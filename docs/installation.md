# Procédure d'installation

Installation complète de la plateforme sur une machine neuve : stockage (RustFS), catalogue
Iceberg (Polaris), base de référence (PostgreSQL), entrepôt (ClickHouse et dbt), flux temps
réel (Redpanda), orchestration (Prefect), supervision (Prometheus, Grafana), catalogue de
données (OpenMetadata) et API REST. Compter une heure, dont une demi-heure de chargement des
données.

Chaque étape se termine par une vérification. Une vérification qui échoue arrête la
procédure : la section [Dépannage](#dépannage) donne les causes connues.

## Sommaire

1. [Prérequis](#1-prérequis)
2. [Code et dépendances Python](#2-code-et-dépendances-python)
3. [Fichier de configuration](#3-fichier-de-configuration-env)
4. [Démarrage du stack](#4-démarrage-du-stack)
5. [Principaux Polaris](#5-principaux-polaris)
6. [Connexion de ClickHouse au catalogue Iceberg](#6-connexion-de-clickhouse-au-catalogue-iceberg)
7. [Chargement des données](#7-chargement-des-données)
8. [Transformation (dbt)](#8-transformation-dbt)
9. [API REST](#9-api-rest)
10. [Catalogue de données](#10-catalogue-de-données-openmetadata)
11. [Exploitation courante](#11-exploitation-courante)
12. [Vérification finale](#12-vérification-finale)
13. [Services et adresses](#13-services-et-adresses)
14. [Dépannage](#dépannage)

## 1. Prérequis

| Élément | Version ou valeur |
|---|---|
| Système | Linux, ou Windows avec WSL2 |
| Docker Engine et Docker Compose | Docker 27 et Compose 2.20 ou plus (testé avec Docker 29.8 et Compose 5.5) |
| Mémoire vive | 16 Go au moins : le stack complet en utilise environ 7 |
| Disque | 20 Go libres : environ 9 Go d'images, puis les données |
| Python et uv | Python 3.12, uv 0.12 |
| Git | toute version récente |
| Réseau | accès à Internet : images Docker, sources de données (ODRE, Open-Meteo, API Géo, Wikipédia), paquets Python |

Les ports de la [section 13](#13-services-et-adresses) doivent être libres. Tous les services
sont liés à `127.0.0.1` : ils ne sont joignables que depuis la machine elle-même.

## 2. Code et dépendances Python

```bash
git clone https://github.com/cebdewaelle/Transition_Energetique_Regionale.git
cd Transition_Energetique_Regionale
uv sync
```

**Vérification** : `uv run python -c "import transition_energetique_regionale"` ne renvoie rien.

## 3. Fichier de configuration (.env)

`.env.example` liste toutes les variables. Le script suivant crée `.env` en remplaçant chaque
mot de passe, secret et clé par une valeur aléatoire. Il n'affiche aucune valeur, et il refuse
d'écraser un `.env` existant :

```bash
python3 docker/generer-env.py
```

Sept valeurs restent vides : elles sont produites par l'installation elle-même (les principaux
Polaris à l'étape 5, le jeton du catalogue à l'étape 10).

**Vérification** : `grep -c '=$' .env` affiche `7`.

`.env` contient tous les secrets : il n'est jamais versionné (`.gitignore`), et ne doit
apparaître ni à l'écran ni dans une capture.

## 4. Démarrage du stack

```bash
docker compose up -d
```

Grâce à `COMPOSE_FILE` dans `.env`, la commande démarre aussi le catalogue de données
(`docker-compose.catalogue.yml`). Au premier lancement, Docker télécharge environ 9 Go d'images.

Ordre de démarrage, assuré par les dépendances du fichier compose :

1. RustFS et PostgreSQL ;
2. création du bucket et des utilisateurs de lecture de RustFS (`rustfs-setup`) ;
3. Polaris, puis la création du catalogue, du namespace `bronze` et des rôles (`polaris-setup`) ;
4. ClickHouse, qui crée la connexion au catalogue et ses rôles ;
5. Redpanda et son topic, Prefect, la supervision, puis OpenMetadata (base, index de recherche,
   migration, serveur).

Au premier démarrage, PostgreSQL crée la base de référence, ses tables, ses contraintes et ses
rôles (`docker/postgres/create-referentiel.sh`).

**Vérification** (2 à 3 minutes après le lancement) :

```bash
docker compose ps -a --format '{{.Service}} {{.Status}}' | grep -vE '\(healthy\)|Exited \(0\)'
```

La commande n'affiche que des services sans contrôle de santé (supervision), tous `Up`. Les
services de mise en place (`*-setup`, `om-cles`, `om-migrate`) sont terminés en `Exited (0)`.

```bash
docker compose logs postgres | grep -cE '^.*ERROR'
```

La commande affiche `0` : la base de référence est créée sans erreur.

## 5. Principaux Polaris

Les scripts n'utilisent jamais l'administrateur de Polaris. Trois principaux, chacun avec son
rôle, sont créés une seule fois. Polaris ne rend leur secret qu'à la création : les commandes
l'écrivent directement dans `.env`, sans l'afficher.

| Principal | Rôle | Usage |
|---|---|---|
| `clickhouse` | `lecture_source` | lecture de `bronze` par ClickHouse |
| `ingestion` | `alimentation_source` | écriture dans `bronze` par les scripts de collecte |
| `maintenance` | `maintenance_source` | cycle de vie (expiration, compactage, effacement) |

```bash
for p in "clickhouse lecture_source POLARIS_CLICKHOUSE" \
         "ingestion alimentation_source POLARIS_INGESTION" \
         "maintenance maintenance_source POLARIS_MAINTENANCE"; do
  set -- $p
  docker compose exec -T polaris-setup sh /polaris/create-principal.sh "$1" "$2" "$3" | grep "^$3_" >> .env
done
```

**Vérification** : `grep -cE '^POLARIS_(CLICKHOUSE|INGESTION|MAINTENANCE)_CLIENT_.+=.+' .env`
affiche `6`.

## 6. Connexion de ClickHouse au catalogue Iceberg

Au premier démarrage, ClickHouse a créé sa connexion à Polaris avec des identifiants encore
vides. Il est recréé avec ceux de l'étape 5, puis ses scripts d'initialisation sont rejoués :

```bash
docker compose up -d --force-recreate clickhouse
docker compose exec clickhouse bash /docker-entrypoint-initdb.d/01-create-catalog.sh
docker compose exec clickhouse bash /docker-entrypoint-initdb.d/02-create-access.sh
```

**Vérification** :

```bash
docker compose exec clickhouse bash /scripts/tester-acces.sh | tail -n 1
```

La commande affiche `Tous les cas sont conformes.`

## 7. Chargement des données

Les commandes suivantes se lancent depuis la racine du projet. Chaque script lit `.env` lui-même.

| Ordre | Commande | Source → destination | Durée indicative |
|---|---|---|---|
| 1 | `uv run python -m transition_energetique_regionale.referentiel` | API Géo et fichiers CSV → PostgreSQL | 1 min |
| 2 | `uv run python -m transition_energetique_regionale.bronze_referentiel` | PostgreSQL → Bronze | quelques secondes |
| 3 | `uv run python -m transition_energetique_regionale.jours_feries` | Wikipédia (scraping) → Bronze | quelques secondes |
| 4 | `uv run python -m transition_energetique_regionale.open_meteo` | API Open-Meteo (2024 et 2025) → Bronze | 5 min |
| 5 | voir ci-dessous | API Open-Meteo (2026) → Bronze | 3 min |
| 6 | `uv run python -m transition_energetique_regionale.eco2mix` | export Parquet de l'ODRE → Bronze | 8 min |
| 7 | `uv run python -m transition_energetique_regionale.registre` | export Parquet de l'ODRE → Bronze | 1 min |
| 8 | voir ci-dessous | API éCO2mix temps réel → Redpanda → Bronze | 4 min |

Étape 5, l'année en cours jusqu'au dernier mois terminé :

```bash
uv run python -c "from dotenv import load_dotenv; load_dotenv()
from transition_energetique_regionale.open_meteo import ingerer_periode
ingerer_periode('2026-01-01', '2026-10-31')"
```

Étape 8, rattrapage des 3 mois que garde la source, puis écriture par gros lots :

```bash
uv run python -m transition_energetique_regionale.temps_reel_producteur --heures 2400
uv run python -m transition_energetique_regionale.temps_reel_consommateur --taille-lot 25000 --duree 180
```

**Vérification** : chaque script se termine sans erreur. Les nombres de lignes sont contrôlés à
l'étape 12.

## 8. Transformation (dbt)

dbt lit ses identifiants dans l'environnement : `.env` est chargé dans le terminal avant.

```bash
set -a; . ./.env; set +a
(cd dbt && uv run dbt run && uv run dbt docs generate && uv run dbt test)
```

L'ordre compte : chaque commande dbt réécrit `dbt/target/run_results.json`, et `dbt test` vient en
dernier pour que ce fichier garde les résultats des tests, lus par le catalogue de données et par
le tableau de bord du projet.

**Vérification** : `dbt test` se termine par `ERROR=0` et deux avertissements connus (agrégats
suspects du registre, heures suspectes d'éCO2mix).

## 9. API REST

Comptes de démonstration (les mots de passe sont lus dans `.env`) :

```bash
uv run python -c "from dotenv import load_dotenv; load_dotenv(); import os
from transition_energetique_regionale.api.comptes import ajouter_compte
ajouter_compte(os.environ['API_DEMO_PARTENAIRE'], 'partenaire', os.environ['API_DEMO_PARTENAIRE_PASSWORD'])
ajouter_compte(os.environ['API_DEMO_ANALYSTE'], 'analyste', os.environ['API_DEMO_ANALYSTE_PASSWORD'])"
```

Un compte réel se crée avec une commande qui demande le mot de passe sans l'afficher :

```bash
uv run python -m transition_energetique_regionale.api.comptes ajouter <identifiant> <partenaire|analyste>
```

Lancement de l'API :

```bash
uv run uvicorn transition_energetique_regionale.api.principal:app --host 127.0.0.1 --port 8000
```

**Vérification** : `curl -s http://127.0.0.1:8000/sante` renvoie
`{"clickhouse":"ok","referentiel":"ok"}`. La documentation interactive est sur
http://127.0.0.1:8000/docs, et la collection Postman dans
`docs/api/demonstration.postman_collection.json`.

## 10. Catalogue de données (OpenMetadata)

La mise en place remplace le mot de passe par défaut de l'administrateur et écrit le jeton du
robot d'ingestion dans `.env`. Elle crée ensuite la classification de sensibilité, les
propriétés, les politiques, les équipes et les comptes de démonstration, et publie le schéma du
topic. Puis les connecteurs alimentent le catalogue. Il n'y a pas d'Airflow : c'est Prefect qui
les lance en exploitation.

```bash
uv run python -m transition_energetique_regionale.catalogue_donnees.mise_en_place
uv run python -m transition_energetique_regionale.catalogue_donnees.connecteurs
```

Le premier passage télécharge le client d'OpenMetadata dans un environnement isolé (uvx), sans
toucher aux dépendances du projet.

**Vérification** : chaque connecteur finit par `Workflow Success %: 100.0`, puis
`Entités documentées : 7`, `Durées de conservation : 10` et `Liens de lignage appliqués : 3`.
L'interface est sur http://127.0.0.1:8585 (compte `admin@open-metadata.org` et
`OPENMETADATA_ADMIN_PASSWORD`).

## 11. Exploitation courante

Deux processus tournent en continu, chacun dans son terminal :

```bash
uv run python -m transition_energetique_regionale.pipeline                 # planifications Prefect
uv run python -m transition_energetique_regionale.temps_reel_consommateur  # flux temps réel (Ctrl+C pour l'arrêter proprement)
```

| Flow Prefect | Planification | Rôle |
|---|---|---|
| `pipeline-temps-reel` | tous les quarts d'heure | publie les relevés éCO2mix dans Redpanda |
| `pipeline-meteo` | le 10 de chaque mois, à 6 h | météo du mois écoulé, `dbt build`, mise à jour du catalogue |
| `pipeline-catalogue` | chaque jour à 7 h ; profil toutes les heures | connecteurs d'OpenMetadata |
| `pipeline-maintenance` | le dimanche à 3 h | cycle de vie du lac |
| `pipeline-rgpd` | le 1er du mois, à 4 h | tri des comptes de l'API |

## 12. Vérification finale

```bash
uv run pytest -q                                               # tous les tests passent
docker compose exec clickhouse bash /scripts/tester-acces.sh   # Tous les cas sont conformes.
bash docker/tester-acces-sources.sh                            # Tous les cas sont conformes.
uv run python -m transition_energetique_regionale.maintenance maintenir   # une ligne par table Bronze, en simulation
```

Ordres de grandeur attendus (ils évoluent avec les mises à jour des sources) :

| Table | Lignes |
|---|---|
| `bronze.ref_departements` | 94 |
| `bronze.eco2mix_regional` | 2 874 816 |
| `bronze.registre` | 141 589 |
| `silver.silver_meteo_horaire` | 2 334 960 |
| `gold.fact_energie_horaire` | 280 464 |
| `gold.fact_energie_journaliere` | 11 688 |

La supervision suit 13 cibles, toutes `up` :

```bash
curl -s http://127.0.0.1:9090/api/v1/targets | python3 -c "import json,sys; print(sorted({c['health'] for c in json.load(sys.stdin)['data']['activeTargets']}))"
```

## 13. Services et adresses

| Service | Adresse | Rôle |
|---|---|---|
| RustFS | http://127.0.0.1:9000 (S3), http://127.0.0.1:9001 (console) | stockage objet du lac |
| Polaris | http://127.0.0.1:8181 | catalogue Iceberg (API REST) |
| PostgreSQL | 127.0.0.1:5432 | base de référence, et base de Polaris |
| ClickHouse | http://127.0.0.1:8123 | entrepôt (Silver, Gold, datamarts) et lecture des tables Iceberg |
| Redpanda | 127.0.0.1:19092 (Kafka), http://127.0.0.1:18081 (registre de schémas) | flux temps réel |
| Redpanda Console | http://127.0.0.1:8080 | topics, messages, retard des consommateurs |
| Prefect | http://127.0.0.1:4200 | orchestration |
| Prometheus | http://127.0.0.1:9090 | métriques et règles d'alerte |
| Alertmanager | http://127.0.0.1:9093 | envoi des alertes |
| Mailpit | http://127.0.0.1:8025 | boîte de réception des alertes |
| Grafana | http://127.0.0.1:3000 | tableaux de bord : indicateurs de l'observatoire, pilotage du projet, supervision |
| Pushgateway | http://127.0.0.1:9091 | état de fin des flows |
| OpenMetadata | http://127.0.0.1:8585 | catalogue de données |
| API REST | http://127.0.0.1:8000 | mise à disposition des datamarts |

## Dépannage

| Symptôme | Cause et solution |
|---|---|
| `dependency polaris failed to start` au premier démarrage | Polaris met parfois plus de 25 secondes à démarrer à froid. Relancer `docker compose up -d`. |
| `create-principal.sh` : « existe déjà » | Le principal a été créé lors d'une installation précédente. Supprimer ses deux lignes de `.env`, puis générer un nouveau secret avec `POST /api/management/v1/principals/<nom>/rotate`. |
| ClickHouse ne voit aucune table dans la base `polaris` | Étape 6 non faite : la connexion utilise encore des identifiants vides. |
| La sonde de Polaris reste à `DOWN` après un redémarrage de PostgreSQL | Polaris ne reconnecte pas son pool : `docker compose restart polaris`. |
| `om-server` long à démarrer | Normal au premier démarrage (migration de la base) : compter 2 minutes. |
| `node-exporter` refuse de démarrer sous WSL2 avec `rslave` | Le fichier compose monte `/` sans `rslave` : ne pas le rajouter. |
| `dbt` : `Env var required but not provided` | `.env` n'est pas chargé dans le terminal : `set -a; . ./.env; set +a`. |
