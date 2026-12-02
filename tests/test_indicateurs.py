import json
import re
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from transition_energetique_regionale import indicateurs, pipeline, supervision, temps_reel_consommateur

RACINE = Path(__file__).resolve().parents[1]
TABLEAUX = RACINE / "docker" / "monitoring" / "grafana" / "dashboards"


def mesures(envois, job):
    """Les mesures envoyées pour un job : {(nom, étiquettes): valeur}."""
    return {cle: valeur for envoi in envois if envoi["job"] == job for cle, valeur in envoi["mesures"].items()}


def resultats_dbt(tmp_path, tests, generated_at="2026-12-01T14:00:00Z"):
    chemin = tmp_path / "run_results.json"
    chemin.write_text(json.dumps({"metadata": {"generated_at": generated_at}, "results": [
        {"unique_id": f"test.transition_energetique_regionale.{nom}", "status": statut, "failures": echecs}
        for nom, statut, echecs in tests
    ] + [{"unique_id": "model.transition_energetique_regionale.silver_eco2mix", "status": "success", "failures": None}]}))
    return chemin


# --- O2 et O3 : les tests dbt ---


def test_les_tests_sont_comptes_par_statut_avec_les_ecarts_rte(tmp_path):
    chemin = resultats_dbt(tmp_path, [
        ("silver_eco2mix_reconciliation_rte", "fail", 3), ("not_null_x", "pass", 0),
        ("silver_registre_agregats_suspects", "warn", 12), ("unique_y", "pass", 0),
    ])

    resultats = indicateurs.lire_resultats_tests(chemin)

    assert resultats["statuts"] == {"pass": 2, "warn": 1, "fail": 1, "error": 0, "skipped": 0}
    assert resultats["ecarts_rte"] == 3
    assert resultats["date"] == datetime(2026, 12, 1, 14, tzinfo=timezone.utc).timestamp()


def test_un_test_de_reconciliation_reussi_compte_zero_ecart(tmp_path):
    chemin = resultats_dbt(tmp_path, [("silver_eco2mix_reconciliation_rte", "pass", 0)])

    assert indicateurs.lire_resultats_tests(chemin)["ecarts_rte"] == 0


def test_des_resultats_ecrases_par_une_autre_commande_dbt_sont_refuses(tmp_path):
    # dbt docs generate réécrit run_results.json : les tests y ont le statut « success ».
    chemin = resultats_dbt(tmp_path, [("not_null_x", "success", None)])

    with pytest.raises(ValueError, match="aucun résultat de test"):
        indicateurs.lire_resultats_tests(chemin)


def test_les_tests_sont_envoyes_sous_le_job_du_flow_meteo(tmp_path, envois_pushgateway):
    chemin = resultats_dbt(tmp_path, [("silver_eco2mix_reconciliation_rte", "pass", 0), ("not_null_x", "warn", 1)])

    indicateurs.signaler_tests_dbt(chemin)

    envoye = mesures(envois_pushgateway, "pipeline-meteo")
    assert envoye[("projet_tests_dbt", (("statut", "pass"),))] == 1
    assert envoye[("projet_tests_dbt", (("statut", "warn"),))] == 1
    assert envoye[("projet_ecarts_rte", ())] == 0


# --- O4 : la fraîcheur du temps réel ---


def test_le_dernier_releve_d_un_lot_est_envoye(envois_pushgateway):
    releve = datetime(2026, 12, 1, 13, 45, tzinfo=timezone.utc)

    indicateurs.signaler_lot_temps_reel(releve, datetime(2026, 12, 1, 14, 12, tzinfo=timezone.utc))

    assert mesures(envois_pushgateway, "temps-reel-consommateur")[("temps_reel_dernier_releve_timestamp_seconds", ())] \
        == releve.timestamp()


def test_le_consommateur_signale_le_releve_le_plus_recent_de_chaque_lot(monkeypatch):
    signale = []
    monkeypatch.setattr(temps_reel_consommateur, "ouvrir_table", MagicMock)
    monkeypatch.setattr(temps_reel_consommateur, "pa", SimpleNamespace(Table=SimpleNamespace(from_pylist=MagicMock())))
    monkeypatch.setattr(temps_reel_consommateur, "signaler_lot_temps_reel", lambda releve, ecriture: signale.append(releve))
    lot = [{"date_heure": datetime(2026, 12, 1, h, tzinfo=timezone.utc)} for h in (10, 12, 11)]

    temps_reel_consommateur.ecrire_et_valider(MagicMock(), lot)

    assert signale == [datetime(2026, 12, 1, 12, tzinfo=timezone.utc)]


# --- O7 : la documentation du catalogue ---

COMPLETE = {"name": "bronze.registre", "description": "Registre", "owners": [{"name": "IngenierieDonnees"}],
            "tags": [{"tagFQN": "Sensibilite.Publique"}], "extension": {"source": "ODRE", "frequenceCollecte": ["Annuelle"]}}


@pytest.mark.parametrize(
    ("modification", "documentee"),
    [
        pytest.param({}, True, id="complete"),
        pytest.param({"description": ""}, False, id="sans_description"),
        pytest.param({"owners": []}, False, id="sans_proprietaire"),
        pytest.param({"tags": [{"tagFQN": "Tier.Tier1"}]}, False, id="sans_sensibilite"),
        pytest.param({"extension": {"source": "ODRE"}}, False, id="sans_frequence"),
    ],
)
def test_une_table_n_est_documentee_qu_avec_tous_ses_elements(modification, documentee):
    assert indicateurs.table_documentee(COMPLETE | modification) is documentee


def test_les_tables_exclues_du_catalogue_ne_sont_pas_comptees():
    om = SimpleNamespace(lire=lambda chemin, **p: {"data": [
        COMPLETE, COMPLETE | {"name": "bronze.meteo_horaire", "owners": []}, {"name": "bronze.sentinelle_controle"}]})

    assert indicateurs.compter_tables_documentees(om, {"sentinelle_controle"}) == (1, 2)


# --- O8 : les comptes à trier ---


def test_le_tri_applique_envoie_ce_qu_il_reste_a_trier(monkeypatch):
    appels = []

    def trier(inactivite, delai_suppression, appliquer=False):
        appels.append(appliquer)
        return {"a_desactiver": ["ancien"] if appliquer else [], "a_supprimer": []}

    monkeypatch.setattr(pipeline, "trier_comptes", trier)
    monkeypatch.setattr(pipeline, "get_run_logger", MagicMock())
    restants = []
    monkeypatch.setattr(pipeline, "signaler_comptes_inactifs", restants.append)

    pipeline.pipeline_rgpd.fn()

    assert appels == [True, False]
    assert restants == [0]


def test_le_tri_en_simulation_n_envoie_rien(monkeypatch):
    monkeypatch.setattr(pipeline, "trier_comptes", lambda **o: {"a_desactiver": ["ancien"], "a_supprimer": []})
    monkeypatch.setattr(pipeline, "get_run_logger", MagicMock())
    envoi = MagicMock()
    monkeypatch.setattr(pipeline, "signaler_comptes_inactifs", envoi)

    pipeline.pipeline_rgpd.fn(appliquer=False)

    envoi.assert_not_called()


# --- branchement sur dbt ---


def test_les_tests_dbt_sont_signales_meme_en_echec(monkeypatch):
    monkeypatch.setattr(pipeline.subprocess, "run", MagicMock(return_value=SimpleNamespace(returncode=1, stdout="", stderr="")))
    monkeypatch.setattr(pipeline, "get_run_logger", MagicMock())
    signale = MagicMock()
    monkeypatch.setattr(pipeline, "signaler_tests_dbt", signale)

    with pytest.raises(RuntimeError, match="dbt test a échoué"):
        pipeline.lancer_dbt.fn("test")

    signale.assert_called_once()


def test_un_signalement_impossible_ne_change_pas_le_resultat_de_dbt(monkeypatch):
    monkeypatch.setattr(pipeline.subprocess, "run", MagicMock(return_value=SimpleNamespace(returncode=0, stdout="", stderr="")))
    journal = MagicMock()
    monkeypatch.setattr(pipeline, "get_run_logger", lambda: journal)
    monkeypatch.setattr(pipeline, "signaler_tests_dbt", MagicMock(side_effect=ValueError("écrasé")))

    pipeline.lancer_dbt.fn("test")

    assert "non signalés" in journal.warning.call_args.args[0]


def test_seul_dbt_test_signale_ses_resultats(monkeypatch):
    monkeypatch.setattr(pipeline.subprocess, "run", MagicMock(return_value=SimpleNamespace(returncode=0, stdout="", stderr="")))
    monkeypatch.setattr(pipeline, "get_run_logger", MagicMock())
    signale = MagicMock()
    monkeypatch.setattr(pipeline, "signaler_tests_dbt", signale)

    pipeline.lancer_dbt.fn("run")
    pipeline.lancer_dbt.fn("docs generate")

    signale.assert_not_called()


# --- envoi générique ---


def test_des_mesures_a_etiquettes_partagent_une_meme_metrique(envois_pushgateway):
    supervision.pousser("essai", [supervision.Mesure("m", "aide", 1, {"statut": "pass"}),
                                  supervision.Mesure("m", "aide", 2, {"statut": "warn"})])

    assert mesures(envois_pushgateway, "essai") == {("m", (("statut", "pass"),)): 1, ("m", (("statut", "warn"),)): 2}


# --- tableaux de bord ---


@pytest.fixture(params=["indicateurs-observatoire", "pilotage-projet"])
def tableau(request):
    return json.loads((TABLEAUX / f"{request.param}.json").read_text())


def test_chaque_panneau_a_un_titre_unique_et_une_description(tableau):
    titres = [p["title"] for p in tableau["panels"]]

    assert len(titres) == len(set(titres))
    assert all(p.get("description") for p in tableau["panels"])


def test_les_requetes_clickhouse_ne_lisent_que_les_datamarts(tableau):
    requetes = [c["rawSql"] for p in tableau["panels"] for c in p["targets"] if "rawSql" in c]
    requetes += [v["query"] for v in tableau.get("templating", {}).get("list", []) if v.get("type") == "query"]

    for requete in requetes:
        assert set(re.findall(r"\b(\w+)\.\w+\b", re.sub(r"'[^']*'", "", requete))) <= {"marts"}, requete


def test_les_metriques_du_tableau_de_pilotage_sont_bien_envoyees():
    tableau = json.loads((TABLEAUX / "pilotage-projet.json").read_text())
    expressions = " ".join(c["expr"] for p in tableau["panels"] for c in p["targets"] if "expr" in c)
    code = (RACINE / "src" / "transition_energetique_regionale" / "indicateurs.py").read_text()
    code += (RACINE / "src" / "transition_energetique_regionale" / "supervision.py").read_text()

    for metrique in set(re.findall(r"\b(projet_\w+|temps_reel_\w+|pipeline_\w+)", expressions)):
        assert f'"{metrique}"' in code, metrique
