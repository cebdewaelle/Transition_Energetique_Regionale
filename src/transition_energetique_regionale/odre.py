from pathlib import Path
import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry
import pyarrow.parquet as pq
from datetime import date
import pyarrow as pa


def creer_session() -> requests.Session:
    """Crée la session HTTP, qui réessaie en cas de limite d'appels ou d'erreur serveur.

    Returns:
        requests.Session: La session à réutiliser pour tous les appels.
    """
    session = requests.Session()
    reessais = Retry(
        total=5,
        backoff_factor=2,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
    )
    session.mount("https://", HTTPAdapter(max_retries=reessais))
    return session


def telecharger_export(url: str, chemin: str | Path) -> None:
    """Télécharge un export ODRE, sans écraser le fichier existant en cas de coupure.

    Args:
        url (str): URL du fichier à télécharger
        chemin (str | Path): Le chemin du fichier Parquet à écrire.
    """
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)

    # téléchargement en flux pour éviter de charger tout le fichier en mémoire
    temporaire = chemin.with_suffix(".tmp")

    session = creer_session()
    with session.get(url, stream=True, timeout=(30, 120)) as reponse:
        reponse.raise_for_status()
        with open(temporaire, "wb") as fichier:
            for bloc in reponse.iter_content(chunk_size=1024 * 1024):
                fichier.write(bloc)
    temporaire.replace(chemin)


def lire_export(chemin: str | Path) -> pa.Table:
    """Lit l'export sans modifier ses données, et ajoute la date d'extraction.

    Args:
        chemin (str | Path): Le chemin du fichier Parquet.

    Returns:
        pa.Table: Les données brutes, avec la colonne date_extraction.
    """
    donnees = pq.read_table(chemin)
    donnees = donnees.append_column(
        "date_extraction",
        pa.repeat(pa.scalar(date.today(), pa.date32()), donnees.num_rows),
    )
    return donnees
