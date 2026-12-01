"""Maintenance du lac et procédure d'effacement, selon docker/maintenance/cycle_de_vie.yml.

Quatre opérations par table Bronze, dans cet ordre :
  1. purge : suppression des lignes plus anciennes que la durée de conservation ;
  2. compactage : réécriture en un fichier de chaque partition passée trop fragmentée ;
  3. expiration : retrait des snapshots trop anciens (fin du time travel), sauf les N derniers
     et ceux qu'un tag ou une branche référence, encore utilisés ;
  4. orphelins : suppression des fichiers que plus aucun snapshot ne référence.

L'expiration ne retire que des métadonnées : sans l'étape 4, une ligne effacée resterait dans
les fichiers Parquet du stockage. C'est ce qui rend l'effacement réel (droit à l'effacement).

Par défaut, rien n'est modifié : le rapport indique seulement ce qui serait fait.
"""

import argparse
import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import yaml
from pyarrow import fs
from pyiceberg.expressions import And, BooleanExpression, GreaterThanOrEqual, LessThan, parser
from pyiceberg.table import Table
from pyiceberg.transforms import DayTransform, MonthTransform

from transition_energetique_regionale.catalogue import charger_catalogue

RACINE = Path(__file__).resolve().parents[2]
FICHIER_CYCLE_DE_VIE = RACINE / "docker" / "maintenance" / "cycle_de_vie.yml"
NAMESPACE = "bronze"


@dataclass
class Rapport:
    """Ce que la maintenance a fait (ou ferait, en simulation) sur une table."""

    table: str
    simulation: bool
    lignes_purgees: int = 0
    partitions_compactees: list[str] = field(default_factory=list)
    snapshots_expires: list[int] = field(default_factory=list)
    orphelins: list[str] = field(default_factory=list)
    octets_liberes: int = 0
    avertissements: list[str] = field(default_factory=list)


def lire_cycle_de_vie(fichier: Path = FICHIER_CYCLE_DE_VIE) -> dict:
    return yaml.safe_load(fichier.read_text())


def systeme_fichiers(table: Table) -> fs.S3FileSystem:
    """Accès au stockage avec les identifiants fournis par Polaris pour cette table seulement.

    Ils permettent de lister et de supprimer dans le dossier de la table, et nulle part ailleurs.
    """
    p = table.io.properties
    return fs.S3FileSystem(
        access_key=p["s3.access-key-id"], secret_key=p["s3.secret-access-key"],
        session_token=p.get("s3.session-token"), endpoint_override=p["s3.endpoint"],
        scheme="http" if p["s3.endpoint"].startswith("http:") else "https",
        region=p.get("s3.region", "us-east-1"), force_virtual_addressing=False,
    )


def sans_schema(chemin: str) -> str:
    """s3://bucket/cle devient bucket/cle, comme dans les listes de pyarrow."""
    return chemin.split("://", 1)[-1]


# --- 1. purge ---


def purger(table: Table, regle: dict, maintenant: datetime, appliquer: bool) -> int:
    """Supprime les lignes plus anciennes que la durée de conservation de la table.

    Returns:
        int: Le nombre de lignes supprimées (ou à supprimer).
    """
    if regle.get("conservation") == "illimitée" or not table.current_snapshot():
        return 0
    limite = maintenant - timedelta(days=regle["conservation"])
    filtre = LessThan(regle["colonne_date"], limite.isoformat())
    nombre = table.scan(row_filter=filtre, selected_fields=(regle["colonne_date"],)).to_arrow().num_rows
    if nombre and appliquer:
        table.delete(filtre)
    return nombre


# --- 2. compactage ---


def bornes_partition(transformation, valeur: date) -> tuple[datetime, datetime]:
    """Début et fin (exclue) d'une partition par jour ou par mois, en UTC."""
    debut = datetime(valeur.year, valeur.month, valeur.day, tzinfo=timezone.utc)
    if isinstance(transformation, DayTransform):
        return debut, debut + timedelta(days=1)
    if isinstance(transformation, MonthTransform):
        mois_suivant = date(valeur.year + valeur.month // 12, valeur.month % 12 + 1, 1)
        return debut, datetime(mois_suivant.year, mois_suivant.month, 1, tzinfo=timezone.utc)
    raise ValueError(f"Compactage non prévu pour la transformation {transformation}")


def partitions_a_compacter(table: Table, seuil: int, aujourdhui: date) -> list[date]:
    """Partitions passées qui comptent plus de `seuil` fichiers de données.

    La partition du jour est exclue : le consommateur temps réel y écrit encore, et un
    compactage concurrent ferait échouer l'un des deux commits.
    """
    champ = table.spec().fields[0]
    comptes: dict[date, int] = {}
    for partition in table.inspect.files().column("partition").to_pylist():
        valeur = partition[champ.name]
        comptes[valeur] = comptes.get(valeur, 0) + 1
    return sorted(v for v, n in comptes.items() if n > seuil and v < aujourdhui)


def compacter(table: Table, regle: dict, aujourdhui: date, appliquer: bool) -> list[str]:
    """Réécrit en un seul fichier chaque partition passée trop fragmentée.

    PyIceberg 0.12 n'a pas de réécriture des fichiers : la partition est relue, puis remplacée
    par son propre contenu (overwrite limité à la partition).

    Returns:
        list: Les partitions compactées (ou à compacter).
    """
    if "compactage" not in regle or not table.spec().fields:
        return []
    champ = table.spec().fields[0]
    colonne = table.schema().find_field(champ.source_id).name
    partitions = partitions_a_compacter(table, regle["compactage"]["seuil_fichiers"], aujourdhui)
    for valeur in partitions if appliquer else []:
        debut, fin = bornes_partition(champ.transform, valeur)
        filtre = And(GreaterThanOrEqual(colonne, debut.isoformat()), LessThan(colonne, fin.isoformat()))
        table.overwrite(table.scan(row_filter=filtre).to_arrow(), overwrite_filter=filtre)
        table = table.refresh()
    return [p.isoformat() for p in partitions]


# --- 3. expiration ---


def snapshots_proteges(table: Table) -> set[int]:
    """Snapshots référencés par une branche (dont main) ou un tag : encore utilisés."""
    return {ref.snapshot_id for ref in table.metadata.refs.values()}


def snapshots_a_expirer(table: Table, historique_jours: int, minimum: int, maintenant: datetime) -> list[int]:
    """Snapshots plus anciens que l'historique prévu, hors des `minimum` plus récents et des protégés."""
    limite_ms = (maintenant - timedelta(days=historique_jours)).timestamp() * 1000
    recents_d_abord = sorted(table.snapshots(), key=lambda s: s.timestamp_ms, reverse=True)
    proteges = snapshots_proteges(table)
    return [s.snapshot_id for s in recents_d_abord[minimum:]
            if s.timestamp_ms < limite_ms and s.snapshot_id not in proteges]


def expirer(table: Table, snapshots: list[int], appliquer: bool) -> list[int]:
    if snapshots and appliquer:
        table.maintenance.expire_snapshots().by_ids(snapshots).commit()
    return snapshots


# --- 4. orphelins ---


def fichiers_references(table: Table) -> set[str]:
    """Tous les fichiers encore utiles : données et suppressions de tous les snapshots restants,
    manifestes, listes de manifestes, fichiers de métadonnées et de statistiques."""
    references = {sans_schema(c) for c in table.inspect.all_files().column("file_path").to_pylist()}
    references |= {sans_schema(c) for c in table.inspect.all_manifests().column("path").to_pylist()}
    references |= {sans_schema(s.manifest_list) for s in table.snapshots()}
    references |= {sans_schema(e.metadata_file) for e in table.metadata.metadata_log}
    references |= {sans_schema(s.statistics_path) for s in table.metadata.statistics}
    references.add(sans_schema(table.metadata_location))
    return references


def fichiers_orphelins(table: Table, s3: fs.FileSystem, delai: timedelta, maintenant: datetime) -> list[fs.FileInfo]:
    """Fichiers du dossier de la table que rien ne référence, plus anciens que le délai.

    Les fichiers de métadonnées (.metadata.json) sont toujours gardés : ils ne contiennent
    aucune valeur des données, et retracent l'historique des modifications de la table.
    """
    references = fichiers_references(table)
    selecteur = fs.FileSelector(sans_schema(table.location()), recursive=True, allow_not_found=True)
    return [
        info for info in s3.get_file_info(selecteur)
        if info.type == fs.FileType.File
        and info.path not in references
        and not info.path.endswith(".metadata.json")
        and info.mtime < maintenant - delai
    ]


def supprimer_orphelins(s3: fs.FileSystem, orphelins: list[fs.FileInfo], appliquer: bool) -> int:
    if appliquer:
        for info in orphelins:
            s3.delete_file(info.path)
    return sum(info.size for info in orphelins)


# --- une table, puis tout le lac ---


def maintenir(table: Table, nom: str, regle: dict, cycle: dict, maintenant: datetime, appliquer: bool) -> Rapport:
    rapport = Rapport(table=nom, simulation=not appliquer)
    rapport.lignes_purgees = purger(table, regle, maintenant, appliquer)
    table = table.refresh()
    rapport.partitions_compactees = compacter(table, regle, maintenant.date(), appliquer)
    table = table.refresh()
    a_expirer = snapshots_a_expirer(table, regle["historique_jours"], regle["snapshots_minimum"], maintenant)
    rapport.snapshots_expires = expirer(table, a_expirer, appliquer)
    table = table.refresh()
    s3 = systeme_fichiers(table)
    # En simulation, les snapshots à expirer sont encore là : leurs fichiers ne sont pas comptés.
    orphelins = fichiers_orphelins(table, s3, timedelta(days=cycle["orphelins"]["delai_jours"]), maintenant)
    rapport.orphelins = [info.path for info in orphelins]
    rapport.octets_liberes = supprimer_orphelins(s3, orphelins, appliquer)
    return rapport


def maintenir_lac(
    tables: list[str] | None = None, appliquer: bool = False, maintenant: datetime | None = None
) -> list[Rapport]:
    """Applique le cycle de vie à chaque table Bronze qu'il décrit.

    Raises:
        RuntimeError: Si une table Bronze n'a pas de règle : sans règle, rien ne la protège ni ne la purge.
    """
    cycle, catalogue = lire_cycle_de_vie(), charger_catalogue("MAINTENANCE")
    maintenant = maintenant or datetime.now(timezone.utc)
    existantes = sorted(nom for _, nom in catalogue.list_tables(NAMESPACE))
    if sans_regle := set(existantes) - set(cycle["tables"]):
        raise RuntimeError(f"Tables sans règle de cycle de vie : {', '.join(sorted(sans_regle))}")
    rapports = []
    for nom in tables or existantes:
        table = catalogue.load_table(f"{NAMESPACE}.{nom}")
        rapports.append(maintenir(table, nom, cycle["tables"][nom], cycle, maintenant, appliquer))
    return rapports


# --- procédure d'effacement (droit à l'effacement) ---


def effacer(nom: str, filtre: str, appliquer: bool = False) -> Rapport:
    """Efface des lignes pour de bon : suppression, expiration de tout l'historique de la table,
    puis suppression immédiate des fichiers qui les contenaient encore.

    À lancer quand personne n'écrit dans la table : les orphelins sont supprimés sans délai.

    Raises:
        RuntimeError: Si un tag retient un ancien snapshot : il garderait les lignes lisibles.
            Le tag doit être retiré (ou la demande refusée, avec sa justification) avant.
    """
    table = charger_catalogue("MAINTENANCE").load_table(f"{NAMESPACE}.{nom}")
    rapport = Rapport(table=nom, simulation=not appliquer)
    if tags := [n for n, ref in table.metadata.refs.items() if n != "main"]:
        raise RuntimeError(f"Références qui retiennent l'historique de {nom} : {', '.join(tags)}")

    condition: BooleanExpression = parser.parse(filtre)
    rapport.lignes_purgees = table.scan(row_filter=condition).to_arrow().num_rows
    if appliquer and rapport.lignes_purgees:
        table.delete(condition)
    table = table.refresh()
    courant = table.current_snapshot().snapshot_id if table.current_snapshot() else None
    rapport.snapshots_expires = expirer(
        table, [s.snapshot_id for s in table.snapshots() if s.snapshot_id != courant], appliquer
    )
    table = table.refresh()
    s3 = systeme_fichiers(table)
    orphelins = fichiers_orphelins(table, s3, timedelta(0), datetime.now(timezone.utc) + timedelta(minutes=1))
    rapport.orphelins = [info.path for info in orphelins]
    rapport.octets_liberes = supprimer_orphelins(s3, orphelins, appliquer)
    return rapport


PERSONNES_FICTIVES = [
    {"personne_id": "P-001", "nom": "Jeanne Fictive", "commune": "Rouen", "consommation_annuelle_kwh": 4200},
    {"personne_id": "P-002", "nom": "Paul Exemple", "commune": "Caen", "consommation_annuelle_kwh": 3100},
    {"personne_id": "P-003", "nom": "Lina Témoin", "commune": "Évreux", "consommation_annuelle_kwh": 5600},
]


def remplir_temoin() -> int:
    """Écrit les personnes fictives dans bronze.temoin_effacement, pour la démonstration."""
    table = charger_catalogue("MAINTENANCE").load_table(f"{NAMESPACE}.temoin_effacement")
    lignes = [p | {"date_collecte": date.today()} for p in PERSONNES_FICTIVES]
    table.append(pa.Table.from_pylist(lignes, schema=table.schema().as_arrow()))
    return len(lignes)


def chercher(nom: str, colonne: str, valeur: str) -> dict:
    """Où une valeur est-elle encore présente ? Dans la table, dans son historique (time travel),
    et dans les fichiers Parquet du stockage, référencés ou non.

    C'est la preuve d'un effacement : les trois comptes doivent être à zéro.
    """
    table = charger_catalogue("MAINTENANCE").load_table(f"{NAMESPACE}.{nom}")
    condition = parser.parse(f"{colonne} = '{valeur}'")
    courant = table.scan(row_filter=condition).to_arrow().num_rows if table.current_snapshot() else 0
    historique = [s.snapshot_id for s in table.snapshots()
                  if table.scan(row_filter=condition, snapshot_id=s.snapshot_id).to_arrow().num_rows]
    s3 = systeme_fichiers(table)
    selecteur = fs.FileSelector(f"{sans_schema(table.location())}/data", recursive=True, allow_not_found=True)
    fichiers = []
    for info in s3.get_file_info(selecteur):
        if info.type == fs.FileType.File and info.path.endswith(".parquet"):
            valeurs = pq.read_table(info.path, columns=[colonne], filesystem=s3).column(colonne).to_pylist()
            if valeur in valeurs:
                fichiers.append(info.path)
    return {"table_courante": courant, "snapshots_qui_la_contiennent": historique, "fichiers_qui_la_contiennent": fichiers}


def afficher(rapports: list[Rapport]) -> None:
    for r in rapports:
        mode = "simulation" if r.simulation else "appliqué"
        print(f"{r.table:22} [{mode}] lignes purgées {r.lignes_purgees}, partitions compactées "
              f"{len(r.partitions_compactees)}, snapshots expirés {len(r.snapshots_expires)}, "
              f"orphelins {len(r.orphelins)} ({r.octets_liberes / 1_048_576:.1f} Mo)")


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv(RACINE / ".env")
    analyseur = argparse.ArgumentParser(description="Maintenance du lac et procédure d'effacement")
    actions = analyseur.add_subparsers(dest="action", required=True)
    entretien = actions.add_parser("maintenir", help="appliquer le cycle de vie aux tables Bronze")
    entretien.add_argument("tables", nargs="*", help="tables à traiter (toutes par défaut)")
    entretien.add_argument("--appliquer", action="store_true", help="modifier (simulation par défaut)")
    effacement = actions.add_parser("effacer", help="effacer des lignes pour de bon")
    effacement.add_argument("table")
    effacement.add_argument("filtre", help="par exemple : personne_id = 'P-001'")
    effacement.add_argument("--appliquer", action="store_true", help="modifier (simulation par défaut)")
    actions.add_parser("temoin", help="écrire les personnes fictives de la démonstration d'effacement")
    recherche = actions.add_parser("chercher", help="où une valeur est-elle encore présente ?")
    recherche.add_argument("table")
    recherche.add_argument("colonne")
    recherche.add_argument("valeur")
    arguments = analyseur.parse_args()

    if arguments.action == "maintenir":
        afficher(maintenir_lac(arguments.tables or None, arguments.appliquer))
    elif arguments.action == "effacer":
        afficher([effacer(arguments.table, arguments.filtre, arguments.appliquer)])
    elif arguments.action == "temoin":
        print(f"{remplir_temoin()} personnes fictives écrites dans {NAMESPACE}.temoin_effacement")
    else:
        print(json.dumps(chercher(arguments.table, arguments.colonne, arguments.valeur), indent=2, ensure_ascii=False))
