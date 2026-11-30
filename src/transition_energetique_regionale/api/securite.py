import os
from datetime import datetime, timedelta, timezone

import jwt
from pwdlib import PasswordHash

# Argon2, l'algorithme recommandé par pwdlib (et par l'OWASP) pour les mots de passe.
HACHEUR = PasswordHash.recommended()

ALGORITHME = "HS256"
DUREE_JETON = timedelta(minutes=30)

# Droits de chaque profil : la règle d'autorisation de l'API.
DROITS = {
    "partenaire": {"mensuel"},
    "analyste": {"mensuel", "journalier"},
}

# Hachage d'un mot de passe quelconque : la vérification d'un identifiant inconnu prend
# autant de temps que celle d'un vrai compte, ce qui ne révèle pas quels comptes existent.
HACHAGE_FICTIF = HACHEUR.hash("compte-inexistant")


def hacher(mot_de_passe: str) -> str:
    """Hache un mot de passe avec Argon2.

    Args:
        mot_de_passe (str): Le mot de passe en clair.

    Returns:
        str: Le hachage, qui commence par $argon2.
    """
    return HACHEUR.hash(mot_de_passe)


def verifier(mot_de_passe: str, hachage: str | None) -> bool:
    """Vérifie un mot de passe, en temps constant même pour un compte inexistant.

    Args:
        mot_de_passe (str): Le mot de passe saisi.
        hachage (str): Le hachage enregistré, ou None si le compte n'existe pas.

    Returns:
        bool: Vrai si le mot de passe correspond.
    """
    if hachage is None:
        HACHEUR.verify(mot_de_passe, HACHAGE_FICTIF)
        return False
    return HACHEUR.verify(mot_de_passe, hachage)


def cle_jeton() -> str:
    """Lit la clé de signature des jetons dans l'environnement.

    Returns:
        str: La clé (API_CLE_JETON).
    """
    cle = os.environ.get("API_CLE_JETON", "")
    if len(cle) < 32:
        raise RuntimeError("API_CLE_JETON manquante ou trop courte (32 caractères au moins)")
    return cle


def creer_jeton(identifiant: str, profil: str, maintenant: datetime | None = None) -> str:
    """Crée un jeton JWT signé, valable DUREE_JETON.

    Args:
        identifiant (str): L'identifiant du compte.
        profil (str): Le profil du compte.
        maintenant (datetime): L'instant de création, pour les tests.

    Returns:
        str: Le jeton.
    """
    maintenant = maintenant or datetime.now(timezone.utc)
    contenu = {"sub": identifiant, "profil": profil, "iat": maintenant, "exp": maintenant + DUREE_JETON}
    return jwt.encode(contenu, cle_jeton(), algorithm=ALGORITHME)


def lire_jeton(jeton: str) -> dict:
    """Vérifie la signature et l'expiration d'un jeton, puis renvoie son contenu.

    Args:
        jeton (str): Le jeton reçu dans l'en-tête Authorization.

    Returns:
        dict: Le contenu du jeton (sub, profil, iat, exp).

    Raises:
        jwt.InvalidTokenError: Si le jeton est invalide, falsifié ou expiré.
    """
    contenu = jwt.decode(jeton, cle_jeton(), algorithms=[ALGORITHME], options={"require": ["sub", "exp"]})
    if contenu.get("profil") not in DROITS:
        raise jwt.InvalidTokenError("profil inconnu")
    return contenu
