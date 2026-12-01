import argparse
import getpass
import os
from datetime import datetime, timedelta, timezone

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
            "profil = EXCLUDED.profil, actif = true, desactive_le = NULL",
            (identifiant, hacher(mot_de_passe), profil),
        )


def enregistrer_connexion(identifiant: str) -> None:
    """Date la dernière connexion d'un compte, à chaque jeton délivré.

    Seule écriture du rôle de l'API, limitée à cette colonne : elle permet le tri RGPD des
    comptes inactifs.
    """
    with _connecter(os.environ["API_PG_USER"], os.environ["API_PG_PASSWORD"]) as connexion:
        connexion.execute(
            "UPDATE api.utilisateur SET derniere_connexion = now() WHERE identifiant = %s", (identifiant,)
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
            "UPDATE api.utilisateur SET actif = false, desactive_le = coalesce(desactive_le, now()) "
            "WHERE identifiant = %s",
            (identifiant,),
        )
        return curseur.rowcount == 1


def supprimer_compte(identifiant: str) -> bool:
    """Supprime un compte et toutes ses données (droit à l'effacement).

    Le compte n'est copié nulle part ailleurs : ni dans le lac, ni dans les journaux.

    Args:
        identifiant (str): L'identifiant du compte.

    Returns:
        bool: Vrai si un compte a été supprimé.
    """
    with _connecter(os.environ["POSTGRES_USER"], os.environ["POSTGRES_PASSWORD"]) as connexion:
        curseur = connexion.execute("DELETE FROM api.utilisateur WHERE identifiant = %s", (identifiant,))
        return curseur.rowcount == 1


def trier_comptes(
    inactivite: timedelta,
    delai_suppression: timedelta,
    maintenant: datetime | None = None,
    appliquer: bool = False,
) -> dict[str, list[str]]:
    """Tri RGPD des comptes : désactive les comptes inactifs, supprime les comptes désactivés
    depuis le délai prévu.

    Un compte jamais utilisé est daté par sa création. Par défaut, rien n'est modifié : le tri
    renvoie seulement ce qu'il ferait.

    Args:
        inactivite (timedelta): Durée sans connexion au-delà de laquelle un compte est désactivé.
        delai_suppression (timedelta): Durée après la désactivation au-delà de laquelle il est supprimé.
        maintenant (datetime): L'heure du tri (pour les tests).
        appliquer (bool): Vrai pour modifier les comptes.

    Returns:
        dict: Les identifiants « a_desactiver » et « a_supprimer ».
    """
    maintenant = maintenant or datetime.now(timezone.utc)
    with _connecter(os.environ["POSTGRES_USER"], os.environ["POSTGRES_PASSWORD"]) as connexion:
        a_desactiver = [ligne[0] for ligne in connexion.execute(
            "SELECT identifiant FROM api.utilisateur WHERE actif "
            "AND coalesce(derniere_connexion, cree_le) < %s ORDER BY identifiant",
            (maintenant - inactivite,),
        )]
        a_supprimer = [ligne[0] for ligne in connexion.execute(
            "SELECT identifiant FROM api.utilisateur WHERE NOT actif "
            "AND coalesce(desactive_le, cree_le) < %s ORDER BY identifiant",
            (maintenant - delai_suppression,),
        )]
        if appliquer:
            connexion.execute(
                "UPDATE api.utilisateur SET actif = false, desactive_le = %s WHERE identifiant = ANY(%s)",
                (maintenant, a_desactiver),
            )
            connexion.execute("DELETE FROM api.utilisateur WHERE identifiant = ANY(%s)", (a_supprimer,))
    return {"a_desactiver": a_desactiver, "a_supprimer": a_supprimer}


if __name__ == "__main__":
    load_dotenv()

    analyseur = argparse.ArgumentParser(description="Gestion des comptes de l'API REST")
    actions = analyseur.add_subparsers(dest="action", required=True)
    ajout = actions.add_parser("ajouter", help="créer un compte ou changer son mot de passe")
    ajout.add_argument("identifiant")
    ajout.add_argument("profil", choices=sorted(DROITS))
    retrait = actions.add_parser("desactiver", help="désactiver un compte")
    retrait.add_argument("identifiant")
    effacement = actions.add_parser("supprimer", help="supprimer un compte (droit à l'effacement)")
    effacement.add_argument("identifiant")
    arguments = analyseur.parse_args()

    if arguments.action == "ajouter":
        # getpass : le mot de passe n'apparaît ni à l'écran, ni dans l'historique du terminal.
        ajouter_compte(arguments.identifiant, arguments.profil, getpass.getpass("Mot de passe : "))
        print(f"Compte {arguments.identifiant} ({arguments.profil}) enregistré.")
    elif arguments.action == "desactiver" and desactiver_compte(arguments.identifiant):
        print(f"Compte {arguments.identifiant} désactivé.")
    elif arguments.action == "supprimer" and supprimer_compte(arguments.identifiant):
        print(f"Compte {arguments.identifiant} supprimé.")
    else:
        print(f"Aucun compte {arguments.identifiant}.")
