"""Crée le fichier .env d'une nouvelle installation à partir de .env.example.

Chaque mot de passe, secret ou clé de .env.example est remplacé par une valeur aléatoire ; les
noms d'utilisateurs et les adresses sont repris tels quels. Les identifiants des principaux
Polaris et le jeton du robot d'OpenMetadata restent vides : ils sont produits plus tard par
l'installation (docs/installation.md). Aucune valeur n'est affichée.

    python3 docker/generer-env.py

Refuse d'écraser un .env existant.
"""

import base64
import os
import re
import secrets
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]

# Produits par l'installation elle-même : à laisser vides.
PRODUITS_PLUS_TARD = re.compile(r"^POLARIS_(CLICKHOUSE|INGESTION|MAINTENANCE)_CLIENT_(ID|SECRET)$|^OPENMETADATA_JWT_TOKEN$")
SECRET = re.compile(r"PASSWORD|SECRET|CREDENTIALS|CLE_JETON")


def valeur_secrete(nom: str) -> str:
    if nom == "OPENMETADATA_FERNET_KEY":
        return base64.urlsafe_b64encode(os.urandom(32)).decode()
    if nom == "API_CLE_JETON":
        return secrets.token_urlsafe(48)
    valeur = secrets.token_urlsafe(24)
    # Une valeur qui commence par un tiret serait prise pour une option (clickhouse-client --password).
    while not valeur[0].isalnum():
        valeur = secrets.token_urlsafe(24)
    # OpenMetadata exige majuscule, minuscule, chiffre et caractère spécial.
    return valeur + "Aa1!" if nom.startswith("OPENMETADATA_") else valeur


def generer(exemple: str) -> str:
    lignes = []
    for ligne in exemple.splitlines():
        nom, egal, _ = ligne.partition("=")
        if egal and not ligne.startswith("#"):
            if PRODUITS_PLUS_TARD.match(nom):
                ligne = f"{nom}="
            elif SECRET.search(nom) or nom == "OPENMETADATA_FERNET_KEY":
                ligne = f"{nom}={valeur_secrete(nom)}"
        lignes.append(ligne)
    return "\n".join(lignes) + "\n"


if __name__ == "__main__":
    cible = RACINE / ".env"
    if cible.exists():
        sys.exit(f"{cible} existe déjà : il n'est pas écrasé.")
    descripteur = os.open(cible, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descripteur, "w") as fichier:
        fichier.write(generer((RACINE / ".env.example").read_text()))
    print(f"{cible} créé, lisible par vous seul.")
