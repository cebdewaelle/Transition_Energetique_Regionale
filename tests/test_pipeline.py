from datetime import date
from unittest.mock import MagicMock

import pytest

from transition_energetique_regionale import pipeline


@pytest.mark.parametrize(
    ("aujourdhui", "attendu"),
    [
        pytest.param(date(2026, 11, 4), ("2026-10-01", "2026-10-31"), id="courant"),
        pytest.param(date(2026, 1, 15), ("2025-12-01", "2025-12-31"), id="janvier"),
        pytest.param(date(2024, 3, 1), ("2024-02-01", "2024-02-29"), id="bissextile"),
        pytest.param(date(2025, 3, 31), ("2025-02-01", "2025-02-28"), id="fin_de_mois"),
    ],
)
def test_mois_precedent(aujourdhui, attendu):
    assert pipeline.mois_precedent(aujourdhui) == attendu


@pytest.fixture
def etapes(monkeypatch):
    """Remplace les tâches et mémorise l'ordre des appels, sans serveur Prefect."""
    appels = []
    monkeypatch.setattr(pipeline, "get_run_logger", MagicMock())
    monkeypatch.setattr(
        pipeline, "ingerer", lambda debut, fin: appels.append(("ingerer", debut, fin))
    )
    monkeypatch.setattr(
        pipeline, "lancer_dbt", lambda commande: appels.append(("dbt", commande))
    )
    monkeypatch.setattr(
        pipeline, "declencher_catalogue", lambda: appels.append(("catalogue",))
    )
    return appels


def test_le_flow_enchaine_ingestion_dbt_puis_catalogue(etapes):
    pipeline.pipeline_meteo.fn("2024-01-01", "2024-01-31")

    assert etapes == [
        ("ingerer", "2024-01-01", "2024-01-31"),
        ("dbt", "run"),
        # Avant les tests : chaque commande dbt réécrit run_results.json.
        ("dbt", "docs generate"),
        ("dbt", "test"),
        ("catalogue",),
    ]


def test_le_flow_prend_le_mois_precedent_par_defaut(monkeypatch, etapes):
    monkeypatch.setattr(
        pipeline, "mois_precedent", lambda _: ("2026-10-01", "2026-10-31")
    )

    pipeline.pipeline_meteo.fn()

    assert etapes[0] == ("ingerer", "2026-10-01", "2026-10-31")


def test_le_flow_s_arrete_si_l_ingestion_echoue(monkeypatch, etapes):
    def echec(debut, fin):
        raise RuntimeError("panne API")

    monkeypatch.setattr(pipeline, "ingerer", echec)

    with pytest.raises(RuntimeError, match="panne API"):
        pipeline.pipeline_meteo.fn("2024-01-01", "2024-01-31")

    assert etapes == []


@pytest.mark.parametrize(
    ("debut", "fin"),
    [
        pytest.param("2999-01-01", "2999-01-31", id="futur"),
        pytest.param(date.today().isoformat(), date.today().isoformat(), id="aujourdhui"),
    ],
)
def test_le_flow_refuse_une_fin_de_periode_non_passee(etapes, debut, fin):
    with pytest.raises(ValueError, match="doit être passée"):
        pipeline.pipeline_meteo.fn(debut, fin)

    assert etapes == []


def preparer_dbt(monkeypatch, code_retour):
    resultat = MagicMock(returncode=code_retour, stdout="sortie dbt")
    executer = MagicMock(return_value=resultat)
    journal = MagicMock()
    monkeypatch.setattr(pipeline.subprocess, "run", executer)
    monkeypatch.setattr(pipeline, "get_run_logger", lambda: journal)
    return executer, journal


def test_lancer_dbt_s_execute_dans_le_dossier_dbt(monkeypatch):
    executer, journal = preparer_dbt(monkeypatch, code_retour=0)

    pipeline.lancer_dbt.fn("run")

    assert executer.call_args.args[0] == ["dbt", "run"]
    assert executer.call_args.kwargs["cwd"] == pipeline.DOSSIER_DBT
    assert (pipeline.DOSSIER_DBT / "dbt_project.yml").is_file()
    journal.info.assert_called_once_with("sortie dbt")


def test_lancer_dbt_separe_les_arguments(monkeypatch):
    executer, _ = preparer_dbt(monkeypatch, code_retour=0)

    pipeline.lancer_dbt.fn("docs generate")

    assert executer.call_args.args[0] == ["dbt", "docs", "generate"]


def test_lancer_dbt_echoue_si_dbt_echoue(monkeypatch):
    preparer_dbt(monkeypatch, code_retour=1)

    with pytest.raises(RuntimeError, match="dbt test a échoué"):
        pipeline.lancer_dbt.fn("test")


def test_ingerer_appelle_ingerer_periode(monkeypatch):
    ingerer_periode = MagicMock()
    monkeypatch.setattr(pipeline, "ingerer_periode", ingerer_periode)

    pipeline.ingerer.fn("2024-01-01", "2024-01-31")

    ingerer_periode.assert_called_once_with("2024-01-01", "2024-01-31")


def test_l_ingestion_est_reessayee():
    assert pipeline.ingerer.retries == 2
    assert pipeline.ingerer.retry_delay_seconds == 300


# --- catalogue de données ---


@pytest.fixture
def connecteurs_lances(monkeypatch):
    """Remplace la tâche des connecteurs, sans serveur Prefect : garde l'ordre des lancements et
    rend un état en échec pour les connecteurs de « en_echec »."""
    lances, en_echec = [], set()

    def lancer(nom, return_state):
        lances.append(nom)
        return MagicMock(is_failed=lambda: nom in en_echec)

    monkeypatch.setattr(pipeline, "lancer_connecteur", lancer)
    return lances, en_echec


def test_le_flow_catalogue_lance_tous_les_connecteurs_dans_l_ordre(connecteurs_lances):
    lances, _ = connecteurs_lances

    pipeline.pipeline_catalogue.fn()

    assert lances == pipeline.CONNECTEURS


def test_un_connecteur_en_echec_n_empeche_pas_les_suivants(connecteurs_lances):
    lances, en_echec = connecteurs_lances
    en_echec.add("dbt")

    with pytest.raises(RuntimeError, match="Connecteurs en échec : dbt"):
        pipeline.pipeline_catalogue.fn(["dbt", "profilage"])

    assert lances == ["dbt", "profilage"]


def test_le_flow_catalogue_peut_ne_lancer_que_le_profil(connecteurs_lances):
    lances, _ = connecteurs_lances

    pipeline.pipeline_catalogue.fn(["profilage"])

    assert lances == ["profilage"]


def test_un_connecteur_est_reessaye_une_fois():
    assert pipeline.lancer_connecteur.retries == 1
    assert pipeline.lancer_connecteur.retry_delay_seconds == 60


def test_la_tache_journalise_le_resultat_du_connecteur(monkeypatch):
    journal = MagicMock()
    monkeypatch.setattr(pipeline, "executer", lambda nom: f"{nom} : Workflow Success %: 100.0")
    monkeypatch.setattr(pipeline, "get_run_logger", lambda: journal)

    pipeline.lancer_connecteur.fn("redpanda")

    journal.info.assert_called_once_with("redpanda : Workflow Success %: 100.0")


def test_le_catalogue_est_planifie_sans_etre_attendu(monkeypatch):
    planifier = MagicMock()
    monkeypatch.setattr(pipeline, "run_deployment", planifier)
    monkeypatch.setattr(pipeline, "get_run_logger", MagicMock())

    pipeline.declencher_catalogue.fn()

    planifier.assert_called_once_with("pipeline-catalogue/quotidien", timeout=0)


def test_un_prefect_injoignable_ne_fait_pas_echouer_l_alimentation(monkeypatch):
    journal = MagicMock()
    monkeypatch.setattr(pipeline, "run_deployment", MagicMock(side_effect=ConnectionError("refus")))
    monkeypatch.setattr(pipeline, "get_run_logger", lambda: journal)

    pipeline.declencher_catalogue.fn()

    assert "non planifiée" in journal.warning.call_args.args[0]


# --- cycle de vie ---


def test_la_maintenance_applique_puis_relance_le_profil_du_catalogue(monkeypatch):
    rapport = MagicMock(table="eco2mix_temps_reel", lignes_purgees=0, partitions_compactees=["2026-11-30"],
                        snapshots_expires=[1, 2], orphelins=["f"], octets_liberes=2_097_152)
    appels = []
    monkeypatch.setattr(pipeline, "maintenir_lac", lambda appliquer: appels.append(("maintenir", appliquer)) or [rapport])
    monkeypatch.setattr(pipeline, "declencher_catalogue", lambda deploiement: appels.append(("catalogue", deploiement)))
    journal = MagicMock()
    monkeypatch.setattr(pipeline, "get_run_logger", lambda: journal)

    pipeline.pipeline_maintenance.fn()

    assert appels == [("maintenir", True), ("catalogue", "pipeline-catalogue/profil-horaire")]
    assert "1 partitions compactées, 2 snapshots expirés, 1 orphelins (2.0 Mo)" in journal.info.call_args.args[0]


def test_la_maintenance_en_simulation_ne_relance_pas_le_catalogue(monkeypatch):
    monkeypatch.setattr(pipeline, "maintenir_lac", lambda appliquer: [])
    declencher = MagicMock()
    monkeypatch.setattr(pipeline, "declencher_catalogue", declencher)
    monkeypatch.setattr(pipeline, "get_run_logger", MagicMock())

    pipeline.pipeline_maintenance.fn(appliquer=False)

    declencher.assert_not_called()


def test_le_tri_rgpd_suit_le_cycle_de_vie_et_ne_journalise_que_des_nombres(monkeypatch):
    from datetime import timedelta

    recu = {}

    def trier(inactivite, delai_suppression, appliquer=False):
        if appliquer:
            recu.update(inactivite=inactivite, delai_suppression=delai_suppression, appliquer=appliquer)
            return {"a_desactiver": ["ancien.analyste"], "a_supprimer": []}
        return {"a_desactiver": [], "a_supprimer": []}  # après le tri, plus rien à désactiver

    monkeypatch.setattr(pipeline, "trier_comptes", trier)
    journal = MagicMock()
    monkeypatch.setattr(pipeline, "get_run_logger", lambda: journal)

    assert pipeline.pipeline_rgpd.fn() == {"a_desactiver": 1, "a_supprimer": 0}
    assert recu == {"inactivite": timedelta(days=365), "delai_suppression": timedelta(days=90), "appliquer": True}
    # L'identifiant est une donnée personnelle : il n'apparaît pas dans le journal de Prefect.
    assert "ancien.analyste" not in journal.info.call_args.args[0]
