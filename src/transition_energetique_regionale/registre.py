from datetime import date
from pathlib import Path

from transition_energetique_regionale.catalogue import charger_catalogue, verifier_namespace
from transition_energetique_regionale.departements import CODES_REGIONS
from transition_energetique_regionale.odre import telecharger_export, lire_export
import pyarrow as pa
from dotenv import load_dotenv

URL_EXPORT = "https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/registre-national-installation-production-stockage-electricite-agrege/exports/parquet"
NB_LIGNES_MIN = 130_000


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

    manquantes = set(CODES_REGIONS) - set(donnees["coderegion"].to_pylist())
    if manquantes:
        raise ValueError(f"Régions manquantes : {sorted(manquantes)}")


def ecrire_table(donnees: pa.Table, annee: int | None = None) -> None:
    """Remplace le contenu de bronze.registre, puis tague la version de l'année.

    Le tag registre-AAAA protège cette version de l'expiration des snapshots : les rapports
    qui la citent peuvent toujours la relire (time travel). Un second chargement la même année
    déplace le tag sur la nouvelle version.

    Args:
        donnees (pa.Table): Les données de l'export.
        annee (int): L'année de la version (l'année en cours par défaut).
    """
    catalogue = charger_catalogue()
    verifier_namespace(catalogue, "bronze")
    table = catalogue.create_table_if_not_exists(
        "bronze.registre", schema=donnees.schema
    )

    table.overwrite(donnees)
    taguer_version(table.refresh(), f"registre-{annee or date.today().year}")


def taguer_version(table, nom: str) -> None:
    """Pose (ou déplace) un tag sur le snapshot courant de la table."""
    gestion = table.manage_snapshots()
    if nom in table.metadata.refs:
        gestion = gestion.remove_tag(nom)
    gestion.create_tag(table.current_snapshot().snapshot_id, nom).commit()


if __name__ == "__main__":
    load_dotenv()

    chemin = Path("data/registre-installations.parquet")
    telecharger_export(URL_EXPORT, chemin)
    donnees = lire_export(chemin)
    controler_export(donnees)
    ecrire_table(donnees)
