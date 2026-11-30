import logging
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from transition_energetique_regionale import jours_feries

# Extrait des deux tableaux de la page Wikipédia, conservé tel quel (voir l'en-tête du fichier).
EXTRAIT = (Path(__file__).parent / "donnees" / "jours_feries_extrait.html").read_text(encoding="utf-8")

# --- date_de_paques ---


@pytest.mark.parametrize(
    ("annee", "paques"),
    [(2023, date(2023, 4, 9)), (2024, date(2024, 3, 31)), (2025, date(2025, 4, 20)), (2026, date(2026, 4, 5))],
)
def test_date_de_paques(annee, paques):
    assert jours_feries.date_de_paques(annee) == paques


# --- extraire_tableau, sur le vrai HTML ---


def test_extraire_le_tableau_national():
    lignes = jours_feries.extraire_tableau(EXTRAIT, "Fêtes légales (France)")

    assert {ligne["annee"] for ligne in lignes} == {2023, 2024, 2025, 2026}
    assert len(lignes) == 11 * 4
    assert {"nom": "Lundi de Pâques", "annee": 2024, "texte": "Lundi 1 er avril"} in lignes


def test_extraire_le_tableau_d_alsace_moselle():
    lignes = jours_feries.extraire_tableau(EXTRAIT, "Fêtes légales (Alsace-Moselle)")

    assert {ligne["nom"] for ligne in lignes} == {"Vendredi saint", "Saint-Étienne"}
    assert len(lignes) == 2 * 4


def test_les_annees_sont_lues_dans_les_en_tetes_et_non_par_position():
    # L'an prochain, la page affichera sans doute d'autres années : seule la colonne compte.
    html = EXTRAIT.replace("Dates de 2023", "Dates de 2027")

    lignes = jours_feries.extraire_tableau(html, "Fêtes légales (France)")

    assert {ligne["annee"] for ligne in lignes} == {2024, 2025, 2026, 2027}


def test_un_tableau_absent_leve_une_erreur():
    with pytest.raises(ValueError, match="introuvable"):
        jours_feries.extraire_tableau("<html><body></body></html>", "Fêtes légales (France)")


# --- convertir_date ---


@pytest.mark.parametrize(
    ("texte", "attendu"),
    [
        pytest.param("Lundi 1 er avril", (date(2024, 4, 1), "lundi"), id="1er_en_balise"),
        pytest.param("Lundi 1er avril", (date(2024, 4, 1), "lundi"), id="1er_en_texte"),
        pytest.param("Jeudi 15 août", (date(2024, 8, 15), "jeudi"), id="mois_accentue"),
        pytest.param("Mercredi 25 décembre", (date(2024, 12, 25), "mercredi"), id="decembre"),
    ],
)
def test_convertir_date(texte, attendu):
    assert jours_feries.convertir_date(texte, 2024) == attendu


@pytest.mark.parametrize("texte", ["", "Lundi", "Lundi 1er brumaire", "1er avril 2024"])
def test_convertir_date_refuse_un_texte_illisible(texte):
    with pytest.raises(ValueError, match="illisible"):
        jours_feries.convertir_date(texte, 2024)


# --- controler (C10 : suppression des entrées corrompues) ---


def lignes_nationales(annee=2024):
    return [ligne for ligne in jours_feries.extraire_tableau(EXTRAIT, "Fêtes légales (France)") if ligne["annee"] == annee]


def test_controler_garde_toutes_les_lignes_du_vrai_tableau():
    valides = jours_feries.controler(lignes_nationales(), "nationale")

    assert len(valides) == 11
    assert {"date_ferie": date(2024, 4, 1), "nom": "Lundi de Pâques", "portee": "nationale", "annee": 2024} in valides


def test_une_date_au_mauvais_jour_de_la_semaine_est_ecartee(caplog):
    lignes = lignes_nationales()
    for ligne in lignes:
        if ligne["nom"] == "Fête nationale":
            ligne["texte"] = "Lundi 14 juillet"  # le 14 juillet 2024 était un dimanche

    with caplog.at_level(logging.WARNING), pytest.raises(ValueError, match="10 jours fériés valides au lieu de 11"):
        jours_feries.controler(lignes, "nationale")

    assert "n'est pas un lundi" in caplog.text


def test_une_fete_mobile_fausse_est_ecartee(caplog):
    lignes = lignes_nationales()
    for ligne in lignes:
        if ligne["nom"] == "Lundi de Pentecôte":
            ligne["texte"] = "Lundi 27 mai"  # bon jour de la semaine, mais Pâques + 57

    with caplog.at_level(logging.WARNING), pytest.raises(ValueError):
        jours_feries.controler(lignes, "nationale")

    assert "ne respecte pas la date de Pâques" in caplog.text


def test_une_date_illisible_est_ecartee(caplog):
    lignes = lignes_nationales()
    lignes[0]["texte"] = "à venir"

    with caplog.at_level(logging.WARNING), pytest.raises(ValueError):
        jours_feries.controler(lignes, "nationale")

    assert "illisible" in caplog.text


def test_les_fetes_d_alsace_moselle_respectent_paques():
    lignes = jours_feries.extraire_tableau(EXTRAIT, "Fêtes légales (Alsace-Moselle)")

    valides = jours_feries.controler(lignes, "alsace_moselle")

    assert {"date_ferie": date(2024, 3, 29), "nom": "Vendredi saint", "portee": "alsace_moselle", "annee": 2024} in valides


# --- ecrire_table ---


def test_ecrire_table_ne_remplace_que_les_annees_lues(monkeypatch):
    table = MagicMock()
    catalogue = MagicMock()
    catalogue.create_table_if_not_exists.return_value = table
    monkeypatch.setattr(jours_feries, "charger_catalogue", lambda: catalogue)
    lignes = [
        {"date_ferie": date(2025, 1, 1), "nom": "Jour de l'an", "portee": "nationale", "annee": 2025},
        {"date_ferie": date(2026, 1, 1), "nom": "Jour de l'an", "portee": "nationale", "annee": 2026},
    ]

    jours_feries.ecrire_table(lignes, "https://exemple.test/version")

    filtre = table.overwrite.call_args.kwargs["overwrite_filter"]
    assert filtre.term.name == "annee"
    assert {litteral.value for litteral in filtre.literals} == {2025, 2026}
    donnees = table.overwrite.call_args.args[0]
    assert donnees.schema == jours_feries.SCHEMA
    assert set(donnees["source"].to_pylist()) == {"https://exemple.test/version"}


# --- lien_de_la_version ---


def test_lien_de_la_version_pointe_vers_la_version_lue():
    html = '<script>RLCONF={"wgRevisionId":241595464,"wgCurRevisionId":241595464};</script>'

    assert jours_feries.lien_de_la_version(html) == (
        "https://fr.wikipedia.org/w/index.php"
        "?title=F%C3%AAtes_et_jours_f%C3%A9ri%C3%A9s_en_France&oldid=241595464"
    )


def test_sans_numero_de_version_la_source_est_l_adresse_de_la_page(caplog):
    with caplog.at_level(logging.WARNING):
        assert jours_feries.lien_de_la_version("<html></html>") == jours_feries.URL_PAGE

    assert "introuvable" in caplog.text


def test_scraper_ecrit_le_lien_de_la_version(monkeypatch):
    html = EXTRAIT.replace("<html>", '<html><script>"wgRevisionId":123</script>', 1)
    monkeypatch.setattr(jours_feries, "telecharger_page", lambda: html)
    ecrire = MagicMock()
    monkeypatch.setattr(jours_feries, "ecrire_table", ecrire)

    lignes = jours_feries.scraper_jours_feries()

    assert len(lignes) == 13 * 4
    assert ecrire.call_args.args[1].endswith("&oldid=123")


# --- telecharger_page ---


def test_telecharger_page_s_identifie_aupres_de_wikipedia(monkeypatch):
    session = MagicMock()
    session.headers = {}
    session.get.return_value.text = "<html></html>"
    monkeypatch.setattr(jours_feries, "creer_session", lambda: session)

    assert jours_feries.telecharger_page() == "<html></html>"
    assert "TransitionEnergetiqueRegionale" in session.headers["User-Agent"]
    assert session.get.call_args.args[0] == jours_feries.URL_PAGE
