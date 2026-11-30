import argparse
import getpass
import os

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

from transition_energetique_regionale.api.securite import DROITS, hacher


def _connecter(utilisateur: str, mot_de_passe: str) -> psycopg.Connection:
    return psycopg.connect(
        host=os.environ.get("REFERENTIEL_HOST", "localhost"),
        port=os.environ.get("REFERENTIEL_PORT", "5432"),
        dbname=os.environ["REFERENTIEL_DB"],
        user=utilisateur,
        password=mot_de_passe,
    )


def trouver_compte(identifiant: str) -> dict | None:
    """Cherche un compte actif, avec le rôle PostgreSQL de l'API (lecture seule).

    Args:
        identifiant (str): L'identifiant saisi.

    Returns:
        dict: Le compte (identifiant, hash_mot_de_passe, profil), ou None s'il n'existe pas
        ou s'il est désactivé.
    """
    with _connecter(os.environ["API_PG_USER"], os.environ["API_PG_PASSWORD"]) as connexion:
        with connexion.cursor(row_factory=dict_row) as curseur:
            return curseur.execute(
                "SELECT identifiant, hash_mot_de_passe, profil FROM api.utilisateur "
                "WHERE identifiant = %s AND actif",
                (identifiant,),
            ).fetchone()


def ajouter_compte(identifiant: str, profil: str, mot_de_passe: str) -> None:
    """Crée un compte, ou remplace le mot de passe et le profil d'un compte existant.

    La gestion des comptes est une tâche d'administration : elle passe par l'administrateur
    PostgreSQL, et non par le rôle de lecture de l'API.

    Args:
        identifiant (str): L'identifiant du compte.
        profil (str): partenaire ou analyste.
        mot_de_passe (str): Le mot de passe en clair, haché avant l'écriture.
    """
    if profil not in DROITS:
        raise ValueError(f"Profil inconnu : {profil}")
    if len(mot_de_passe) < 12:
        raise ValueError("Mot de passe trop court (12 caractères au moins)")
    with _connecter(os.environ["POSTGRES_USER"], os.environ["POSTGRES_PASSWORD"]) as connexion:
        connexion.execute(
            "INSERT INTO api.utilisateur (identifiant, hash_mot_de_passe, profil) VALUES (%s, %s, %s) "
            "ON CONFLICT (identifiant) DO UPDATE SET hash_mot_de_passe = EXCLUDED.hash_mot_de_passe, "
            "profil = EXCLUDED.profil, actif = true",
            (identifiant, hacher(mot_de_passe), profil),
        )


def desactiver_compte(identifiant: str) -> bool:
    """Désactive un compte : il ne peut plus obtenir de jeton.

    Args:
        identifiant (str): L'identifiant du compte.

    Returns:
        bool: Vrai si un compte a été désactivé.
    """
    with _connecter(os.environ["POSTGRES_USER"], os.environ["POSTGRES_PASSWORD"]) as connexion:
        curseur = connexion.execute(
            "UPDATE api.utilisateur SET actif = false WHERE identifiant = %s", (identifiant,)
        )
        return curseur.rowcount == 1


if __name__ == "__main__":
    load_dotenv()

    analyseur = argparse.ArgumentParser(description="Gestion des comptes de l'API REST")
    actions = analyseur.add_subparsers(dest="action", required=True)
    ajout = actions.add_parser("ajouter", help="créer un compte ou changer son mot de passe")
    ajout.add_argument("identifiant")
    ajout.add_argument("profil", choices=sorted(DROITS))
    retrait = actions.add_parser("desactiver", help="désactiver un compte")
    retrait.add_argument("identifiant")
    arguments = analyseur.parse_args()

    if arguments.action == "ajouter":
        # getpass : le mot de passe n'apparaît ni à l'écran, ni dans l'historique du terminal.
        ajouter_compte(arguments.identifiant, arguments.profil, getpass.getpass("Mot de passe : "))
        print(f"Compte {arguments.identifiant} ({arguments.profil}) enregistré.")
    elif desactiver_compte(arguments.identifiant):
        print(f"Compte {arguments.identifiant} désactivé.")
    else:
        print(f"Aucun compte {arguments.identifiant}.")
