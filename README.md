# Transition_Energetique_Regionale

L'idée est de créer une plateforme qui compare la consommation réelle à la production d'énergies renouvelables (éolien, solaire, hydraulique, bioénergies) par région avec prise en compte de la météo (température, ensoleillement, vent, précipitations, neige).

**Le défi** : croiser des séries de consommation et de production électriques sur plus de dix ans, au pas de 30 minutes, avec des données météo historiques, à l'échelle des régions métropolitaines françaises.

**Le pipeline** :

- **Collecte (Python)** : cinq types de sources (API REST, fichiers, scraping, base de données, flux temps réel), écrites en tables Apache Iceberg (via PyIceberg) dans RustFS et référencées dans le catalogue Apache Polaris. Le temps réel passe par Redpanda.
- **Stockage brut (Bronze)** : tables Iceberg au format Parquet sur RustFS (évolution du schéma, time travel, cycle de vie).
- **Transformation (Silver, Gold)** : dbt s'exécute sur ClickHouse (via dbt-clickhouse). ClickHouse lit les tables Iceberg via le catalogue Polaris, sans import préalable.
- **Entrepôt (Gold)** : modèle en constellation (3 dimensions, 3 faits), en tables ClickHouse MergeTree, et quatre datamarts, un par besoin d'analyse.
- **Mise à disposition** : accès SQL des analystes, tableaux de bord Grafana, API REST sécurisée pour les partenaires.
- **Gouvernance** : catalogue de données (OpenMetadata), droits par rôle, supervision et alertes, cycle de vie et RGPD.
- **Qualité des données** : tests dbt (valeurs aberrantes, unités, continuité, réconciliation avec les taux publiés par RTE) et tests Python.

La météo apporte quatre dimensions :

- la **température** → la consommation : corrélation entre le froid et les pics de consommation, et normalisation via les DJU (Degrés Jour Unifiés). Les DJU de chauffage mesurent, pour chaque jour, l'écart entre une température de référence, habituellement 18 °C, et la température moyenne du jour : plus l'hiver est rigoureux, plus ils sont élevés, ce qui permet de comparer des hivers entre eux. Le projet utilise la méthode dite « météo » : DJU = 18 − (Tmin + Tmax) / 2, ramené à 0 lorsque le résultat est négatif. Les DJU sont calculés pour chaque département, puis agrégés par région en pondérant par la population.
  *Source : [Wikipédia, Degré jour unifié](https://fr.wikipedia.org/wiki/Degr%C3%A9_jour_unifi%C3%A9).*

- la **vitesse du vent** → la production éolienne : la plupart des éoliennes démarrent à partir d'un vent d'environ 3 m/s et s'arrêtent par sécurité vers 25 m/s. Entre ces deux seuils, la puissance produite augmente environ comme le cube de la vitesse du vent (de 3 à 10 m/s), puis plafonne à la puissance maximale de l'éolienne. Le vent permet donc d'expliquer pourquoi la production éolienne varie autant d'un jour à l'autre, d'une saison à l'autre et d'une région à l'autre, et de distinguer une année peu venteuse d'un parc éolien qui progresse peu.
  *Sources : [Connaissance des énergies, Énergie éolienne](https://www.connaissancedesenergies.org/fiche-pedagogique/energie-eolienne) ; [Wikipédia, Éolienne](https://fr.wikipedia.org/wiki/%C3%89olienne).*

- l'**ensoleillement** (rayonnement solaire reçu au sol) → la production solaire : l'électricité photovoltaïque est produite en convertissant une partie du rayonnement solaire, et son rendement dépend de l'ensoleillement, d'où de fortes variations selon le lieu et les conditions météorologiques. Le rayonnement est plus pertinent que la durée d'ensoleillement : à Rouen, par exemple, environ 1 750 heures d'ensoleillement par an ne correspondent qu'à près de 1 100 heures de production à pleine puissance. Il permet d'expliquer les écarts entre le nord et le sud, entre l'été et l'hiver, et de séparer l'effet de la météo de celui de l'augmentation du nombre de panneaux installés.
  *Sources : [Connaissance des énergies, Solaire photovoltaïque](https://www.connaissancedesenergies.org/fiche-pedagogique/solaire-photovoltaique) ; [Wikipédia, Énergie solaire photovoltaïque](https://fr.wikipedia.org/wiki/%C3%89nergie_solaire_photovolta%C3%AFque).*

- les **précipitations et la neige** → la production hydraulique : les centrales au fil de l'eau turbinent le débit de la rivière au moment où il arrive, alors que les centrales de lac stockent l'eau derrière un barrage et la turbinent aux heures où l'électricité est la plus nécessaire, notamment pendant les pointes de consommation. Les stations de transfert d'énergie par pompage (STEP) servent, elles, au stockage. La pluie ne se retrouve donc pas dans la production du jour même : elle agit avec un décalage, à travers les débits des rivières. La neige est une réserve d'eau, dont la fonte au printemps et au début de l'été alimente les rivières de montagne. L'hydraulique s'analyse donc plutôt au mois ou à la saison (année sèche ou humide, effet de la fonte des neiges), avec des cumuls de précipitations sur plusieurs semaines, et surtout dans les régions de montagne et de grands fleuves.
  *Source : [Connaissance des énergies, Hydroélectricité](https://www.connaissancedesenergies.org/fiche-pedagogique/hydroelectricite).*

Les **bioénergies** (biomasse, biogaz, incinération des déchets), elles, brûlent un combustible stockable : comme le nucléaire ou le thermique fossile, ce sont des filières pilotables, dont la production dépend du parc installé et de son exploitation, pas de la météo. Elles sont suivies par leur taux de charge et par l'évolution du parc. Une hypothèse sera testée : les installations en cogénération, qui produisent à la fois de l'électricité et de la chaleur pour des réseaux de chauffage, devraient produire davantage en hiver, et donc suivre les DJU.
*Sources : [Wikipédia, Énergie renouvelable](https://fr.wikipedia.org/wiki/%C3%89nergie_renouvelable) ; [Connaissance des énergies, Biomasse](https://www.connaissancedesenergies.org/fiche-pedagogique/biomasse).*


# L'architecture technique

## Stack (100 % gratuite, 100 % open-source)

- **Orchestration** : Prefect 3 (collecte, transformations, catalogue, cycle de vie et tri RGPD planifiés — plus léger qu'Airflow, interface web intégrée).
- **Collecte** : Python (ODRE, Open-Meteo, API Géo, Wikipédia, base de référence).
- **Base de référence** : PostgreSQL, modélisée selon MERISE (régions, départements, filières, variables météo, comptes de l'API).
- **API REST** : FastAPI, authentification OAuth2 et jetons JWT, deux profils (partenaire, analyste), documentation OpenAPI.
- **Stockage (Data Lake)** : RustFS (stockage objet compatible S3) + Apache Iceberg, format de table ouvert pour les données brutes (Bronze).
- **Catalogue Iceberg** : Apache Polaris, avec ses métadonnées persistées dans PostgreSQL.
- **Temps réel** : Redpanda (compatible avec l'API Kafka), pour le flux éCO2mix temps réel.
- **Catalogue de données** : OpenMetadata (recherche, lignage, propriétaires, classification de sensibilité), alimenté par des connecteurs lancés par Prefect.
- **Supervision** : Prometheus, Alertmanager et Grafana, avec des alertes par e-mail (Mailpit en local).
- **Cycle de vie et RGPD** : maintenance hebdomadaire du lac (purge, compactage, expiration des snapshots, fichiers orphelins), procédure d'effacement, tri mensuel des comptes de l'API ; [registre des traitements](docs/rgpd/registre_traitements.md) et [procédure de tri](docs/rgpd/procedure_tri.md).
- **Transformation (Data Warehouse)** : ClickHouse comme moteur OLAP + dbt (via dbt-clickhouse) pour les transformations SQL.
- **Qualité des données** : tests dbt (schéma et contenu) + pytest (tests unitaires et d'intégration).
- **Tableaux de bord** : Grafana, avec le plugin ClickHouse : indicateurs de l'observatoire (couverture renouvelable, effet de la météo, parc installé) et pilotage du projet (objectifs mesurés). Metabase, pour l'exploration libre par les analystes, est prévu en version 2.
- **Conteneurisation** : Docker / Docker Compose pour faire tourner tous les services localement.

**Tests et intégration continue** : environ 400 tests Python (unitaires, et d'intégration sur le stack quand il tourne), 175 tests dbt sur les données, deux matrices d'accès. Le workflow GitHub Actions lance les tests Python à chaque push ; les tests dbt et les matrices demandent le stack, et se lancent sur la machine. Commits conventionnels vérifiés par commitizen.

## Stratégie de collecte et de modélisation

Le projet travaille à l'échelle des **12 régions métropolitaines** couvertes par les données éCO2mix (la Corse n'y figure pas). Le cœur du projet est le croisement de trois sources de données :

- **Consommation et production (ODRE, éCO2mix régional)** : consommation et production d'électricité par région et par filière, au pas de 30 minutes, depuis 2013. Le projet se concentre sur les filières renouvelables (éolien, solaire, hydraulique, bioénergies). Les autres filières (nucléaire, thermique fossile : gaz, charbon, fioul) figurent dans les mêmes données et pourront être exploitées dans une future version.

- **Parc de production (ODRE, registre national des installations)** : installations de production d'électricité avec leur filière, leur puissance installée, leur commune et leur date de mise en service.

- **Météo (Open-Meteo)** : Open-Meteo fournit des séries météo horaires en des points géographiques (latitude, longitude), sans notion de région. Je relève donc la météo au centre de chaque département, puis je calcule une moyenne régionale **pondérée selon ce que chaque variable doit expliquer** :
  - la température à 2 m, pondérée par la **population** (on consomme là où l'on habite), sert à expliquer la consommation et à calculer les DJU ;
  - la vitesse du vent à 100 m (hauteur des nacelles d'éoliennes), pondérée par la **puissance éolienne installée** ;
  - le rayonnement solaire, pondéré par la **puissance solaire installée** ;
  - les précipitations et la neige, pondérées par la **puissance hydraulique installée**, et cumulées sur plusieurs semaines.

  API gratuite, sans clé, données historiques disponibles depuis 1940.


# Démarrage

La procédure complète, de la machine neuve à la vérification finale, est dans
[docs/installation.md](docs/installation.md). En résumé :

```bash
uv sync                          # dépendances Python
python3 docker/generer-env.py    # .env avec des secrets aléatoires
docker compose up -d             # stockage, catalogue, entrepôt, flux, supervision, OpenMetadata
```


# Les scripts

Tous les scripts sont des modules Python du paquet `transition_energetique_regionale`
(`src/`). Ils se lancent depuis la racine du projet, avec `uv run python -m <module>`, et lisent
leur configuration dans `.env`.

## Dépendances

- **Langage** : Python 3.12, dépendances gérées par uv (`pyproject.toml`, versions figées dans
  `uv.lock`) : `uv sync` les installe.
- **Bibliothèques principales** :

  | Bibliothèque | Usage |
  |---|---|
  | `requests` | appels aux API (ODRE, Open-Meteo, API Géo) et téléchargement des exports |
  | `beautifulsoup4` | scraping de Wikipédia |
  | `psycopg` | base de référence PostgreSQL |
  | `pyiceberg`, `pyarrow` | lecture et écriture des tables Iceberg (Bronze) |
  | `confluent-kafka` | producteur et consommateur du flux temps réel |
  | `dbt-core`, `dbt-clickhouse` | transformations Silver, Gold et datamarts |
  | `clickhouse-connect` | requêtes de l'API sur ClickHouse |
  | `fastapi`, `uvicorn`, `pyjwt`, `pwdlib` | API REST, jetons JWT, hachage Argon2 |
  | `prefect` | orchestration et planification |
  | `prometheus-client` | état des flows pour la supervision |

- **Services externes** : le stack Docker (`docker compose up -d`), et l'accès à Internet pour
  les sources de données.

## Collecte : des sources vers le lac (Bronze)

| Module | Type de source | Source → destination | Options |
|---|---|---|---|
| `referentiel` | service web et fichiers | API Géo (régions, départements, communes) et `donnees_reference/*.csv` → base PostgreSQL `referentiel` | — |
| `bronze_referentiel` | base de données | PostgreSQL (`region`, `departement`, `filiere`, `variable_meteo`) → `bronze.ref_*` | — |
| `jours_feries` | page web (scraping) | Wikipédia, version figée par lien permanent → `bronze.ref_jours_feries` | — |
| `open_meteo` | service web | API d'archives Open-Meteo, un point par département → `bronze.meteo_horaire` | période dans le code ; `ingerer_periode(debut, fin)` pour une autre |
| `eco2mix` | fichier de données | export Parquet de l'ODRE → `bronze.eco2mix_regional` | — |
| `registre` | fichier de données | export Parquet de l'ODRE → `bronze.registre`, tagué `registre-AAAA` | — |
| `temps_reel_producteur` | service web | API éCO2mix temps réel → topic Redpanda `eco2mix-temps-reel` | `--heures` (3 par défaut) |
| `temps_reel_consommateur` | système big data (flux) | topic Redpanda → `bronze.eco2mix_temps_reel` | `--taille-lot`, `--duree` |

Chaque script contrôle ce qu'il a reçu avant d'écrire : un export incomplet, une région
manquante ou une réponse d'API invalide arrête le script, et la table Bronze garde sa version
précédente. Un message corrompu du flux temps réel est écarté et signalé, sans arrêter le flux.

## Agrégation et import : du lac à l'entrepôt

| Commande | Rôle |
|---|---|
| `cd dbt && uv run dbt build` | Silver (nettoyage, dédoublonnage, homogénéisation des unités et des fuseaux), Gold (constellation : 3 dimensions, 3 faits) et datamarts, puis leurs 175 tests |
| `cd dbt && uv run dbt docs generate` | documentation et lignage des modèles (`dbt docs serve`) |

dbt lit ses identifiants dans l'environnement : charger `.env` avant (`set -a; . ./.env; set +a`).
Les règles de nettoyage et d'agrégation sont détaillées dans [docs/agregation.md](docs/agregation.md),
et les requêtes d'extraction dans [docs/requetes.md](docs/requetes.md).

## Mise à disposition, catalogue et exploitation

| Module ou commande | Rôle | Options |
|---|---|---|
| `uv run uvicorn transition_energetique_regionale.api.principal:app` | API REST (documentation sur `/docs`) | `--host 127.0.0.1 --port 8000` |
| `api.comptes` | comptes de l'API | `ajouter <identifiant> <profil>`, `desactiver`, `supprimer` |
| `catalogue_donnees.mise_en_place` | organisation du catalogue OpenMetadata | — |
| `catalogue_donnees.connecteurs` | connecteurs d'OpenMetadata | noms des connecteurs (tous par défaut) |
| `maintenance` | cycle de vie du lac et effacement | `maintenir [--appliquer]`, `effacer <table> <filtre> [--appliquer]`, `chercher`, `temoin` |
| `pipeline` | planifications Prefect de tous les flows | — |

## Tests

```bash
uv run pytest -q                                  # tests Python
cd dbt && uv run dbt test                         # tests des données
bash docker/tester-acces-sources.sh               # droits sur Polaris, RustFS, ClickHouse, PostgreSQL
docker compose exec clickhouse bash /scripts/tester-acces.sh   # droits dans ClickHouse
```


# Documentation

| Document | Contenu |
|---|---|
| [docs/installation.md](docs/installation.md) | procédure d'installation complète, et vérifications |
| [docs/sources.md](docs/sources.md) | sources de données, méthode d'alimentation de chacune, qualité, données non retenues |
| [docs/architecture.md](docs/architecture.md) | schéma d'architecture, sources, zones, nommage, partitionnement, choix techniques |
| [docs/modeles.md](docs/modeles.md) | modèles MERISE de la base de référence, modèle en constellation de l'entrepôt |
| [docs/requetes.md](docs/requetes.md) | requêtes d'extraction et leurs optimisations |
| [docs/agregation.md](docs/agregation.md) | nettoyage, homogénéisation et agrégation (dbt) |
| [docs/api/openapi.json](docs/api/openapi.json) | spécification OpenAPI de l'API REST (documentation interactive sur `/docs`) |
| [docs/acces.md](docs/acces.md) | groupes, droits par outil, comptes individuels, procédures de mise à jour des accès |
| [docs/rgpd/](docs/rgpd/) | registre des traitements et procédure de tri des données |


# Avancement

- [Feuille de route](docs/feuille_de_route.md) : étapes de construction et outils utilisés.
- [Journal de bord](docs/JOURNAL.md) : avancement au fil de l'eau, difficultés rencontrées et décisions prises.


# Les données

Chaque source est décrite dans [docs/sources.md](docs/sources.md) : format, fréquence, volume, méthode d'alimentation, licence et qualité. Les données se trouvent ici :

- [éCO2mix régional, consolidé et définitif (ODRE)](https://odre.opendatasoft.com/explore/dataset/eco2mix-regional-cons-def/)
- [éCO2mix régional, temps réel (ODRE)](https://odre.opendatasoft.com/explore/dataset/eco2mix-regional-tr/)
- [Registre national des installations de production et de stockage d'électricité, dernière version (ODRE)](https://odre.opendatasoft.com/explore/dataset/registre-national-installation-production-stockage-electricite-agrege/)
- [Open-Meteo, API météo historique (gratuit, sans clé API)](https://open-meteo.com/en/docs/historical-weather-api)
- [API Géo (régions, départements, communes)](https://geo.api.gouv.fr)
- [Wikipédia, Fêtes et jours fériés en France](https://fr.wikipedia.org/wiki/F%C3%AAtes_et_jours_f%C3%A9ri%C3%A9s_en_France) (version figée par lien permanent)
- [Agence ORE](https://portail.agenceore.fr/pages/explore) (consommation par secteur, pour une future version)
- [Hub'Eau, API hydrométrie](https://hubeau.eaufrance.fr/page/api-hydrometrie) (débits des rivières, pour une future version)
