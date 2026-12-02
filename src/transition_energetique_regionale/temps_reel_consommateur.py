import argparse
import json
import logging
import time
from datetime import datetime, timezone

import pyarrow as pa
from confluent_kafka import Consumer
from dotenv import load_dotenv
from pyiceberg.table import Table
from pyiceberg.transforms import DayTransform

from transition_energetique_regionale.catalogue import charger_catalogue, verifier_namespace
from transition_energetique_regionale.indicateurs import signaler_lot_temps_reel
from transition_energetique_regionale.temps_reel import (
    CHAMPS_DECIMAUX,
    CHAMPS_ENTIERS,
    CHAMPS_TEXTE,
    GROUPE_CONSOMMATEUR,
    SCHEMA,
    TABLE_BRONZE,
    TOPIC,
    brokers,
)

journal = logging.getLogger(__name__)

# Écriture par lots : un fichier par message multiplierait les petits fichiers dans le lac.
TAILLE_LOT = 500
DELAI_LOT_SECONDES = 60


def vers_ligne(message) -> dict | None:
    """Transforme un message en ligne de la table Bronze, ou None s'il est corrompu.

    Un message est corrompu s'il n'est pas du JSON, ou s'il manque la région, l'instant ou la
    consommation. Il est écarté et signalé, sans bloquer le flux.

    Args:
        message: Le message Kafka.

    Returns:
        dict: La ligne, avec sa date de réception, sa partition et son offset.
    """
    try:
        valeur = json.loads(message.value())
        ligne = {champ: (None if valeur.get(champ) is None else str(valeur[champ])) for champ in CHAMPS_TEXTE}
        ligne |= {champ: valeur.get(champ) for champ in CHAMPS_ENTIERS + CHAMPS_DECIMAUX}
        ligne["date_heure"] = datetime.fromisoformat(valeur["date_heure"])
        ligne["date_publication"] = datetime.fromisoformat(valeur["date_publication"])
    except (ValueError, TypeError, KeyError) as erreur:
        journal.warning("Message écarté (partition %s, offset %s) : %s", message.partition(), message.offset(), erreur)
        return None

    if not ligne["code_insee_region"] or ligne["consommation"] is None:
        journal.warning("Message écarté (partition %s, offset %s) : région ou consommation absente",
                        message.partition(), message.offset())
        return None

    ligne["date_reception"] = datetime.now(timezone.utc)
    ligne["partition_kafka"] = message.partition()
    ligne["offset_kafka"] = message.offset()
    return ligne


def ouvrir_table() -> Table:
    """Ouvre la table Bronze du temps réel, en la créant et en la partitionnant par jour si besoin.

    Elle est rouverte avant chaque écriture : les identifiants de stockage fournis par Polaris
    expirent au bout de 60 minutes, alors que le consommateur tourne en continu.

    Returns:
        Table: La table Iceberg.
    """
    catalogue = charger_catalogue()
    verifier_namespace(catalogue, "bronze")
    table = catalogue.create_table_if_not_exists(TABLE_BRONZE, schema=SCHEMA)
    if not table.spec().fields:
        with table.update_spec() as evolution:
            evolution.add_field("date_heure", DayTransform(), "date_heure_day")
    return table


def ecrire_et_valider(consommateur: Consumer, lot: list[dict]) -> None:
    """Écrit un lot dans Iceberg, puis seulement ensuite valide la position de lecture.

    Si l'écriture échoue, rien n'est validé : au redémarrage, le consommateur relira ces messages.
    Aucune donnée ne se perd, au prix de doublons possibles, réglés en Silver (« au moins une fois »).

    Args:
        consommateur (Consumer): Le consommateur Kafka.
        lot (list): Les lignes à écrire.
    """
    ouvrir_table().append(pa.Table.from_pylist(lot, schema=SCHEMA))
    consommateur.commit(asynchronous=False)
    journal.info("%s lignes écrites dans %s", len(lot), TABLE_BRONZE)
    # Indicateur O4 : la fraîcheur des données temps réel dans le lac.
    signaler_lot_temps_reel(max(ligne["date_heure"] for ligne in lot), datetime.now(timezone.utc))


def consommer(
    consommateur: Consumer | None = None,
    duree_max: float | None = None,
    taille_lot: int = TAILLE_LOT,
    delai_lot: float = DELAI_LOT_SECONDES,
) -> int:
    """Lit le topic en continu et écrit les messages par lots dans la table Bronze.

    Un lot part quand il atteint taille_lot messages, ou après delai_lot secondes. Ctrl+C arrête
    le consommateur proprement : le dernier lot est écrit avant la fermeture.

    Args:
        consommateur (Consumer): Le consommateur Kafka, créé s'il n'est pas fourni.
        duree_max (float): Arrêt après cette durée, en secondes (sans limite par défaut).
        taille_lot (int): Le nombre de messages par lot.
        delai_lot (float): Le délai maximal avant l'écriture d'un lot, en secondes.

    Returns:
        int: Le nombre de lignes écrites.
    """
    if consommateur is None:
        consommateur = Consumer({
            "bootstrap.servers": brokers(),
            "group.id": GROUPE_CONSOMMATEUR,
            "enable.auto.commit": False,
            "auto.offset.reset": "earliest",
        })
        consommateur.subscribe([TOPIC])

    lot, ecrites = [], 0
    debut, debut_lot = time.monotonic(), time.monotonic()
    try:
        try:
            while duree_max is None or time.monotonic() - debut < duree_max:
                message = consommateur.poll(1.0)
                if message is not None:
                    if message.error():
                        journal.warning("Erreur de lecture : %s", message.error())
                    else:
                        ligne = vers_ligne(message)
                        if ligne:
                            lot.append(ligne)
                if lot and (len(lot) >= taille_lot or time.monotonic() - debut_lot >= delai_lot):
                    ecrire_et_valider(consommateur, lot)
                    ecrites += len(lot)
                    lot, debut_lot = [], time.monotonic()
        except KeyboardInterrupt:
            journal.info("Arrêt demandé")

        # Arrêt normal ou demandé : le dernier lot est écrit. Une erreur d'écriture, elle,
        # remonte sans rien valider.
        if lot:
            ecrire_et_valider(consommateur, lot)
            ecrites += len(lot)
    finally:
        consommateur.close()
    return ecrites


if __name__ == "__main__":
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    analyseur = argparse.ArgumentParser(description="Écrit le flux temps réel d'éCO2mix dans Bronze")
    analyseur.add_argument("--taille-lot", type=int, default=TAILLE_LOT,
                           help="messages par lot (500 par défaut ; davantage pour un rattrapage)")
    analyseur.add_argument("--duree", type=float, default=None, help="arrêt après cette durée, en secondes")
    arguments = analyseur.parse_args()
    consommer(duree_max=arguments.duree, taille_lot=arguments.taille_lot)
