from unittest.mock import MagicMock

import psycopg
import pytest
from dotenv import load_dotenv

from transition_energetique_regionale import referentiel
from transition_energetique_regionale.departements import CODES_REGIONS, NB_DEPARTEMENTS

# --- fichiers versionnés ---


def test_les_variables_meteo_couvrent_les_six_variables_relevees():
    variables = referentiel.lire_csv("variables_meteo.csv")

    assert {v["code_variable"] for v in variables} == {
        "temperature_2m", "wind_speed_100m", "shortwave_radiation",
        "precipitation", "snowfall", "snow_depth",
    }
    criteres = {"population", "puissance_solaire", "puissance_eolienne", "puissance_hydraulique"}
    assert {v["critere_ponderation"] for v in variables} <= criteres


def test_lire_filieres_convertit_les_colonnes():
    filieres = {f["code_filiere"]: f for f in referentiel.lire_filieres()}

    assert len(filieres) == 10
    assert filieres["SOLAI"]["est_renouvelable"] is True
    assert filieres["NUCLE"]["est_renouvelable"] is False
    assert filieres["SOLAI"]["code_variable"] == "shortwave_radiation"
    assert filieres["NUCLE"]["code_variable"] is None


def test_chaque_filiere_reference_une_variable_existante():
    variables = {v["code_variable"] for v in referentiel.lire_csv("variables_meteo.csv")}

    for filiere in referentiel.lire_filieres():
        assert filiere["code_variable"] in variables | {None}


def test_lire_filieres_refuse_un_booleen_invalide(monkeypatch):
    monkeypatch.setattr(
        referentiel, "lire_csv",
        lambda nom: [{"code_filiere": "SOLAI", "libelle": "Solaire", "est_renouvelable": "oui", "code_variable": ""}],
    )

    with pytest.raises(ValueError, match="est_renouvelable invalide pour SOLAI"):
        referentiel.lire_filieres()


# --- recuperer_regions ---


def test_recuperer_regions_garde_les_regions_d_eco2mix(monkeypatch):
    regions_api = [{"code": code, "nom": nom} for code, nom in CODES_REGIONS.items()]
    regions_api += [{"code": "94", "nom": "Corse"}, {"code": "01", "nom": "Guadeloupe"}]
    monkeypatch.setattr(referentiel, "_get_json", lambda chemin: regions_api)

    regions = referentiel.recuperer_regions()

    assert {r["code_region"] for r in regions} == set(CODES_REGIONS)
    assert {"code_region": "28", "nom_region": "Normandie"} in regions


def test_recuperer_regions_refuse_une_region_manquante(monkeypatch):
    regions_api = [{"code": code, "nom": nom} for code, nom in CODES_REGIONS.items() if code != "84"]
    monkeypatch.setattr(referentiel, "_get_json", lambda chemin: regions_api)

    with pytest.raises(ValueError, match="11 régions au lieu de 12"):
        referentiel.recuperer_regions()


# --- preparer_donnees ---


def test_preparer_donnees_refuse_un_departement_manquant(monkeypatch):
    monkeypatch.setattr(referentiel, "recuperer_departements", lambda: [{}] * (NB_DEPARTEMENTS - 1))

    with pytest.raises(ValueError, match="93 départements au lieu de 94"):
        referentiel.preparer_donnees()


# --- importer, sans base ---


def fausse_connexion():
    curseur = MagicMock()
    curseur.fetchone.return_value = (7,)
    connexion = MagicMock()
    connexion.cursor.return_value.__enter__.return_value = curseur
    return connexion, curseur


def test_importer_respecte_l_ordre_des_cles_etrangeres():
    connexion, curseur = fausse_connexion()
    donnees = {table: [{"ligne": table}] for table in referentiel.ORDRE_IMPORT}

    referentiel.importer(connexion, donnees)

    tables = [appel.args[1][0]["ligne"] for appel in curseur.executemany.call_args_list]
    assert tables == ["region", "departement", "variable_meteo", "filiere"]


def test_importer_ecrit_dans_une_transaction_et_renvoie_les_comptes():
    connexion, _ = fausse_connexion()
    donnees = {table: [] for table in referentiel.ORDRE_IMPORT}

    comptes = referentiel.importer(connexion, donnees)

    connexion.transaction.assert_called_once()
    assert comptes == dict.fromkeys(referentiel.ORDRE_IMPORT, 7)


def test_les_requetes_sont_des_insertions_idempotentes():
    for table, requete in referentiel.REQUETES.items():
        assert "ON CONFLICT" in requete, table


# --- importer, sur la vraie base (ignoré si elle n'est pas joignable, comme en CI) ---


@pytest.fixture
def base():
    """Connexion du rôle d'import, dans une transaction annulée à la fin du test."""
    load_dotenv()
    try:
        connexion = referentiel.connecter()
    except (KeyError, psycopg.OperationalError):
        pytest.skip("base de référence non joignable")
    connexion.execute("SELECT 1")  # ouvre la transaction englobante
    yield connexion
    connexion.rollback()
    connexion.close()


def contenu_actuel(connexion):
    donnees = {}
    for table in referentiel.ORDRE_IMPORT:
        curseur = connexion.cursor(row_factory=psycopg.rows.dict_row)
        donnees[table] = curseur.execute(f"SELECT * FROM {table}").fetchall()
    return donnees


def test_un_second_import_ne_cree_aucun_doublon(base):
    donnees = contenu_actuel(base)
    if not donnees["departement"]:
        pytest.skip("base de référence vide : lancer l'import d'abord")
    avant = {table: len(lignes) for table, lignes in donnees.items()}

    apres = referentiel.importer(base, donnees)

    assert apres == avant


def test_une_ligne_refusee_annule_tout_l_import(base):
    donnees = contenu_actuel(base)
    if not donnees["departement"]:
        pytest.skip("base de référence vide : lancer l'import d'abord")
    avant = {table: len(lignes) for table, lignes in donnees.items()}
    donnees["region"] = [*donnees["region"], {"code_region": "99", "nom_region": "Région d'essai"}]
    donnees["departement"] = [
        *donnees["departement"],
        {"code_departement": "999", "nom": "Essai", "population": -5,
         "longitude": 3.5, "latitude": 49.5, "code_region": "99"},
    ]

    with pytest.raises(psycopg.errors.CheckViolation):
        referentiel.importer(base, donnees)

    assert {table: len(lignes) for table, lignes in contenu_actuel(base).items()} == avant
