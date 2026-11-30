import logging
import re
import unicodedata
from datetime import date, timedelta

import pyarrow as pa
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from pyiceberg.expressions import In

from transition_energetique_regionale.catalogue import charger_catalogue, verifier_namespace
from transition_energetique_regionale.odre import creer_session

journal = logging.getLogger(__name__)

# Page Wikipédia (licence CC BY-SA), autorisée par son robots.txt pour /wiki/.
TITRE_PAGE = "F%C3%AAtes_et_jours_f%C3%A9ri%C3%A9s_en_France"
URL_PAGE = f"https://fr.wikipedia.org/wiki/{TITRE_PAGE}"

# Lien permanent vers une version précise de la page : Wikipédia conserve toutes les versions.
URL_VERSION = "https://fr.wikipedia.org/w/index.php?title={titre}&oldid={revision}"

# La politique de Wikimédia demande un User-Agent qui identifie l'auteur des requêtes.
USER_AGENT = (
    "TransitionEnergetiqueRegionale/1.0 "
    "(projet de formation ; https://github.com/cebdewaelle/Transition_Energetique_Regionale)"
)

# Tableaux à lire, repérés par le texte de leur première cellule, et leur portée.
TABLEAUX = {
    "Fêtes légales (France)": "nationale",
    "Fêtes légales (Alsace-Moselle)": "alsace_moselle",
}

# Nombre de jours fériés attendus chaque année, par portée.
NB_FERIES = {"nationale": 11, "alsace_moselle": 2}

MOIS = {
    "janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
    "juillet": 7, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
}
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]

# Fêtes mobiles : écart en jours avec le dimanche de Pâques.
ECARTS_PAQUES = {
    "lundi de paques": 1,
    "jeudi de l'ascension": 39,
    "lundi de pentecote": 50,
    "vendredi saint": -2,
}

SCHEMA = pa.schema(
    [
        ("date_ferie", pa.date32()),
        ("nom", pa.string()),
        ("portee", pa.string()),
        ("annee", pa.int32()),
        ("source", pa.string()),
        ("date_extraction", pa.date32()),
    ]
)


def normaliser(texte: str) -> str:
    """Met un texte en minuscules, sans accents ni espaces superflus, pour le comparer.

    Args:
        texte (str): Le texte d'une cellule.

    Returns:
        str: Le texte normalisé, par exemple « jeudi de l'ascension ».
    """
    sans_accents = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", sans_accents.replace("’", "'")).strip().lower()


def date_de_paques(annee: int) -> date:
    """Calcule la date du dimanche de Pâques (algorithme de Gauss, calendrier grégorien).

    Args:
        annee (int): L'année.

    Returns:
        date: Le dimanche de Pâques.
    """
    a, b, c = annee % 19, annee // 100, annee % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mois = (h + l - 7 * m + 114) // 31
    jour = (h + l - 7 * m + 114) % 31 + 1
    return date(annee, mois, jour)


def telecharger_page() -> str:
    """Télécharge la page Wikipédia des jours fériés, en une seule requête.

    Returns:
        str: Le HTML de la page.
    """
    session = creer_session()
    session.headers["User-Agent"] = USER_AGENT
    reponse = session.get(URL_PAGE, timeout=30)
    reponse.raise_for_status()
    return reponse.text


def lien_de_la_version(html: str) -> str:
    """Construit le lien permanent vers la version de la page qui a été lue.

    Le numéro de version figure dans le HTML (wgRevisionId). Le lien permet de retrouver
    exactement le tableau lu, même après une modification de la page.

    Args:
        html (str): Le HTML de la page.

    Returns:
        str: Le lien permanent, ou l'adresse de la page si le numéro est introuvable.
    """
    trouve = re.search(r'"wgRevisionId":(\d+)', html)
    if not trouve:
        journal.warning("Numéro de version introuvable : la source sera l'adresse de la page")
        return URL_PAGE
    return URL_VERSION.format(titre=TITRE_PAGE, revision=trouve.group(1))


def extraire_tableau(html: str, titre: str) -> list[dict]:
    """Lit un tableau de la page : une ligne par jour férié et par année.

    Le tableau est repéré par le texte de sa première cellule, et les années sont lues dans
    les en-têtes (« Dates de 2024 ») : les colonnes changent chaque année.

    Args:
        html (str): Le HTML de la page.
        titre (str): Le texte de la première cellule du tableau.

    Returns:
        list: Des dictionnaires (nom, annee, texte), par exemple
        {"nom": "Lundi de Pâques", "annee": 2024, "texte": "Lundi 1 er avril"}.
    """
    for tableau in BeautifulSoup(html, "html.parser").select("table.wikitable"):
        lignes = tableau.find_all("tr")
        entetes = [cellule.get_text(" ", strip=True) for cellule in lignes[0].find_all(["td", "th"])]
        if normaliser(entetes[0]) != normaliser(titre):
            continue

        annees = {}
        for colonne, entete in enumerate(entetes[1:], start=1):
            trouve = re.search(r"(\d{4})", entete)
            if trouve:
                annees[colonne] = int(trouve.group(1))

        resultat = []
        for ligne in lignes[1:]:
            cellules = [cellule.get_text(" ", strip=True) for cellule in ligne.find_all(["td", "th"])]
            for colonne, annee in annees.items():
                if colonne < len(cellules) and cellules[colonne]:
                    resultat.append({"nom": cellules[0], "annee": annee, "texte": cellules[colonne]})
        return resultat

    raise ValueError(f"Tableau « {titre} » introuvable dans la page")


def convertir_date(texte: str, annee: int) -> tuple[date, str]:
    """Convertit un texte de cellule en date.

    Args:
        texte (str): Par exemple « Lundi 1 er avril » ou « Samedi 1er novembre ».
        annee (int): L'année de la colonne.

    Returns:
        tuple: La date et le jour de la semaine écrit dans la cellule, en minuscules.

    Raises:
        ValueError: Si le texte n'a pas la forme attendue.
    """
    trouve = re.fullmatch(r"(\w+) (\d{1,2}) ?(?:er)? (\w+)", normaliser(texte))
    if not trouve or trouve.group(3) not in MOIS:
        raise ValueError(f"Date illisible : « {texte} »")
    jour_ecrit, jour, mois = trouve.groups()
    return date(annee, MOIS[mois], int(jour)), jour_ecrit


def controler(lignes: list[dict], portee: str) -> list[dict]:
    """Écarte les entrées corrompues, puis vérifie qu'aucune année n'est incomplète.

    Une entrée est corrompue si sa date est illisible, si le jour de la semaine écrit ne
    correspond pas à la date, ou si une fête mobile ne respecte pas la date de Pâques.

    Args:
        lignes (list): Les lignes lues par extraire_tableau.
        portee (str): La portée du tableau (nationale ou alsace_moselle).

    Returns:
        list: Les lignes valides, avec leur date.

    Raises:
        ValueError: Si une année n'a pas tous ses jours fériés après le tri.
    """
    valides = []
    for ligne in lignes:
        try:
            date_ferie, jour_ecrit = convertir_date(ligne["texte"], ligne["annee"])
        except ValueError as erreur:
            journal.warning("Entrée écartée (%s) : %s", ligne["nom"], erreur)
            continue

        if JOURS[date_ferie.weekday()] != jour_ecrit:
            journal.warning(
                "Entrée écartée (%s %s) : le %s n'est pas un %s",
                ligne["nom"], ligne["annee"], date_ferie, jour_ecrit,
            )
            continue

        ecart = ECARTS_PAQUES.get(normaliser(ligne["nom"]))
        if ecart is not None and date_ferie != date_de_paques(ligne["annee"]) + timedelta(days=ecart):
            journal.warning(
                "Entrée écartée (%s %s) : %s ne respecte pas la date de Pâques",
                ligne["nom"], ligne["annee"], date_ferie,
            )
            continue

        valides.append({"date_ferie": date_ferie, "nom": ligne["nom"], "portee": portee, "annee": ligne["annee"]})

    for annee in sorted({ligne["annee"] for ligne in lignes}):
        nb = sum(1 for ligne in valides if ligne["annee"] == annee)
        if nb != NB_FERIES[portee]:
            raise ValueError(f"{portee} {annee} : {nb} jours fériés valides au lieu de {NB_FERIES[portee]}")
    return valides


def ecrire_table(lignes: list[dict], source: str) -> None:
    """Remplace en Bronze les jours fériés des seules années lues sur la page.

    La page n'affiche qu'une fenêtre de quelques années : les années qui en sortent restent
    dans la table.

    Args:
        lignes (list): Les lignes contrôlées, toutes portées confondues.
        source (str): Le lien permanent vers la version de la page qui a été lue.
    """
    date_extraction = date.today()
    donnees = pa.Table.from_pylist(
        [{**ligne, "source": source, "date_extraction": date_extraction} for ligne in lignes],
        schema=SCHEMA,
    )
    annees = sorted({ligne["annee"] for ligne in lignes})

    catalogue = charger_catalogue()
    verifier_namespace(catalogue, "bronze")
    table = catalogue.create_table_if_not_exists("bronze.ref_jours_feries", schema=SCHEMA)
    table.overwrite(donnees, overwrite_filter=In("annee", annees))


def scraper_jours_feries() -> list[dict]:
    """Télécharge la page, lit et contrôle les deux tableaux, puis écrit en Bronze.

    Returns:
        list: Les lignes écrites.
    """
    html = telecharger_page()
    lignes = []
    for titre, portee in TABLEAUX.items():
        lignes += controler(extraire_tableau(html, titre), portee)
    ecrire_table(lignes, lien_de_la_version(html))
    return lignes


if __name__ == "__main__":
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    lignes = scraper_jours_feries()
    for annee in sorted({ligne["annee"] for ligne in lignes}):
        nb = sum(1 for ligne in lignes if ligne["annee"] == annee)
        print(f"{annee} : {nb} jours fériés")
