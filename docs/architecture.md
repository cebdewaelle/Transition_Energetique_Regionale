# Architecture de la plateforme

La plateforme collecte des données énergétiques et météorologiques publiques, les conserve
dans un lac de données (data lake), les transforme dans un entrepôt (data warehouse) et les met
à disposition des analystes et des partenaires. Tout tient sur une seule machine, en conteneurs
Docker, avec des outils libres et gratuits.

## Sommaire

1. [Vue d'ensemble](#1-vue-densemble)
2. [Les sources : volume, vitesse et variété](#2-les-sources--volume-vitesse-et-variété)
3. [Les zones du lac et de l'entrepôt](#3-les-zones-du-lac-et-de-lentrepôt)
4. [Nommage et partitionnement](#4-nommage-et-partitionnement)
5. [Les flux](#5-les-flux)
6. [Les choix techniques](#6-les-choix-techniques)
7. [Le choix du catalogue de données](#7-le-choix-du-catalogue-de-données)

## 1. Vue d'ensemble

### 1.1 Les flux de données

```mermaid
flowchart TB
    subgraph Sources
        direction LR
        API["Services web<br/>ODRE, Open-Meteo, API Géo"]
        FIC["Fichiers<br/>Parquet de l'ODRE, CSV"]
        WEB["Page web<br/>Wikipédia"]
        PG[("Base de référence<br/>PostgreSQL")]
        TR["API temps réel<br/>éCO2mix, chaque 1/4 h"]
    end

    TR --> PROD["Producteur"] --> RP[["Redpanda<br/>topic eco2mix-temps-reel"]] --> CONS["Consommateur<br/>par lots"]

    subgraph Lac["Lac de données"]
        direction LR
        BR["Bronze<br/>tables Iceberg, Parquet sur RustFS"] -.- POL["Catalogue Iceberg<br/>Polaris"]
    end

    API & FIC & WEB & PG -->|"scripts Python, batch"| BR
    CONS --> BR

    subgraph Entrepot["Entrepôt : ClickHouse et dbt"]
        direction LR
        SI["Silver<br/>nettoyé, homogénéisé"] --> GO["Gold<br/>constellation"] --> MA["Datamarts<br/>vues"]
    end

    POL -->|"lecture seule"| SI

    subgraph Usages
        direction LR
        ANA["Analystes<br/>SQL et tableaux de bord"]
        REST["API REST<br/>OAuth2, JWT"] --> PART["Partenaires"]
    end

    MA --> ANA & REST
```

*Description du schéma* : cinq types de sources alimentent la zone Bronze du lac. Quatre passent
par des scripts Python en batch ; l'API temps réel passe par le flux Redpanda (un producteur
publie chaque relevé dans un topic, un consommateur les écrit par lots). Le lac stocke des tables
Iceberg sur RustFS, décrites par le catalogue Polaris. ClickHouse les lit en lecture seule pour
construire Silver, puis Gold, puis les datamarts, que consultent les analystes, en SQL ou par
les tableaux de bord de Grafana, et, par l'API REST, les partenaires. Les flux sont détaillés en texte à la [section 5](#5-les-flux).

### 1.2 Les services d'exploitation

```mermaid
flowchart LR
    PF{{"Prefect<br/>orchestration"}} -->|"planifie"| C1["collecte batch<br/>et producteur"] & C2["dbt"] & C3["catalogue<br/>et cycle de vie"]
    OM{{"OpenMetadata<br/>catalogue de données"}} -->|"catalogue"| D1["lac, entrepôt,<br/>topic, base de référence,<br/>flows Prefect"]
    SUP{{"Prometheus, Alertmanager,<br/>Grafana"}} -->|"surveille"| E1["machine, services,<br/>retard du flux,<br/>échecs des flows"] -->|"alerte"| E2["e-mail à<br/>l'équipe data"]
```

*Description du schéma* : trois services encadrent les flux sans en faire partie. Prefect
planifie la collecte, les transformations dbt, la mise à jour du catalogue et la maintenance du
lac. OpenMetadata catalogue le lac, l'entrepôt, le topic, la base de référence et les flows.
Prometheus surveille la machine, l'état des services, le retard du flux temps réel et les échecs
des flows ; Alertmanager envoie une alerte par e-mail à l'équipe data, et Grafana affiche le tableau de bord.

## 2. Les sources : volume, vitesse et variété

| Source | Variété (format) | Vitesse (fréquence) | Volume |
|---|---|---|---|
| éCO2mix consolidé (ODRE) | fichier Parquet, une ligne par région et par demi-heure | ponctuelle : export complet, rechargé à chaque mise à jour publiée par RTE | 2,9 millions de lignes depuis 2013, 76 Mo en Parquet |
| éCO2mix temps réel (ODRE) | API REST, JSON | **flux** : un relevé par région tous les quarts d'heure, avec environ 25 minutes de retard | 1 152 relevés par jour ; 105 000 en 3 mois |
| Météo (Open-Meteo) | API REST, JSON, un appel par département | mensuelle | 2,3 millions de lignes horaires, 10 Mo |
| Registre des installations (ODRE) | fichier Parquet, 51 colonnes | annuelle : une version retenue et taguée par an | 142 000 lignes, 5 Mo |
| Départements et régions (API Géo) | API REST, JSON | ponctuelle | 94 départements, à partir d'environ 35 000 communes |
| Filières et variables météo | fichiers CSV versionnés | ponctuelle | 10 filières, 4 variables |
| Jours fériés (Wikipédia) | page HTML (scraping) | ponctuelle, une fois par an | 52 dates, de 2023 à 2026 |

Ce que ces caractéristiques imposent :

- **Volume modeste**, de l'ordre du gigaoctet avec l'historique : une seule machine suffit, sans
  calcul distribué (pas de Spark). Le stockage objet et le format Iceberg gardent la porte ouverte
  à une croissance.
- **Vitesse** : une seule source est un flux. Un bus de messages (Redpanda) découple sa collecte
  de son écriture dans le lac, et garantit qu'aucun relevé ne se perd. Les autres sources sont en
  batch, planifiées par Prefect.
- **Variété** : JSON, Parquet, CSV, HTML et une base relationnelle. Tout est converti, dès la
  zone Bronze, en tables Iceberg au schéma explicite, et lisible par un seul moteur SQL.

## 3. Les zones du lac et de l'entrepôt

| Zone | Où | Contenu | Format | Qui écrit |
|---|---|---|---|---|
| **Bronze** (brut) | lac : RustFS et Polaris | les données telles que fournies, avec leur date d'extraction | tables Iceberg (Parquet) | scripts de collecte, principal `ingestion` |
| **Silver** (nettoyé) | entrepôt : ClickHouse | une table par source, nettoyée, dédoublonnée, aux noms et unités homogènes | tables MergeTree | dbt, rôle `transformation` |
| **Gold** (modélisé) | entrepôt : ClickHouse | modèle en constellation : 3 dimensions, 3 faits | tables MergeTree | dbt |
| **Datamarts** | entrepôt : ClickHouse | une vue par besoin d'analyse | vues | dbt ; lues par le rôle `analyste` |

L'historique du lac (time travel d'Iceberg) tient lieu de zone d'archive : chaque chargement
crée un snapshot, conservé selon le cycle de vie de la table (`docker/maintenance/cycle_de_vie.yml`).

## 4. Nommage et partitionnement

**Nommage** :

| Objet | Convention | Exemple |
|---|---|---|
| Table Bronze | `bronze.<source>` ; `bronze.ref_<objet>` pour un référentiel | `bronze.eco2mix_regional`, `bronze.ref_departements` |
| Fichiers d'une table | `<bucket>/bronze/<table>/data/<partition>/` et `.../metadata/` | `transition-energetique-regionale/bronze/eco2mix_regional/data/date_heure_month=2026-08/` |
| Table Silver | `silver.silver_<source>` | `silver.silver_eco2mix` |
| Table Gold | `gold.dim_<axe>`, `gold.fact_<sujet>_<grain>` | `gold.dim_date`, `gold.fact_energie_horaire` |
| Datamart | `marts.mart_<besoin>` | `marts.mart_couverture_mensuelle` |
| Colonnes | minuscules, en français, unités en suffixe | `consommation_mw`, `puissance_mw`, `horodatage` |

**Partitionnement** :

| Table | Partition | Raison |
|---|---|---|
| `bronze.eco2mix_regional` | mois de `date_heure` | les analyses portent sur des périodes : un filtre sur un mois ne lit qu'un fichier sur 165 |
| `bronze.eco2mix_temps_reel` | jour de `date_heure` | un lot par écriture : le compactage réécrit une journée passée en un fichier |
| `bronze.meteo_horaire` | mois de `horodatage` | le chargement est mensuel : chaque mois remplace sa seule partition |
| Référentiels, registre | aucune | petites tables, remplacées en entier |
| Silver et Gold | année de l'horodatage, et tri par `(code_region, horodatage)` | le filtre sur la région utilise l'index primaire de ClickHouse |

## 5. Les flux

**Batch** : chaque script de collecte télécharge ou interroge sa source, contrôle ce qu'il a
reçu (nombre de lignes, régions attendues, réponse valide), puis écrit dans Bronze. Un contrôle
qui échoue arrête le script, et la table garde sa version précédente. Prefect planifie la
météo chaque mois, puis lance dbt et la mise à jour du catalogue.

**Temps réel** : tous les quarts d'heure, le producteur relit les trois dernières heures de l'API
et publie un message JSON par relevé, avec le code de la région pour clé. Le consommateur lit en
continu et écrit par lots dans `bronze.eco2mix_temps_reel`. Il ne valide sa position dans le topic
qu'après l'écriture : un relevé n'est jamais perdu, et les doublons possibles sont réglés en Silver.

**Mise à disposition** : les analystes interrogent les datamarts dans ClickHouse ; les partenaires
passent par l'API REST, qui limite les données selon leur profil.

## 6. Les choix techniques

| Besoin | Choix | Alternative écartée, et pourquoi |
|---|---|---|
| Stockage objet | **RustFS** (compatible S3, guide d'intégration officiel de Polaris) | MinIO : son projet communautaire n'est plus maintenu ; Ceph : trop lourd pour une seule machine |
| Format des tables | **Apache Iceberg** | Parquet seul : ni transactions, ni historique, ni évolution du schéma |
| Catalogue Iceberg | **Apache Polaris** (API REST d'Iceberg) | catalogue SQL de PyIceberg : pas de gestion des droits par rôle |
| Moteur SQL et entrepôt | **ClickHouse** | PostgreSQL : moins adapté aux agrégations sur des millions de lignes ; DuckDB : mono-utilisateur, sans gestion des droits |
| Transformations | **dbt** | scripts SQL à la main : ni tests, ni documentation, ni lignage |
| Flux temps réel | **Redpanda** (API Kafka) | Kafka : demande une JVM et plus de mémoire ; RabbitMQ : pas de relecture d'un topic |
| Orchestration | **Prefect** | Airflow : plus lourd (base, ordonnanceur, exécuteurs) pour une dizaine de flows |
| Catalogue de données | **OpenMetadata** | Apache Atlas : centré sur Hadoop ; DataHub : plus de composants et de mémoire |
| Supervision | **Prometheus, Alertmanager, Grafana** | Zabbix : moins adapté aux métriques des conteneurs et des services |
| Tableaux de bord des indicateurs | **Grafana**, déjà installé pour la supervision, avec le plugin ClickHouse | Metabase : un service de plus, avec sa base ; prévu en version 2 pour l'exploration libre par les analystes |

## 7. Le choix du catalogue de données

Le catalogue doit rendre chaque donnée trouvable et compréhensible (description, propriétaire,
source, fréquence, sensibilité, lignage), se connecter au lac et à l'entrepôt, et protéger l'accès
aux données personnelles.

| Critère | **OpenMetadata 2.1** (retenu) | DataHub | Apache Atlas |
|---|---|---|---|
| **Fonctionnalités** | recherche, lignage, glossaire, classification, propriétaires, propriétés personnalisées ; profilage et tests de qualité intégrés | recherche, lignage, glossaire, classification ; la qualité passe par des outils externes | lignage et classification ; interface vieillissante |
| **Connecteurs vers le stockage et la pile** | ClickHouse (et, à travers lui, les tables Iceberg de Polaris), S3 (RustFS), dbt, Kafka (Redpanda), PostgreSQL, Prefect | Iceberg REST en direct (Polaris), ClickHouse, dbt, Kafka, S3 | des « hooks » de l'écosystème Hadoop (Hive, HBase, Kafka) ; rien pour ClickHouse, dbt, Polaris ou Prefect, tout passerait par son API |
| **Ressources** | 3 conteneurs (serveur, Elasticsearch, PostgreSQL) : **5 Go de mémoire mesurés** ; les connecteurs tournent à la demande | Kafka, registre de schémas, Elasticsearch, MySQL, serveur et interface : la pile la plus lourde | HBase, Solr et Kafka, même en mode embarqué |
| **Droits d'accès** | rôles et politiques en open source, **conditionnés par les tags** (refuser le contenu d'une table marquée `Personnelle`) ; équipes | rôles et politiques en open source | délégués à Apache Ranger, un composant de plus |
| **Exploitabilité** | configuration versionnée (organisation, connecteurs en YAML) ; mise en place scriptée ; connecteurs lancés par Prefect, sans l'Airflow fourni | ingestion en recettes YAML ; exploitation de Kafka en plus | centré sur Hadoop, hors de notre pile |

**Choix : OpenMetadata.** Il couvre toute la pile avec le moins de composants, intègre le profilage
et la qualité des données, et ses politiques conditionnées par la sensibilité répondent directement
à la protection des données personnelles. Atlas est écarté : il suppose un écosystème Hadoop absent
du projet.

**Ce qu'il faut reconnaître** : DataHub est le concurrent sérieux, et il lit les tables Iceberg de
Polaris directement, alors qu'OpenMetadata n'a plus de connecteur Iceberg (il est absent des versions
1.13.4, 2.0 et 2.1) et passe par ClickHouse. Le lac reste couvert deux fois : par ClickHouse pour les tables, et par le
connecteur S3 pour le stockage lui-même. Le surcoût d'exploitation de DataHub (Kafka, registre de
schémas, deux bases de plus) n'est pas justifié pour une seule machine.

La mise en place et les droits du catalogue sont détaillés dans [acces.md](acces.md) (section 3.6).

