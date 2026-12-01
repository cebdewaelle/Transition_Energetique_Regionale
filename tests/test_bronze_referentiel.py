from datetime import date
from unittest.mock import MagicMock

import psycopg
import pyarrow as pa
import pytest
from dotenv import load_dotenv

from transition_energetique_regionale import bronze_referentiel

# --- extraire ---


def test_extraire_ajoute_la_date_d_extraction():
    curseur = MagicMock()
    curseur.execute.return_value.fetchall.return_value = [{"code_region": "28", "nom_region": "Normandie"}]
    connexion = MagicMock()
    connexion.cursor.return_value.__enter__.return_value = curseur

    lignes = bronze_referentiel.extraire(connexion, "ref_regions")

    assert lignes == [{"code_region": "28", "nom_region": "Normandie", "date_extraction": date.today()}]
    assert curseur.execute.call_args.args[0] == bronze_referentiel.REQUETES["ref_regions"]


# --- controler ---


@pytest.mark.parametrize(
    ("table", "nb_lignes"),
    [
        pytest.param("ref_regions", 11, id="region_manquante"),
        pytest.param("ref_departements", 95, id="departement_en_trop"),
        pytest.param("ref_filieres", 0, id="filieres_vides"),
    ],
)
def test_controler_refuse_une_extraction_incomplete(table, nb_lignes):
    with pytest.raises(ValueError, match=table):
        bronze_referentiel.controler(table, [{}] * nb_lignes)


@pytest.mark.parametrize(
    ("table", "nb_lignes"),
    [("ref_regions", 12), ("ref_departements", 94), ("ref_filieres", 3)],
)
def test_controler_accepte_une_extraction_complete(table, nb_lignes):
    bronze_referentiel.controler(table, [{}] * nb_lignes)


# --- ecrire_table ---


def test_ecrire_table_remplace_la_table_avec_son_schema(monkeypatch):
    iceberg = MagicMock()
    catalogue = MagicMock()
    catalogue.create_table_if_not_exists.return_value = iceberg
    monkeypatch.setattr(bronze_referentiel, "charger_catalogue", lambda: catalogue)
    lignes = [{"code_region": "28", "nom_region": "Normandie", "date_extraction": date(2026, 1, 1)}]

    bronze_referentiel.ecrire_table("ref_regions", lignes)

    catalogue.create_table_if_not_exists.assert_called_once_with(
        "bronze.ref_regions", schema=bronze_referentiel.SCHEMAS["ref_regions"]
    )
    donnees = iceberg.overwrite.call_args.args[0]
    assert donnees.schema == bronze_referentiel.SCHEMAS["ref_regions"]
    assert donnees["code_region"].to_pylist() == ["28"]


def test_le_schema_des_departements_reste_celui_de_bronze():
    from transition_energetique_regionale.departements import SCHEMA

    assert bronze_referentiel.SCHEMAS["ref_departements"] == SCHEMA


# --- extraire_vers_bronze ---


def test_rien_n_est_ecrit_si_une_extraction_est_incomplete(monkeypatch):
    monkeypatch.setattr(bronze_referentiel, "connecter_lecture", MagicMock())
    extractions = {"ref_regions": [{}] * 12, "ref_departements": [{}] * 93, "ref_filieres": [{}] * 10}
    monkeypatch.setattr(bronze_referentiel, "extraire", lambda connexion, table: extractions[table])
    ecrire = MagicMock()
    monkeypatch.setattr(bronze_referentiel, "ecrire_table", ecrire)

    with pytest.raises(ValueError, match="ref_departements"):
        bronze_referentiel.extraire_vers_bronze()

    ecrire.assert_not_called()


def test_extraire_vers_bronze_ecrit_les_trois_tables(monkeypatch):
    monkeypatch.setattr(bronze_referentiel, "connecter_lecture", MagicMock())
    extractions = {"ref_regions": [{}] * 12, "ref_departements": [{}] * 94, "ref_filieres": [{}] * 10}
    monkeypatch.setattr(bronze_referentiel, "extraire", lambda connexion, table: extractions[table])
    ecrire = MagicMock()
    monkeypatch.setattr(bronze_referentiel, "ecrire_table", ecrire)

    comptes = bronze_referentiel.extraire_vers_bronze()

    assert comptes == {"ref_regions": 12, "ref_departements": 94, "ref_filieres": 10}
    assert [appel.args[0] for appel in ecrire.call_args_list] == list(extractions)


# --- requêtes et droits, sur la vraie base (ignoré si elle n'est pas joignable, comme en CI) ---


@pytest.fixture
def lecture():
    load_dotenv()
    try:
        connexion = bronze_referentiel.connecter_lecture()
    except (KeyError, psycopg.OperationalError):
        pytest.skip("base de référence non joignable")
    yield connexion
    connexion.rollback()
    connexion.close()


@pytest.mark.parametrize("table", list(bronze_referentiel.REQUETES))
def test_chaque_requete_renvoie_les_colonnes_du_schema_bronze(lecture, table):
    lignes = bronze_referentiel.extraire(lecture, table)
    if not lignes:
        pytest.skip("base de référence vide : lancer l'import d'abord")

    lignes_arrow = pa.Table.from_pylist(lignes, schema=bronze_referentiel.SCHEMAS[table])

    assert set(lignes[0]) == set(bronze_referentiel.SCHEMAS[table].names)
    assert lignes_arrow.num_rows == len(lignes)


def test_les_coordonnees_exactes_en_base_arrivent_en_flottants(lecture):
    # En base, numeric(9,6) : psycopg renverrait des Decimal, que pyarrow refuse en float64.
    lignes = bronze_referentiel.extraire(lecture, "ref_departements")
    if not lignes:
        pytest.skip("base de référence vide : lancer l'import d'abord")

    assert all(isinstance(ligne["longitude"], float) and isinstance(ligne["latitude"], float) for ligne in lignes)
    # 6 décimales au plus : la précision du type en base.
    assert all(round(ligne["longitude"], 6) == ligne["longitude"] for ligne in lignes)


def test_le_role_de_lecture_ne_peut_pas_ecrire(lecture):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        lecture.execute("INSERT INTO region VALUES ('99', 'Région d''essai')")


def test_le_role_de_lecture_ne_peut_pas_supprimer(lecture):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        lecture.execute("DELETE FROM filiere WHERE code_filiere = 'inexistant'")
