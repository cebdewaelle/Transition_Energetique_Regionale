from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pyarrow as pa
import pytest
import requests
import yaml
from dotenv import dotenv_values
from pyarrow import fs
from pyiceberg.transforms import DayTransform, MonthTransform

from transition_energetique_regionale import maintenance

RACINE = Path(__file__).resolve().parents[1]
CYCLE = maintenance.lire_cycle_de_vie()
MAINTENANT = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
REQUETE_RESEAU = requests.sessions.Session.request  # avant le blocage du réseau (conftest)


def snapshot(identifiant, jours):
    return SimpleNamespace(snapshot_id=identifiant, timestamp_ms=(MAINTENANT - timedelta(days=jours)).timestamp() * 1000,
                           manifest_list=f"s3://lac/t/metadata/snap-{identifiant}.avro")


def table_factice(snapshots, refs=None):
    refs = refs if refs is not None else {"main": snapshots[0].snapshot_id}
    return SimpleNamespace(
        snapshots=lambda: snapshots,
        metadata=SimpleNamespace(refs={nom: SimpleNamespace(snapshot_id=i) for nom, i in refs.items()},
                                 metadata_log=[], statistics=[]),
    )


# --- cycle de vie ---


def test_chaque_source_bronze_a_une_regle_de_cycle_de_vie():
    sources = yaml.safe_load((RACINE / "dbt" / "models" / "sources.yml").read_text())["sources"][0]["tables"]

    assert {s["name"] for s in sources} <= set(CYCLE["tables"])


@pytest.mark.parametrize("nom", list(CYCLE["tables"]))
def test_chaque_regle_est_complete(nom):
    regle = CYCLE["tables"][nom]

    assert regle["justification"]
    assert regle["historique_jours"] > 0 and regle["snapshots_minimum"] >= 1
    if regle["conservation"] != "illimitée":
        assert isinstance(regle["conservation"], int) and regle["colonne_date"]


def test_le_delai_des_orphelins_protege_les_ecritures_en_cours():
    assert CYCLE["orphelins"]["delai_jours"] >= 1


# --- expiration ---


def test_les_snapshots_recents_et_les_derniers_sont_gardes():
    table = table_factice([snapshot(i, jours) for i, jours in [(5, 1), (4, 10), (3, 40), (2, 50), (1, 60)]])

    # Historique de 30 jours, 3 snapshots au moins : 5, 4 et 3 restent, 2 et 1 expirent.
    assert maintenance.snapshots_a_expirer(table, 30, 3, MAINTENANT) == [2, 1]


def test_un_snapshot_tague_n_expire_jamais():
    table = table_factice([snapshot(3, 1), snapshot(2, 400), snapshot(1, 500)], refs={"main": 3, "registre-2025": 1})

    assert maintenance.snapshots_a_expirer(table, 30, 1, MAINTENANT) == [2]


def test_l_expiration_en_simulation_ne_modifie_rien():
    table = MagicMock()

    assert maintenance.expirer(table, [1, 2], appliquer=False) == [1, 2]
    table.maintenance.expire_snapshots.assert_not_called()


# --- compactage ---


def table_partitionnee(jours_et_fichiers):
    partitions = [{"date_heure_day": jour} for jour, n in jours_et_fichiers for _ in range(n)]
    return SimpleNamespace(
        spec=lambda: SimpleNamespace(fields=[SimpleNamespace(name="date_heure_day", source_id=9, transform=DayTransform())]),
        inspect=SimpleNamespace(files=lambda: pa.table({"partition": partitions})),
    )


def test_seules_les_partitions_passees_et_fragmentees_sont_compactees():
    table = table_partitionnee([(date(2026, 11, 28), 2), (date(2026, 11, 29), 6), (date(2026, 12, 1), 9)])

    # Le 1er décembre est le jour en cours : le consommateur y écrit encore.
    assert maintenance.partitions_a_compacter(table, 4, date(2026, 12, 1)) == [date(2026, 11, 29)]


@pytest.mark.parametrize(
    ("transformation", "valeur", "fin"),
    [
        pytest.param(DayTransform(), date(2026, 12, 31), datetime(2027, 1, 1, tzinfo=timezone.utc), id="jour"),
        pytest.param(MonthTransform(), date(2026, 12, 1), datetime(2027, 1, 1, tzinfo=timezone.utc), id="decembre"),
        pytest.param(MonthTransform(), date(2026, 2, 1), datetime(2026, 3, 1, tzinfo=timezone.utc), id="fevrier"),
    ],
)
def test_bornes_partition(transformation, valeur, fin):
    debut, fin_obtenue = maintenance.bornes_partition(transformation, valeur)

    assert debut == datetime(valeur.year, valeur.month, valeur.day, tzinfo=timezone.utc)
    assert fin_obtenue == fin


def test_une_table_sans_regle_de_compactage_n_est_pas_compactee():
    assert maintenance.compacter(MagicMock(), {"historique_jours": 30}, date(2026, 12, 1), appliquer=True) == []


# --- purge ---


def test_une_conservation_illimitee_ne_purge_rien():
    table = MagicMock()

    assert maintenance.purger(table, {"conservation": "illimitée"}, MAINTENANT, appliquer=True) == 0
    table.delete.assert_not_called()


def test_la_purge_supprime_les_lignes_trop_anciennes():
    table = MagicMock()
    table.scan.return_value.to_arrow.return_value.num_rows = 12

    nombre = maintenance.purger(table, CYCLE["tables"]["eco2mix_temps_reel"], MAINTENANT, appliquer=True)

    filtre = table.delete.call_args.args[0]
    assert nombre == 12
    assert filtre.term.name == "date_heure"
    assert filtre.literal.value == "2025-11-01T12:00:00+00:00"  # 395 jours plus tôt


# --- orphelins ---


@pytest.fixture
def stockage(tmp_path):
    """Un dossier de table sur le disque, vu comme bucket/cle par un système de fichiers pyarrow."""
    local = fs.SubTreeFileSystem(str(tmp_path), fs.LocalFileSystem())

    def fichier(chemin, age_jours):
        (tmp_path / chemin).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / chemin).write_bytes(b"x" * 10)
        horodatage = (MAINTENANT - timedelta(days=age_jours)).timestamp()
        import os
        os.utime(tmp_path / chemin, (horodatage, horodatage))

    return local, fichier


def table_avec_fichiers(references):
    return SimpleNamespace(
        location=lambda: "s3://lac/t",
        metadata_location="s3://lac/t/metadata/00002.metadata.json",
        snapshots=lambda: [snapshot(1, 1)],
        inspect=SimpleNamespace(all_files=lambda: pa.table({"file_path": [f"s3://{r}" for r in references]}),
                                all_manifests=lambda: pa.table({"path": ["s3://lac/t/metadata/m1.avro"]})),
        metadata=SimpleNamespace(metadata_log=[], statistics=[], refs={}),
    )


def test_seul_un_fichier_ancien_et_sans_reference_est_orphelin(stockage):
    s3, fichier = stockage
    fichier("lac/t/data/utilise.parquet", 30)
    fichier("lac/t/data/ancien-orphelin.parquet", 30)
    fichier("lac/t/data/ecriture-en-cours.parquet", 0)
    fichier("lac/t/metadata/m1.avro", 30)
    fichier("lac/t/metadata/snap-1.avro", 30)
    fichier("lac/t/metadata/00001.metadata.json", 30)
    table = table_avec_fichiers(["lac/t/data/utilise.parquet"])

    orphelins = maintenance.fichiers_orphelins(table, s3, timedelta(days=3), MAINTENANT)

    # Le fichier récent peut appartenir à une écriture pas encore validée ; les fichiers de
    # métadonnées sont toujours gardés.
    assert [o.path for o in orphelins] == ["lac/t/data/ancien-orphelin.parquet"]


def test_la_suppression_des_orphelins_en_simulation_ne_supprime_rien(stockage):
    s3, fichier = stockage
    fichier("lac/t/data/ancien-orphelin.parquet", 30)
    orphelins = maintenance.fichiers_orphelins(table_avec_fichiers([]), s3, timedelta(days=3), MAINTENANT)

    assert maintenance.supprimer_orphelins(s3, orphelins, appliquer=False) == 10
    assert s3.get_file_info("lac/t/data/ancien-orphelin.parquet").type == fs.FileType.File

    maintenance.supprimer_orphelins(s3, orphelins, appliquer=True)
    assert s3.get_file_info("lac/t/data/ancien-orphelin.parquet").type == fs.FileType.NotFound


# --- tout le lac ---


def test_une_table_sans_regle_arrete_la_maintenance(monkeypatch):
    catalogue = SimpleNamespace(list_tables=lambda ns: [("bronze", "registre"), ("bronze", "nouvelle_table")])
    monkeypatch.setattr(maintenance, "charger_catalogue", lambda principal: catalogue)

    with pytest.raises(RuntimeError, match="nouvelle_table"):
        maintenance.maintenir_lac()


def test_la_maintenance_utilise_le_principal_de_maintenance(monkeypatch):
    principaux = []

    def charger(principal):
        principaux.append(principal)
        return SimpleNamespace(list_tables=lambda ns: [])

    monkeypatch.setattr(maintenance, "charger_catalogue", charger)

    assert maintenance.maintenir_lac() == []
    assert principaux == ["MAINTENANCE"]


def test_un_tag_empeche_l_effacement(monkeypatch):
    table = SimpleNamespace(metadata=SimpleNamespace(refs={"main": None, "registre-2025": None}))
    monkeypatch.setattr(maintenance, "charger_catalogue",
                        lambda principal: SimpleNamespace(load_table=lambda nom: table))

    with pytest.raises(RuntimeError, match="registre-2025"):
        maintenance.effacer("registre", "codeinseecommune = '76540'", appliquer=True)


# --- de bout en bout, sur le vrai lac (ignoré s'il ne répond pas, comme en CI) ---


@pytest.fixture
def lac_reel(monkeypatch):
    env = dotenv_values(RACINE / ".env")
    if not env.get("POLARIS_MAINTENANCE_CLIENT_ID"):
        pytest.skip("principal de maintenance absent")
    for cle, valeur in env.items():
        monkeypatch.setenv(cle, valeur or "")
    monkeypatch.setattr(requests.sessions.Session, "request", REQUETE_RESEAU)
    try:
        requests.get(f"{env['POLARIS_URI'].rsplit('/api', 1)[0]}/api/catalog/v1/config", timeout=5)
    except requests.RequestException:
        pytest.skip("Polaris ne répond pas")


def test_une_personne_effacee_ne_reste_ni_dans_la_table_ni_dans_l_historique_ni_dans_les_fichiers(lac_reel):
    maintenance.remplir_temoin()
    assert maintenance.chercher("temoin_effacement", "personne_id", "P-002")["fichiers_qui_la_contiennent"]

    maintenance.effacer("temoin_effacement", "personne_id = 'P-002'", appliquer=True)

    assert maintenance.chercher("temoin_effacement", "personne_id", "P-002") == {
        "table_courante": 0, "snapshots_qui_la_contiennent": [], "fichiers_qui_la_contiennent": []}
    # Les autres personnes sont intactes.
    assert maintenance.chercher("temoin_effacement", "personne_id", "P-003")["table_courante"] >= 1

    # La table témoin est rendue vide, prête pour la démonstration.
    maintenance.effacer("temoin_effacement", "personne_id IS NOT NULL", appliquer=True)
    assert not maintenance.chercher("temoin_effacement", "personne_id", "P-003")["fichiers_qui_la_contiennent"]


def test_chaque_table_du_lac_a_une_regle(lac_reel):
    rapports = maintenance.maintenir_lac(appliquer=False)

    assert {r.table for r in rapports} == set(CYCLE["tables"])
    assert all(r.simulation for r in rapports)


# --- journaux : les durées du cycle de vie sont celles qu'appliquent les outils ---


def test_les_durees_des_journaux_sont_celles_des_outils():
    import re
    import xml.etree.ElementTree as ET

    journaux = CYCLE["journaux"]
    config = ET.parse(RACINE / "docker" / "clickhouse" / "config.d" / "journaux.xml").getroot()
    durees = {e.tag: int(re.search(r"INTERVAL (\d+) DAY", e.find("ttl").text).group(1)) for e in config}
    compose = (RACINE / "docker-compose.yml").read_text()
    topic = (RACINE / "docker" / "redpanda" / "create-topics.sh").read_text()

    assert durees["query_log"] == durees["query_thread_log"] == journaux["clickhouse_requetes"]
    assert {d for t, d in durees.items() if t not in ("query_log", "query_thread_log")} == {journaux["clickhouse_techniques"]}
    assert f"--storage.tsdb.retention.time={journaux['prometheus']}d" in compose
    assert f"RETENTION_MS={journaux['redpanda_topic'] * 86_400_000}" in topic
    assert "journaux.xml:/etc/clickhouse-server/config.d/journaux.xml:ro" in compose
