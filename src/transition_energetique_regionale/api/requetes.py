import os
from datetime import date
from functools import cache

import clickhouse_connect
from clickhouse_connect.driver.client import Client

# Requêtes paramétrées : les valeurs passent par {nom:Type} et sont liées par ClickHouse,
# jamais concaténées au texte SQL.


@cache
def client() -> Client:
    """Ouvre, une seule fois, la connexion à ClickHouse avec l'utilisateur de l'API.

    Returns:
        Client: Le client ClickHouse (rôle analyste : lecture des datamarts seulement).
    """
    return clickhouse_connect.get_client(
        host=os.environ.get("CLICKHOUSE_HOST", "localhost"),
        port=int(os.environ.get("CLICKHOUSE_PORT", "8123")),
        username=os.environ["CLICKHOUSE_API_USER"],
        password=os.environ["CLICKHOUSE_API_PASSWORD"],
    )


def _lignes(requete: str, parametres: dict | None = None) -> list[dict]:
    return list(client().query(requete, parameters=parametres or {}).named_results())


def clickhouse_disponible() -> bool:
    """Vérifie que ClickHouse répond.

    Returns:
        bool: Vrai si ClickHouse répond.
    """
    try:
        return bool(client().ping())
    except Exception:
        return False


def regions() -> list[dict]:
    """Les 12 régions, triées par code."""
    return _lignes(
        "SELECT code_region, nom_region, population, nb_departements "
        "FROM marts.mart_regions ORDER BY code_region"
    )


def region_existe(code_region: str) -> bool:
    """Vrai si le code correspond à l'une des 12 régions."""
    return bool(
        _lignes("SELECT 1 FROM marts.mart_regions WHERE code_region = {code:String}", {"code": code_region})
    )


def couverture_mensuelle(code_region: str, debut: date | None, fin: date | None) -> list[dict]:
    """Couverture mensuelle d'une région, entre deux mois inclus (toute la période sinon)."""
    return _lignes(
        """
        SELECT mois, consommation_gwh, production_enr_gwh, taux_couverture_enr,
               part_eolien, part_solaire, part_hydraulique, part_bioenergies,
               nb_heures, nb_heures_suspectes
        FROM marts.mart_couverture_mensuelle
        WHERE code_region = {code:String}
          AND mois >= toStartOfMonth({debut:Date})
          AND mois <= toStartOfMonth({fin:Date})
        ORDER BY mois
        """,
        {"code": code_region, "debut": debut or date(1970, 1, 1), "fin": fin or date(2149, 6, 1)},
    )


def couverture_annuelle(annee: int) -> list[dict]:
    """Couverture annuelle des 12 régions : rapport des sommes de l'année, et non moyenne des mois."""
    # Les totaux sont calculés sous d'autres noms : dans ClickHouse, un alias identique au nom
    # de la colonne la masquerait, et sum(production_enr_gwh) deviendrait une somme de somme.
    return _lignes(
        """
        SELECT code_region, nom_region,
               conso AS consommation_gwh,
               enr AS production_enr_gwh,
               100 * enr / conso AS taux_couverture_enr,
               nb_mois,
               suspectes AS nb_heures_suspectes
        FROM (
            SELECT code_region, nom_region,
                   sum(consommation_gwh) AS conso,
                   sum(production_enr_gwh) AS enr,
                   count() AS nb_mois,
                   sum(nb_heures_suspectes) AS suspectes
            FROM marts.mart_couverture_mensuelle
            WHERE toYear(mois) = {annee:UInt16}
            GROUP BY code_region, nom_region
        )
        ORDER BY code_region
        """,
        {"annee": annee},
    )


def consommation_journaliere(
    code_region: str, debut: date | None, fin: date | None, type_jour: str | None, limite: int, decalage: int
) -> tuple[int, list[dict]]:
    """Consommation journalière d'une région, paginée.

    Returns:
        tuple: Le nombre total de jours correspondants, et la page demandée.
    """
    filtre = """
        WHERE code_region = {code:String}
          AND date_jour >= {debut:Date} AND date_jour <= {fin:Date}
          AND ({type_jour:Nullable(String)} IS NULL OR type_jour = {type_jour:Nullable(String)})
    """
    parametres = {
        "code": code_region,
        "debut": debut or date(1970, 1, 1),
        "fin": fin or date(2149, 6, 1),
        "type_jour": type_jour,
        "limite": limite,
        "decalage": decalage,
    }
    total = _lignes(f"SELECT count() AS total FROM marts.mart_consommation_dju {filtre}", parametres)[0]["total"]
    page = _lignes(
        f"""
        SELECT date_jour, type_jour, nom_ferie, consommation_mwh, consommation_kwh_par_habitant,
               dju, temperature_min, temperature_max
        FROM marts.mart_consommation_dju
        {filtre}
        ORDER BY date_jour
        LIMIT {{limite:UInt32}} OFFSET {{decalage:UInt32}}
        """,
        parametres,
    )
    return total, page
