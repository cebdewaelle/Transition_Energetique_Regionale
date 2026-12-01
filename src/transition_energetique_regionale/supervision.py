"""Envoi de mesures à Prometheus, par le Pushgateway : fin des flows Prefect, et indicateurs du
projet (tableau de bord « Pilotage du projet »)."""

import logging
import os
import time
from dataclasses import dataclass, field

from prometheus_client import CollectorRegistry, Gauge, pushadd_to_gateway

journal = logging.getLogger(__name__)


@dataclass
class Mesure:
    """Une valeur à envoyer : le nom de la métrique, sa description, et ses étiquettes éventuelles."""

    nom: str
    aide: str
    valeur: float
    etiquettes: dict[str, str] = field(default_factory=dict)


def pousser(job: str, mesures: list[Mesure]) -> None:
    """Envoie des mesures au Pushgateway, sous le job indiqué.

    pushadd ne remplace que les métriques envoyées : les autres métriques du même job restent.
    Un Pushgateway injoignable ne fait jamais échouer le traitement : il est seulement signalé.

    Args:
        job (str): Le job dans Prometheus (le nom du flow ou du traitement).
        mesures (list): Les mesures ; celles d'un même nom doivent avoir les mêmes étiquettes.
    """
    registre, jauges = CollectorRegistry(), {}
    for mesure in mesures:
        if mesure.nom not in jauges:
            jauges[mesure.nom] = Gauge(mesure.nom, mesure.aide, sorted(mesure.etiquettes), registry=registre)
        jauge = jauges[mesure.nom]
        (jauge.labels(**mesure.etiquettes) if mesure.etiquettes else jauge).set(mesure.valeur)
    try:
        pushadd_to_gateway(os.environ.get("PUSHGATEWAY_URL", "localhost:9091"), job=job, registry=registre, timeout=5)
    except OSError as erreur:
        journal.warning("Pushgateway injoignable, mesures de %s non envoyées : %s", job, erreur)


def signaler(nom_flow: str, reussi: bool, maintenant: float | None = None) -> None:
    """Pousse le statut du dernier passage d'un flow, et l'heure de sa réussite ou de son échec.

    Un échec garde l'heure de la dernière réussite, ce qui permet l'alerte « aucun passage réussi
    depuis une heure ».

    Args:
        nom_flow (str): Le nom du flow, qui devient le job dans Prometheus.
        reussi (bool): Vrai si le passage a réussi.
        maintenant (float): L'heure du passage, en secondes (pour les tests).
    """
    nom_heure = "pipeline_derniere_reussite_timestamp_seconds" if reussi else "pipeline_dernier_echec_timestamp_seconds"
    pousser(nom_flow, [
        Mesure("pipeline_dernier_statut", "1 si le dernier passage a réussi, 0 sinon", int(reussi)),
        Mesure(nom_heure, "Heure du dernier passage réussi (ou en échec)", maintenant or time.time()),
    ])


def a_la_reussite(flow, flow_run, state) -> None:
    """Crochet Prefect (on_completion) : le passage a réussi."""
    signaler(flow.name, reussi=True)


def a_l_echec(flow, flow_run, state) -> None:
    """Crochet Prefect (on_failure) : le passage a échoué."""
    signaler(flow.name, reussi=False)
