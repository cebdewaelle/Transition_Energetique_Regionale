from unittest.mock import MagicMock

import pyarrow as pa
import pytest

from transition_energetique_regionale import registre
from transition_energetique_regionale.departements import CODES_REGIONS

# --- controler_export ---


def export(regions):
    return pa.table({"coderegion": pa.array(regions, type=pa.string())})


@pytest.fixture
def sans_minimum(monkeypatch):
    """Permet de contrôler de petits exports."""
    monkeypatch.setattr(registre, "NB_LIGNES_MIN", 1)


def test_controler_export_accepte_un_export_complet(sans_minimum):
    registre.controler_export(export(list(CODES_REGIONS)))


def test_controler_export_accepte_les_regions_hors_du_perimetre(sans_minimum):
    # Le registre contient aussi la Corse, l'outre-mer et quelques lignes sans région.
    registre.controler_export(export([*CODES_REGIONS, "94", "01", None]))


def test_controler_export_accepte_des_regions_de_tailles_differentes(sans_minimum):
    registre.controler_export(export([*CODES_REGIONS, "84", "84"]))


def test_controler_export_refuse_trop_peu_de_lignes(monkeypatch):
    monkeypatch.setattr(registre, "NB_LIGNES_MIN", 13)

    with pytest.raises(ValueError, match="12 lignes, minimum 13"):
        registre.controler_export(export(list(CODES_REGIONS)))


def test_controler_export_refuse_une_region_manquante(sans_minimum):
    regions = [code for code in CODES_REGIONS if code != "84"]

    with pytest.raises(ValueError, match="Régions manquantes.*84"):
        registre.controler_export(export(regions))


# --- ecrire_table ---


def preparer_catalogue(monkeypatch):
    table = MagicMock()
    catalogue = MagicMock()
    catalogue.create_table_if_not_exists.return_value = table
    monkeypatch.setattr(registre, "charger_catalogue", lambda: catalogue)
    return catalogue, table


def test_ecrire_table_cree_la_table_avec_le_schema_du_parquet(monkeypatch):
    catalogue, _ = preparer_catalogue(monkeypatch)
    donnees = export(["11"])

    registre.ecrire_table(donnees)

    catalogue.namespace_exists.assert_called_once_with("bronze")
    catalogue.create_namespace_if_not_exists.assert_not_called()
    catalogue.create_table_if_not_exists.assert_called_once_with(
        "bronze.registre", schema=donnees.schema
    )


def test_ecrire_table_remplace_toute_la_table_sans_partition(monkeypatch):
    _, table = preparer_catalogue(monkeypatch)
    donnees = export(["11"])

    registre.ecrire_table(donnees)

    table.overwrite.assert_called_once_with(donnees)
    table.update_spec.assert_not_called()


def test_la_version_de_l_annee_est_taguee(monkeypatch):
    _, table = preparer_catalogue(monkeypatch)
    actualisee = table.refresh.return_value
    actualisee.metadata.refs = {"main": object()}
    actualisee.current_snapshot.return_value.snapshot_id = 42

    registre.ecrire_table(export(["11"]), annee=2026)

    actualisee.manage_snapshots.return_value.create_tag.assert_called_once_with(42, "registre-2026")
    actualisee.manage_snapshots.return_value.remove_tag.assert_not_called()


def test_un_second_chargement_dans_l_annee_deplace_le_tag(monkeypatch):
    _, table = preparer_catalogue(monkeypatch)
    actualisee = table.refresh.return_value
    actualisee.metadata.refs = {"main": object(), "registre-2026": object()}
    actualisee.current_snapshot.return_value.snapshot_id = 43

    registre.ecrire_table(export(["11"]), annee=2026)

    gestion = actualisee.manage_snapshots.return_value
    gestion.remove_tag.assert_called_once_with("registre-2026")
    gestion.remove_tag.return_value.create_tag.assert_called_once_with(43, "registre-2026")
