import argparse
import json
import logging
from datetime import datetime, timezone

from confluent_kafka import Producer
from dotenv import load_dotenv

from transition_energetique_regionale.odre import creer_session
from transition_energetique_regionale.temps_reel import CHAMPS_SOURCE, TOPIC, brokers

journal = logging.getLogger(__name__)

URL_EXPORT = (
    "https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/eco2mix-regional-tr/exports/json"
)

# Chaque passage relit les 3 dernières heures : il rattrape une région en retard et une valeur
# corrigée par RTE. Les doublons qui en résultent sont réglés en Silver.
FENETRE_HEURES = 3


def recuperer_releves(fenetre_heures: int = FENETRE_HEURES) -> list[dict]:
    """Interroge l'API ODRE : les relevés non vides des dernières heures.

    Les quarts d'heure à venir de la journée existent déjà dans la source, sans valeur : ils
    sont écartés par le filtre sur la consommation.

    Args:
        fenetre_heures (int): Le nombre d'heures relues.

    Returns:
        list: Les relevés, au format de l'API.
    """
    session = creer_session()
    reponse = session.get(
        URL_EXPORT,
        params={
            "select": ",".join(CHAMPS_SOURCE),
            "where": f"date_heure >= now(hours=-{fenetre_heures}) and consommation is not null",
        },
        timeout=(30, 120),
    )
    reponse.raise_for_status()
    return reponse.json()


def vers_message(releve: dict, date_publication: datetime) -> tuple[str, bytes]:
    """Transforme un relevé en message : clé (code de la région) et valeur (JSON).

    La clé place tous les relevés d'une région dans la même partition, dans l'ordre.

    Args:
        releve (dict): Un relevé de l'API.
        date_publication (datetime): L'heure de publication, la même pour tout le passage.

    Returns:
        tuple: La clé et la valeur du message.
    """
    valeur = {champ: releve.get(champ) for champ in CHAMPS_SOURCE}
    valeur["date_publication"] = date_publication.isoformat()
    return releve["code_insee_region"], json.dumps(valeur, ensure_ascii=False).encode()


def publier(releves: list[dict], producteur: Producer | None = None) -> int:
    """Publie les relevés dans Redpanda et attend la confirmation de chaque message.

    Args:
        releves (list): Les relevés de l'API.
        producteur (Producer): Le producteur Kafka, créé s'il n'est pas fourni.

    Returns:
        int: Le nombre de messages confirmés.

    Raises:
        RuntimeError: Si un message n'a pas été confirmé par Redpanda.
    """
    producteur = producteur or Producer({"bootstrap.servers": brokers(), "acks": "all", "enable.idempotence": True})
    echecs = []

    def confirmation(erreur, message):
        if erreur is not None:
            echecs.append(erreur)

    date_publication = datetime.now(timezone.utc)
    for releve in releves:
        cle, valeur = vers_message(releve, date_publication)
        producteur.produce(TOPIC, key=cle, value=valeur, on_delivery=confirmation)
        producteur.poll(0)
    restants = producteur.flush(30)

    if echecs or restants:
        raise RuntimeError(f"{len(echecs)} messages refusés, {restants} sans confirmation")
    return len(releves)


def publier_temps_reel(fenetre_heures: int = FENETRE_HEURES) -> int:
    """Un passage du producteur : lire l'API, puis publier.

    Args:
        fenetre_heures (int): Le nombre d'heures relues (3 en régime normal, toute la fenêtre de
            la source pour un rattrapage).

    Returns:
        int: Le nombre de messages publiés.
    """
    releves = recuperer_releves(fenetre_heures)
    nombre = publier(releves)
    journal.info("%s relevés publiés dans %s", nombre, TOPIC)
    return nombre


if __name__ == "__main__":
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    analyseur = argparse.ArgumentParser(description="Publie les relevés temps réel d'éCO2mix dans Redpanda")
    analyseur.add_argument("--heures", type=int, default=FENETRE_HEURES,
                           help="heures relues (3 par défaut ; 2400 pour rattraper les 3 mois de la source)")
    publier_temps_reel(analyseur.parse_args().heures)
