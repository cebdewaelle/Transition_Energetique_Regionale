"""Compléments de documentation que les connecteurs d'OpenMetadata n'appliquent pas seuls."""

import json
from pathlib import Path
from urllib.parse import quote

from transition_energetique_regionale.catalogue_donnees.api import OpenMetadata

SERVICE_CLICKHOUSE = "lakehouse-clickhouse"


def nom_complet_table(schema: str, table: str) -> str:
    """Nom complet (FQN) d'une table de ClickHouse dans le catalogue.

    Un nom qui contient un point est entouré de guillemets : bronze.registre, dans la base
    polaris, devient lakehouse-clickhouse.default.polaris."bronze.registre".
    """
    if "." in table:
        table = f'"{table}"'
    return f"{SERVICE_CLICKHOUSE}.default.{schema}.{table}"


def completer_colonnes_sources(om: OpenMetadata, manifeste: Path) -> int:
    """Reporte sur les tables Bronze les descriptions de colonnes des sources dbt.

    Le connecteur dbt 2.1.1 ne trouve pas les colonnes d'une table dont le nom contient un point
    (toutes les tables Bronze, vues par ClickHouse dans la base polaris) : il construit leur nom
    complet sans guillemets. Une description déjà saisie dans le catalogue n'est pas écrasée.

    Returns:
        int: Le nombre de colonnes documentées.
    """
    sources = json.loads(manifeste.read_text())["sources"].values()
    documentees = 0
    for source in sources:
        descriptions = {nom: c["description"] for nom, c in source["columns"].items() if c.get("description")}
        if not descriptions:
            continue
        fqn = nom_complet_table(source["schema"], source["identifier"])
        table = om.lire(f"v1/tables/name/{quote(fqn, safe='')}", fields="columns")
        if table is None:
            continue
        operations = [
            {"op": "add", "path": f"/columns/{rang}/description", "value": descriptions[colonne["name"]]}
            for rang, colonne in enumerate(table["columns"])
            if colonne["name"] in descriptions and not colonne.get("description")
        ]
        if operations:
            om.modifier(f"v1/tables/{table['id']}", operations)
            documentees += len(operations)
    return documentees


# Route de l'API par type d'entité.
ROUTES = {"table": "tables", "topic": "topics", "pipeline": "pipelines", "container": "containers"}


def appliquer_lignage(om: OpenMetadata, liens: list[dict]) -> int:
    """Crée ou met à jour les liens de lignage déclarés (PUT idempotent).

    Raises:
        KeyError: Si une entité d'un lien n'existe pas dans le catalogue.

    Returns:
        int: Le nombre de liens appliqués.
    """
    def reference(extremite: dict) -> dict:
        entite = om.lire(f"v1/{ROUTES[extremite['type']]}/name/{quote(extremite['nom'], safe='')}")
        if entite is None:
            raise KeyError(f"Entité absente du catalogue : {extremite['type']} {extremite['nom']}")
        return {"id": entite["id"], "type": extremite["type"]}

    for lien in liens:
        om.ecrire("v1/lineage", {"edge": {
            "fromEntity": reference(lien["de"]), "toEntity": reference(lien["vers"]),
            "lineageDetails": {"description": lien["description"], "source": "Manual"},
        }})
    return len(liens)


def etiquettes(noms: list[str]) -> list[dict]:
    """Tags de classification, posés à la main (et non suggérés par une détection automatique)."""
    return [{"tagFQN": nom, "source": "Classification", "labelType": "Manual", "state": "Confirmed"} for nom in noms]


def proprietes_a_choix(om: OpenMetadata, type_entite: str) -> set[str]:
    """Noms des propriétés personnalisées de type liste à choix, dont la valeur s'écrit en liste."""
    definition = om.lire(f"v1/metadata/types/name/{type_entite}", fields="customProperties") or {}
    return {p["name"] for p in definition.get("customProperties") or [] if p["propertyType"]["name"] == "enum"}


def appliquer_metadonnees(om: OpenMetadata, entites: list[dict]) -> int:
    """Applique description, propriétaire, tags, propriétés et tags de colonnes déclarés.

    Les tags d'autres classifications (posés à la main dans l'interface) sont conservés.

    Raises:
        KeyError: Si une entité n'existe pas dans le catalogue.

    Returns:
        int: Le nombre d'entités documentées.
    """
    for declaree in entites:
        route = ROUTES[declaree["type"]]
        champs = "tags,owners,extension" + (",columns" if declaree["type"] == "table" else "")
        entite = om.lire(f"v1/{route}/name/{quote(declaree['nom'], safe='')}", fields=champs)
        if entite is None:
            raise KeyError(f"Entité absente du catalogue : {declaree['type']} {declaree['nom']}")

        operations = []
        if "description" in declaree:
            operations.append({"op": "add", "path": "/description", "value": declaree["description"].strip()})
        if "proprietaire" in declaree:
            equipe = om.lire(f"v1/teams/name/{declaree['proprietaire']}")
            operations.append({"op": "add", "path": "/owners", "value": [{"id": equipe["id"], "type": "team"}]})
        if "tags" in declaree:
            classifications = {nom.split(".")[0] for nom in declaree["tags"]}
            autres = [t for t in entite.get("tags", []) if t["tagFQN"].split(".")[0] not in classifications]
            operations.append({"op": "add", "path": "/tags", "value": autres + etiquettes(declaree["tags"])})
        if "proprietes" in declaree:
            a_choix = proprietes_a_choix(om, declaree["type"])
            valeurs = {nom: [v] if nom in a_choix and isinstance(v, str) else v for nom, v in declaree["proprietes"].items()}
            operations.append({"op": "add", "path": "/extension", "value": (entite.get("extension") or {}) | valeurs})
        for rang, colonne in enumerate(entite.get("columns", [])):
            if colonne["name"] in declaree.get("colonnes", {}):
                operations.append({"op": "add", "path": f"/columns/{rang}/tags",
                                   "value": etiquettes(declaree["colonnes"][colonne["name"]])})
        if operations:
            om.modifier(f"v1/{route}/{entite['id']}", operations)
    return len(entites)


# Tables du cycle de vie que le connecteur ClickHouse ne catalogue pas (cibles des tests d'accès).
HORS_CATALOGUE = {"sentinelle_controle"}
COMPTES_API = "referentiel-postgres.referentiel.api.utilisateur"


def durees_conservation(cycle: dict) -> list[dict]:
    """La durée de conservation de chaque table Bronze et des comptes de l'API, au format des
    compléments (propriété dureeConservation), à partir du cycle de vie des données."""
    entites = []
    for nom, regle in cycle["tables"].items():
        if nom in HORS_CATALOGUE:
            continue
        lignes = "illimitée" if regle["conservation"] == "illimitée" else f"{regle['conservation']} jours, puis purge"
        texte = f"Lignes : {lignes}. Historique (time travel) : {regle['historique_jours']} jours."
        entites.append({"type": "table", "nom": nom_complet_table("polaris", f"bronze.{nom}"),
                        "proprietes": {"dureeConservation": texte}})
    comptes = cycle["comptes_api"]
    entites.append({"type": "table", "nom": COMPTES_API, "proprietes": {"dureeConservation": (
        f"Désactivation après {comptes['desactivation_apres_inactivite_jours']} jours sans connexion, "
        f"suppression {comptes['suppression_apres_desactivation_jours']} jours après la désactivation, "
        "ou immédiatement sur demande (droit à l'effacement)."
    )}})
    return entites


def resultats_rattachables(manifeste: dict, resultats: dict) -> tuple[dict, int]:
    """Retire des résultats dbt ceux des tests rattachés à une table Bronze (nom avec un point).

    Le connecteur dbt 2.1.1 construit le nom complet de ces tests sans guillemets autour du nom de
    la table : il ne les retrouve pas, et chacun compte comme une erreur. Au-delà de 10 % d'erreurs,
    le passage du connecteur échoue. Les autres résultats sont transmis tels quels.

    Un test est rattaché à la table qu'il vérifie (attached_node), ou, pour un test SQL écrit à la
    main, à sa première dépendance : c'est la règle du connecteur.

    Returns:
        tuple: Les résultats filtrés, et le nombre de résultats retirés.
    """
    pointees = {uid for uid, source in manifeste["sources"].items() if "." in source["identifier"]}

    def rattachement(test: dict) -> str | None:
        return test.get("attached_node") or (test["depends_on"]["nodes"] or [None])[0]

    exclus = {uid for uid, noeud in manifeste["nodes"].items()
              if noeud["resource_type"] == "test" and rattachement(noeud) in pointees}
    gardes = [r for r in resultats["results"] if r["unique_id"] not in exclus]
    return resultats | {"results": gardes}, len(resultats["results"]) - len(gardes)
