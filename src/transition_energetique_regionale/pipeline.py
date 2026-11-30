import subprocess
from pathlib import Path

from dotenv import load_dotenv
from prefect import flow, get_run_logger, serve, task
from datetime import date, timedelta
from transition_energetique_regionale.open_meteo import ingerer_periode
from transition_energetique_regionale.supervision import a_l_echec, a_la_reussite
from transition_energetique_regionale.temps_reel_producteur import publier_temps_reel

DOSSIER_DBT = Path(__file__).resolve().parents[2] / "dbt"


@task(retries=2, retry_delay_seconds=300)
def ingerer(debut: str, fin: str) -> None:
    ingerer_periode(debut, fin)


@task
def lancer_dbt(commande: str) -> None:
    resultat = subprocess.run(
        ["dbt", commande], cwd=DOSSIER_DBT, capture_output=True, text=True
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
    )
