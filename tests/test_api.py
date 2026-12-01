import os
from datetime import date, datetime, timedelta, timezone

import jwt
import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient

from transition_energetique_regionale.api import comptes, principal, requetes, securite

CLE_TEST = "cle-de-test-uniquement-pour-les-tests-0123456789"


@pytest.fixture(autouse=True)
def cle_jeton(monkeypatch):
    monkeypatch.setenv("API_CLE_JETON", CLE_TEST)


# --- securite ---


def test_le_mot_de_passe_est_hache_avec_argon2():
    hachage = securite.hacher("un-mot-de-passe-long")

    assert hachage.startswith("$argon2")
    assert "un-mot-de-passe-long" not in hachage
    assert securite.verifier("un-mot-de-passe-long", hachage)
    assert not securite.verifier("un-autre", hachage)


def test_un_compte_inexistant_n_est_jamais_valide():
    assert not securite.verifier("nimporte-quoi", None)


def test_le_jeton_contient_le_compte_et_expire_apres_30_minutes():
    maintenant = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    jeton = securite.creer_jeton("analyste.demo", "analyste", maintenant)

    contenu = jwt.decode(jeton, CLE_TEST, algorithms=["HS256"], options={"verify_exp": False})

    assert contenu["sub"] == "analyste.demo"
    assert contenu["profil"] == "analyste"
    assert contenu["exp"] - contenu["iat"] == 30 * 60


def test_un_jeton_expire_est_refuse():
    jeton = securite.creer_jeton("analyste.demo", "analyste", datetime.now(timezone.utc) - timedelta(hours=1))

    with pytest.raises(jwt.ExpiredSignatureError):
        securite.lire_jeton(jeton)


def test_un_jeton_signe_avec_une_autre_cle_est_refuse():
    jeton = jwt.encode({"sub": "pirate", "profil": "analyste", "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
                       "une-autre-cle-de-signature-de-32-caracteres", algorithm="HS256")

    with pytest.raises(jwt.InvalidSignatureError):
        securite.lire_jeton(jeton)


def test_un_jeton_avec_un_profil_inconnu_est_refuse():
    jeton = jwt.encode({"sub": "x", "profil": "administrateur", "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
                       CLE_TEST, algorithm="HS256")

    with pytest.raises(jwt.InvalidTokenError):
        securite.lire_jeton(jeton)


def test_une_cle_trop_courte_est_refusee(monkeypatch):
    monkeypatch.setenv("API_CLE_JETON", "courte")

    with pytest.raises(RuntimeError, match="trop courte"):
        securite.creer_jeton("x", "analyste")


def test_seul_l_analyste_a_le_detail_journalier():
    assert securite.DROITS["partenaire"] == {"mensuel"}
    assert securite.DROITS["analyste"] == {"mensuel", "journalier"}


# --- comptes ---


@pytest.mark.parametrize(
    ("profil", "mot_de_passe", "message"),
    [("administrateur", "un-mot-de-passe-long", "Profil inconnu"), ("analyste", "court", "trop court")],
)
def test_ajouter_compte_refuse_un_profil_ou_un_mot_de_passe_invalide(profil, mot_de_passe, message):
    with pytest.raises(ValueError, match=message):
        comptes.ajouter_compte("essai", profil, mot_de_passe)


# --- routes, avec ClickHouse et les comptes simulés ---

COMPTES = {
    "partenaire.test": {"identifiant": "partenaire.test", "profil": "partenaire", "mot_de_passe": "mdp-partenaire-test"},
    "analyste.test": {"identifiant": "analyste.test", "profil": "analyste", "mot_de_passe": "mdp-analyste-test"},
}
HACHAGES = {identifiant: securite.hacher(compte["mot_de_passe"]) for identifiant, compte in COMPTES.items()}


@pytest.fixture
def api(monkeypatch):
    def trouver_compte(identifiant):
        compte = COMPTES.get(identifiant)
        return compte and {**compte, "hash_mot_de_passe": HACHAGES[identifiant]}

    monkeypatch.setattr(comptes, "trouver_compte", trouver_compte)
    connexions = []
    monkeypatch.setattr(comptes, "enregistrer_connexion", connexions.append)
    monkeypatch.setattr(requetes, "clickhouse_disponible", lambda: True)
    monkeypatch.setattr(requetes, "region_existe", lambda code: code == "28")
    monkeypatch.setattr(requetes, "regions", lambda: [
        {"code_region": "28", "nom_region": "Normandie", "population": 3317023, "nb_departements": 5}])
    monkeypatch.setattr(requetes, "couverture_mensuelle", lambda code, debut, fin: [{
        "mois": date(2025, 6, 1), "consommation_gwh": 1500.0, "production_enr_gwh": 300.0, "taux_couverture_enr": 20.0,
        "part_eolien": 12.0, "part_solaire": 5.0, "part_hydraulique": 1.0, "part_bioenergies": 2.0,
        "nb_heures": 720, "nb_heures_suspectes": 0}])
    monkeypatch.setattr(requetes, "couverture_annuelle", lambda annee: [] if annee != 2025 else [{
        "code_region": "28", "nom_region": "Normandie", "consommation_gwh": 18000.0, "production_enr_gwh": 3600.0,
        "taux_couverture_enr": 20.0, "nb_mois": 12, "nb_heures_suspectes": 2}])
    appels = []

    def consommation(code, debut, fin, type_jour, limite, decalage):
        appels.append({"type_jour": type_jour, "limite": limite, "decalage": decalage})
        return 1, [{"date_jour": date(2025, 5, 1), "type_jour": "férié", "nom_ferie": "Fête du Travail",
                    "consommation_mwh": 60000.0, "consommation_kwh_par_habitant": 18.1, "dju": 2.0,
                    "temperature_min": 9.0, "temperature_max": 18.0}]

    monkeypatch.setattr(requetes, "consommation_journaliere", consommation)
    client = TestClient(principal.app)
    client.appels_consommation = appels
    client.connexions = connexions
    return client


def entete(api, identifiant):
    reponse = api.post("/jeton", data={"username": identifiant, "password": COMPTES[identifiant]["mot_de_passe"]})
    assert reponse.status_code == 200
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


def test_jeton_obtenu_avec_les_bons_identifiants(api):
    reponse = api.post("/jeton", data={"username": "analyste.test", "password": "mdp-analyste-test"})

    assert reponse.status_code == 200
    assert reponse.json()["token_type"] == "bearer"
    assert reponse.json()["expire_dans"] == 1800
    # La connexion est datée, pour le tri RGPD des comptes inactifs.
    assert api.connexions == ["analyste.test"]


@pytest.mark.parametrize(
    ("identifiant", "mot_de_passe"),
    [pytest.param("analyste.test", "faux", id="mauvais_mot_de_passe"), pytest.param("inconnu", "faux", id="compte_inconnu")],
)
def test_jeton_refuse_avec_de_mauvais_identifiants(api, identifiant, mot_de_passe):
    reponse = api.post("/jeton", data={"username": identifiant, "password": mot_de_passe})

    assert reponse.status_code == 401
    assert reponse.headers["WWW-Authenticate"] == "Bearer"
    # Même message dans les deux cas : la réponse ne révèle pas si le compte existe.
    assert reponse.json()["detail"] == "Identifiant ou mot de passe incorrect"
    assert api.connexions == []


def test_sante_sans_authentification(api):
    assert api.get("/sante").json() == {"api": "ok", "clickhouse": "ok", "referentiel": "ok"}


def test_sante_signale_une_source_indisponible(api, monkeypatch):
    monkeypatch.setattr(requetes, "clickhouse_disponible", lambda: False)

    reponse = api.get("/sante")

    assert reponse.status_code == 503
    assert reponse.json()["clickhouse"] == "indisponible"


@pytest.mark.parametrize(
    "chemin", ["/regions", "/regions/28/couverture", "/couverture/2025", "/regions/28/consommation"]
)
def test_toutes_les_donnees_exigent_un_jeton(api, chemin):
    assert api.get(chemin).status_code == 401
    assert api.get(chemin, headers={"Authorization": "Bearer jeton.falsifie.xyz"}).status_code == 401


def test_un_jeton_expire_est_refuse_par_les_routes(api):
    jeton = securite.creer_jeton("analyste.test", "analyste", datetime.now(timezone.utc) - timedelta(hours=1))

    assert api.get("/regions", headers={"Authorization": f"Bearer {jeton}"}).status_code == 401


@pytest.mark.parametrize("identifiant", ["partenaire.test", "analyste.test"])
@pytest.mark.parametrize("chemin", ["/regions", "/regions/28/couverture", "/couverture/2025"])
def test_les_agregats_sont_ouverts_aux_deux_profils(api, identifiant, chemin):
    assert api.get(chemin, headers=entete(api, identifiant)).status_code == 200


def test_le_detail_journalier_est_refuse_au_partenaire(api):
    reponse = api.get("/regions/28/consommation", headers=entete(api, "partenaire.test"))

    assert reponse.status_code == 403
    assert "partenaire" in reponse.json()["detail"]


def test_le_detail_journalier_est_ouvert_a_l_analyste_avec_pagination(api):
    reponse = api.get(
        "/regions/28/consommation", params={"type_jour": "férié", "limite": 10, "decalage": 20},
        headers=entete(api, "analyste.test"),
    )

    assert reponse.status_code == 200
    assert reponse.json()["total"] == 1
    assert reponse.json()["elements"][0]["nom_ferie"] == "Fête du Travail"
    assert api.appels_consommation[-1] == {"type_jour": "férié", "limite": 10, "decalage": 20}


@pytest.mark.parametrize(
    ("chemin", "code"),
    [
        pytest.param("/regions/99/couverture", 404, id="region_inconnue"),
        pytest.param("/couverture/2019", 404, id="annee_sans_donnees"),
        pytest.param("/regions/abc/couverture", 422, id="code_invalide"),
        pytest.param("/couverture/1900", 422, id="annee_hors_bornes"),
        pytest.param("/regions/28/couverture?debut=2025-12-01&fin=2025-01-01", 422, id="periode_inversee"),
        pytest.param("/regions/28/couverture?debut=pas-une-date", 422, id="date_invalide"),
        pytest.param("/regions/28/consommation?limite=5000", 422, id="limite_trop_grande"),
        pytest.param("/regions/28/consommation?type_jour=jeudi", 422, id="type_de_jour_inconnu"),
    ],
)
def test_les_requetes_invalides_sont_refusees(api, chemin, code):
    assert api.get(chemin, headers=entete(api, "analyste.test")).status_code == code


# --- documentation OpenAPI ---


def test_la_documentation_declare_l_authentification_oauth2():
    schema = principal.app.openapi()

    assert schema["components"]["securitySchemes"]["OAuth2PasswordBearer"]["flows"]["password"]["tokenUrl"] == "jeton"


def test_chaque_route_de_donnees_est_protegee_et_documente_ses_erreurs():
    chemins = principal.app.openapi()["paths"]

    for chemin in ["/regions", "/regions/{code_region}/couverture", "/couverture/{annee}", "/regions/{code_region}/consommation"]:
        route = chemins[chemin]["get"]
        assert route["security"] == [{"OAuth2PasswordBearer": []}], chemin
        assert "401" in route["responses"], chemin
        assert route["summary"], chemin
    assert "403" in chemins["/regions/{code_region}/consommation"]["get"]["responses"]


def test_l_export_versionne_de_la_documentation_est_a_jour():
    import json
    from pathlib import Path

    export = json.loads((Path(__file__).parents[1] / "docs" / "api" / "openapi.json").read_text(encoding="utf-8"))

    assert export == principal.app.openapi(), "relancer l'export de docs/api/openapi.json"


# --- de bout en bout, sur les vraies bases (ignoré si elles ne sont pas joignables, comme en CI) ---


def test_de_bout_en_bout_avec_les_comptes_de_demonstration(monkeypatch):
    env = dotenv_values(".env")
    if not env.get("API_DEMO_ANALYSTE_PASSWORD"):
        pytest.skip("comptes de démonstration absents")
    for cle in ("CLICKHOUSE_API_USER", "CLICKHOUSE_API_PASSWORD", "API_PG_USER", "API_PG_PASSWORD", "REFERENTIEL_DB"):
        monkeypatch.setenv(cle, env.get(cle) or "")
    monkeypatch.setenv("API_CLE_JETON", env.get("API_CLE_JETON") or os.environ["API_CLE_JETON"])
    requetes.client.cache_clear()
    client = TestClient(principal.app)
    try:
        if client.get("/sante").status_code != 200:
            pytest.skip("ClickHouse ou la base des comptes ne répond pas")
        jeton = client.post("/jeton", data={"username": env["API_DEMO_ANALYSTE"], "password": env["API_DEMO_ANALYSTE_PASSWORD"]})
        entetes = {"Authorization": f"Bearer {jeton.json()['access_token']}"}

        regions = client.get("/regions", headers=entetes).json()
        annuelle = client.get("/couverture/2025", headers=entetes).json()
        feries = client.get("/regions/28/consommation", params={"type_jour": "férié", "debut": "2025-01-01", "fin": "2025-12-31"},
                            headers=entetes).json()
    finally:
        requetes.client.cache_clear()

    assert len(regions) == 12
    assert len(annuelle) == 12 and all(r["nb_mois"] == 12 for r in annuelle)
    assert feries["total"] == 11
