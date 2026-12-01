"""Indicateurs du projet (objectifs O2 à O8), envoyés au Pushgateway par les traitements eux-mêmes
et affichés dans le tableau de bord « Pilotage du projet ».

Chaque indicateur est mesuré là où il se produit : les tests dbt à la fin de `dbt test`, la
fraîcheur du temps réel à chaque lot du consommateur, la documentation du catalogue à chaque
passage de ses connecteurs, et les comptes à trier après le tri RGPD.
"""

import json
from datetime import datetime
from pathlib import Path

from transition_energetique_regionale.supervision import Mesure, pousser

RACINE = Path(__file__).resolve().parents[2]
RESULTATS_DBT = RACINE / "dbt" / "target" / "run_results.json"

# Test de réconciliation avec RTE (objectif O2) : ses échecs sont les demi-heures dont le taux de
# couverture calculé s'écarte de plus de 0,1 point de celui que publie RTE.
TEST_RECONCILIATION = "test.transition_energetique_regionale.silver_eco2mix_reconciliation_rte"
STATUTS_TESTS = ("pass", "warn", "fail", "error", "skipped")


# --- O2 et O3 : les tests dbt ---


def lire_resultats_tests(chemin: Path = RESULTATS_DBT) -> dict:
    """Compte les tests dbt par statut, et les écarts du test de réconciliation avec RTE.

    Returns:
        dict: « statuts » (nombre de tests par statut), « ecarts_rte » (ou None si le test n'a pas
        tourné) et « date » (fin de l'exécution, en secondes).

    Raises:
        ValueError: Si le fichier ne contient aucun résultat de test (il a été écrasé par une autre
            commande dbt, comme docs generate).
    """
    resultats = json.loads(chemin.read_text())
    tests = [r for r in resultats["results"] if r["unique_id"].startswith("test.")]
    if not any(r["status"] in STATUTS_TESTS for r in tests):
        raise ValueError(f"{chemin} ne contient aucun résultat de test : lancer dbt test en dernier")
    statuts = {statut: sum(r["status"] == statut for r in tests) for statut in STATUTS_TESTS}
    reconciliation = next((r for r in tests if r["unique_id"] == TEST_RECONCILIATION), None)
    ecarts = None if reconciliation is None else int(reconciliation.get("failures") or 0)
    date = datetime.fromisoformat(resultats["metadata"]["generated_at"].replace("Z", "+00:00")).timestamp()
    return {"statuts": statuts, "ecarts_rte": ecarts, "date": date}


def signaler_tests_dbt(chemin: Path = RESULTATS_DBT) -> dict:
    """Envoie les résultats des tests dbt (O3) et les écarts avec RTE (O2)."""
    resultats = lire_resultats_tests(chemin)
    mesures = [Mesure("projet_tests_dbt", "Tests dbt du dernier dbt test, par statut", nombre, {"statut": statut})
               for statut, nombre in resultats["statuts"].items()]
    mesures.append(Mesure("projet_tests_dbt_timestamp_seconds", "Heure du dernier dbt test", resultats["date"]))
    if resultats["ecarts_rte"] is not None:
        mesures.append(Mesure("projet_ecarts_rte", "Demi-heures dont l'écart avec RTE dépasse 0,1 point",
                              resultats["ecarts_rte"]))
    pousser("pipeline-meteo", mesures)
    return resultats


# --- O4 : la fraîcheur du temps réel ---


def signaler_lot_temps_reel(dernier_releve: datetime, ecriture: datetime) -> None:
    """Envoie l'instant du relevé le plus récent écrit dans le lac, et l'heure de l'écriture."""
    pousser("temps-reel-consommateur", [
        Mesure("temps_reel_dernier_releve_timestamp_seconds", "Relevé le plus récent écrit dans le lac",
               dernier_releve.timestamp()),
        Mesure("temps_reel_derniere_ecriture_timestamp_seconds", "Heure de la dernière écriture d'un lot",
               ecriture.timestamp()),
    ])


# --- O7 : la documentation du catalogue ---

# Ce qu'une table Bronze doit avoir dans le catalogue pour compter comme documentée.
PROPRIETES_REQUISES = ("source", "frequenceCollecte")


def table_documentee(table: dict) -> bool:
    """Description, propriétaire, sensibilité, source et fréquence de collecte."""
    sensibilite = any(t["tagFQN"].startswith("Sensibilite.") for t in table.get("tags", []))
    extension = table.get("extension") or {}
    return bool(table.get("description") and table.get("owners") and sensibilite
                and all(extension.get(p) for p in PROPRIETES_REQUISES))


def compter_tables_documentees(om, exclues: set[str]) -> tuple[int, int]:
    """Compte les tables Bronze (base polaris de ClickHouse) documentées dans le catalogue.

    Returns:
        tuple: Le nombre de tables documentées, et le nombre de tables Bronze.
    """
    tables = om.lire("v1/tables", databaseSchema="lakehouse-clickhouse.default.polaris", limit=100,
                     fields="tags,owners,extension")["data"]
    bronze = [t for t in tables if t["name"].removeprefix("bronze.") not in exclues]
    return sum(table_documentee(t) for t in bronze), len(bronze)


def signaler_documentation(documentees: int, total: int) -> None:
    pousser("pipeline-catalogue", [
        Mesure("projet_tables_bronze_documentees", "Tables Bronze documentées dans le catalogue", documentees),
        Mesure("projet_tables_bronze", "Tables Bronze présentes dans le catalogue", total),
    ])


# --- O8 : les comptes à trier ---


def signaler_comptes_inactifs(nombre: int) -> None:
    """Envoie le nombre de comptes de l'API inactifs depuis le délai prévu et encore actifs."""
    pousser("pipeline-rgpd", [
        Mesure("projet_comptes_inactifs_actifs", "Comptes de l'API inactifs encore actifs, après le tri", nombre),
    ])
