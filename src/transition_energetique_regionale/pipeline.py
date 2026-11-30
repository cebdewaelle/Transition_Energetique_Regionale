import subprocess
from pathlib import Path

from dotenv import load_dotenv
from prefect import flow, get_run_logger, serve, task
from prefect.deployments import run_deployment
from datetime import date, timedelta
from transition_energetique_regionale.catalogue_donnees.connecteurs import CONNECTEURS, executer
from transition_energetique_regionale.open_meteo import ingerer_periode
from transition_energetique_regionale.supervision import a_l_echec, a_la_reussite
from transition_energetique_regionale.temps_reel_producteur import publier_temps_reel

DOSSIER_DBT = Path(__file__).resolve().parents[2] / "dbt"
DEPLOIEMENT_CATALOGUE = "pipeline-catalogue/quotidien"


@task(retries=2, retry_delay_seconds=300)
def ingerer(debut: str, fin: str) -> None:
    ingerer_periode(debut, fin)


@task
def lancer_dbt(commande: str) -> None:
    resultat = subprocess.run(
        ["dbt", *commande.split()], cwd=DOSSIER_DBT, capture_output=True, text=True
    )
    get_run_logger().info(resultat.stdout)
    if resultat.returncode != 0:
        get_run_logger().error(resultat.stderr)
        raise RuntimeError(f"dbt {commande} a échoué")


@flow(name="pipeline-meteo", log_prints=True, on_completion=[a_la_reussite], on_failure=[a_l_echec])
def pipeline_meteo(debut: str | None = None, fin: str | None = None) -> None:
    if debut is None or fin is None:
        today = date.today()
        debut, fin = mois_precedent(today)

    if date.fromisoformat(fin) >= date.today():
        raise ValueError(f"La fin de période doit être passée : {fin}")

    get_run_logger().info(f"Exécution du pipeline du : {debut} au {fin}")

    ingerer(debut, fin)
    lancer_dbt("run")
    lancer_dbt("test")
    # catalog.json, lu par le connecteur dbt du catalogue de données.
    lancer_dbt("docs generate")
    declencher_catalogue()


@task
def declencher_catalogue() -> None:
    """Planifie un passage complet du catalogue, sans l'attendre : le catalogue est mis à jour
    après chaque alimentation, et son échec éventuel est suivi par son propre flow.

    Un serveur Prefect injoignable à ce moment ne fait pas échouer l'alimentation, déjà faite.
    """
    try:
        run_deployment(DEPLOIEMENT_CATALOGUE, timeout=0)
        get_run_logger().info("Mise à jour du catalogue planifiée")
    except Exception as erreur:  # noqa: BLE001 - l'alimentation, elle, a réussi
        get_run_logger().warning(f"Mise à jour du catalogue non planifiée : {erreur}")


@task(retries=2, retry_delay_seconds=60)
def publier() -> int:
    return publier_temps_reel()


@flow(name="pipeline-temps-reel", log_prints=True, on_completion=[a_la_reussite], on_failure=[a_l_echec])
def pipeline_temps_reel() -> int:
    """Un passage du producteur temps réel : les 3 dernières heures d'éCO2mix vers Redpanda.

    Le consommateur, lui, tourne en continu à part : il n'est pas lancé par Prefect.
    """
    nombre = publier()
    get_run_logger().info(f"{nombre} relevés publiés")
    return nombre


@task(retries=1, retry_delay_seconds=60)
def lancer_connecteur(nom: str) -> None:
    get_run_logger().info(executer(nom))


@flow(name="pipeline-catalogue", log_prints=True, on_completion=[a_la_reussite], on_failure=[a_l_echec])
def pipeline_catalogue(connecteurs: list[str] | None = None) -> None:
    """Met à jour le catalogue de données (OpenMetadata) : les connecteurs remplacent l'Airflow
    d'OpenMetadata.

    Chaque connecteur est tenté, même après l'échec d'un autre ; le flow échoue ensuite si l'un
    d'eux a échoué, ce que la supervision signale (TraitementBatchEnEchec).

    Args:
        connecteurs (list): Les connecteurs à lancer, dans l'ordre (tous par défaut).
    """
    etats = {nom: lancer_connecteur(nom, return_state=True) for nom in connecteurs or CONNECTEURS}
    if echecs := [nom for nom, etat in etats.items() if etat.is_failed()]:
        raise RuntimeError(f"Connecteurs en échec : {', '.join(echecs)}")


def mois_precedent(date_ref: date) -> tuple[str, str]:
    first_day_of_current_month = date_ref.replace(day=1)
    last_day_of_previous_month = first_day_of_current_month - timedelta(days=1)
    first_day_of_previous_month = last_day_of_previous_month.replace(day=1)

    return (
        first_day_of_previous_month.strftime("%Y-%m-%d"),
        last_day_of_previous_month.strftime("%Y-%m-%d"),
    )


if __name__ == "__main__":
    load_dotenv()
    serve(
        pipeline_meteo.to_deployment(name="mensuel", cron="0 6 10 * *"),
        # La source est mise à jour tous les quarts d'heure, avec environ 25 minutes de retard.
        pipeline_temps_reel.to_deployment(name="quart-d-heure", interval=900),
        # Catalogue complet chaque jour (et après chaque flow météo), et profil des tables toutes
        # les heures : le nombre de lignes et la date du dernier passage suivent le flux temps réel.
        pipeline_catalogue.to_deployment(name="quotidien", cron="0 7 * * *"),
        pipeline_catalogue.to_deployment(name="profil-horaire", interval=3600,
                                         parameters={"connecteurs": ["profilage"]}),
    )
