from datetime import date
from unittest.mock import MagicMock

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import requests

from transition_energetique_regionale import odre

URL = "https://exemple.test/export.parquet"

# --- creer_session ---


def test_la_session_reessaie_les_erreurs_temporaires():
    reessais = odre.creer_session().get_adapter("https://exemple.test").max_retries

    assert reessais.total == 5
    assert reessais.backoff_factor == 2
    assert {429, 500, 502, 503, 504} == set(reessais.status_forcelist)
    assert set(reessais.allowed_methods) == {"GET"}


# --- telecharger_export ---


def preparer_session(monkeypatch, blocs=(b"debut", b"fin"), erreur=None, statut=None):
    """Remplace la session HTTP. L'erreur éventuelle survient après les blocs."""

    def lire_blocs(chunk_size):
        yield from blocs
        if erreur:
            raise erreur

    reponse = MagicMock()
    reponse.__enter__.return_value = reponse
    reponse.iter_content.side_effect = lire_blocs
    if statut:
        reponse.raise_for_status.side_effect = requests.HTTPError(str(statut))

    session = MagicMock()
    session.get.return_value = reponse
    monkeypatch.setattr(odre, "creer_session", lambda: session)
    return session


def test_telecharger_export_ecrit_le_fichier_complet(monkeypatch, tmp_path):
    preparer_session(monkeypatch)
    chemin = tmp_path / "export.parquet"

    odre.telecharger_export(URL, chemin)

    assert chemin.read_bytes() == b"debutfin"
    assert not chemin.with_suffix(".tmp").exists()


def test_telecharger_export_accepte_un_chemin_en_texte(monkeypatch, tmp_path):
    preparer_session(monkeypatch)
    chemin = tmp_path / "export.parquet"

    odre.telecharger_export(URL, str(chemin))

    assert chemin.is_file()


def test_telecharger_export_cree_le_dossier(monkeypatch, tmp_path):
    preparer_session(monkeypatch)
    chemin = tmp_path / "data" / "export.parquet"

    odre.telecharger_export(URL, chemin)

    assert chemin.is_file()


def test_telecharger_export_lit_en_flux_avec_un_delai_par_attente(monkeypatch, tmp_path):
    session = preparer_session(monkeypatch)

    odre.telecharger_export(URL, tmp_path / "export.parquet")

    args, kwargs = session.get.call_args
    assert args == (URL,)
    assert kwargs["stream"] is True
    assert kwargs["timeout"] == (30, 120)


def test_une_coupure_conserve_l_export_precedent(monkeypatch, tmp_path):
    preparer_session(monkeypatch, erreur=requests.ConnectionError("coupure"))
    chemin = tmp_path / "export.parquet"
    chemin.write_bytes(b"export precedent")

    with pytest.raises(requests.ConnectionError, match="coupure"):
        odre.telecharger_export(URL, chemin)

    assert chemin.read_bytes() == b"export precedent"


def test_une_coupure_ne_laisse_pas_de_fichier_final_tronque(monkeypatch, tmp_path):
    preparer_session(monkeypatch, erreur=requests.ConnectionError("coupure"))
    chemin = tmp_path / "export.parquet"

    with pytest.raises(requests.ConnectionError):
        odre.telecharger_export(URL, chemin)

    assert not chemin.exists()


def test_une_erreur_http_n_ecrit_rien(monkeypatch, tmp_path):
    preparer_session(monkeypatch, statut=503)
    chemin = tmp_path / "export.parquet"

    with pytest.raises(requests.HTTPError):
        odre.telecharger_export(URL, chemin)

    assert not chemin.exists()
    assert not chemin.with_suffix(".tmp").exists()


# --- lire_export ---


def ecrire_parquet(chemin):
    pq.write_table(
        pa.table(
            {
                "code_insee_region": ["11", "24"],
                "eolien": ["-", "12"],
                "column_30": pa.array([None, None], type=pa.string()),
            }
        ),
        chemin,
    )


def test_lire_export_ajoute_la_date_d_extraction(tmp_path):
    chemin = tmp_path / "export.parquet"
    ecrire_parquet(chemin)

    donnees = odre.lire_export(chemin)

    assert donnees.schema.field("date_extraction").type == pa.date32()
    assert donnees["date_extraction"].to_pylist() == [date.today()] * 2


def test_lire_export_garde_les_donnees_brutes(tmp_path):
    chemin = tmp_path / "export.parquet"
    ecrire_parquet(chemin)

    donnees = odre.lire_export(chemin)

    assert donnees["eolien"].to_pylist() == ["-", "12"]
    assert donnees.schema.field("eolien").type == pa.string()
    assert donnees["column_30"].to_pylist() == [None, None]


def test_lire_export_refuse_un_fichier_tronque(tmp_path):
    chemin = tmp_path / "export.parquet"
    ecrire_parquet(chemin)
    chemin.write_bytes(chemin.read_bytes()[:50])

    with pytest.raises(pa.ArrowInvalid):
        odre.lire_export(chemin)
