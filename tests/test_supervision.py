import json
import shutil
import subprocess
from pathlib import Path
from urllib.error import URLError

import pytest

from transition_energetique_regionale import pipeline, supervision

DOSSIER_MONITORING = Path(__file__).resolve().parents[1] / "docker" / "monitoring"


@pytest.fixture
def envois(monkeypatch):
    """Remplace l'envoi au Pushgateway et garde, pour chaque envoi, l'adresse, le job et les métriques."""
    envois = []

    def faux_envoi(adresse, job, registry, timeout):
        metriques = {
            echantillon.name: echantillon.value
            for famille in registry.collect()
            for echantillon in famille.samples
        }
        envois.append({"adresse": adresse, "job": job, "metriques": metriques})

    monkeypatch.setattr(supervision, "pushadd_to_gateway", faux_envoi)
    return envois


# --- envoi des métriques ---


def test_une_reussite_pousse_le_statut_et_son_heure(envois, monkeypatch):
    monkeypatch.delenv("PUSHGATEWAY_URL", raising=False)

    supervision.signaler("pipeline-temps-reel", reussi=True, maintenant=1_800_000_000)

    assert envois == [{
        "adresse": "localhost:9091",
        "job": "pipeline-temps-reel",
        "metriques": {
            "pipeline_dernier_statut": 1,
            "pipeline_derniere_reussite_timestamp_seconds": 1_800_000_000,
        },
    }]


def test_un_echec_ne_touche_pas_l_heure_de_la_derniere_reussite(envois):
    supervision.signaler("pipeline-meteo", reussi=False, maintenant=1_800_000_000)

    # pushadd ne remplace que les métriques envoyées : la dernière réussite reste au Pushgateway.
    assert envois[0]["metriques"] == {
        "pipeline_dernier_statut": 0,
        "pipeline_dernier_echec_timestamp_seconds": 1_800_000_000,
    }


def test_l_adresse_du_pushgateway_vient_de_l_environnement(envois, monkeypatch):
    monkeypatch.setenv("PUSHGATEWAY_URL", "pushgateway:9091")

    supervision.signaler("pipeline-meteo", reussi=True)

    assert envois[0]["adresse"] == "pushgateway:9091"


@pytest.mark.parametrize(
    "erreur",
    [pytest.param(URLError("connexion refusée"), id="injoignable"),
     pytest.param(TimeoutError("délai dépassé"), id="delai_depasse")],
)
def test_un_pushgateway_indisponible_ne_fait_pas_echouer_le_flow(monkeypatch, caplog, erreur):
    def envoi_impossible(*args, **kwargs):
        raise erreur

    monkeypatch.setattr(supervision, "pushadd_to_gateway", envoi_impossible)

    supervision.signaler("pipeline-meteo", reussi=True)

    assert "Pushgateway injoignable" in caplog.text


# --- branchement sur les flows Prefect ---


class FauxFlow:
    name = "pipeline-meteo"


def test_les_crochets_signalent_reussite_et_echec(envois):
    supervision.a_la_reussite(FauxFlow(), None, None)
    supervision.a_l_echec(FauxFlow(), None, None)

    assert [(envoi["job"], envoi["metriques"]["pipeline_dernier_statut"]) for envoi in envois] == [
        ("pipeline-meteo", 1), ("pipeline-meteo", 0)
    ]


@pytest.mark.parametrize(
    "flow",
    [pipeline.pipeline_meteo, pipeline.pipeline_temps_reel, pipeline.pipeline_catalogue,
     pipeline.pipeline_maintenance, pipeline.pipeline_rgpd],
    ids=lambda f: f.name,
)
def test_chaque_flow_signale_sa_fin(flow):
    assert supervision.a_la_reussite in flow.on_completion_hooks
    assert supervision.a_l_echec in flow.on_failure_hooks


# --- configuration de la supervision ---


def test_les_metriques_attendues_par_les_alertes_sont_bien_celles_envoyees():
    regles = (DOSSIER_MONITORING / "alertes.yml").read_text()

    assert "pipeline_dernier_statut" in regles
    assert "pipeline_derniere_reussite_timestamp_seconds" in regles


def test_le_tableau_de_bord_est_un_json_valide():
    tableau = json.loads((DOSSIER_MONITORING / "grafana" / "dashboards" / "supervision.json").read_text())

    assert tableau["uid"] == "supervision-lac"
    assert all(panneau["datasource"]["uid"] == "prometheus" for panneau in tableau["panels"])


def image_presente(image: str) -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "image", "inspect", image], capture_output=True).returncode == 0


def outil(image: str, dossier: str, *commande: str) -> subprocess.CompletedProcess:
    """Lance promtool ou amtool dans son image, avec les fichiers de supervision montés en lecture seule."""
    if not image_presente(image):
        pytest.skip(f"image {image} absente")
    return subprocess.run(
        ["docker", "run", "--rm", "-v", f"{DOSSIER_MONITORING}:{dossier}:ro", "--entrypoint", *commande],
        capture_output=True, text=True, timeout=120,
    )


PROMETHEUS = "prom/prometheus:v3.5.0"
ALERTMANAGER = "prom/alertmanager:v0.28.1"


@pytest.mark.parametrize(
    "image, dossier, commande",
    [
        pytest.param(PROMETHEUS, "/etc/prometheus",
                     ["promtool", PROMETHEUS, "check", "config", "/etc/prometheus/prometheus.yml"],
                     id="config_prometheus"),
        pytest.param(PROMETHEUS, "/etc/prometheus",
                     ["promtool", PROMETHEUS, "test", "rules", "/etc/prometheus/tests/alertes_test.yml"],
                     id="regles_d_alerte"),
        pytest.param(ALERTMANAGER, "/etc/alertmanager",
                     ["amtool", ALERTMANAGER, "check-config", "/etc/alertmanager/alertmanager.yml"],
                     id="config_alertmanager"),
    ],
)
def test_la_configuration_de_la_supervision_est_valide(image, dossier, commande):
    resultat = outil(image, dossier, *commande)

    assert resultat.returncode == 0, resultat.stdout + resultat.stderr
