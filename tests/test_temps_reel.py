import json
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pyarrow as pa
import pytest

from transition_energetique_regionale import pipeline, temps_reel_consommateur, temps_reel_producteur
from transition_energetique_regionale.temps_reel import CHAMPS_SOURCE, SCHEMA, TOPIC

RELEVE = {
    "code_insee_region": "28", "libelle_region": "Normandie", "nature": "Données temps réel",
    "date": "2026-11-30", "heure": "15:00", "date_heure": "2026-11-30T14:00:00+00:00",
    "consommation": 4200, "thermique": 9, "nucleaire": 2600, "eolien": 300, "solaire": 120,
    "hydraulique": 5, "pompage": "0", "bioenergies": 40, "ech_physiques": -900,
    "stockage_batterie": "0", "destockage_batterie": "0", "tco_eolien": 7.1, "tch_eolien": 15.2,
}

# --- producteur ---


def test_recuperer_releves_ecarte_les_quarts_d_heure_vides(monkeypatch):
    session = MagicMock()
    session.get.return_value.json.return_value = [RELEVE]
    monkeypatch.setattr(temps_reel_producteur, "creer_session", lambda: session)

    assert temps_reel_producteur.recuperer_releves(3) == [RELEVE]
    parametres = session.get.call_args.kwargs["params"]
    assert "consommation is not null" in parametres["where"]
    assert "now(hours=-3)" in parametres["where"]
    assert parametres["select"].split(",") == CHAMPS_SOURCE


def test_vers_message_cle_par_region_et_valeur_json():
    publication = datetime(2026, 11, 30, 14, 26, tzinfo=timezone.utc)

    cle, valeur = temps_reel_producteur.vers_message(RELEVE, publication)

    assert cle == "28"
    message = json.loads(valeur)
    assert message["consommation"] == 4200
    assert message["date_publication"] == "2026-11-30T14:26:00+00:00"
    assert set(message) == set(CHAMPS_SOURCE) | {"date_publication"}


class FauxProducteur:
    def __init__(self, erreur=None, restants=0):
        self.messages, self.erreur, self.restants = [], erreur, restants

    def produce(self, topic, key, value, on_delivery):
        self.messages.append((topic, key, value))
        on_delivery(self.erreur, None)

    def poll(self, delai):
        pass

    def flush(self, delai):
        return self.restants


def test_publier_envoie_un_message_par_releve():
    producteur = FauxProducteur()

    assert temps_reel_producteur.publier([RELEVE, {**RELEVE, "code_insee_region": "11"}], producteur) == 2
    assert [(topic, cle) for topic, cle, _ in producteur.messages] == [(TOPIC, "28"), (TOPIC, "11")]


@pytest.mark.parametrize(
    "producteur",
    [pytest.param(FauxProducteur(erreur="refusé"), id="message_refuse"),
     pytest.param(FauxProducteur(restants=1), id="message_sans_confirmation")],
)
def test_publier_echoue_si_redpanda_ne_confirme_pas(producteur):
    with pytest.raises(RuntimeError, match="refusés"):
        temps_reel_producteur.publier([RELEVE], producteur)


# --- consommateur : transformation des messages ---


class FauxMessage:
    def __init__(self, valeur, partition=0, offset=0, erreur=None):
        self._valeur, self._partition, self._offset, self._erreur = valeur, partition, offset, erreur

    def value(self):
        return self._valeur

    def partition(self):
        return self._partition

    def offset(self):
        return self._offset

    def error(self):
        return self._erreur


def message(offset=0, **modifications):
    valeur = {**RELEVE, "date_publication": "2026-11-30T14:26:00+00:00", **modifications}
    return FauxMessage(json.dumps(valeur).encode(), partition=1, offset=offset)


def test_vers_ligne_respecte_le_schema_bronze():
    ligne = temps_reel_consommateur.vers_ligne(message(offset=42))

    assert ligne["date_heure"] == datetime(2026, 11, 30, 14, tzinfo=timezone.utc)
    assert ligne["pompage"] == "0"
    assert (ligne["partition_kafka"], ligne["offset_kafka"]) == (1, 42)
    assert pa.Table.from_pylist([ligne], schema=SCHEMA).num_rows == 1


@pytest.mark.parametrize(
    "corrompu",
    [
        pytest.param(FauxMessage(b"pas du json"), id="pas_du_json"),
        pytest.param(message(date_heure="hier"), id="date_illisible"),
        pytest.param(message(consommation=None), id="consommation_absente"),
        pytest.param(message(code_insee_region=None), id="region_absente"),
    ],
)
def test_un_message_corrompu_est_ecarte(caplog, corrompu):
    assert temps_reel_consommateur.vers_ligne(corrompu) is None
    assert "Message écarté" in caplog.text


# --- consommateur : écriture par lots et validation des offsets ---


class FauxConsommateur:
    """Rend les messages prévus, puis None (ou l'exception prévue)."""

    def __init__(self, messages, fin=None):
        self.a_lire, self.fin, self.validations, self.ferme = list(messages), fin, 0, False

    def poll(self, delai):
        if self.a_lire:
            return self.a_lire.pop(0)
        if self.fin:
            raise self.fin
        return None

    def commit(self, asynchronous):
        self.validations += 1

    def close(self):
        self.ferme = True


@pytest.fixture
def table(monkeypatch):
    table = MagicMock()
    monkeypatch.setattr(temps_reel_consommateur, "ouvrir_table", lambda: table)
    return table


def lignes_ecrites(table):
    return sum(appel.args[0].num_rows for appel in table.append.call_args_list)


def test_les_messages_sont_ecrits_par_lots_puis_valides(table):
    consommateur = FauxConsommateur([message(offset=i) for i in range(5)])

    ecrites = temps_reel_consommateur.consommer(consommateur, duree_max=0.5, taille_lot=2, delai_lot=60)

    assert ecrites == 5
    assert [appel.args[0].num_rows for appel in table.append.call_args_list] == [2, 2, 1]
    assert consommateur.validations == 3
    assert consommateur.ferme


def test_un_lot_part_apres_le_delai_meme_incomplet(table):
    consommateur = FauxConsommateur([message()])

    temps_reel_consommateur.consommer(consommateur, duree_max=0.5, taille_lot=500, delai_lot=0)

    assert lignes_ecrites(table) == 1


def test_un_message_corrompu_n_arrete_pas_le_flux(table):
    consommateur = FauxConsommateur([message(offset=0), FauxMessage(b"{"), message(offset=2)])

    assert temps_reel_consommateur.consommer(consommateur, duree_max=0.5, taille_lot=500) == 2


def test_rien_n_est_valide_si_l_ecriture_echoue(table):
    table.append.side_effect = OSError("stockage indisponible")
    consommateur = FauxConsommateur([message(offset=i) for i in range(3)])

    with pytest.raises(OSError, match="stockage indisponible"):
        temps_reel_consommateur.consommer(consommateur, duree_max=0.5, taille_lot=2)

    # Au redémarrage, ces messages seront relus : aucune donnée ne se perd.
    assert consommateur.validations == 0
    assert consommateur.ferme


def test_l_arret_par_ctrl_c_ecrit_le_dernier_lot(table):
    consommateur = FauxConsommateur([message(offset=0), message(offset=1)], fin=KeyboardInterrupt())

    ecrites = temps_reel_consommateur.consommer(consommateur, taille_lot=500, delai_lot=60)

    assert ecrites == 2
    assert consommateur.validations == 1
    assert consommateur.ferme


# --- Prefect ---


def test_le_flow_temps_reel_publie_et_renvoie_le_nombre(monkeypatch):
    monkeypatch.setattr(pipeline, "get_run_logger", MagicMock())
    monkeypatch.setattr(pipeline, "publier", lambda: 109)

    assert pipeline.pipeline_temps_reel.fn() == 109


def test_la_publication_est_reessayee():
    assert pipeline.publier.retries == 2
    assert pipeline.publier.retry_delay_seconds == 60
