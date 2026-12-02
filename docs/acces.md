# Gouvernance des accès

Qui peut faire quoi sur la plateforme, pourquoi, et comment un accès s'ajoute, se modifie ou se
retire. Tous les droits sont écrits dans des scripts versionnés et rejouables : ce document les
décrit, les scripts en font foi.

## Sommaire

1. [Principes](#1-principes)
2. [Les groupes et leurs besoins](#2-les-groupes-et-leurs-besoins)
3. [Les droits par outil](#3-les-droits-par-outil)
4. [Les comptes individuels](#4-les-comptes-individuels)
5. [Données personnelles](#5-données-personnelles)
6. [Procédures de mise à jour](#6-procédures-de-mise-à-jour)
7. [Vérification](#7-vérification)
8. [Limites connues](#8-limites-connues)

## 1. Principes

- **Les droits sont donnés à des rôles (ou des groupes, des équipes), jamais à une personne.** Un
  compte reçoit un rôle ; changer les droits d'un groupe, c'est changer son rôle.
- **Moindre privilège** : chaque compte n'a que les droits de son usage. Les applications ont leur
  propre compte technique, distinct des comptes des personnes.
- **Aucun secret dans le dépôt** : les mots de passe et les clés sont dans `.env`, générés à
  l'installation (`docker/generer-env.py`), jamais affichés.
- **Aucun service ouvert sur le réseau** : tous les ports sont liés à `127.0.0.1`.
- **Des droits prouvés** : deux matrices d'accès rejouent les cas autorisés et refusés (section 7).

## 2. Les groupes et leurs besoins

| Groupe | Besoin | Ce qu'il obtient | Ce qui lui est refusé |
|---|---|---|---|
| **Administration** | installer, exploiter et dépanner la plateforme | les comptes administrateurs de chaque outil | — (comptes réservés, dans `.env`) |
| **Ingénierie des données** | documenter et faire évoluer les données | modification des métadonnées du catalogue (descriptions, tags, propriétaires) | la suppression d'entités du catalogue |
| **Analyse** | interroger et explorer les indicateurs | lecture des datamarts (SQL, tableaux de bord), lecture du catalogue, API en profil `analyste` | Silver, Gold, Bronze ; toute écriture ; le contenu des données personnelles dans le catalogue |
| **Partenaires** | obtenir les indicateurs de leur territoire | API en profil `partenaire` : agrégats mensuels et annuels | le détail journalier ; tout accès direct aux bases |
| **Applications** (comptes techniques) | faire tourner les traitements | un compte par usage, limité à ce traitement (section 3) | tout ce qui sort de leur usage |

## 3. Les droits par outil

### 3.1 Lac de données : catalogue Iceberg (Polaris)

Modèle de Polaris : privilèges → rôle de catalogue → rôle de principal → principal. Script :
`docker/polaris/create-access.sh`.

| Rôle de principal | Rôle de catalogue | Privilèges, sur le namespace `bronze` | Principal | Usage |
|---|---|---|---|---|
| `lecture_source` | `lecture_bronze` | lister ; lire les propriétés et les données | `clickhouse` | lecture du lac par l'entrepôt |
| `alimentation_source` | `ecriture_bronze` | lister ; créer des tables ; lire et écrire propriétés et données | `ingestion` | scripts de collecte |
| `maintenance_source` | `maintenance_bronze` | lister ; lire et écrire propriétés et données (sans créer de table) | `maintenance` | cycle de vie, effacement |
| (administrateur) | `catalog_admin` | gestion complète du catalogue | `root` | administration |

Aucun principal applicatif ne peut supprimer une table, créer un namespace, ni écrire hors de
`bronze`.

### 3.2 Lac de données : stockage (RustFS)

Script : `docker/rustfs/create-access.sh`.

| Groupe RustFS | Politique | Droits | Membres |
|---|---|---|---|
| `lecture-lac` | `lecture-lakehouse` | lister le bucket, lire les objets | `clickhouse-lecture` (entrepôt), `openmetadata-lecture` (catalogue) |

Les scripts de collecte n'ont pas de clé RustFS : Polaris leur fournit, table par table, des
identifiants temporaires limités au dossier de la table. La clé d'administration de RustFS ne sert
qu'à l'installation.

### 3.3 Entrepôt (ClickHouse)

Script : `docker/clickhouse/create-access.sh`.

| Rôle | Droits | Comptes |
|---|---|---|
| `transformation` | lire `polaris` (Bronze) ; créer, écrire et supprimer dans `silver`, `gold` et `marts` | `clickhouseDbt` (dbt) |
| `analyste` | lire les seuls datamarts (`marts`), des vues exécutées avec les droits de dbt | `clickhouseApi` (API), `clickhouseGrafana` (tableaux de bord), `clickhouseCeb` (analyste nominatif) |
| `catalogage` | lire les métadonnées système (bases, tables, colonnes) et les tables pour le profilage ; aucune écriture | `clickhouseOpenmetadata` (catalogue) |
| (administrateur) | tous les droits | `CLICKHOUSE_USER` de `.env` |

Le journal des requêtes (`system.query_log`), qui garde l'utilisateur et l'adresse IP de chaque
requête, n'est lisible que par l'administrateur.

### 3.4 Base de référence (PostgreSQL)

Script : `docker/postgres/create-referentiel.sh`. Aucun rôle ne peut se connecter aux bases
`polaris` et `postgres`, sauf l'administrateur.

| Rôle | Droits | Usage |
|---|---|---|
| `referentiel_import` | lire et écrire le référentiel (schéma `public`) | import du référentiel |
| `referentiel_lecture` | lire le référentiel | extraction vers le lac |
| `referentiel_catalogue` | lire le référentiel ; voir la **structure** du schéma `api`, sans son contenu | catalogue de données |
| `api_lecture` | lire les comptes (`api.utilisateur`) ; écrire la seule colonne `derniere_connexion` | API REST |
| (administrateur) | tous les droits ; seul à gérer les comptes de l'API | `POSTGRES_USER` de `.env` |

### 3.5 API REST

Authentification par identifiant et mot de passe (`POST /jeton`), puis jeton JWT valable
30 minutes. Comptes : `api.utilisateur`, mots de passe hachés (Argon2).

| Point de terminaison | Sans jeton | Profil `partenaire` | Profil `analyste` |
|---|---|---|---|
| `POST /jeton`, `GET /sante` | oui | oui | oui |
| `GET /regions` | non (401) | oui | oui |
| `GET /regions/{code}/couverture`, `GET /couverture/{annee}` | non (401) | oui | oui |
| `GET /regions/{code}/consommation` (détail journalier) | non (401) | **non (403)** | oui |

### 3.6 Catalogue de données (OpenMetadata)

Organisation : `docker/openmetadata/organisation.yml`, appliquée par la mise en place.

| Équipe | Rôles | Ce que permettent ses politiques |
|---|---|---|
| `IngenierieDonnees` | `DataSteward`, `IngenieurCatalogue` | rechercher, lire, modifier descriptions, tags et propriétaires ; **pas de suppression** (`SansSuppression`) |
| `Analyse` | `DataConsumer`, `AnalysteRestreint` | rechercher et lire ; **aucune modification** (`LectureSeule`) ; **ni échantillons ni profil des tables marquées `Sensibilite.Personnelle`** (`SansDonneesPersonnelles`) |
| (robot) | `IngestionBotRole` | `ingestion-bot`, utilisé par les connecteurs |
| (administrateur) | administrateur | `admin@open-metadata.org` |

C'est le droit d'accès à **l'index de recherche** : un analyste trouve une table personnelle par la
recherche, et voit qu'elle existe, sans en voir les valeurs.

### 3.7 Tableaux de bord (Grafana)

| Rôle Grafana | Droits | Comptes |
|---|---|---|
| `Viewer` | voir les tableaux de bord, sans les modifier | `analyste.demo` (créé par `docker/monitoring/grafana/creer-comptes.sh`) |
| `Admin` | tout | `GRAFANA_ADMIN_USER` de `.env` |

La source ClickHouse de Grafana utilise `clickhouseGrafana` (rôle `analyste`) : les tableaux ne
voient que les datamarts.

### 3.8 Services sans authentification

Redpanda et sa console, Prefect, Prometheus, Alertmanager, Mailpit et le Pushgateway n'ont pas
d'authentification. Ils ne sont joignables que depuis la machine elle-même (`127.0.0.1`), et ne
contiennent aucune donnée personnelle (section 8).

## 4. Les comptes individuels

| Compte | Personne ou usage | Outil | Rôle |
|---|---|---|---|
| `clickhouseCeb` | analyste (compte nominatif) | ClickHouse | `analyste` |
| `analyste.demo` | analyste de démonstration | API, OpenMetadata, Grafana | profil `analyste` ; équipe `Analyse` ; `Viewer` |
| `partenaire.demo` | partenaire de démonstration | API | profil `partenaire` |
| `ingenieur.demo` | ingénieur de démonstration | OpenMetadata | équipe `IngenierieDonnees` |
| comptes administrateurs | administration | chacun des outils | administrateur |
| comptes techniques | applications | section 3 | un rôle par usage |

Les mots de passe des comptes de démonstration sont dans `.env`. Un compte réel de l'API se crée
avec une commande qui demande le mot de passe sans l'afficher (section 6).

## 5. Données personnelles

La seule donnée personnelle de la plateforme est la table des comptes de l'API
(`api.utilisateur`). Les droits qui la protègent :

| Qui | Accès |
|---|---|
| l'API (`api_lecture`) | lecture du compte au moment de la connexion ; écriture de la seule date de connexion |
| l'administrateur PostgreSQL | gestion des comptes (création, désactivation, suppression) |
| le catalogue (`referentiel_catalogue`) | la structure de la table, jamais son contenu |
| l'équipe `Analyse` dans le catalogue | la table et ses descriptions, sans échantillons ni profil |
| tous les autres rôles | aucun accès |

Le registre des traitements et la procédure de tri sont dans [docs/rgpd/](rgpd/).

## 6. Procédures de mise à jour

Chaque script de droits est rejouable : le modifier, le relancer, puis lancer les matrices
(section 7). Une modification de droits passe par une pull request, comme le code.

### 6.1 Ajouter un analyste

1. **ClickHouse** : ajouter dans `docker/clickhouse/create-access.sh` un utilisateur avec le rôle
   `analyste` (sur le modèle de `clickhouseCeb`), son mot de passe dans `.env`, puis :
   `docker compose exec clickhouse bash /docker-entrypoint-initdb.d/02-create-access.sh`.
2. **Catalogue** : ajouter le compte dans `docker/openmetadata/organisation.yml`, équipe `Analyse`,
   puis relancer la mise en place
   (`uv run python -m transition_energetique_regionale.catalogue_donnees.mise_en_place`).
3. **Tableaux de bord** : créer le compte dans Grafana (Administration → Utilisateurs), rôle
   `Viewer`.
4. **API**, s'il en a besoin :
   `uv run python -m transition_energetique_regionale.api.comptes ajouter <identifiant> analyste`.

### 6.2 Ajouter un partenaire

`uv run python -m transition_energetique_regionale.api.comptes ajouter <identifiant> partenaire`
(le mot de passe est demandé sans être affiché). Aucun autre accès.

### 6.3 Retirer un accès (départ d'une personne)

| Outil | Action |
|---|---|
| ClickHouse | retirer l'utilisateur de `create-access.sh`, puis `DROP USER <nom>` (administrateur) |
| API | `uv run python -m transition_energetique_regionale.api.comptes supprimer <identifiant>` |
| Catalogue | retirer le compte de `organisation.yml`, puis le supprimer dans l'interface (Settings → Users) |
| Grafana | Administration → Utilisateurs → supprimer |

Les comptes de l'API inactifs depuis 12 mois sont aussi désactivés automatiquement, puis supprimés
3 mois après (flow `pipeline-rgpd`).

### 6.4 Modifier les droits d'un groupe

Modifier le rôle dans son script (`create-access.sh` de l'outil, ou `organisation.yml` pour le
catalogue), le relancer, puis ajouter à la matrice d'accès le cas qui prouve le changement. Tous
les comptes du groupe en bénéficient : aucun compte n'est modifié un par un.

### 6.5 Ajouter une application

Créer un compte technique dédié, avec un rôle limité à son usage (sur le modèle de
`clickhouseGrafana` ou du principal `maintenance`), et ses secrets dans `.env.example` (valeur
d'exemple) et `.env` (valeur générée). Jamais de réutilisation du compte d'une autre application.

### 6.6 Renouveler un secret

| Secret | Procédure |
|---|---|
| mot de passe ClickHouse ou PostgreSQL | changer la valeur dans `.env`, recréer le conteneur, rejouer le script de droits |
| principal Polaris | `POST /api/management/v1/principals/<nom>/rotate` (administrateur), puis reporter le nouveau secret dans `.env` |
| clé RustFS d'un lecteur | changer la valeur dans `.env`, puis `docker compose up -d --force-recreate rustfs-setup` |
| clé de signature des jetons de l'API | changer `API_CLE_JETON` dans `.env` : tous les jetons en cours deviennent invalides |

### 6.7 Revue annuelle

Une fois par an, l'administration relit la liste des comptes de chaque outil (section 4), supprime
ceux qui n'ont plus de titulaire, et relance les deux matrices d'accès.

## 7. Vérification

| Contrôle | Commande | Cas |
|---|---|---|
| Droits dans ClickHouse | `docker compose exec clickhouse bash /scripts/tester-acces.sh` | 16 |
| Droits sur les sources (Polaris, RustFS, ClickHouse, PostgreSQL) | `bash docker/tester-acces-sources.sh` | 28 |
| Profils de l'API (401, 403) | `uv run pytest tests/test_api.py` | — |
| Droits du catalogue (lecture seule, données personnelles) | `uv run pytest tests/test_catalogue_donnees.py` | — |

Chaque matrice joue chaque cas avec le compte concerné, et compare le résultat obtenu (autorisé ou
refusé) au résultat attendu.

## 8. Limites connues

- **Polaris ne sépare pas « écrire » et « réécrire l'historique »** : le privilège qui permet
  d'écrire des fichiers (`TABLE_WRITE_DATA`) permet aussi d'expirer des snapshots. Le principal
  `ingestion` le peut donc, comme `maintenance` ; la séparation entre les deux est
  organisationnelle.
- **Les services sans authentification** (section 3.8) reposent sur leur seule exposition locale.
  Une installation partagée sur un réseau demanderait leur authentification (SASL pour Redpanda,
  authentification de Prefect) ou un proxy authentifiant.
- **Les comptes nominatifs sont gérés à la main**, dans chaque outil, sans annuaire commun. Un
  annuaire (LDAP ou fournisseur d'identité OIDC) centraliserait les arrivées et les départs.
