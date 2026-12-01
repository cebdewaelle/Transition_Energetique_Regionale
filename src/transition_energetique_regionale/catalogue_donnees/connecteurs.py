"""Lancement des connecteurs d'OpenMetadata, sans Airflow.

Chaque connecteur est décrit par un fichier versionné de docker/openmetadata/connecteurs/, où les
secrets sont des variables ${...}. Au lancement, les variables sont remplacées par celles de
l'environnement, et la configuration complète est écrite dans un fichier temporaire lisible par
le seul utilisateur, supprimé ensuite.

Le client d'OpenMetadata (paquet openmetadata-ingestion) tourne dans un environnement isolé,
créé par uvx : ses nombreuses dépendances ne touchent pas celles du projet.
"""

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

import yaml

from transition_energetique_regionale.catalogue import charger_catalogue
from transition_energetique_regionale.catalogue_donnees.api import client_robot
from transition_energetique_regionale.catalogue_donnees.documentation import (
    appliquer_lignage,
    HORS_CATALOGUE,
    appliquer_metadonnees,
    completer_colonnes_sources,
    durees_conservation,
    resultats_rattachables,
)
from transition_energetique_regionale.indicateurs import compter_tables_documentees, signaler_documentation
from transition_energetique_regionale.maintenance import lire_cycle_de_vie

RACINE = Path(__file__).resolve().parents[3]
DOSSIER_CONNECTEURS = RACINE / "docker" / "openmetadata" / "connecteurs"

PAQUET = "openmetadata-ingestion[clickhouse,dbt,postgres,redpanda,datalake-s3]==2.1.1.0"

# Ordre de lancement : les tables d'abord, puis ce qui s'y rattache (lignage dbt, profil).
# « complements » n'est pas un connecteur : il documente et relie les entités créées par les autres.
CONNECTEURS = ["clickhouse", "dbt", "profilage", "rustfs", "redpanda", "prefect", "postgres", "complements"]
FICHIER_COMPLEMENTS = RACINE / "docker" / "openmetadata" / "complements.yml"

# Commande du client par connecteur : ingest par défaut.
COMMANDES = {"profilage": "profile"}

VARIABLE = re.compile(r"\$\{(\w+)\}")


def remplacer_variables(valeur, variables: dict):
    """Remplace les ${NOM} dans toutes les chaînes d'une configuration.

    Raises:
        KeyError: Si une variable n'est pas définie.
    """
    if isinstance(valeur, dict):
        return {cle: remplacer_variables(v, variables) for cle, v in valeur.items()}
    if isinstance(valeur, list):
        return [remplacer_variables(v, variables) for v in valeur]
    if isinstance(valeur, str):
        return VARIABLE.sub(lambda m: str(variables[m.group(1)]), valeur)
    return valeur


def charger_configuration(nom: str, variables: dict) -> dict:
    """Lit la configuration d'un connecteur et y ajoute l'accès au serveur OpenMetadata."""
    configuration = yaml.safe_load((DOSSIER_CONNECTEURS / f"{nom}.yml").read_text())
    configuration["workflowConfig"] = {
        "loggerLevel": "INFO",
        "openMetadataServerConfig": {
            "hostPort": "${OPENMETADATA_URL}",
            "authProvider": "openmetadata",
            "securityConfig": {"jwtToken": "${OPENMETADATA_JWT_TOKEN}"},
        },
    }
    return remplacer_variables(configuration, variables)


def manifeste_stockage() -> dict:
    """Décrit, pour le connecteur S3, le dossier de données de chaque table Bronze.

    Le manifeste est tiré de Polaris (emplacement et partitionnement de chaque table) : une
    nouvelle table Bronze apparaît dans le catalogue du stockage sans rien modifier.
    """
    catalogue = charger_catalogue()
    entrees = []
    for identifiant in sorted(catalogue.list_tables("bronze")):
        table = catalogue.load_table(identifiant)
        bucket, chemin = table.location().removeprefix("s3://").split("/", 1)
        partitions = [champ.name for champ in table.spec().fields]
        entree = {"containerName": bucket, "dataPath": f"{chemin}/data", "structureFormat": "parquet"}
        if partitions:
            entree |= {"isPartitioned": True,
                       "partitionColumns": [{"name": nom, "dataType": "STRING"} for nom in partitions]}
        entrees.append(entree)
    return {"entries": entrees}


def ecrire_prive(dossier: Path, nom: str, contenu: str) -> Path:
    """Écrit un fichier lisible par le seul utilisateur courant (il contient des secrets)."""
    chemin = dossier / nom
    descripteur = os.open(chemin, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descripteur, "w") as fichier:
        fichier.write(contenu)
    return chemin


def executer(nom: str) -> str:
    """Lance un connecteur et renvoie la fin de son journal.

    Raises:
        RuntimeError: Si le connecteur échoue.
    """
    if nom == "complements":
        complements, om = yaml.safe_load(FICHIER_COMPLEMENTS.read_text()), client_robot()
        entites = appliquer_metadonnees(om, complements["entites"])
        durees = appliquer_metadonnees(om, durees_conservation(lire_cycle_de_vie()))
        liens = appliquer_lignage(om, complements["liens"])
        # Indicateur O7 : les tables Bronze complètement documentées, une fois les compléments posés.
        documentees, total = compter_tables_documentees(om, HORS_CATALOGUE)
        signaler_documentation(documentees, total)
        return (f"Entités documentées : {entites}\nDurées de conservation : {durees}\n"
                f"Liens de lignage appliqués : {liens}\nTables Bronze documentées : {documentees} sur {total}")

    with tempfile.TemporaryDirectory(prefix="openmetadata-") as dossier:
        variables = dict(os.environ, DOSSIER_DBT=str(RACINE / "dbt"))
        if nom == "rustfs":
            manifeste = ecrire_prive(Path(dossier), "manifeste.json", json.dumps(manifeste_stockage()))
            variables["MANIFESTE_STOCKAGE"] = str(manifeste)
        if nom == "dbt":
            cible = RACINE / "dbt" / "target"
            resultats, retires = resultats_rattachables(
                json.loads((cible / "manifest.json").read_text()), json.loads((cible / "run_results.json").read_text())
            )
            variables["RESULTATS_DBT"] = str(ecrire_prive(Path(dossier), "run_results.json", json.dumps(resultats)))
        configuration = ecrire_prive(
            Path(dossier), f"{nom}.yml", yaml.safe_dump(charger_configuration(nom, variables))
        )
        resultat = subprocess.run(
            ["uvx", "--python", "3.12", "--from", PAQUET, "metadata", COMMANDES.get(nom, "ingest"),
             "-c", str(configuration)],
            capture_output=True, text=True, cwd=dossier, timeout=1800,
        )
    fin = "\n".join(ligne for ligne in resultat.stdout.splitlines() + resultat.stderr.splitlines()
                    if "Summary" in ligne or "records" in ligne or "Errors" in ligne
                    or "Success %" in ligne or "ERROR" in ligne)
    if resultat.returncode != 0:
        raise RuntimeError(f"Connecteur {nom} en échec (code {resultat.returncode}) :\n{fin}")
    if nom == "dbt":
        colonnes = completer_colonnes_sources(client_robot(), RACINE / "dbt" / "target" / "manifest.json")
        fin += (f"\nColonnes Bronze documentées depuis les sources dbt : {colonnes}"
                f"\nRésultats de tests non transmis (tables Bronze) : {retires}")
    return fin


if __name__ == "__main__":
    import argparse

    from dotenv import load_dotenv

    load_dotenv(RACINE / ".env")
    analyseur = argparse.ArgumentParser(description="Lance des connecteurs d'OpenMetadata")
    analyseur.add_argument("connecteurs", nargs="*", metavar="connecteur",
                           help=f"parmi {', '.join(CONNECTEURS)} (tous par défaut)")
    demandes = analyseur.parse_args().connecteurs or CONNECTEURS
    if inconnus := set(demandes) - set(CONNECTEURS):
        analyseur.error(f"connecteurs inconnus : {', '.join(sorted(inconnus))}")
    for connecteur in demandes:
        print(f"== {connecteur}\n{executer(connecteur)}")
