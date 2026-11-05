from pathlib import Path

from pyiceberg.transforms import MonthTransform
from transition_energetique_regionale.catalogue import charger_catalogue
from transition_energetique_regionale.open_meteo import creer_session
from transition_energetique_regionale.departements import CODES_REGIONS
import pyarrow.parquet as pq
from datetime import date
import pyarrow as pa
from dotenv import load_dotenv

URL_EXPORT = "https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/eco2mix-regional-cons-def/exports/parquet"
NB_LIGNES_MIN = 2_800_000


def telecharger_export(chemin: str | Path) -> None:
    """Télécharge l'export éCO2mix, sans écraser le fichier existant en cas de coupure.

    Args:
        chemin (str | Path): Le chemin du fichier Parquet à écrire.
    """
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)

    # téléchargement en flux pour éviter de charger tout le fichier en mémoire
    temporaire = chemin.with_suffix(".tmp")

    session = creer_session()
    with session.get(URL_EXPORT, stream=True, timeout=(30, 120)) as reponse:
        reponse.raise_for_status()
        with open(temporaire, "wb") as fichier:
            for bloc in reponse.iter_content(chunk_size=1024 * 1024):
                fichier.write(bloc)
    temporaire.replace(chemin)


def lire_export(chemin: str | Path) -> pa.Table:
    """Lit l'export sans modifier ses données, et ajoute la date d'extraction.

    Args:
        chemin (str | Path): Le chemin du fichier Parquet.

    Returns:
        pa.Table: Les données brutes, avec la colonne date_extraction.
    """
    donnees = pq.read_table(chemin)
    donnees = donnees.append_column(
        "date_extraction",
        pa.repeat(pa.scalar(date.today(), pa.date32()), donnees.num_rows),
    )
    return donnees


def controler_export(donnees: pa.Table) -> None:
    """Refuse un export incomplet, avant de remplacer la table.

    Args:
        donnees (pa.Table): Les données de l'export.

    Raises:
        ValueError: Si l'export a trop peu de lignes, si les régions ne sont pas
            celles attendues, ou si leurs nombres de lignes diffèrent.
    """
    if donnees.num_rows < NB_LIGNES_MIN:
        raise ValueError(f"{donnees.num_rows} lignes, minimum {NB_LIGNES_MIN}")

    comptes = {
        ligne["code_insee_region"]: ligne["date_heure_count"]
        for ligne in donnees.group_by("code_insee_region")
        .aggregate([("date_heure", "count")])
        .to_pylist()
    }

    if set(comptes) != set(CODES_REGIONS):
        raise ValueError(f"Régions inattendues : {sorted(comptes, key=str)}")

    if len(set(comptes.values())) != 1:
        raise ValueError(f"Nombres de lignes différents selon les régions : {comptes}")


def ecrire_table(donnees: pa.Table) -> None:
    """Remplace le contenu de bronze.eco2mix_regional, en la créant et en la partitionnant par mois si besoin.

    Args:
        donnees (pa.Table): Les données de l'export.
    """
    catalogue = charger_catalogue()
    catalogue.create_namespace_if_not_exists("bronze")
    table = catalogue.create_table_if_not_exists(
        "bronze.eco2mix_regional", schema=donnees.schema
    )

    if not table.spec().fields:
        with table.update_spec() as evolution:
            evolution.add_field("date_heure", MonthTransform(), "date_heure_month")

    table.overwrite(donnees)


if __name__ == "__main__":
    load_dotenv()

    chemin = Path("data/eco2mix-regional-cons-def.parquet")
    telecharger_export(chemin)
    donnees = lire_export(chemin)
    controler_export(donnees)
    ecrire_table(donnees)
