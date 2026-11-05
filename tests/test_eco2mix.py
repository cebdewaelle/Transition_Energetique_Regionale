from datetime import date, datetime, timezone
from unittest.mock import MagicMock

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import requests
from pyiceberg.transforms import MonthTransform

from transition_energetique_regionale import eco2mix
from transition_energetique_regionale.departements import CODES_REGIONS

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
    monkeypatch.setattr(eco2mix, "creer_session", lambda: session)
    return session


def test_telecharger_export_ecrit_le_fichier_complet(monkeypatch, tmp_path):
    preparer_session(monkeypatch)
    chemin = tmp_path / "export.parquet"

    eco2mix.telecharger_export(chemin)

    assert chemin.read_bytes() == b"debutfin"
    assert not chemin.with_suffix(".tmp").exists()


def test_telecharger_export_accepte_un_chemin_en_texte(monkeypatch, tmp_path):
    preparer_session(monkeypatch)
    chemin = tmp_path / "export.parquet"

    eco2mix.telecharger_export(str(chemin))

    assert chemin.is_file()


def test_telecharger_export_cree_le_dossier(monkeypatch, tmp_path):
    preparer_session(monkeypatch)
    chemin = tmp_path / "data" / "export.parquet"

    eco2mix.telecharger_export(chemin)

    assert chemin.is_file()


def test_telecharger_export_lit_en_flux_avec_un_delai_par_attente(monkeypatch, tmp_path):
    session = preparer_session(monkeypatch)

    eco2mix.telecharger_export(tmp_path / "export.parquet")

    args, kwargs = session.get.call_args
    assert args == (eco2mix.URL_EXPORT,)
    assert kwargs["stream"] is True
    assert kwargs["timeout"] == (30, 120)


def test_une_coupure_conserve_l_export_precedent(monkeypatch, tmp_path):
    preparer_session(monkeypatch, erreur=requests.ConnectionError("coupure"))
    chemin = tmp_path / "export.parquet"
    chemin.write_bytes(b"export precedent")

    with pytest.raises(requests.ConnectionError, match="coupure"):
        eco2mix.telecharger_export(chemin)

    assert chemin.read_bytes() == b"export precedent"


def test_une_coupure_ne_laisse_pas_de_fichier_final_tronque(monkeypatch, tmp_path):
    preparer_session(monkeypatch, erreur=requests.ConnectionError("coupure"))
    chemin = tmp_path / "export.parquet"

    with pytest.raises(requests.ConnectionError):
        eco2mix.telecharger_export(chemin)

    assert not chemin.exists()


def test_une_erreur_http_n_ecrit_rien(monkeypatch, tmp_path):
    preparer_session(monkeypatch, statut=503)
    chemin = tmp_path / "export.parquet"

    with pytest.raises(requests.HTTPError):
        eco2mix.telecharger_export(chemin)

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

    donnees = eco2mix.lire_export(chemin)

    assert donnees.schema.field("date_extraction").type == pa.date32()
    assert donnees["date_extraction"].to_pylist() == [date.today()] * 2


def test_lire_export_garde_les_donnees_brutes(tmp_path):
    chemin = tmp_path / "export.parquet"
    ecrire_parquet(chemin)

    donnees = eco2mix.lire_export(chemin)

    assert donnees["eolien"].to_pylist() == ["-", "12"]
    assert donnees.schema.field("eolien").type == pa.string()
    assert donnees["column_30"].to_pylist() == [None, None]


def test_lire_export_refuse_un_fichier_tronque(tmp_path):
    chemin = tmp_path / "export.parquet"
    ecrire_parquet(chemin)
    chemin.write_bytes(chemin.read_bytes()[:50])

    with pytest.raises(pa.ArrowInvalid):
        eco2mix.lire_export(chemin)


# --- controler_export ---


def export(comptes):
    """Construit un export à partir du nombre de lignes de chaque région."""
    regions = [code for code, nb in comptes.items() for _ in range(nb)]
    instant = datetime(2024, 1, 1, tzinfo=timezone.utc)
    return pa.table(
        {
            "code_insee_region": regions,
            "date_heure": pa.array(
                [instant] * len(regions), type=pa.timestamp("ms", tz="UTC")
            ),
        }
    )


@pytest.fixture
def sans_minimum(monkeypatch):
    """Permet de contrôler de petits exports."""
    monkeypatch.setattr(eco2mix, "NB_LIGNES_MIN", 1)


def test_controler_export_accepte_un_export_complet(sans_minimum):
    eco2mix.controler_export(export(dict.fromkeys(CODES_REGIONS, 2)))


def test_controler_export_refuse_trop_peu_de_lignes(monkeypatch):
    monkeypatch.setattr(eco2mix, "NB_LIGNES_MIN", 25)

    with pytest.raises(ValueError, match="24 lignes, minimum 25"):
        eco2mix.controler_export(export(dict.fromkeys(CODES_REGIONS, 2)))


def test_controler_export_refuse_une_region_manquante(sans_minimum):
    comptes = dict.fromkeys(CODES_REGIONS, 2)
    del comptes["84"]

    with pytest.raises(ValueError, match="Régions inattendues"):
        eco2mix.controler_export(export(comptes))


def test_controler_export_refuse_une_region_en_trop(sans_minimum):
    comptes = dict.fromkeys(CODES_REGIONS, 2)
    comptes["94"] = 2

    with pytest.raises(ValueError, match="Régions inattendues"):
        eco2mix.controler_export(export(comptes))


def test_controler_export_refuse_un_trou_dans_une_seule_region(sans_minimum):
    comptes = dict.fromkeys(CODES_REGIONS, 2)
    comptes["84"] = 1

    with pytest.raises(ValueError, match="Nombres de lignes différents"):
        eco2mix.controler_export(export(comptes))


def test_controler_export_refuse_une_region_vide(sans_minimum):
    donnees = export(dict.fromkeys(CODES_REGIONS, 1))
    regions = donnees["code_insee_region"].to_pylist()
    regions[0] = None
    donnees = donnees.set_column(
        0, "code_insee_region", pa.array(regions, type=pa.string())
    )

    with pytest.raises(ValueError, match="Régions inattendues"):
        eco2mix.controler_export(donnees)


def test_controler_export_refuse_une_date_vide_dans_une_region(sans_minimum):
    donnees = export(dict.fromkeys(CODES_REGIONS, 2))
    instants = donnees["date_heure"].to_pylist()
    instants[0] = None
    donnees = donnees.set_column(
        1, "date_heure", pa.array(instants, type=pa.timestamp("ms", tz="UTC"))
    )

    with pytest.raises(ValueError, match="Nombres de lignes différents"):
        eco2mix.controler_export(donnees)


# --- ecrire_table ---


def preparer_catalogue(monkeypatch, partitions):
    table = MagicMock()
    table.spec.return_value.fields = partitions
    catalogue = MagicMock()
    catalogue.create_table_if_not_exists.return_value = table
    monkeypatch.setattr(eco2mix, "charger_catalogue", lambda: catalogue)
    return catalogue, table


def test_ecrire_table_cree_la_table_avec_le_schema_du_parquet(monkeypatch):
    catalogue, _ = preparer_catalogue(monkeypatch, partitions=[])
    donnees = export({"11": 1})

    eco2mix.ecrire_table(donnees)

    catalogue.create_namespace_if_not_exists.assert_called_once_with("bronze")
    catalogue.create_table_if_not_exists.assert_called_once_with(
        "bronze.eco2mix_regional", schema=donnees.schema
    )


def test_ecrire_table_partitionne_par_mois_une_table_sans_partition(monkeypatch):
    _, table = preparer_catalogue(monkeypatch, partitions=[])

    eco2mix.ecrire_table(export({"11": 1}))

    evolution = table.update_spec.return_value.__enter__.return_value
    colonne, transformation, nom = evolution.add_field.call_args.args
    assert colonne == "date_heure"
    assert isinstance(transformation, MonthTransform)
    assert nom == "date_heure_month"


def test_ecrire_table_ne_repartitionne_pas_une_table_deja_partitionnee(monkeypatch):
    _, table = preparer_catalogue(monkeypatch, partitions=["date_heure_month"])

    eco2mix.ecrire_table(export({"11": 1}))

    table.update_spec.assert_not_called()


def test_ecrire_table_remplace_toute_la_table(monkeypatch):
    _, table = preparer_catalogue(monkeypatch, partitions=["date_heure_month"])
    donnees = export({"11": 1})

    eco2mix.ecrire_table(donnees)

    table.overwrite.assert_called_once_with(donnees)
