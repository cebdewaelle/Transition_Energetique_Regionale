import pytest
import requests


@pytest.fixture(autouse=True)
def bloquer_reseau(monkeypatch):
    """Fait échouer tout test qui tenterait un vrai appel HTTP."""

    def appel_interdit(*args, **kwargs):
        raise AssertionError("Appel réseau interdit dans les tests unitaires")

    monkeypatch.setattr(requests.sessions.Session, "request", appel_interdit)


@pytest.fixture(autouse=True)
def envois_pushgateway(monkeypatch):
    """Garde en mémoire les mesures qu'un test enverrait au Pushgateway, sans rien envoyer.

    Sans elle, un test qui exerce un traitement réel (consommateur, flow) pousserait de fausses
    valeurs dans la vraie supervision, et pourrait déclencher une alerte.
    """
    from transition_energetique_regionale import supervision

    envois = []

    def faux_envoi(adresse, job, registry, timeout):
        mesures = {(e.name, tuple(sorted(e.labels.items()))): e.value
                   for famille in registry.collect() for e in famille.samples}
        envois.append({"adresse": adresse, "job": job, "mesures": mesures})

    monkeypatch.setattr(supervision, "pushadd_to_gateway", faux_envoi)
    return envois
