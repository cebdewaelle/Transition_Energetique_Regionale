"""Mise en place du catalogue OpenMetadata : compte administrateur, jeton du robot d'ingestion,
classification de sensibilité, propriétés personnalisées, politiques, rôles, équipes et comptes.

Idempotente : chaque objet est créé ou mis à jour à partir de docker/openmetadata/organisation.yml.
Aucun secret n'est affiché.
"""

import json
import os
from pathlib import Path

import requests
import yaml
from dotenv import load_dotenv, set_key

from transition_energetique_regionale.catalogue_donnees.api import (
    ADMIN,
    MOT_DE_PASSE_INITIAL,
    ErreurOpenMetadata,
    OpenMetadata,
    se_connecter,
)
from transition_energetique_regionale.temps_reel import TOPIC, schema_message

RACINE = Path(__file__).resolve().parents[3]
ORGANISATION = RACINE / "docker" / "openmetadata" / "organisation.yml"
FICHIER_ENV = RACINE / ".env"


def connecter_admin(url: str, mot_de_passe: str) -> OpenMetadata:
    """Ouvre une session administrateur, en remplaçant d'abord le mot de passe livré par défaut.

    Raises:
        ErreurOpenMetadata: Si ni le mot de passe de .env ni celui par défaut ne sont acceptés.
    """
    jeton = se_connecter(url, ADMIN, mot_de_passe)
    if jeton:
        return OpenMetadata(url, jeton)

    jeton = se_connecter(url, ADMIN, MOT_DE_PASSE_INITIAL)
    if not jeton:
        raise ErreurOpenMetadata("Mot de passe administrateur refusé (ni celui de .env, ni celui par défaut)")
    om = OpenMetadata(url, jeton)
    om.appel("PUT", "v1/users/changePassword", json={
        "username": "admin", "oldPassword": MOT_DE_PASSE_INITIAL, "newPassword": mot_de_passe,
        "confirmPassword": mot_de_passe, "requestType": "SELF",
    })
    print("Mot de passe par défaut de l'administrateur remplacé")
    return om


def enregistrer_jeton_robot(om: OpenMetadata, fichier_env: Path = FICHIER_ENV) -> None:
    """Écrit dans .env le jeton du robot ingestion-bot, utilisé par les connecteurs."""
    robot = om.lire("v1/bots/name/ingestion-bot", fields="botUser")
    jeton = om.lire(f"v1/users/auth-mechanism/{robot['botUser']['id']}")["config"]["JWTToken"]
    if os.environ.get("OPENMETADATA_JWT_TOKEN") != jeton:
        set_key(fichier_env, "OPENMETADATA_JWT_TOKEN", jeton, quote_mode="never")
        os.environ["OPENMETADATA_JWT_TOKEN"] = jeton
        print("Jeton du robot ingestion-bot écrit dans .env")


def appliquer_classification(om: OpenMetadata, classification: dict) -> None:
    nom = classification["name"]
    om.ecrire("v1/classifications", {
        "name": nom, "displayName": classification["displayName"],
        "description": classification["description"], "mutuallyExclusive": True,
    })
    for tag in classification["tags"]:
        om.ecrire("v1/tags", {"classification": nom, "name": tag["name"], "description": tag["description"]})
    print(f"Classification {nom} : {', '.join(t['name'] for t in classification['tags'])}")


def appliquer_proprietes(om: OpenMetadata, proprietes: list[dict]) -> None:
    """Ajoute les propriétés personnalisées au type « table »."""
    type_table = om.lire("v1/metadata/types/name/table")
    types = {t["name"]: t["id"] for t in om.lire("v1/metadata/types", category="field", limit=100)["data"]}
    for propriete in proprietes:
        contenu = {
            "name": propriete["name"],
            "displayName": propriete.get("displayName", propriete["name"]),
            "description": propriete["description"],
            "propertyType": {"id": types[propriete["type"]], "type": "type"},
        }
        if propriete["type"] == "enum":
            contenu["customPropertyConfig"] = {"config": {"values": propriete["valeurs"], "multiSelect": False}}
        om.ecrire(f"v1/metadata/types/{type_table['id']}", contenu)
    print(f"Propriétés des tables : {', '.join(p['name'] for p in proprietes)}")


def appliquer_droits(om: OpenMetadata, organisation: dict) -> None:
    """Politiques, puis rôles, puis équipes : chaque objet référence le précédent par son nom."""
    for politique in organisation["politiques"]:
        om.ecrire("v1/policies", {
            "name": politique["name"], "displayName": politique["displayName"],
            "description": politique["description"],
            # Une règle sans condition s'applique à toutes les ressources visées.
            "rules": [
                {"name": r["name"], "effect": r["effect"], "resources": r["resources"],
                 "operations": r["operations"]} | ({"condition": r["condition"]} if "condition" in r else {})
                for r in politique["regles"]
            ],
        })
    for role in organisation["roles"]:
        om.ecrire("v1/roles", {
            "name": role["name"], "displayName": role["displayName"],
            "description": role["description"], "policies": role["politiques"],
        })
    for equipe in organisation["equipes"]:
        # Les équipes référencent leurs rôles par identifiant, et non par nom.
        roles = [om.lire(f"v1/roles/name/{nom}")["id"] for nom in equipe["roles"]]
        # Le PUT remplace toute l'équipe : sans la liste de ses membres, il la viderait.
        existante = om.lire(f"v1/teams/name/{equipe['name']}", fields="users") or {}
        om.ecrire("v1/teams", {
            "name": equipe["name"], "displayName": equipe["displayName"],
            "description": equipe["description"], "teamType": "Group", "defaultRoles": roles,
            "users": [membre["id"] for membre in existante.get("users", [])],
        })
        print(f"Équipe {equipe['name']} : rôles {', '.join(equipe['roles'])}")


def appliquer_utilisateurs(om: OpenMetadata, utilisateurs: list[dict]) -> None:
    """Crée les comptes de démonstration, ou les rattache à leur équipe s'ils existent déjà."""
    for compte in utilisateurs:
        equipe = om.lire(f"v1/teams/name/{compte['equipe']}")["id"]
        existant = om.lire(f"v1/users/name/{compte['name']}", fields="teams")
        if existant is None:
            mot_de_passe = os.environ[compte["mot_de_passe"]]
            om.appel("POST", "v1/users", json={
                "name": compte["name"], "displayName": compte["displayName"], "email": compte["email"],
                "teams": [equipe], "isBot": False, "createPasswordType": "ADMIN_CREATE",
                "password": mot_de_passe, "confirmPassword": mot_de_passe,
            })
            print(f"Compte {compte['name']} créé ({compte['equipe']})")
        elif equipe not in [t["id"] for t in existant.get("teams", [])]:
            om.modifier(f"v1/users/{existant['id']}", [
                {"op": "add", "path": "/teams/-", "value": {"id": equipe, "type": "team"}}
            ])
            print(f"Compte {compte['name']} rattaché à {compte['equipe']}")


def enregistrer_schema_message(registre: str) -> None:
    """Publie le schéma des messages du topic dans le registre de Redpanda (sujet <topic>-value).

    Idempotent : un schéma identique au dernier publié n'en crée pas de nouvelle version.
    """
    reponse = requests.post(
        f"{registre.rstrip('/')}/subjects/{TOPIC}-value/versions",
        json={"schemaType": "JSON", "schema": json.dumps(schema_message())},
        headers={"Content-Type": "application/vnd.schemaregistry.v1+json"},
        timeout=30,
    )
    if reponse.status_code == 409:
        raise ErreurOpenMetadata(
            f"Schéma du topic {TOPIC} refusé par le registre : il n'est pas rétrocompatible avec la "
            "version publiée (un consommateur existant ne pourrait plus lire les messages)"
        )
    reponse.raise_for_status()
    print(f"Schéma du topic {TOPIC} publié (identifiant {reponse.json()['id']})")


def mettre_en_place(organisation: dict) -> None:
    om = connecter_admin(os.environ["OPENMETADATA_URL"], os.environ["OPENMETADATA_ADMIN_PASSWORD"])
    enregistrer_jeton_robot(om)
    appliquer_classification(om, organisation["classification"])
    appliquer_proprietes(om, organisation["proprietes"])
    appliquer_droits(om, organisation)
    appliquer_utilisateurs(om, organisation["utilisateurs"])
    enregistrer_schema_message(os.environ.get("REDPANDA_SCHEMA_REGISTRY", "http://localhost:18081"))


if __name__ == "__main__":
    load_dotenv(FICHIER_ENV)
    mettre_en_place(yaml.safe_load(ORGANISATION.read_text()))
    print("Done.")
