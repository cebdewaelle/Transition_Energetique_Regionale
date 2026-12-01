import os
from datetime import date

import psycopg
import pyarrow as pa
from dotenv import load_dotenv
from psycopg.rows import dict_row

from transition_energetique_regionale.catalogue import charger_catalogue, verifier_namespace
from transition_energetique_regionale.departements import (
    CODES_REGIONS,
    NB_DEPARTEMENTS,
)
from transition_energetique_regionale.departements import SCHEMA as SCHEMA_DEPARTEMENTS

# Requêtes d'extraction depuis la base de référence (rôle en lecture seule).
REQUETES = {
    # Toutes les régions du référentiel : elles sont déjà limitées à la métropole hors Corse.
    "ref_regions": """
        SELECT code_region, nom_region
        FROM region
        ORDER BY code_region
    """,
    # Jointure interne : un département sans région connue ne passe pas, même si la clé
    # étrangère de la base l'interdit déjà. Les colonnes suivent le schéma Bronze existant.
    # Les coordonnées, exactes en base (numeric), sont converties en flottants pour le lac :
    # le schéma Bronze et ses lecteurs (météo, Silver) les attendent en float64.
    "ref_departements": """
        SELECT d.code_departement, d.nom, d.code_region,
               d.longitude::double precision AS longitude,
               d.latitude::double precision AS latitude,
               d.population
        FROM departement AS d
        INNER JOIN region AS r ON r.code_region = d.code_region
        ORDER BY d.code_departement
    """,
    # Jointure externe : une filière sans variable météo (nucléaire, thermique…) est gardée,
    # avec des colonnes de variable vides.
    "ref_filieres": """
        SELECT f.code_filiere, f.libelle, f.est_renouvelable, f.code_variable,
               v.libelle AS libelle_variable, v.unite, v.critere_ponderation
        FROM filiere AS f
        LEFT JOIN variable_meteo AS v ON v.code_variable = f.code_variable
        ORDER BY f.code_filiere
    """,
}

SCHEMAS = {
    "ref_regions": pa.schema(
        [
            ("code_region", pa.string()),
            ("nom_region", pa.string()),
            ("date_extraction", pa.date32()),
        ]
    ),
    "ref_departements": SCHEMA_DEPARTEMENTS,
    "ref_filieres": pa.schema(
        [
            ("code_filiere", pa.string()),
            ("libelle", pa.string()),
            ("est_renouvelable", pa.bool_()),
            ("code_variable", pa.string()),
            ("libelle_variable", pa.string()),
            ("unite", pa.string()),
            ("critere_ponderation", pa.string()),
            ("date_extraction", pa.date32()),
        ]
    ),
}

# Nombre de lignes attendu pour chaque table, ou None si seul un minimum de 1 est exigé.
NB_LIGNES_ATTENDUES = {
    "ref_regions": len(CODES_REGIONS),
    "ref_departements": NB_DEPARTEMENTS,
    "ref_filieres": None,
}


def connecter_lecture() -> psycopg.Connection:
    """Ouvre une connexion à la base de référence avec le rôle de lecture seule.

    Returns:
        psycopg.Connection: La connexion.
    """
    return psycopg.connect(
        host=os.environ.get("REFERENTIEL_HOST", "localhost"),
        port=os.environ.get("REFERENTIEL_PORT", "5432"),
        dbname=os.environ["REFERENTIEL_DB"],
        user=os.environ["REFERENTIEL_LECTURE_USER"],
        password=os.environ["REFERENTIEL_LECTURE_PASSWORD"],
    )


def extraire(connexion: psycopg.Connection, table: str) -> list[dict]:
    """Exécute la requête d'extraction d'une table et ajoute la date d'extraction.

    Args:
        connexion (psycopg.Connection): La connexion à la base de référence.
        table (str): Le nom de la table Bronze à alimenter.

    Returns:
        list: Une liste de dictionnaires, un par ligne.
    """
    with connexion.cursor(row_factory=dict_row) as curseur:
        lignes = curseur.execute(REQUETES[table]).fetchall()
    date_extraction = date.today()
    return [{**ligne, "date_extraction": date_extraction} for ligne in lignes]


def controler(table: str, lignes: list[dict]) -> None:
    """Refuse une extraction vide ou incomplète, avant de remplacer la table Bronze.

    Args:
        table (str): Le nom de la table Bronze.
        lignes (list): Les lignes extraites.

    Raises:
        ValueError: Si le nombre de lignes n'est pas celui attendu.
    """
    attendu = NB_LIGNES_ATTENDUES[table]
    if not lignes:
        raise ValueError(f"{table} : aucune ligne extraite")
    if attendu is not None and len(lignes) != attendu:
        raise ValueError(f"{table} : {len(lignes)} lignes au lieu de {attendu}")


def ecrire_table(table: str, lignes: list[dict]) -> None:
    """Remplace le contenu d'une table de référence en Bronze.

    Args:
        table (str): Le nom de la table, sans le namespace.
        lignes (list): Les lignes à écrire.
    """
    donnees = pa.Table.from_pylist(lignes, schema=SCHEMAS[table])
    catalogue = charger_catalogue()
    verifier_namespace(catalogue, "bronze")
    iceberg = catalogue.create_table_if_not_exists(f"bronze.{table}", schema=SCHEMAS[table])
    iceberg.overwrite(donnees)


def extraire_vers_bronze() -> dict[str, int]:
    """Extrait les tables de la base de référence et les écrit en Bronze.

    Toutes les extractions sont contrôlées avant la première écriture : une table de
    référence incomplète n'en remplace aucune.

    Returns:
        dict: Le nombre de lignes écrites, par table Bronze.
    """
    with connecter_lecture() as connexion:
        extractions = {table: extraire(connexion, table) for table in REQUETES}
    for table, lignes in extractions.items():
        controler(table, lignes)

    for table, lignes in extractions.items():
        ecrire_table(table, lignes)
    return {table: len(lignes) for table, lignes in extractions.items()}


if __name__ == "__main__":
    load_dotenv()

    for table, nombre in extraire_vers_bronze().items():
        print(f"bronze.{table} : {nombre} lignes")
