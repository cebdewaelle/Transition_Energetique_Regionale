import csv
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

from transition_energetique_regionale.departements import (
    CODES_REGIONS,
    NB_DEPARTEMENTS,
    _get_json,
    recuperer_departements,
)

# Fichiers versionnés des variables météo et des filières.
DOSSIER_REFERENCE = Path(__file__).resolve().parents[2] / "donnees_reference"

# Insertion ou mise à jour : relancer l'import ne crée pas de doublon.
REQUETES = {
    "region": """
        INSERT INTO region (code_region, nom_region)
        VALUES (%(code_region)s, %(nom_region)s)
        ON CONFLICT (code_region) DO UPDATE SET nom_region = EXCLUDED.nom_region
    """,
    "departement": """
        INSERT INTO departement (code_departement, nom, population, longitude, latitude, code_region)
        VALUES (%(code_departement)s, %(nom)s, %(population)s, %(longitude)s, %(latitude)s, %(code_region)s)
        ON CONFLICT (code_departement) DO UPDATE SET
            nom = EXCLUDED.nom,
            population = EXCLUDED.population,
            longitude = EXCLUDED.longitude,
            latitude = EXCLUDED.latitude,
            code_region = EXCLUDED.code_region
    """,
    "variable_meteo": """
        INSERT INTO variable_meteo (code_variable, libelle, unite, critere_ponderation)
        VALUES (%(code_variable)s, %(libelle)s, %(unite)s, %(critere_ponderation)s)
        ON CONFLICT (code_variable) DO UPDATE SET
            libelle = EXCLUDED.libelle,
            unite = EXCLUDED.unite,
            critere_ponderation = EXCLUDED.critere_ponderation
    """,
    "filiere": """
        INSERT INTO filiere (code_filiere, libelle, est_renouvelable, code_variable)
        VALUES (%(code_filiere)s, %(libelle)s, %(est_renouvelable)s, %(code_variable)s)
        ON CONFLICT (code_filiere) DO UPDATE SET
            libelle = EXCLUDED.libelle,
            est_renouvelable = EXCLUDED.est_renouvelable,
            code_variable = EXCLUDED.code_variable
    """,
}

# Ordre imposé par les clés étrangères : une table référencée est remplie avant celles qui la référencent.
ORDRE_IMPORT = ["region", "departement", "variable_meteo", "filiere"]


def recuperer_regions() -> list[dict]:
    """Interroge l'API Géo et garde les 12 régions couvertes par éCO2mix.

    Returns:
        list: Une liste de dictionnaires (code_region, nom_region).
    """
    regions = [
        {"code_region": region["code"], "nom_region": region["nom"]}
        for region in _get_json("/regions")
        if region["code"] in CODES_REGIONS
    ]
    if len(regions) != len(CODES_REGIONS):
        raise ValueError(f"{len(regions)} régions au lieu de {len(CODES_REGIONS)}")
    return regions


def lire_csv(nom: str) -> list[dict]:
    """Lit un fichier CSV du dossier donnees_reference.

    Args:
        nom (str): Le nom du fichier, sans le dossier.

    Returns:
        list: Une liste de dictionnaires, un par ligne.
    """
    with open(DOSSIER_REFERENCE / nom, encoding="utf-8", newline="") as fichier:
        return list(csv.DictReader(fichier))


def lire_filieres() -> list[dict]:
    """Lit les filières et convertit les colonnes au format de la base.

    Returns:
        list: Une liste de dictionnaires, avec est_renouvelable en booléen et code_variable
        à None quand aucune variable n'explique la filière.
    """
    filieres = []
    for ligne in lire_csv("filieres.csv"):
        if ligne["est_renouvelable"] not in ("true", "false"):
            raise ValueError(f"est_renouvelable invalide pour {ligne['code_filiere']}")
        filieres.append(
            {
                **ligne,
                "est_renouvelable": ligne["est_renouvelable"] == "true",
                "code_variable": ligne["code_variable"] or None,
            }
        )
    return filieres


def connecter() -> psycopg.Connection:
    """Ouvre une connexion à la base de référence avec le rôle d'import.

    Returns:
        psycopg.Connection: La connexion.
    """
    return psycopg.connect(
        host=os.environ.get("REFERENTIEL_HOST", "localhost"),
        port=os.environ.get("REFERENTIEL_PORT", "5432"),
        dbname=os.environ["REFERENTIEL_DB"],
        user=os.environ["REFERENTIEL_IMPORT_USER"],
        password=os.environ["REFERENTIEL_IMPORT_PASSWORD"],
    )


def importer(connexion: psycopg.Connection, donnees: dict[str, list[dict]]) -> dict[str, int]:
    """Écrit les données dans la base, en une seule transaction.

    Si une ligne est refusée (contrainte, clé étrangère), rien n'est écrit : la base n'est
    jamais laissée à moitié remplie.

    Args:
        connexion (psycopg.Connection): La connexion à la base de référence.
        donnees (dict): Les lignes de chaque table, par nom de table.

    Returns:
        dict: Le nombre de lignes de chaque table après l'import.
    """
    comptes = {}
    with connexion.transaction():
        with connexion.cursor() as curseur:
            for table in ORDRE_IMPORT:
                curseur.executemany(REQUETES[table], donnees[table])
            for table in ORDRE_IMPORT:
                curseur.execute(f"SELECT count(*) FROM {table}")
                comptes[table] = curseur.fetchone()[0]
    return comptes


def preparer_donnees() -> dict[str, list[dict]]:
    """Rassemble les lignes à importer, depuis l'API Géo et les fichiers versionnés.

    Returns:
        dict: Les lignes de chaque table, par nom de table.
    """
    departements = recuperer_departements()
    if len(departements) != NB_DEPARTEMENTS:
        raise ValueError(f"{len(departements)} départements au lieu de {NB_DEPARTEMENTS}")

    return {
        "region": recuperer_regions(),
        "departement": departements,
        "variable_meteo": lire_csv("variables_meteo.csv"),
        "filiere": lire_filieres(),
    }


if __name__ == "__main__":
    load_dotenv()

    # Les appels à l'API passent avant la connexion : une panne réseau ne bloque pas la base.
    donnees = preparer_donnees()
    with connecter() as connexion:
        comptes = importer(connexion, donnees)

    for table, nombre in comptes.items():
        print(f"{table} : {nombre} lignes")
