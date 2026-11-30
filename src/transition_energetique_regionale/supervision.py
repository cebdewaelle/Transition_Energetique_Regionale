"""Signalement de la fin des flows Prefect à Prometheus, par le Pushgateway."""

import logging
import os
import time

from prometheus_client import CollectorRegistry, Gauge, pushadd_to_gateway

journal = logging.getLogger(__name__)


def signaler(nom_flow: str, reussi: bool, maintenant: float | None = None) -> None:
    """Pousse le statut du dernier passage d'un flow, et l'heure de sa réussite ou de son échec.

    pushadd ne remplace que les métriques envoyées : un échec garde l'heure de la dernière
    réussite, ce qui permet l'alerte « aucun passage réussi depuis une heure ».

    Un Pushgateway injoignable ne fait jamais échouer le flow : il est seulement signalé.

    Args:
        nom_flow (str): Le nom du flow, qui devient le job dans Prometheus.
        reussi (bool): Vrai si le passage a réussi.
        maintenant (float): L'heure du passage, en secondes (pour les tests).
    """
    registre = CollectorRegistry()
    Gauge("pipeline_dernier_statut", "1 si le dernier passage a réussi, 0 sinon", registry=registre).set(int(reussi))
    nom_heure = "pipeline_derniere_reussite_timestamp_seconds" if reussi else "pipeline_dernier_echec_timestamp_seconds"
    Gauge(nom_heure, "Heure du dernier passage réussi (ou en échec)", registry=registre).set(maintenant or time.time())
    try:
        pushadd_to_gateway(os.environ.get("PUSHGATEWAY_URL", "localhost:9091"), job=nom_flow, registry=registre, timeout=5)
    except OSError as erreur:
        journal.warning("Pushgateway injoignable, statut du flow %s non signalé : %s", nom_flow, erreur)


def a_la_reussite(flow, flow_run, state) -> None:
    """Crochet Prefect (on_completion) : le passage a réussi."""
    signaler(flow.name, reussi=True)


def a_l_echec(flow, flow_run, state) -> None:
    """Crochet Prefect (on_failure) : le passage a échoué."""
    signaler(flow.name, reussi=False)
