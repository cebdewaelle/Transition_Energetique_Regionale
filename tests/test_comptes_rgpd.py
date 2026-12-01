from datetime import datetime, timedelta, timezone

import psycopg
import pytest
from dotenv import dotenv_values

from transition_energetique_regionale.api import comptes, securite

MAINTENANT = datetime(2026, 12, 1, tzinfo=timezone.utc)
UN_AN, TROIS_MOIS = timedelta(days=365), timedelta(days=90)


class FausseConnexion:
    """Garde les requêtes et rend, pour chaque SELECT, la réponse prévue."""

    def __init__(self, reponses):
        self.reponses, self.requetes = list(reponses), []

    def __enter__(self):
        return self

    def __exit__(self, *erreur):
        return False

    def execute(self, requete, parametres=()):
        self.requetes.append((requete, parametres))
        if requete.startswith("SELECT"):
            return [(identifiant,) for identifiant in self.reponses.pop(0)]
        return self


@pytest.fixture
def connexion(monkeypatch):
    def preparer(inactifs, a_supprimer):
        fausse = FausseConnexion([inactifs, a_supprimer])
        monkeypatch.setattr(comptes, "_connecter", lambda utilisateur, mot_de_passe: fausse)
        monkeypatch.setenv("POSTGRES_USER", "admin")
        monkeypatch.setenv("POSTGRES_PASSWORD", "x")
        return fausse

    return preparer


def test_le_tri_en_simulation_ne_modifie_aucun_compte(connexion):
    fausse = connexion(["ancien.analyste"], ["parti.partenaire"])

    tri = comptes.trier_comptes(UN_AN, TROIS_MOIS, maintenant=MAINTENANT)

    assert tri == {"a_desactiver": ["ancien.analyste"], "a_supprimer": ["parti.partenaire"]}
    assert all(requete.startswith("SELECT") for requete, _ in fausse.requetes)


def test_le_tri_compare_aux_bonnes_dates(connexion):
    fausse = connexion([], [])

    comptes.trier_comptes(UN_AN, TROIS_MOIS, maintenant=MAINTENANT)

    (inactivite, (limite_inactivite,)), (desactivation, (limite_suppression,)) = fausse.requetes
    # Un compte jamais connecté est daté par sa création.
    assert "coalesce(derniere_connexion, cree_le)" in inactivite and limite_inactivite == MAINTENANT - UN_AN
    assert "NOT actif" in desactivation and limite_suppression == MAINTENANT - TROIS_MOIS


def test_le_tri_applique_desactive_puis_supprime(connexion):
    fausse = connexion(["ancien.analyste"], ["parti.partenaire"])

    comptes.trier_comptes(UN_AN, TROIS_MOIS, maintenant=MAINTENANT, appliquer=True)

    (miseajour, (date_desactivation, desactives)), (suppression, (supprimes,)) = fausse.requetes[2:]
    assert miseajour.startswith("UPDATE") and date_desactivation == MAINTENANT and desactives == ["ancien.analyste"]
    assert suppression.startswith("DELETE") and supprimes == ["parti.partenaire"]


def test_supprimer_un_compte_passe_par_l_administrateur(monkeypatch):
    fausse = FausseConnexion([])
    fausse.rowcount = 1
    utilisateurs = []
    monkeypatch.setattr(comptes, "_connecter", lambda utilisateur, mdp: utilisateurs.append(utilisateur) or fausse)
    monkeypatch.setenv("POSTGRES_USER", "admin")
    monkeypatch.setenv("POSTGRES_PASSWORD", "x")

    assert comptes.supprimer_compte("analyste.test") is True
    assert utilisateurs == ["admin"]
    assert fausse.requetes == [("DELETE FROM api.utilisateur WHERE identifiant = %s", ("analyste.test",))]


def test_la_connexion_est_datee_avec_le_role_de_l_api(monkeypatch):
    fausse = FausseConnexion([])
    utilisateurs = []
    monkeypatch.setattr(comptes, "_connecter", lambda utilisateur, mdp: utilisateurs.append(utilisateur) or fausse)
    monkeypatch.setenv("API_PG_USER", "api_lecture")
    monkeypatch.setenv("API_PG_PASSWORD", "x")

    comptes.enregistrer_connexion("analyste.test")

    assert utilisateurs == ["api_lecture"]
    assert fausse.requetes[0][0].startswith("UPDATE api.utilisateur SET derniere_connexion = now()")


# --- sur la vraie base (ignoré si elle ne répond pas, comme en CI) ---


@pytest.fixture
def base_reelle(monkeypatch):
    env = dotenv_values(".env")
    if not env.get("POSTGRES_PASSWORD"):
        pytest.skip(".env absent")
    for cle in ("POSTGRES_USER", "POSTGRES_PASSWORD", "REFERENTIEL_DB", "API_PG_USER", "API_PG_PASSWORD"):
        monkeypatch.setenv(cle, env.get(cle) or "")
    try:
        admin = comptes._connecter(env["POSTGRES_USER"], env["POSTGRES_PASSWORD"])
    except psycopg.OperationalError:
        pytest.skip("base de référence non joignable")
    essais = {
        # identifiant : (actif, créé il y a, dernière connexion il y a, désactivé il y a), en jours
        "essai.rgpd.inactif": (True, 800, 400, None),
        "essai.rgpd.jamais": (True, 400, None, None),
        "essai.rgpd.recent": (True, 800, 10, None),
        "essai.rgpd.desactive": (False, 800, 500, 100),
        "essai.rgpd.desactive.recent": (False, 800, 500, 20),
    }
    jours = lambda n: None if n is None else datetime.now(timezone.utc) - timedelta(days=n)  # noqa: E731
    with admin:
        for identifiant, (actif, cree, connexion, desactive) in essais.items():
            admin.execute(
                "INSERT INTO api.utilisateur (identifiant, hash_mot_de_passe, profil, actif, cree_le, "
                "derniere_connexion, desactive_le) VALUES (%s, %s, 'analyste', %s, %s, %s, %s)",
                (identifiant, securite.hacher("mot-de-passe-essai"), actif, jours(cree), jours(connexion), jours(desactive)),
            )
    yield
    with comptes._connecter(env["POSTGRES_USER"], env["POSTGRES_PASSWORD"]) as admin:
        admin.execute("DELETE FROM api.utilisateur WHERE identifiant LIKE 'essai.rgpd.%'")


def test_le_tri_reel_choisit_les_bons_comptes(base_reelle):
    tri = comptes.trier_comptes(UN_AN, TROIS_MOIS)

    essais = {action: [i for i in identifiants if i.startswith("essai.rgpd.")] for action, identifiants in tri.items()}
    assert essais == {"a_desactiver": ["essai.rgpd.inactif", "essai.rgpd.jamais"], "a_supprimer": ["essai.rgpd.desactive"]}


def test_le_role_de_l_api_ne_peut_modifier_que_la_date_de_connexion(base_reelle):
    env = dotenv_values(".env")
    with comptes._connecter(env["API_PG_USER"], env["API_PG_PASSWORD"]) as api:
        api.execute("UPDATE api.utilisateur SET derniere_connexion = now() WHERE identifiant = 'essai.rgpd.recent'")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with comptes._connecter(env["API_PG_USER"], env["API_PG_PASSWORD"]) as api:
            api.execute("UPDATE api.utilisateur SET actif = true WHERE identifiant = 'essai.rgpd.desactive'")
