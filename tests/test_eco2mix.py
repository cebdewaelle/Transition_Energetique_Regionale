from datetime import datetime, timezone
from unittest.mock import MagicMock

import pyarrow as pa
import pytest
from pyiceberg.transforms import MonthTransform

from transition_energetique_regionale import eco2mix
from transition_energetique_regionale.departements import CODES_REGIONS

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

    catalogue.namespace_exists.assert_called_once_with("bronze")
    catalogue.create_namespace_if_not_exists.assert_not_called()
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
