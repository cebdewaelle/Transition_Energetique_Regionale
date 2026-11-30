"""Client minimal de l'API REST d'OpenMetadata."""

import base64
import os

import requests

ADMIN = "admin@open-metadata.org"
MOT_DE_PASSE_INITIAL = "admin"


class ErreurOpenMetadata(RuntimeError):
    pass


class OpenMetadata:
    """Appels authentifiés à l'API d'OpenMetadata, par un jeton JWT.

    Args:
        url (str): L'adresse de l'API, par exemple http://localhost:8585/api.
        jeton (str): Le jeton JWT d'un utilisateur ou d'un robot.
    """

    def __init__(self, url: str, jeton: str):
        self.url = url.rstrip("/")
        self.session = requests.Session()
        self.session.headers["Authorization"] = f"Bearer {jeton}"

    def appel(self, methode: str, chemin: str, *, accepte: tuple[int, ...] = (), **options) -> dict | None:
        """Envoie une requête et renvoie sa réponse JSON, ou None pour un code de `accepte`.

        Raises:
            ErreurOpenMetadata: Pour toute autre réponse en erreur.
        """
        reponse = self.session.request(methode, f"{self.url}/{chemin.lstrip('/')}", timeout=30, **options)
        if reponse.status_code in accepte:
            return None
        if not reponse.ok:
            raise ErreurOpenMetadata(f"{methode} {chemin} : {reponse.status_code} {reponse.text[:300]}")
        return reponse.json() if reponse.content else {}

    def lire(self, chemin: str, **parametres) -> dict | None:
        """Lit une ressource, ou renvoie None si elle n'existe pas."""
        return self.appel("GET", chemin, accepte=(404,), params=parametres)

    def ecrire(self, chemin: str, contenu: dict) -> dict:
        """Crée ou remplace une ressource (PUT, idempotent)."""
        return self.appel("PUT", chemin, json=contenu)

    def modifier(self, chemin: str, operations: list[dict]) -> dict:
        """Modifie une ressource par un patch JSON (RFC 6902)."""
        return self.appel(
            "PATCH", chemin, json=operations, headers={"Content-Type": "application/json-patch+json"}
        )


def se_connecter(url: str, email: str, mot_de_passe: str) -> str | None:
    """Ouvre une session par mot de passe et renvoie le jeton, ou None si le mot de passe est refusé.

    L'API attend le mot de passe encodé en base64.
    """
    reponse = requests.post(
        f"{url.rstrip('/')}/v1/users/login",
        json={"email": email, "password": base64.b64encode(mot_de_passe.encode()).decode()},
        timeout=30,
    )
    if reponse.status_code == 401:
        return None
    reponse.raise_for_status()
    return reponse.json()["accessToken"]


def client_robot() -> OpenMetadata:
    """Le client du robot d'ingestion, avec le jeton de .env (écrit par la mise en place)."""
    jeton = os.environ.get("OPENMETADATA_JWT_TOKEN")
    if not jeton:
        raise ErreurOpenMetadata("OPENMETADATA_JWT_TOKEN vide : lancer d'abord la mise en place du catalogue")
    return OpenMetadata(os.environ["OPENMETADATA_URL"], jeton)
