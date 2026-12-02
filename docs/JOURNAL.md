# Journal de bord

Suivi d'avancement du projet, tenu au fil de l'eau. Sert à reprendre le
fil d'une session à l'autre et de matière brute pour préparer la
soutenance (difficultés rencontrées, décisions prises et pourquoi).

## Format d'une entrée

```
## AAAA-MM-JJ

**Objectif du jour** :
**Fait** :
**Bloqué sur / décisions prises** :
**Prochaine étape** :
```

---

------------------------------------------------------------------------------
## 2026-09-26

**Objectif du jour** : démarrer concrètement la mise en place du projet.

**Fait** :
- Liste des outils à installer et ordre de construction du projet
  (feuille de route) définis.
- Création de ce journal.
- Identifié un point à garder en tête : travail sur deux machines
  (portable Linux natif en formation, PC fixe Windows + WSL2 en perso) —
  le repo Git est le seul lien entre les deux, les volumes Docker
  (RustFS, ClickHouse) restent locaux à chaque machine et sont
  reconstruits via le pipeline (d'où l'importance d'un chargement
  idempotent).
- Outils système vérifiés/mis à jour sur le PC fixe (WSL2) :
  - Docker mis à jour 29.0.2 → 29.8.1, Docker Compose en v2.39.1
    (intégration Docker Desktop/WSL2).
  - Python 3.12.3 déjà présent, suffisant (minimum requis : 3.11+).
  - `uv` 0.12.19 installé (absent auparavant).

**Bloqué sur / décisions prises** : aucune décision d'architecture
nouvelle — celles-ci (RustFS, Apache Polaris) avaient déjà été actées lors
des sessions précédentes.

**Prochaine étape** : vérifier/installer les mêmes outils sur le portable
Linux (formation) pour garder les deux machines alignées, puis initialiser
la structure du repo (étape 1 de la feuille de route).

------------------------------------------------------------------------------
## 2026-09-27

**Objectif du jour** : faire le ménage dans Docker et initialiser le projet
Python.

**Fait** :
- Suppression des restes d'un ancien projet : 4 volumes et 7 images 
  qui vont entrer en conflit avec ceux nécéssaires au projet. 
- Découverte de **deux moteurs Docker en parallèle** sur le PC fixe : le
  Docker Engine natif installé via apt dans WSL2 (contexte `default`) et
  celui de Docker Desktop (contexte `desktop-linux`). Le nettoyage a dû être
  refait dans l'interface de Docker Desktop (après redémarrage de l'app),
  car ce moteur n'est pas joignable depuis WSL2.
- Initialisation du projet avec `uv` (src layout :
  `src/transition_energetique_regionale/`, tests dans `tests/` à la
  racine), premier smoke test pytest qui vérifie que le paquet s'importe.
- Installation de l'extension VS Code Conventional Commits (vivaxy).

**Bloqué sur / décisions prises** :
- Choisir un seul moteur Docker pour le projet — **toujours ouvert**.
  Recommandation : garder Docker Desktop avec intégration WSL2 et
  désinstaller le `docker-ce` natif.

**Prochaine étape** : mettre en place la validation des messages de commit
et la CI.

------------------------------------------------------------------------------
## 2026-09-28

**Objectif du jour** : outillage Git (commits conventionnels, branches) et
première CI GitHub Actions.

**Fait** :
- **commitizen** configuré dans `pyproject.toml` (`version_provider = "uv"`,
  `pep440`, tags `v$version`, changelog automatique au bump, version
  majeure bloquée à 0) et branché en hook `commit-msg` via **pre-commit**
  (`.pre-commit-config.yaml`, commitizen v4.19.0). Les messages non
  conformes sont refusés au moment du commit.
- Gitmoji adopté, placé après le type (`build: :tada: …`) pour rester
  compatible avec la règle de commitizen.
- Locale `en_US.UTF-8` générée dans WSL2 : VS Code l'impose pour lancer
  Git, son absence provoquait un avertissement.
- Authentification GitHub corrigée : le fine-grained token de `gh` n'avait
  pas accès en écriture au dépôt (erreur 403 au push). Reconnexion via
  `gh auth login` avec le scope `workflow`.
- Modèle de branches : `main` (stable) / `develop` (intégration) /
  `feature/*`.
- CI GitHub Actions (`.github/workflows/ci.yml`) : checkout, `setup-uv`,
  `uv sync --locked`, `uv run pytest`. **Verte**, PR #1 fusionnée dans
  `develop`.
- Portable Linux aligné : clone du dépôt, `uv`, `uv sync`, smoke test OK,
  hook commitizen actif, fine-grained token dédié au portable.
- Fine-grained token du PC complété (permissions Pull requests et Actions) :
  un jeton par machine, limité à ce dépôt.
- **Décision : moteur Docker natif uniquement, Docker Desktop désinstallé.**
  Raisons : même configuration que le portable (moteur natif), plus léger,
  et fin des conflits. L'intégration WSL2 de Docker Desktop masquait le
  plugin `compose` installé par apt et prenait la place du socket
  `/var/run/docker.sock`. Après désinstallation : ligne `credsStore`
  retirée de `~/.docker/config.json`, contexte `desktop-linux` supprimé,
  liens de plugins morts supprimés, socket recréé.
- Pour remplacer l'interface de Docker Desktop : extension Container Tools
  de VS Code.

**Difficultés rencontrées** :
- Extension Conventional Commits : le réglage `lineBreak` est transformé en
  expression régulière sans échappement. Avec `|`, un retour à la ligne
  était inséré entre chaque caractère du message. Solution : `\n`.
- Premier run CI en échec : `astral-sh/setup-uv` ne publie pas de tag de
  version majeure flottant (`@v10` introuvable), contrairement à
  `actions/checkout@v7`. Épinglé en version complète `@v10.2.0`.

**Prochaine étape** : étape 2 de la feuille de route, RustFS + Polaris dans
un premier `docker-compose.yml`, sur une branche `feature/…` créée depuis
`develop`.

------------------------------------------------------------------------------
## 2026-09-28 (suite)

**Objectif du jour** : étape 2 de la feuille de route, stockage RustFS et
catalogue Polaris dans un premier `docker-compose.yml`.

**Fait** :
- Branche `feature/rustfs-polaris` créée depuis `develop`.
- `docker-compose.yml` construit à partir des exemples officiels de Polaris
  (sources et licence Apache 2.0 citées en en-tête), puis adapté :
  - versions figées : RustFS 1.0.0, Polaris 1.8.0, outil d'administration
    Polaris 1.8.0, Postgres 18.6 ;
  - volumes persistants pour RustFS et Postgres ;
  - identifiants dans un `.env` non versionné, `.env.example` versionné ;
  - port de débogage Java retiré, pas de port Postgres publié ;
  - noms propres au projet : bucket `transition-energetique-regionale`,
    catalogue `ter_catalog`.
- Scripts d'initialisation du catalogue dans `docker/polaris/` : obtention
  du jeton OAuth, création du catalogue, ajout des droits.
- **Persistance de Polaris dans Postgres** (mode `relational-jdbc`) : service
  `postgres`, service ponctuel `polaris-bootstrap` qui initialise le royaume
  `POLARIS`, schéma `polaris_schema` créé au premier démarrage
  (`docker/postgres/create-polaris-schema.sql`).
- `create-catalog.sh` rendu idempotent : il vérifie si le catalogue existe
  (`GET`) avant de le créer. 200 → création sautée, 404 → création, autre
  code → erreur.
- Validation : bucket visible dans la console RustFS, jeton obtenu depuis
  l'hôte, catalogue listé, namespace `test` créé puis retrouvé après un
  `docker compose down` / `up -d`.
- `jq` installé pour lire les réponses de l'API.

**Difficultés rencontrées** :
- **Chemins de montage** : l'exemple officiel monte `../assets/polaris`, un
  chemin relatif à l'arborescence du dépôt Polaris. Chez moi, Docker a créé
  un dossier vide (appartenant à root) en dehors du projet, et le script
  était introuvable dans le conteneur. Solution : scripts copiés dans
  `docker/polaris/`. Retenu : `hôte:conteneur`, et une commande exécutée
  dans le conteneur ne voit que les chemins du conteneur.
- **Volumes mal placés** : le volume RustFS était monté sur un autre
  dossier que celui où RustFS écrit (`RUSTFS_VOLUMES=/data`), donc rien
  n'était conservé. Même piège évité pour Postgres 18, dont les données
  sont sous `/var/lib/postgresql/18/docker` : volume monté sur
  `/var/lib/postgresql` (vérifié avec `docker image inspect`).
- **Console RustFS** : elle est sous `/rustfs/console/`, la racine du port
  9001 renvoie une erreur 403.
- **Polaris en mémoire** : un redémarrage effaçait le catalogue et
  régénérait la clé de signature des jetons (erreur 401 « Failed to verify
  the token »). D'où la persistance Postgres.
- **Secret visible dans les logs** : l'outil d'administration affiche sa
  ligne de commande complète, donc le secret admin passé via
  `--credential`. Solution : option `--credentials-file`, avec un fichier
  généré par Compose (`configs`) à partir du `.env`, qui n'existe jamais
  sur le disque du projet. Secret admin changé ensuite.
- **Priorité des variables** : des variables exportées dans le shell
  (`set -a; source .env`) l'emportent sur le `.env` pour Compose. Le
  bootstrap avait utilisé l'ancien secret resté dans le terminal. Retenu :
  charger le `.env` dans un sous-shell, `( set -a; source .env; set +a; … )`.
- **Redémarrage avec Postgres** : `polaris-setup` échouait (code 22 de
  `curl`) car le catalogue existait déjà. Le bootstrap, lui, était déjà
  idempotent (« already bootstrapped; skipping »).

**Décisions prises** :
- Persistance de Polaris dans Postgres dès maintenant, avant toute
  ingestion de vraies données.
- Identifiants passés par fichier plutôt qu'en argument de commande quand
  un outil affiche ses arguments dans les logs.

**Points en suspens** :
- Clé de signature des jetons Polaris régénérée à chaque redémarrage : les
  jetons en cours deviennent invalides (sans impact pour les clients qui
  redemandent un jeton automatiquement, comme PyIceberg).
- Barre de progression du `curl` des droits dans les logs de
  `polaris-setup` (ajouter `-s`).

**Prochaine étape** : commit et PR de `feature/rustfs-polaris` vers
`develop`, puis étape 3 : premier script d'ingestion Open-Meteo avec
PyIceberg.

------------------------------------------------------------------------------
## 2026-10-06

**Objectif du jour** : finir d'installer les outils en ligne de commande
avant de passer à l'ingestion.

**Fait** :
- PR #2 (stockage et catalogue) fusionnée dans `develop`.
- **AWS CLI v2** installée avec l'installateur officiel (le paquet apt
  `awscli` est l'ancienne version 1), et un profil `rustfs` :
  identifiants RustFS, `endpoint_url` sur `http://localhost:9000`,
  `s3.addressing_style` en `path`. Vérifié avec
  `aws --profile rustfs s3 ls` : le bucket est bien retrouvé dans le
  volume.
- **DuckDB 1.5.6** installé.
- Client `rc` de RustFS écarté (redondant avec AWS CLI, version 0.1.x).
- `clickhouse-client` non installé en local : j'utiliserai celui de
  l'image du serveur, toujours à la même version.

**Difficultés rencontrées** :
- **Configuration AWS sur le disque Windows** : `~/.aws` était un lien
  vers le dossier Windows de mon profil, créé par un outil installé
  auparavant. La configuration, clé secrète comprise, s'est donc
  retrouvée côté Windows, où les droits Linux ne s'appliquent pas (tous
  les fichiers y apparaissent en `777`). Remplacé par un vrai dossier
  Linux (droits `700` pour le dossier, `600` pour les fichiers), et
  copie Windows supprimée.

**Prochaine étape** : clarifier les sources de données avant d'écrire le
premier script d'ingestion.

------------------------------------------------------------------------------
## 2026-10-07

**Objectif du jour** : choisir précisément les données à utiliser et
remettre à plat la documentation.

**Fait** :
- Documentation réorganisée : `docs/` contient le journal et la feuille
  de route (PR #3 fusionnée dans `develop`).
- README revu : moins détaillé, sans les éléments qui n'existent pas
  encore (nombre de tests, tables, résultats chiffrés), avec Polaris et
  PostgreSQL dans la stack, les tests et la CI formulés comme une cible,
  et des sources citées pour chaque explication. Schéma d'architecture
  retiré pour l'instant : je préfère une image à un schéma en texte.
- Sources de données choisies et vérifiées directement sur les API des
  portails.

**Décisions prises** :
- **Granularité régionale, sans codes IRIS** : les 12 régions
  métropolitaines couvertes par éCO2mix (la Corse n'y figure pas).
  Partir de données déjà publiées par région évite la correspondance
  IRIS → région, les changements de codes géographiques dans le temps et
  le masquage des petites zones pour secret statistique.
- **Sources** :
  - éCO2mix régional consolidé et définitif (ODRE) : consommation et
    production par filière, au pas de 30 minutes, depuis 2013. Il fournit
    aussi les taux de couverture et de charge calculés par RTE, qui
    serviront de référence pour tester mes propres calculs ;
  - registre national des installations de production (ODRE) :
    puissance installée par filière et par commune.
- **Météo par région** : Open-Meteo raisonne par points, pas par zones.
  Un point par département, puis une moyenne régionale pondérée selon ce
  que chaque variable explique : température → population, vent à
  100 m → puissance éolienne installée, rayonnement → puissance solaire
  installée, précipitations et neige (en cumuls) → puissance hydraulique
  installée.
- **DJU** : méthode « météo », base 18 °C, calculés par département puis
  agrégés par région. La méthode COSTIC est gardée pour une version
  ultérieure.
- **Hydraulique** : analysée au mois ou à la saison, car les barrages
  sont pilotés selon la demande et la pluie agit avec un décalage.
  **Bioénergies** : filières pilotables, sans indicateur météo. Hypothèse
  à tester : la cogénération suivrait les DJU.
- Terme retenu : « hydraulique », comme dans les données (éCO2mix et
  registre).

**Difficultés rencontrées** :
- Le portail Enedis propose des centaines de jeux de données : il a été
  plus efficace de partir de la question (comparer des régions) que des
  données disponibles.
- Faire correspondre les codes IRIS et les points météo n'était pas
  possible simplement : la granularité régionale et la pondération par
  département règlent les deux problèmes.

**Prochaine étape** : étape 3, table de référence des départements et
premier script d'ingestion Open-Meteo.

------------------------------------------------------------------------------
## 2026-11-02

**Objectif du jour** : organiser l'étape 3 et valider l'écriture d'une table
Iceberg depuis Python.

**Fait** :
- Étape 3 découpée : test d'écriture, table de référence des départements,
  puis ingestion Open-Meteo, d'abord sur un petit périmètre.
- `pyiceberg` et `python-dotenv` ajoutés au projet.
- **Test d'écriture de bout en bout réussi**, avec un script jetable :
  connexion à Polaris, création du namespace `bronze`, écriture de 3 lignes
  dans une table de test, relecture, puis purge de la table. Les fichiers de
  données et de métadonnées sont apparus dans le bucket, puis ont disparu
  après la purge.
- Lecture de la structure d'une table Iceberg dans le bucket : fichiers
  Parquet (`data/`), versions de la table (`metadata.json`), snapshots et
  manifests (`.avro`).

**Décisions prises** :
- **Connexion à Polaris en tant que catalogue REST** : PyIceberg ne connaît
  pas Polaris en tant que tel, seulement le protocole REST d'Iceberg.
- **Pas de clés RustFS côté client** : les identifiants Polaris suffisent,
  Polaris fournit l'accès au stockage (`vended-credentials`, comportement par
  défaut de PyIceberg).
- **Point météo de chaque département** : centre géographique, approché par
  la moyenne des centres des communes. L'API Géo ne donne ni centre ni
  population au niveau du département, ces deux valeurs sont donc agrégées à
  partir des communes.
- La chaîne sera d'abord validée sur **2 ans de données, 2024 et 2025**, avant
  de lancer l'historique complet : ce sont les deux dernières années complètes
  et en « données définitives » d'éCO2mix. Côté Open-Meteo, cela représente
  environ 4 900 appels, à étaler sur plus d'une heure.

**Difficultés rencontrées** :
- **Limites de l'offre gratuite d'Open-Meteo** : 600 appels par minute, 5 000
  par heure, 10 000 par jour et 300 000 par mois. Une requête de plus de
  2 semaines compte pour plusieurs appels : l'historique complet représente
  environ 33 500 appels pour 94 départements, soit au moins 4 jours de
  téléchargement. Il faudra découper par année, gérer les réessais (l'API
  renvoie parfois une erreur 503) et permettre la reprise.
- **Documentation** : rien sur « Polaris » dans la documentation de
  PyIceberg, il faut chercher « REST Catalog ».
- **Trou dans des données « définitives »** : dans l'export éCO2mix téléchargé
  en octobre, Auvergne-Rhône-Alpes s'arrête le 16 février 2025, soit 15 270
  lignes manquantes. Le 7 octobre, la source annonçait le même nombre de lignes
  que ce fichier (2 859 546). Elle en compte aujourd'hui 2 874 816, avec une
  année 2025 complète pour cette région : le trou était donc très probablement
  dans la source, corrigé depuis. Seuls les nombres de lignes ont été comparés.
  Conséquences :
  - export à retélécharger avant l'étape 7 ;
  - test de complétude à prévoir dans dbt : 17 520 lignes par région et par an,
    17 568 pour une année bissextile ;
  - chargement incrémental à concevoir pour pouvoir recharger des périodes
    passées, et pas seulement les nouvelles dates.

**Références** :
- [PyIceberg, configuration du catalogue REST](https://py.iceberg.apache.org/configuration/#rest-catalog)
- [PyIceberg, API Python (namespaces, tables, écriture, lecture)](https://py.iceberg.apache.org/api/)
- [Open-Meteo, limites et décompte des appels](https://open-meteo.com/en/pricing)
- [API Géo](https://geo.api.gouv.fr/)

**Prochaine étape** : table de référence `bronze.ref_departements`, puis
ingestion Open-Meteo sur un département et un mois.

------------------------------------------------------------------------------
## 2026-11-03

**Objectif du jour** : table de référence des départements et première
ingestion Open-Meteo.

**Fait** :
- **Table `bronze.ref_departements`** : 94 départements, avec leur région,
  leur centre (moyenne des centres des communes) et leur population, à partir
  de l'API Géo. Contrôlée sur le nombre de lignes et les valeurs du Nord, de
  Paris et de l'Isère. Colonne `date_extraction` ajoutée par évolution de
  schéma Iceberg, sans recréer la table.
- **Table `bronze.meteo_horaire`** : ingestion d'Open-Meteo sur un département
  et un mois (Nord, janvier 2024), soit 744 lignes, sans valeur vide,
  partitionnées par mois. Horodatages en UTC. Six variables : température à
  2 m, vent à 100 m (en m/s), rayonnement, précipitations, chutes de neige et
  épaisseur de neige.
- Contrôle du nombre de lignes avant écriture : départements × jours × 24.
- Tests unitaires (42) sans réseau ni Docker, exécutés aussi en CI : calculs,
  appels API simulés, schémas, contrôles avant écriture, partitionnement.

**Décisions prises** :
- **`requests` et JSON** plutôt que le client `openmeteo-requests` : lecture
  des variables par leur nom et non par leur position, tests plus simples, gain
  de performance négligeable ici. Pas d'asynchrone : la contrainte est la
  limite d'appels de l'API, pas la vitesse.
- **Pas de cache de requêtes** : la table Iceberg joue ce rôle, et un cache
  pourrait masquer des données corrigées à la source.
- **Fuseau `GMT`** pour Open-Meteo. Avec un fuseau local, l'API applique un
  décalage fixe calculé au moment de la requête, sans tenir compte des
  changements d'heure de la période demandée. Le résultat serait décalé d'une
  heure sur une partie de l'année.

**Difficultés rencontrées** :
- **Changements d'heure dans éCO2mix** : la source compte toujours 48 lignes
  par jour local, alors que ces journées durent 23 ou 25 heures. Observé sur
  les Hauts-de-France en 2024 :
  - le 31 mars, l'heure locale 02:00-02:30, qui n'existe pas, est présente et
    reprend les instants et les valeurs de 03:00-03:30 : 2 doublons ;
  - le 27 octobre, les relevés de 00:00 et 00:30 UTC sont absents : 2 demi-heures
    manquantes.

  Sur une année complète, doublons et trou se compensent : le nombre de lignes
  est juste alors que les données ne le sont pas. Sur la colonne `date`, le
  comptage ne détecte jamais rien. À confirmer sur toutes les régions et années.
  Conséquences pour Silver : filtrer et joindre uniquement sur `date_heure`,
  dédoublonner, et tester l'unicité et la continuité, en plus du comptage.
- **Écriture partitionnée** : le calcul des partitions demande le composant
  `pyiceberg-core`, à installer en plus.
- **Purge refusée par Polaris** : `purge_table` est désactivée par défaut
  (`DROP_WITH_PURGE_ENABLED`), et `drop_table` ne supprime pas les fichiers.
- **Anciens fichiers Parquet** : un `overwrite` ne supprime rien physiquement.
  Les fichiers restent accessibles par les anciens snapshots, c'est le principe
  du time travel. Ils ne doivent pas être supprimés à la main.
- **Données modélisées** : Open-Meteo peut indiquer de la neige par 7 °C au sol
  (0,14 cm le 1er janvier 2024 dans le Nord). Valeur conservée en Bronze, à
  contrôler en Silver.

**Références** :
- [Open-Meteo, API météo historique](https://open-meteo.com/en/docs/historical-weather-api)
- [PyIceberg, évolution du partitionnement](https://py.iceberg.apache.org/api/#partition-evolution)

**Suite de la journée** : passage aux 94 départements et aux 2 années.

**Fait** :
- **`bronze.meteo_horaire` chargée sur 2024 et 2025** : 1 649 136 lignes,
  24 partitions, 94 départements avec 17 544 heures chacun, sans doublon ni
  valeur vide.
- Écriture par mois, tous départements confondus : chaque lot remplace
  uniquement son mois, et n'est écrit que lorsque les 94 départements sont
  récupérés.
- Réessais automatiques en cas de limite d'appels ou d'erreur serveur, pause
  d'une seconde entre les appels, et reprise qui saute les mois déjà complets.
- Comportement vérifié sur une table Iceberg jetable (écriture, relance sans
  appel à l'API, panne, reprise), puis en conditions réelles.

**Décisions prises** :
- **Un lot = un mois** : le lot correspond à une partition, une panne coûte au
  plus un mois, et l'écriture par département aurait créé 2 256 commits et
  autant de petits fichiers.

**Difficultés rencontrées** :
- **Expiration des identifiants après une heure** : le téléchargement s'est
  arrêté en septembre 2025 sur une erreur `ACCESS_DENIED`. Les identifiants S3
  temporaires fournis par Polaris sont valables 60 minutes, et la table n'était
  ouverte qu'une fois au démarrage. Les 20 premiers mois étaient intacts, et la
  reprise a terminé les 4 derniers. Correction : rouvrir la table avant chaque
  écriture. Un test simulé ne pouvait pas le montrer : le bug n'apparaît
  qu'après une heure d'exécution réelle.
- **Durée sous-estimée** : un mois prend près de 3 minutes, soit environ
  70 minutes pour 2 ans.
- **Table neuve** : `inspect.partitions()` lève une erreur tant que la table
  n'a jamais été écrite. Découvert en testant sur une vraie table.
- **Filtre d'écriture** : un filtre couvrant toute la période aurait effacé les
  mois précédents à chaque écriture. Détecté avant le lancement.

**Limites à garder en tête** :
- **Montagne mal représentée** : un point par département reste bas, 827 m pour
  les Hautes-Alpes, et 1 303 m au plus haut (Cantal).
- **532 lignes de neige avec plus de 5 °C** (0,03 %), à contrôler en Silver.
- **DuckDB affiche les horodatages dans le fuseau local** : les données sont bien
  en UTC, mais les calculs d'heure doivent préciser le fuseau.

**Prochaine étape** : étape 4, ajouter ClickHouse et lire les tables Iceberg.

------------------------------------------------------------------------------
## 2026-11-04

**Objectif du jour** : étape 4, ajouter ClickHouse et lui faire lire les tables
Iceberg.

**Fait** :
- **Service `clickhouse`** dans le compose (version 26.8.36.3, LTS) : volume
  persistant, identifiants dans le `.env`, healthcheck sur `/ping`.
- **Base `polaris`** créée au premier démarrage par un script d'initialisation,
  avec le moteur `DataLakeCatalog`. ClickHouse voit les tables du catalogue sans
  import : 94 départements et 1 649 136 lignes de météo.
- Jointure validée entre la météo et les départements : température de janvier
  2024 pondérée par la population, 3,89 °C pour l'Île-de-France.
- **Time travel validé dans ClickHouse** (`iceberg_snapshot_id` et
  `iceberg_timestamp_ms`), en lecture d'un ancien snapshot.
- Connexion conservée après un `docker compose down` puis `up -d`.

**Décisions prises** :
- **Clés RustFS configurées dans ClickHouse** (`vended_credentials = 0`) : avec
  les identifiants fournis par Polaris, la lecture échoue en 404. Cause probable,
  non prouvée : l'endpoint `localhost:9000` transmis aux clients, qui ne désigne
  pas RustFS depuis un conteneur.
- **Seul le port HTTP 8123 est publié** : le port natif 9000 de ClickHouse reste
  interne, RustFS occupe déjà ce port sur la machine.

**Difficultés rencontrées** :
- **Script d'initialisation** : SQL placé directement dans un fichier `.sh`, donc
  exécuté par bash (`SET: command not found`). Le SQL doit être transmis à
  `clickhouse-client`. Le script ne s'exécute que si le volume est vide : après
  un échec, il faut supprimer le volume pour le relancer.
- **Clés stockées dans la base** : si une clé change, il faudra supprimer et
  recréer la base `polaris`.
- **Syntaxe des tables** : le nom complet s'écrit entre backticks,
  `` polaris.`bronze.meteo_horaire` ``.

**Références** :
- [ClickHouse, guide du catalogue Polaris](https://github.com/ClickHouse/ClickHouse/blob/fb4661a3478a/docs/guides/use-cases/data-warehousing/polaris-catalog.mdx)
- [ClickHouse, moteur de base DataLakeCatalog](https://github.com/ClickHouse/ClickHouse/blob/master/docs/reference/engines/database-engines/datalake.mdx)

**Prochaine étape** : étape 5, squelette dbt avec un premier modèle Silver.

------------------------------------------------------------------------------
## 2026-11-04 (suite)

**Objectif du jour** : étape 5, squelette dbt avec un premier modèle Silver.

**Fait** :
- **Projet dbt** dans `dbt/`, avec `dbt-core` 1.12.6 et `dbt-clickhouse` 1.10.3.
  Les identifiants du profil viennent des variables d'environnement.
- **Sources** déclarées sur les tables Iceberg vues par ClickHouse.
- **Modèle `silver.silver_meteo_horaire`** : 1 649 136 lignes dans une table
  MergeTree, triée par département et heure, partitionnée par mois.
- **21 tests dbt** : valeurs vides sur toutes les colonnes et sur la source,
  unicité du référentiel et du couple département/heure, relation avec le
  référentiel, complétude de chaque mois, plages de valeurs plausibles.

**Décisions prises** :
- **Base `silver` plutôt que `default_silver`** : surcharge de la macro
  `generate_schema_name`. Le préfixe de dbt sert à séparer les développeurs d'une
  équipe, inutile ici, et les noms suivent l'architecture médaillon.
- **`date_extraction` conservée en Silver** : peu coûteuse, utile pour la
  traçabilité et le contrôle de fraîcheur.

**Difficultés rencontrées** :
- **Nom de table avec un point** : `bronze.meteo_horaire` est un seul nom côté
  ClickHouse. La source doit l'indiquer dans `identifier`, avec `quoting`, pour
  qu'il soit mis entre backticks.
- **Colonnes nullable** : les colonnes Iceberg sont nullable, et ClickHouse les
  refuse dans une clé de tri ou de partition. `assumeNotNull` règle le problème,
  mais remplace une valeur vide sans le signaler : d'où les tests `not_null` sur
  la source elle-même.
- **Modèle vide** : un fichier non enregistré donne `Nothing to do`, sans erreur.
- **`.env`** : dbt le charge seul, en remontant depuis le dossier courant. Une
  variable déjà présente dans le terminal reste prioritaire.
- **Extension VS Code** : elle utilise son propre moteur et ne voit pas ces
  variables, d'où une erreur dans l'éditeur alors que la ligne de commande
  fonctionne.

**Limite** : les tests dbt ne tournent pas encore en CI, car ils ont besoin du
stack complet.

**Prochaine étape** : étape 6, orchestration avec Prefect.

------------------------------------------------------------------------------
## 2026-11-04 (fin de journée)

**Objectif du jour** : étape 6, orchestration avec Prefect.

**Fait** :
- **Serveur Prefect** dans le compose (version 3.9.1), avec son volume et son
  interface sur le port 4200.
- **Flow `pipeline-meteo`** : ingestion Open-Meteo, puis `dbt run`, puis
  `dbt test`. Sans paramètres, il traite le mois précédent.
- **Déploiement `mensuel`** avec `serve` : le 10 de chaque mois à 6 h UTC, et
  lancement manuel possible depuis l'interface.
- **Données étendues à 34 mois** : janvier 2024 à octobre 2026, soit 2 334 960
  lignes dans Silver.
- **Test dbt de continuité** : aucun mois manquant entre le premier et le dernier
  mois chargés. Il y a maintenant 22 tests dbt et 79 tests Python.
- Échecs vérifiés en conditions réelles : ingestion en erreur, `dbt test` en
  échec et date future. Dans chaque cas, le flow passe à `Failed` et les étapes
  suivantes ne se lancent pas.

**Décisions prises** :
- **Le flow s'exécute sur la machine, pas dans un conteneur** : il garde
  `localhost` pour Polaris et RustFS, sans revoir la question des deux endpoints.
- **`pipeline.py` dans le paquet** : Prefect n'impose pas de dossier comme le
  `dags/` d'Airflow, un flow est une fonction Python.
- **Lancement de dbt en sous-processus**, avec contrôle du code de retour :
  sans ce contrôle, un `dbt test` en échec passerait pour un succès.
- **Planification le 10 du mois** : les données d'octobre étaient déjà disponibles
  le 4 novembre, ce qui laisse de la marge.
- **Trou comblé plutôt que mois retiré** : janvier à septembre 2026 ont été
  chargés, pour permettre les moyennes mobiles et les comparaisons entre mois.

**Difficultés rencontrées** :
- **`dbt run` absent du flow** : le run restait au vert, car ses tests contrôlaient
  l'ancienne table Silver et le mois testé était déjà chargé. Détecté par un test
  sur l'ordre des étapes.
- **Réessais inutiles** : une erreur 400 sur une date future a été réessayée
  pendant 10 minutes. Une date de fin non passée est maintenant refusée au début
  du flow.
- **Trou de données involontaire** : un lancement sans paramètres a ajouté octobre
  2026 sans janvier à septembre. Le test de complétude contrôlait uniquement les
  mois présents, d'où le test de continuité.

**Limites** :
- **La planification dépend du terminal du `serve`** : s'il est fermé le 10 du
  mois, l'exécution n'a pas lieu.
- **Les tests dbt ne tournent pas en CI**, car ils ont besoin du stack complet.

**Références** :
- [Prefect, planifier avec `serve`](https://docs.prefect.io/v3/how-to-guides/deployment_infra/run-flows-in-local-processes)

**Prochaine étape** : étape 7, éCO2mix régional et registre des installations,
sur la même période que la météo.

------------------------------------------------------------------------------
## 2026-11-05

**Objectif du jour** : étape 7, ingestion d'éCO2mix régional en Bronze.

**Fait** :
- **Script `eco2mix.py`** : téléchargement de l'export complet, contrôle, puis
  écriture dans `bronze.eco2mix_regional`, partitionnée par mois sur `date_heure`.
- **Chargement validé dans ClickHouse** : 2 874 816 lignes, 12 régions et 165
  partitions, de fin décembre 2012 à fin août 2026 (UTC). Après deux relances, le
  nombre de lignes reste le même.
- **Contrôles avant écriture** : nombre minimal de lignes, liste des 12 régions et
  même nombre de lignes pour chaque région.
- **21 tests Python ajoutés**, soit 100 au total : téléchargement interrompu,
  fichier tronqué, région manquante ou incomplète, partitionnement et écriture.

**Décisions prises** :
- **Tout l'historique en Bronze** : les indicateurs porteront ensuite sur la période
  commune avec la météo, de janvier 2024 à août 2026. Septembre et octobre 2026 ne
  sont pas encore dans l'export et restent de côté.
- **Remplacement complet à chaque chargement** : la source peut corriger le passé.
  Le coût reste faible, environ 75 Mo par chargement.
- **Pas d'archive des fichiers bruts avec boto3** : les snapshots Iceberg conservent
  les versions précédentes, ce qui évite de maintenir un second stockage.
- **Pas de schéma écrit à la main** : le Parquet contient déjà ses colonnes et leurs
  types. Les données restent brutes, seule `date_extraction` est ajoutée.

**Difficultés rencontrées** :
- **Changements d'heure dans éCO2mix, vérifiés sur tout l'historique** : la
  vérification annoncée à l'étape 3 confirme les 336 doublons de mars (12 régions,
  14 printemps, 2 demi-heures) et les 156 trous d'1 h 30 en octobre (12 régions,
  13 automnes). En revanche, les doublons ne sont pas toujours identiques : la
  consommation diffère dans 121 cas sur 336, avec jusqu'à 648 MW d'écart. La ligne
  de 02:30, une heure locale qui n'existe pas, recopie le plus souvent celle de
  01:30. J'en déduis qu'il faut garder en Silver la ligne dont l'heure locale est
  la plus tardive : un `DISTINCT` ne suffit pas.
- **Téléchargement lent et sans reprise** : environ 8 minutes pour 93 Mo. Un premier
  essai avec un délai global s'est arrêté à 74 Mo, et le serveur refuse de reprendre
  un téléchargement commencé. Le délai porte donc sur chaque attente de données, et
  le fichier n'est mis en place qu'une fois complet.

**Limites** :
- **Valeurs à traiter en Silver** : `eolien` est en texte, avec 108 valeurs `-` et
  12 `ND`, et `column_30` est entièrement vide. La consommation manque sur 24 lignes, à minuit
  les 1er janvier 2013 et 2026.
- **Les trous d'octobre restent des trous** : ces demi-heures n'existent pas dans la
  source.
- **Ingestion lancée à la main** : elle n'est pas encore dans le flow Prefect.

**Références** :
- [éCO2mix régional, consolidé et définitif (ODRE)](https://odre.opendatasoft.com/explore/dataset/eco2mix-regional-cons-def/)

**Prochaine étape** : modèle Silver d'éCO2mix : dédoublonnage, conversion d'`eolien`
et tests d'unicité et de continuité.

------------------------------------------------------------------------------
## 2026-11-05 (suite)

**Objectif du jour** : modèle Silver d'éCO2mix.

**Fait** :
- **Modèle `silver.silver_eco2mix`** : 2 874 480 lignes, soit celles de Bronze moins
  les 336 doublons, avec une ligne par région et par instant.
- **Colonnes harmonisées** : `code_region` et `horodatage`, comme dans les autres
  tables, pour simplifier les jointures. `date` et `heure` sont retirées, car elles
  sont trompeuses aux changements d'heure, ainsi que `column_30`, qui est vide.
- **`eolien` converti en nombre** : les valeurs `-` et `ND` deviennent vides.
- **16 tests dbt ajoutés**, soit 38 au total : unicité, règle de dédoublonnage,
  continuité, complétude par mois, valeurs vides et plages de valeurs. J'ai vérifié
  leur logique sur des cas anormaux : une ligne retirée crée bien un écart, et garder
  la mauvaise ligne d'un doublon donne les 121 différences attendues.

**Décisions prises** :
- **`LIMIT 1 BY` pour dédoublonner** : il garde la ligne entière d'un coup, sans
  répéter un `argMax` pour chaque colonne.
- **Consommation à 0 passée à vide** : une seule ligne est concernée, en Île-de-France
  le 23 août 2026, alors que les autres filières ont des valeurs normales. Elle aurait
  provoqué une division par zéro dans le taux de couverture.
- **Trous d'octobre conservés** : le test de continuité admet uniquement ceux du
  dernier dimanche du mois.

**Difficultés rencontrées** :
- **Trop de partitions** : avec 165 mois d'historique, ClickHouse refuse l'insertion
  (`Too many partitions for single INSERT block`, limite de 100). Silver est donc
  partitionné par année, soit 15 partitions, alors que Bronze reste partitionné par mois.

**Limites** :
- **Valeurs conservées** : la production négative (solaire, éolien et hydraulique,
  uniquement avant 2024) et un pic de bioénergies à 2 300 MW en Île-de-France en 2021,
  hors de la période commune.
- **Valeur à contrôler** : la Normandie descend à 383 MW le 13 avril 2024 vers 13 h UTC,
  et reste sous 500 MW pendant 3 demi-heures. Rien ne prouve que c'est une erreur.
- **Exceptions datées dans le test des valeurs vides** : le relevé de minuit de chaque
  1er janvier et la ligne d'août 2026. Si la source corrige cette ligne, le test
  continuera de passer.
- **Le flow Prefect dépend maintenant de cette table** : son `dbt run` construit aussi
  `silver_eco2mix`, alors que l'ingestion d'éCO2mix reste lancée à la main.

**Prochaine étape** : registre national des installations, en Bronze.

------------------------------------------------------------------------------
## 2026-11-05 (fin de journée)

**Objectif du jour** : ingestion du registre national des installations en Bronze.

**Fait** :
- **Script `registre.py`** : téléchargement, contrôle, puis écriture dans
  `bronze.registre`. Chargé : 141 589 lignes et 21 régions, Corse et outre-mer compris.
- **Module `odre.py`** : le téléchargement et la lecture des exports sont communs à
  éCO2mix et au registre. `creer_session` y est aussi déplacée. L'ingestion d'éCO2mix
  a été relancée après ce déplacement : le nombre de lignes reste le même.
- **Tests réorganisés** : 107 tests Python, avec `test_odre.py` et `test_registre.py`.

**Décisions prises** :
- **Dernière version du registre plutôt que celle du 31/12/2025** : le parc est arrêté
  au 31/08/2026, comme la fin de la période commune. L'adresse reste la même, mais le
  contenu change à chaque mise à jour : les snapshots Iceberg gardent chaque version.
- **Pas de partitionnement** : la table décrit l'état du parc à une date et reste de
  petite taille.
- **Contrôles adaptés au registre** : nombre minimal de lignes et présence des 12
  régions. Le nombre de lignes par région varie normalement, et le registre contient
  d'autres régions que celles du projet.

**Constats à traiter en Silver et en Gold** :
- **Lignes à exclure des pondérations** en métropole : 25 installations déraccordées
  (152 MW), 31 sans puissance et 33 sans département (29 MW). `puismaxinstallee` est
  en kW.
- **Parc figé** : les installations de moins de 36 kW sont regroupées par commune, avec
  une seule date, et représentent 1,26 million d'installations solaires. Reconstituer le
  parc mois par mois serait peu fiable : je prévois des poids fixes, ce qui reste une
  limite pour 2024.
- **Hydraulique en Bretagne** : la production atteint 258 MW pour 34 MW de parc
  hydraulique, alors que la filière « Energies Marines » compte 243 MW. J'en déduis
  qu'éCO2mix y inclut l'usine marémotrice de la Rance : relier cette production aux
  précipitations n'aurait pas de sens dans cette région.
- **Solaire en Grand Est** : 3 824 MW le 30/06/2025, pour un parc de 2 980 MW un an plus
  tard, alors que 99,9 % des valeurs de 2025 restent sous 2 148 MW. C'est très
  probablement une erreur de la source, dans la période commune.

**Limites** :
- **Les valeurs existantes peuvent changer d'une version à l'autre** : les bioénergies
  passent de 3,2 à 2,6 GW en métropole entre les deux versions comparées.
- **Ingestion lancée à la main** : pas encore dans le flow Prefect, comme pour éCO2mix.

**Références** :
- [Registre national des installations, dernière version (ODRE)](https://odre.opendatasoft.com/explore/dataset/registre-national-installation-production-stockage-electricite-agrege/)

**Prochaine étape** : modèle Silver du registre, puis météo régionale pondérée.

------------------------------------------------------------------------------
## 2026-11-06

**Objectif du jour** : modèles Silver du registre, des poids par département et de la
météo régionale pondérée.

**Fait** :
- **`silver.silver_registre`** : 138 149 lignes pour les 94 départements métropolitains.
  Les lignes hors métropole, déraccordées (25), sans puissance (31) ou sans département
  (33) sont exclues, et la puissance est convertie de kW en MW.
- **`silver.silver_poids_departement`** : la part de chaque département dans sa région,
  selon la population et la puissance solaire, éolienne et hydraulique installée.
- **`silver.silver_meteo_regionale`** : 298 080 lignes, soit 12 régions × 24 840 heures, de
  janvier 2024 à octobre 2026. Chaque variable est pondérée selon ce qu'elle doit expliquer :
  la température par la population, le vent par l'éolien, le rayonnement par le solaire, les
  précipitations et la neige par l'hydraulique.
- **31 tests dbt ajoutés**, soit 69 au total : somme des poids égale à 1 dans chaque région,
  aucun département manquant dans une moyenne, même nombre d'heures pour chaque région,
  couverture des trois filières dans chaque région, plages de valeurs. Les tests de
  complétude et de somme ont été vérifiés sur un département retiré et un poids faussé.

**Décisions prises** :
- **Une ligne du registre comme grain** : les 33 389 agrégats de moins de 36 kW n'ont pas
  d'identifiant, et même dix colonnes ne suffisent pas à les distinguer. L'unicité est donc
  testée sur le code EIC, seulement quand il existe.
- **Toutes les filières conservées en Silver**, nucléaire et thermique compris : seules
  trois filières servent aux pondérations, mais les autres restent disponibles.
- **Agrégats suspects conservés** : 9 agrégats censés regrouper des installations de moins
  de 36 kW affichent une moyenne bien supérieure. Six d'entre eux existent depuis 2020 ou
  2022 avec une puissance presque stable : c'est un comportement constant de la source.
  Le septième, à Goderville (76302), passe de 79 kW à 24,9 MW dans la seule
  dernière version. Rien ne prouve l'erreur : les lignes restent, et un test d'avertissement
  les signale à chaque exécution.
- **DJU hors de ce modèle** : ils seront calculés par département à partir des
  températures minimale et maximale du jour, puis pondérés par la population, en Gold.

**Difficultés rencontrées** :
- **Jointure sans correspondance** : sur ce serveur ClickHouse, une jointure externe sans
  correspondance donne `NULL` et non `0`. Les puissances sont donc protégées par un
  `coalesce`.

**Limites** :
- **Poids des agrégats suspects** : ils représentent 20,6 % du solaire de la Manche et
  13,7 % de celui de la Seine-Maritime.
- **Éolien en mer** : en Normandie, 75 % de la puissance éolienne est rattachée à la
  Seine-Maritime, à cause du parc en mer de Fécamp. Le vent relevé au centre du
  département représente mal le vent en mer.
- **Bretagne** : les précipitations y sont pondérées par 34 MW d'hydraulique, alors que la
  production hydraulique d'éCO2mix vient surtout de la Rance.

**Prochaine étape** : modèle Gold en étoile, avec les DJU et le taux de couverture.

------------------------------------------------------------------------------
## 2026-11-30

**Objectif du jour** : conception de la couche Gold et premières tables du modèle en
étoile.

**Fait** :
- **Conception** : six besoins d'analyse repris du README, et une constellation de trois
  tables de faits qui partagent leurs dimensions (bus matrix) : `fait_energie_horaire`
  (une région, une heure UTC), `fait_energie_journaliere` (une région, un jour local) et
  `fait_parc_installe` (une région, une filière, une version du registre).
- **Dimensions** : `dim_region` (12 régions, avec leur population), `dim_date` (974 jours
  locaux, avec saison et période de chauffe) et `dim_filiere`, chargée depuis un fichier
  CSV versionné (seed dbt).
- **`gold.fait_energie_horaire`** : 280 464 lignes, soit 12 régions × 23 372 heures. Chaque
  heure regroupe les deux demi-heures d'éCO2mix, croisées avec la météo régionale.
- **Période d'analyse en variables dbt** (`debut_periode`, `fin_periode`), en jours locaux.
- **27 tests dbt ajoutés**, soit 96 au total.

**Décisions prises** :
- **Bottom-up (Kimball)** : un seul domaine, un faible volume et des besoins qui arrivent
  sous forme d'hypothèses successives. Un modèle d'entreprise normalisé (top-down) n'apporte
  rien ici.
- **Filières en colonnes** dans les faits horaires : c'est le format d'éCO2mix, et le taux
  de couverture reste un simple calcul par ligne. `dim_filiere` sert au parc installé.
- **Clés naturelles** (code INSEE, date) : elles sont stables, et aucune dimension ne varie
  dans le temps.
- **Heure UTC pour les jointures, jour et heure locaux pour l'analyse** : la consommation
  suit l'heure française.

**Difficultés rencontrées** :
- **Réconciliation avec RTE** : le taux de couverture recalculé, `100 × (éolien + solaire +
  hydraulique + bioénergies) / consommation`, retrouve la somme des `tco_*` publiés par RTE
  à moins de 0,1 point sur chaque demi-heure de l'historique. À l'heure, en revanche, un
  rapport de moyennes ne vaut pas une moyenne de rapports : le contrôle se fait donc à la
  demi-heure, en Silver.
- **Heures aberrantes dans la source** : 15 heures où les deux demi-heures se contredisent.
  Le 23 août 2026 à 16 h UTC, le Centre-Val de Loire affiche 12 354 MW de consommation, puis
  1 505 MW la demi-heure suivante, au moment même où l'Île-de-France affiche 0. Le 13 avril
  2024, des heures de huit régions sont touchées. Elles restent dans les faits et un test
  d'avertissement les signale.

**Limites** :
- **Heures aberrantes** : elles faussent un maximum ou un taux de charge. Leur exclusion des
  indicateurs reste à décider au moment des datamarts.
- **Première heure de la période** : minuit le 1er janvier 2024 en heure locale manque, car la
  météo commence à 00:00 UTC.

**Prochaine étape** : `fait_energie_journaliere`, avec les DJU, puis le parc installé et les
datamarts.

------------------------------------------------------------------------------
## 2026-11-30 (suite)

**Objectif du jour** : table de faits journalière de la couche Gold.

**Fait** :
- **`gold.fait_energie_journaliere`** : 11 688 lignes, soit 12 régions × 974 jours locaux.
  Elle regroupe l'énergie consommée et produite (en MWh), le taux de couverture par les
  renouvelables, les températures minimale et maximale, les DJU et les précipitations.
- **Contrôle de vraisemblance** : la consommation de 2025 vaut 443,8 TWh pour les 12
  régions, soit l'ordre de grandeur de la consommation française hors Corse.
- **Premier résultat** : la corrélation entre la consommation journalière et les DJU va de
  0,72 (Provence-Alpes-Côte d'Azur) à 0,90 (Île-de-France, Normandie).
- **15 tests dbt ajoutés**, soit 111 au total, dont une réconciliation entre les faits
  journaliers et les faits horaires.

**Décisions prises** :
- **DJU calculés par département, puis pondérés par la population** : à cause du seuil à
  0, la moyenne des DJU n'est pas le DJU de la température moyenne. Avec un département à
  22 °C et un autre à 14 °C, la moyenne des DJU vaut 2, alors que le DJU de la température
  moyenne (18 °C) vaut 0.
- **Jour local (Europe/Paris)** pour les agrégats journaliers, comme pour les DJU publiés en
  France.

**Difficultés rencontrées** :
- **Énergie sous-estimée les jours de demi-heure vide** : la première version calculait
  l'énergie du jour par `sum(consommation) * 0.5`. Or `sum()` ignore les valeurs vides : le
  1er janvier 2026 dans toutes les régions, et le 23 août 2026 en Île-de-France, le jour
  perdait environ 2 % de son énergie. Le test de réconciliation avec les faits horaires l'a
  détecté. L'énergie du jour est désormais la somme des moyennes horaires, avec la même
  règle qu'à l'heure : une demi-heure vide prend la valeur de sa voisine.
- **Colonnes après plusieurs jointures** : dans ClickHouse, un `select e.*` après plusieurs
  jointures garde le préfixe dans le nom des colonnes (`e.code_region`). Chaque colonne de
  sortie est donc nommée explicitement.

**Limites** :
- **Jours d'octobre** : les deux demi-heures absentes de la source manquent aussi à
  l'énergie du jour, soit 2 demi-heures sur 50.
- **Premier jour de la période** : le 1er janvier 2024 n'a que 23 heures de météo.

**Prochaine étape** : `fait_parc_installe`, puis les datamarts.

------------------------------------------------------------------------------
## 2026-11-30 (fin de journée)

**Objectif du jour** : table de faits du parc installé.

**Fait** :
- **`gold.fait_parc_installe`** : 91 lignes, une par région et par filière, pour la version
  du registre chargée le 5 novembre. Elles totalisent 172 598 MW et 138 149 lignes du
  registre, comme Silver.
- **9 tests dbt ajoutés**, soit 120 au total, dont une réconciliation de la dernière version
  avec `silver_registre`, filière par filière.

**Décisions prises** :
- **Table incrémentale** (stratégie `delete_insert`, clé région, filière et date de
  chargement) : le registre est remplacé à chaque chargement en Bronze et en Silver. Ici,
  chaque version s'ajoute aux précédentes, ce qui en fait une photo périodique du parc.
  Elle permettra de suivre son évolution et de calculer un taux de charge avec le parc de
  la bonne époque. Vérifié sur trois cas : premier chargement, relance le même jour (la
  version du jour est remplacée, sans doublon) et version plus ancienne conservée (essai
  avec une fausse version, supprimée ensuite).

**Difficultés rencontrées** :
- **Clé de tri et valeurs vides** : ClickHouse refuse une colonne `Nullable` dans une clé de
  tri. `date_extraction` l'est en Silver, mais le test `not_null` garantit qu'elle n'est
  jamais vide : elle passe donc par `assumeNotNull`, comme les autres clés.

**Limites** :
- **Une seule version pour l'instant** : l'historique du parc commence avec ce chargement.
  Les versions annuelles plus anciennes du registre ne sont pas importées.

**Prochaine étape** : datamarts (couverture mensuelle, consommation et DJU), avec la
décision sur les heures aberrantes.

------------------------------------------------------------------------------
## 2026-11-30 (datamarts)

**Objectif du jour** : premiers datamarts et décision sur les heures aberrantes.

**Fait** :
- **Colonne `est_suspecte`** dans `fait_energie_horaire` : vraie pour les 15 heures dont les
  deux demi-heures se contredisent dans la source. Le test d'avertissement s'appuie sur
  cette colonne, ce qui ne laisse qu'une définition d'une heure suspecte.
- **`marts.mart_couverture_mensuelle`** (besoin B1) : 384 lignes, soit 12 régions × 32 mois.
  Consommation et production en GWh, taux de couverture par les renouvelables, part de
  chaque filière et nombre d'heures suspectes du mois. En 2025, la couverture va de 3 % en
  Île-de-France à 58,4 % en Occitanie.
- **`marts.mart_consommation_dju`** (besoin B2) : 11 688 lignes, soit 12 régions × 974 jours.
  Consommation, consommation par habitant, DJU, températures, bioénergies et axes du
  calendrier (week-end, saison, période de chauffe).
- **14 tests dbt ajoutés**, soit 134 au total, dont une réconciliation de chaque datamart
  avec sa table de faits.

**Décisions prises** :
- **Heures aberrantes conservées et signalées** : les exclure reposerait sur une
  hypothèse. Elles sont marquées dans les faits et comptées dans le datamart mensuel, pour
  qu'un analyste les voie sans lancer les tests.
- **Datamarts en vues, dans un schéma `marts` séparé** : ils ne stockent rien de plus, et le
  schéma séparé permettra de limiter l'accès des analystes aux seuls datamarts.
- **Taux mensuels en rapports de sommes** : une moyenne de taux horaires donnerait trop de
  poids aux heures de faible consommation.

**Prochaine étape** : droits d'accès (rôle en lecture seule sur les datamarts, utilisateur
technique pour dbt), puis la phase de test et la documentation d'E5.

------------------------------------------------------------------------------
## 2026-11-30 (accès)

**Objectif du jour** : droits d'accès à l'entrepôt pour dbt et pour les analystes.

**Fait** :
- **Gestion des accès par SQL activée** dans ClickHouse
  (`CLICKHOUSE_DEFAULT_ACCESS_MANAGEMENT`) : jusqu'ici, tout passait par l'administrateur.
- **Deux rôles** : `transformation` (lecture des sources Iceberg, écriture dans `silver`,
  `gold` et `marts`) et `analyste` (lecture des seuls datamarts).
- **Deux utilisateurs** : `clickhouseDbt`, l'utilisateur technique de dbt, et `clickhouseCeb`,
  l'accès nominatif d'un analyste. Les droits vont aux rôles, et chaque utilisateur reçoit un
  rôle.
- **Script `docker/clickhouse/create-access.sh`**, idempotent, lancé à l'initialisation d'un
  volume neuf et relançable à la main. Vérifié sur le volume existant et sur un volume vide.
- **dbt passe par son utilisateur technique** : le `dbt build` complet fonctionne avec les
  seuls droits du rôle `transformation`.
- **Matrice des accès testée** par `docker/clickhouse/tester-acces.sh` : 12 cas sur 12
  conformes, autorisés comme refusés.

**Décisions prises** :
- **Datamarts en vues `SQL SECURITY DEFINER`** : par défaut, une vue ClickHouse s'exécute avec
  les droits de celui qui l'interroge. Un analyste limité à `marts` aurait donc besoin de
  droits sur `gold`. Avec `DEFINER`, la vue s'exécute avec les droits de dbt.
- **Schéma par défaut du profil dbt réglé sur `silver`** : dbt-clickhouse crée la base par
  défaut de la connexion si elle n'existe pas, ce qui demandait des droits sur `default`.
  Chaque dossier de modèles a de toute façon son propre schéma.

**Limites** :
- **La lecture des sources passe encore par les comptes d'administration** de Polaris et de
  RustFS : ce sera la prochaine étape.
- **Un cas non testé volontairement** : la suppression d'une table de `polaris` par dbt. Si le
  droit avait été accordé par erreur, le test aurait supprimé une vraie table Iceberg.

**Prochaine étape** : lecture des sources en lecture seule (principal Polaris et utilisateur
RustFS dédiés).

------------------------------------------------------------------------------
## 2026-11-30 (accès aux sources)

**Objectif du jour** : lecture des sources du lac en lecture seule par ClickHouse.

**Fait** :
- **RustFS** : un utilisateur `clickhouse-lecture` et une politique `lecture-lakehouse`, qui
  permet seulement de lister le bucket et de lire les objets. Ils sont créés par l'API
  d'administration de RustFS, dans un nouveau service `rustfs-setup`.
- **Polaris** : un rôle de catalogue `lecture_bronze` et un rôle de principal
  `lecture_source`, créés par `polaris-setup`. Le principal `clickhouse` est créé une seule
  fois, à la main, par `create-principal.sh`.
- **ClickHouse** : la connexion au catalogue utilise ces identifiants de lecture. Son
  conteneur ne reçoit plus aucun identifiant d'administration de Polaris ou de RustFS.
- **Matrice des accès aux sources** (`docker/tester-acces-sources.sh`) : 8 cas sur 8
  conformes. Lecture autorisée ; création de namespace ou de table refusée côté Polaris ;
  écriture et suppression refusées côté RustFS.
- Le `dbt build` complet et la matrice des accès ClickHouse passent toujours.

**Décisions prises** :
- **Principal créé hors du script de mise en place** : Polaris ne rend le secret d'un
  principal qu'à sa création. Le créer dans `polaris-setup` l'aurait écrit dans les logs du
  conteneur. Le script dédié l'affiche dans le terminal, et une rotation permet d'en obtenir
  un nouveau en cas de perte.
- **Politique RustFS sur mesure** : la politique `readonly` intégrée ne permet pas de lister
  le bucket, ce dont ClickHouse a besoin.
- **Namespace `bronze` créé par la mise en place** : il doit exister pour recevoir des droits,
  dès une installation neuve.

**Difficultés rencontrées** :
- **Droits plus larges que prévu côté Polaris** : au démarrage, ClickHouse liste tout le
  catalogue. Il faut donc `NAMESPACE_LIST` et `TABLE_LIST` au niveau du catalogue, en plus des
  droits sur `bronze`. Ces deux droits ne donnent accès qu'aux noms : la lecture des données
  reste limitée à `bronze`.
- **Tester une suppression sans risque** : le refus de suppression est vérifié sur un objet
  inexistant. Si le droit avait été accordé par erreur, rien n'aurait été supprimé.

**Limites** :
- **L'ingestion Python passe encore par l'administrateur de Polaris** : son principal dédié,
  en écriture sur `bronze`, viendra avec E7.
- **Installation entièrement neuve non testée** : les scripts ont été vérifiés sur le stack
  existant. Une installation à partir de volumes vides reste à faire.

**Prochaine étape** : phase de test et documentation d'E5, puis E4 (base relationnelle,
scraping, API).

------------------------------------------------------------------------------
## 2026-11-30 (base de référence)

**Objectif du jour** : base de référence PostgreSQL, modélisée avec MERISE, et son import.

**Fait** :
- **Modèle MERISE** : quatre entités (région, département, filière, variable météo) et deux
  associations. Un département appartient à une seule région, et une variable météo explique
  zéro, une ou plusieurs filières. Les deux associations deviennent des clés étrangères.
- **Modèle physique** (`docker/postgres/referentiel.sql`) : clés primaires et étrangères,
  contraintes `CHECK` (population positive, coordonnées en métropole, critère de pondération
  connu), index sur la clé étrangère et description de chaque table.
- **Création de la base** (`docker/postgres/create-referentiel.sh`) : la base `referentiel` et
  deux rôles, `referentiel_import` en écriture et `referentiel_lecture` en lecture seule. Le
  script est lancé par Postgres sur un volume vide et peut être relancé à la main. Il a été
  vérifié sur un conteneur jetable, puis sur le stack réel.
- **Import** (`referentiel.py`) : régions et départements depuis l'API Géo, variables météo
  et filières depuis deux fichiers CSV versionnés. Résultat : 12 régions, 94 départements,
  6 variables, 10 filières, et les mêmes comptes après une relance.
- **13 tests Python ajoutés**, soit 120 au total. Deux d'entre eux tournent sur la vraie
  base, dans une transaction annulée à la fin, et sont ignorés quand la base n'est pas
  joignable.

**Décisions prises** :
- **PostgreSQL pour le référentiel** : il fait respecter les clés étrangères et les
  contraintes, ce que ClickHouse ne fait pas, et il est déjà dans le stack.
- **Import en une seule transaction**, avec `INSERT … ON CONFLICT DO UPDATE` dans l'ordre des
  clés étrangères : une ligne refusée annule tout l'import, et une relance ne crée aucun
  doublon.
- **Port publié sur la machine locale seulement** (`127.0.0.1:5432`), pour les scripts
  Python de l'hôte.
- **Modèle physique hors de `/docker-entrypoint-initdb.d`** : Postgres y exécute aussi les
  fichiers `.sql`, dans la base de Polaris.

**Difficultés rencontrées** :
- **Connexion à toutes les bases par défaut** : PostgreSQL accorde le droit `CONNECT` à
  `PUBLIC` sur chaque base. Le rôle de lecture ne pouvait lire aucune table de Polaris, mais
  il pouvait se connecter à sa base. Ce droit est désormais retiré sur les bases `polaris` et
  `postgres`. Polaris, qui se connecte en administrateur, n'est pas concerné.
- **Un délai dépassé faisait échouer toute la collecte** : le premier import s'est arrêté au
  bout d'une minute, sur un seul des quelque 95 appels à l'API Géo. Ces appels passent
  désormais par une session qui réessaie les erreurs passagères, comme ceux d'Open-Meteo.

**Limites** :
- **Aucune donnée personnelle dans le référentiel** : les populations sont agrégées par
  département. Le registre des traitements portera sur les comptes d'accès à la base.

**Prochaine étape** : extraction du référentiel vers Bronze, à la place de l'appel direct à
l'API Géo, puis le scraping des jours fériés.

------------------------------------------------------------------------------
## 2026-11-30 (extraction du référentiel)

**Objectif du jour** : alimenter Bronze depuis la base de référence, et non plus directement
depuis l'API Géo.

**Fait** :
- **Nouvelle chaîne** : API Géo et fichiers CSV, puis la base PostgreSQL `referentiel`, puis
  Bronze, puis dbt. La base de référence devient la seule source des données de référence.
- **Extraction** (`bronze_referentiel.py`), avec le rôle en lecture seule :
  - `bronze.ref_regions` (12 lignes) ;
  - `bronze.ref_departements` (94 lignes) : jointure interne avec les régions, sur le même
    schéma qu'avant ;
  - `bronze.ref_filieres` (10 lignes, nouvelle table) : jointure externe avec les variables
    météo, pour garder les filières qu'aucune variable n'explique.
- **dbt** : `dim_filiere` devient un modèle construit sur `bronze.ref_filieres`, à la place du
  seed, et `dim_region` prend ses noms de région dans le référentiel.
- **`departements.py`** ne garde que la collecte depuis l'API Géo, utilisée par l'import.
  Son écriture directe dans Bronze est supprimée.
- **Tests** : 134 tests Python (16 ajoutés, 2 retirés avec l'ancienne écriture) et 140 tests
  dbt (6 de plus).

**Décisions prises** :
- **Toutes les extractions contrôlées avant la première écriture** : une table de référence
  incomplète n'en remplace aucune.
- **Colonne `colonne_eco2mix` abandonnée** : elle n'était utilisée par aucun modèle, et elle
  ne correspond à aucune propriété du modèle MERISE.

**Limites** :
- **Deux commandes au lieu d'une** : l'import (API vers PostgreSQL) et l'extraction
  (PostgreSQL vers Bronze) se lancent séparément, à la main.

**Prochaine étape** : scraping des jours fériés.

------------------------------------------------------------------------------
## 2026-11-30 (jours fériés)

**Objectif du jour** : scraping des jours fériés et leur prise en compte dans l'analyse de la
consommation.

**Fait** :
- **Source** : la page Wikipédia « Fêtes et jours fériés en France », et ses deux tableaux en
  HTML statique, « Fêtes légales (France) » et « Fêtes légales (Alsace-Moselle) ». Chaque
  tableau a une colonne par année, de 2023 à 2026.
- **Scraper** (`jours_feries.py`, avec BeautifulSoup) : une seule requête, avec un User-Agent qui
  identifie le projet, comme le demande Wikimédia. Les tableaux sont repérés par leur première
  cellule, et les années par leurs en-têtes. Résultat : `bronze.ref_jours_feries`, 52 lignes,
  13 jours fériés par an.
- **Traçabilité** : chaque ligne garde le lien permanent vers la version exacte de la page
  lue (`oldid=241595464`). Wikipédia conserve toutes les versions : le tableau lu reste
  consultable, même après une modification de la page.
- **dbt** : `dim_date` reçoit `est_ferie`, `est_ferie_alsace_moselle`, `nom_ferie` et
  `type_jour` (férié, dimanche, samedi ou ouvré), et le datamart de consommation les reprend.
- **Tests** : 160 tests Python (26 ajoutés, sur un extrait du vrai HTML conservé dans les
  tests) et 150 tests dbt (10 de plus).
- **Premier résultat** : hors période de chauffe, un jour férié consomme comme un week-end,
  entre un samedi et un dimanche, soit environ 10 % de moins qu'un jour ouvré.

**Décisions prises** :
- **Wikipédia plutôt que Service-public.fr** : sa page ne donne que l'année en cours, alors
  qu'il faut 2024 et 2025. L'API officielle des jours fériés relèverait du « service web » et
  non du scraping.
- **Écarter les entrées corrompues** : la page est modifiable par tous. Une date dont le jour
  de la semaine ne correspond pas, ou une fête mobile qui ne respecte pas la date de Pâques
  (algorithme de Gauss), est écartée et signalée. Une année incomplète après ce tri n'est
  pas écrite.
- **Ne remplacer que les années lues sur la page** : la page n'affiche qu'une fenêtre de
  quelques années. Celles qui en sortent restent dans Bronze.
- **Alsace-Moselle à part** : le Vendredi saint et la Saint-Étienne ne sont fériés que dans 3
  des 10 départements du Grand Est. Ils ont leur propre colonne, sans toucher au jour férié
  national.

**Difficultés rencontrées** :
- **Repérer les tableaux** : ils n'ont pas de légende (`<caption>`), d'où le repérage par la
  première cellule. Les dates s'écrivent aussi de deux façons, « 1er » en balise ou en texte,
  ce qui demande une normalisation.
- **Comparer à température égale** : pendant la chauffe, les jours fériés paraissent moins
  consommer qu'un dimanche, mais leurs DJU sont plus bas, parce qu'ils tombent surtout en mai.
  La comparaison se fait donc hors période de chauffe, ou à DJU égal.

**Limites** :
- **Fenêtre de la page** : chaque nouvelle année apparaîtra sur la page vers janvier. Le
  scraper devra alors être relancé, ce qui n'est pas encore automatisé.

**Prochaine étape** : l'API REST sur les datamarts.

------------------------------------------------------------------------------
## 2026-11-30 (API REST)

**Objectif du jour** : mise à disposition des datamarts par une API REST authentifiée.

**Fait** :
- **API FastAPI** (`src/transition_energetique_regionale/api/`), avec 6 routes :
  - `POST /jeton` pour s'authentifier, et `GET /sante` pour la supervision ;
  - `GET /regions`, la couverture mensuelle d'une région et la couverture annuelle des
    12 régions ;
  - la consommation journalière d'une région, avec ses DJU, ses jours fériés et une
    pagination.
- **Authentification OAuth2** : un identifiant et un mot de passe donnent un jeton JWT signé,
  valable 30 minutes, à envoyer dans l'en-tête `Authorization`.
- **Deux profils** : `partenaire` (agrégats mensuels et annuels) et `analyste` (le détail
  journalier en plus). Un partenaire qui demande le détail journalier reçoit un refus 403.
- **Comptes de l'API** dans la base de référence, dans un schéma `api` séparé : identifiant,
  hachage Argon2 du mot de passe, profil, état actif. Le rôle `api_lecture` ne lit que cette
  table, et la création des comptes passe par l'administrateur.
- **Données** : l'API lit ClickHouse avec un utilisateur dédié, rattaché au rôle `analyste`,
  donc sans accès à `gold`. Un datamart `mart_regions` lui donne la liste des régions.
- **Documentation** : OpenAPI 3.1 générée par FastAPI (`/docs`), exportée dans
  `docs/api/openapi.json`, et une collection Postman de 15 cas de démonstration dans
  `docs/api/`. La collection a été rejouée sans écart contre l'API lancée.
- **Tests** : 200 tests Python (40 ajoutés pour l'API, dont un de bout en bout sur les vraies
  bases) et 154 tests dbt (4 de plus).

**Décisions prises** :
- **FastAPI** : la documentation OpenAPI est produite à partir du code et reste donc à jour.
  Les paramètres sont validés, et OAuth2 est pris en charge nativement.
- **L'API n'ajoute aucun droit** : son utilisateur ClickHouse voit exactement ce que voit un
  analyste.
- **Comptes en base plutôt que dans un fichier** : ils peuvent être désactivés sans perdre leur
  historique, et ce sont des données personnelles, inscrites au registre des traitements.
- **Requêtes paramétrées** : les valeurs reçues ne sont jamais collées dans le texte SQL, ce qui
  écarte l'injection SQL.
- **Une même réponse pour un mauvais mot de passe et pour un compte inconnu**, avec un temps de
  vérification identique : l'API ne révèle pas quels comptes existent.

**Difficultés rencontrées** :
- **Alias et agrégats dans ClickHouse** : un alias portant le nom d'une colonne la masque.
  `sum(production_enr_gwh) AS production_enr_gwh` faisait du calcul du taux suivant une
  somme de somme, refusée par ClickHouse : la route de couverture annuelle renvoyait une
  erreur 500. Les totaux passent désormais par d'autres noms.

**Limites** :
- **API lancée à la main**, sur la machine, sans HTTPS : c'est suffisant pour un environnement
  de test, pas pour une mise en production.
- **Pas de limitation du nombre de requêtes** par compte.

**Prochaine étape** : rédaction des livrables E4 et E5, puis les briques d'E7 (temps réel,
monitoring, OpenMetadata).

------------------------------------------------------------------------------
## 2026-11-30 (droits d'alimentation)

**Objectif du jour** : faire écrire l'ingestion avec ses propres droits, et non plus avec
l'administrateur de Polaris (E7, droits d'alimentation du lac).

**Fait** :
- **Rôle `ecriture_bronze`** : créer, partitionner, écrire et relire les tables du namespace
  `bronze`, sans droit de supprimer une table ni de créer un namespace. Il est rattaché au
  rôle de principal `alimentation_source`, et au principal `ingestion`.
- **Les scripts d'ingestion utilisent ce principal** : éCO2mix, registre, Open-Meteo,
  extraction du référentiel et jours fériés. L'administrateur ne sert plus qu'à la mise en
  place.
- **Matrice des accès aux sources** : 13 cas conformes. ClickHouse lit en lecture seule, et
  l'ingestion écrit dans `bronze` seulement, sans pouvoir supprimer, créer de namespace ni
  écrire ailleurs.
- **Premier cas réel de photo périodique du parc** : le registre a été mis à jour par sa
  source (143 712 lignes, contre 141 589 le 5 novembre). `fait_parc_installe` garde les deux
  versions, et le parc solaire a gagné 696 MW en 25 jours.
- **Tests** : 203 tests Python.

**Décisions prises** :
- **Droits calculés par essai** : un principal jetable a joué toutes les opérations des
  scripts, puis a été supprimé, avec sa table et ses fichiers. Seuls les droits nécessaires
  sont accordés.
- **Le namespace `bronze` est vérifié, et non plus créé, par les scripts** : il est créé par la
  mise en place.

**Difficultés rencontrées** :
- **`create_namespace_if_not_exists` refusé** : Polaris vérifie le droit de créer avant de
  constater que le namespace existe déjà, et répond 403. Les cinq scripts se seraient arrêtés :
  ils vérifient désormais l'existence du namespace.
- **Prouver un refus** : Polaris vérifie qu'un objet existe avant de vérifier les droits, et
  répond 404 sur un objet inexistant, quel que soit le droit. Les tests de refus visent donc
  des objets réels sans valeur, créés par la mise en place : la table vide
  `bronze.sentinelle_controle` et le namespace vide `controle_acces`.

**Limites** :
- **Pas de droits nominatifs dans le lac** : les principaux représentent des traitements
  (ingestion, ClickHouse), et non des personnes. Les accès des personnes passent par ClickHouse
  et par l'API.

**Prochaine étape** : le temps réel (éCO2mix temps réel, Redpanda).

------------------------------------------------------------------------------
## 2026-11-30 (temps réel)

**Objectif du jour** : un flux temps réel dans le lac (E7), à partir d'éCO2mix temps réel.

**Fait** :
- **Source** : éCO2mix régional temps réel (ODRE), au pas de 15 minutes, avec environ 25 minutes
  de retard, sur une fenêtre glissante de 3 mois. Cette fenêtre commence fin août 2026, là où
  s'arrêtent les données consolidées.
- **Redpanda** (un nœud, compatible avec l'API Kafka) dans le compose, avec sa console web, et
  le topic `eco2mix-temps-reel` (3 partitions, rétention de 7 jours) créé par la mise en place.
- **Producteur** (`temps_reel_producteur.py`) : il relit les 3 dernières heures non vides de
  l'API et publie un message JSON par relevé, avec le code de la région pour clé. Il attend la
  confirmation de chaque message. Prefect le lance tous les quarts d'heure (`pipeline-temps-reel`).
- **Consommateur** (`temps_reel_consommateur.py`) : il lit en continu et écrit par lots dans
  `bronze.eco2mix_temps_reel`, partitionnée par jour, avec l'heure de réception, la partition et
  l'offset de chaque message.
- **Silver** (`silver_eco2mix_temps_reel`) : la dernière valeur reçue pour chaque région et chaque
  quart d'heure.
- **Rattrapage des 3 mois** : 104 401 relevés publiés en 20 secondes, puis écrits en 5 lots en
  2 minutes 30. Septembre à novembre 2026 sont maintenant dans le lac.
- **Tests** : 220 tests Python (17 ajoutés) et 168 tests dbt (14 de plus).

**Décisions prises** :
- **Redpanda plutôt que Kafka** : il est compatible avec la même API, mais tient en un seul binaire,
  sans ZooKeeper ni JVM, et en environ 1 Go de mémoire.
- **`confluent-kafka` plutôt que `kafka-python`** : c'est le client officiel, basé sur librdkafka,
  et il est mieux maintenu.
- **Écriture par lots** (500 messages ou 60 secondes) : un fichier Iceberg par message
  multiplierait les petits fichiers et les snapshots.
- **Garantie « au moins une fois »** : la position de lecture n'est validée qu'après l'écriture dans
  Iceberg. Après une panne, les messages non écrits sont relus, sans perte. Les doublons qui en
  résultent, comme ceux du chevauchement voulu des passages du producteur, sont réglés en Silver.
- **Données temps réel gardées hors de Gold pour l'instant** : elles pourraient prolonger les faits
  jusqu'à aujourd'hui, en marquant ces mois comme provisoires. Ce n'est pas nécessaire à E7.

**Difficultés rencontrées** :
- **La source n'est pas un flux** : elle se lit par une API mise à jour tous les quarts d'heure. Le
  producteur l'interroge à intervalle régulier, et le traitement en flux commence dans Redpanda :
  chaque message y est traité dès son arrivée par le consommateur.
- **Des quarts d'heure vides dans la source** : les quarts d'heure à venir de la journée existent
  déjà, sans valeur. Le producteur les écarte.
- **Un consommateur qui tourne en continu** : les identifiants de stockage fournis par Polaris
  expirent au bout de 60 minutes. La table est donc rouverte avant chaque lot.
- **Le changement d'heure d'octobre** : comme dans les données consolidées, la source perd les
  quarts d'heure de 00:00 à 00:45 UTC le dernier dimanche du mois. Le test de continuité les admet.

**Limites** :
- **Pas d'authentification sur Redpanda** (SASL et ACL) : il n'est accessible que depuis la machine
  locale.
- **Snapshots plus nombreux** : une écriture par minute en régime normal fait grossir l'historique
  des tables. Leur expiration et le compactage des fichiers sont prévus avec le cycle de vie des
  données.
- **Consommateur lancé à la main**, dans un terminal, et non comme un service.

**Prochaine étape** : le monitoring (Prometheus et Grafana) et son alerte.

------------------------------------------------------------------------------
## 2026-11-30 (monitoring)

**Objectif du jour** : superviser le lac de données et alerter en cas de panne (E7).

**Fait** :
- **Prometheus** collecte toutes les 15 secondes :
  - la machine (disque, mémoire, CPU), par node-exporter ;
  - les métriques natives de Redpanda (dont le retard du consommateur) et de Polaris ;
  - la santé de 7 services (RustFS, Polaris, ClickHouse, Redpanda, sa console, Prefect, PostgreSQL),
    sondés par blackbox-exporter.

  Au total, 12 cibles.
- **Les flows Prefect signalent leur fin** : un crochet de réussite et un crochet d'échec
  (`supervision.py`) poussent vers le Pushgateway le statut du dernier passage et son heure.
- **9 règles d'alerte**, avec une gravité, un résumé et une description :
  - service indisponible ;
  - cible injoignable ;
  - retard du consommateur, et consommateur arrêté ;
  - traitement batch en échec, et temps réel interrompu depuis une heure ;
  - disque, mémoire et CPU.
- **Alertmanager** regroupe les alertes par nom et par service, et les envoie par e-mail à
  l'équipe data, avec un second e-mail au retour à la normale. Les e-mails arrivent dans Mailpit,
  un serveur SMTP local.
- **Grafana** : le tableau « Supervision du lac de données » est provisionné depuis le dépôt,
  avec sa source de données. Il montre l'état des services, les alertes actives, les ressources
  de la machine, le retard du consommateur et l'âge de la dernière réussite de chaque flow.
- **Démonstration réelle** :
  - ClickHouse arrêté : l'e-mail `[FIRING] ServiceIndisponible clickhouse` arrive 1 min 37 plus tard ;
  - ClickHouse redémarré : l'e-mail `[RESOLVED]` arrive 1 minute plus tard ;
  - flow météo lancé sur une période future, donc en échec : l'alerte `TraitementBatchEnEchec`
    et son e-mail suivent.
- **Tests** :
  - 233 tests Python, dont 13 ajoutés : envoi des métriques, Pushgateway indisponible, crochets
    branchés sur les deux flows ;
  - validité des configurations, avec `promtool check config` et `amtool check-config` ;
  - tests des règles avec `promtool test rules`, qui simule des métriques minute par minute.

**Décisions prises** :
- **Prometheus, Alertmanager et Grafana** : c'est la pile standard. Redpanda et Polaris exposent
  déjà leurs métriques à son format, sans adaptateur.
- **Pushgateway pour les flows** : un flow est un traitement court, que Prometheus ne peut pas
  interroger. L'envoi utilise `pushadd`, qui ne remplace que les métriques envoyées : un échec
  conserve l'heure de la dernière réussite.
- **Un Pushgateway indisponible ne fait pas échouer un flow** : la supervision ne doit pas
  arrêter ce qu'elle surveille. L'erreur est seulement journalisée.
- **Des délais `for` avant chaque alerte** (de 1 à 20 minutes) : un redémarrage ou un pic bref ne
  doivent pas déclencher d'e-mail.
- **Le retard du consommateur se calcule côté Redpanda** (dernier offset du topic moins offset
  validé du groupe), sans instrumenter le consommateur. L'alerte survit ainsi à l'arrêt de ce
  dernier, qui est justement le cas à détecter.
- **Mailpit plutôt qu'un vrai serveur de messagerie** : la chaîne complète se démontre en local,
  sans identifiants externes. Passer à un vrai SMTP ne change que le bloc `global` d'Alertmanager.
- **Tous les ports liés à `127.0.0.1`**, et Grafana sans inscription ni accès anonyme.

**Difficultés rencontrées** :
- **node-exporter sous WSL2** : le montage de `/` en `rslave` est refusé. Un montage simple, en
  lecture seule, suffit pour le disque et la mémoire.
- **Postgres ne parle pas HTTP** : il est sondé par une simple connexion TCP.

**Limites** :
- **Pas de haute disponibilité** : Prometheus et Alertmanager sont seuls. Une panne de Prometheus
  coupe les alertes, sans que rien ne le signale.
- **Pas de métriques internes à ClickHouse ni à PostgreSQL** (requêtes lentes, connexions) : seule
  leur disponibilité est suivie.
- **Le mot de passe administrateur de Grafana** n'est lu qu'à la première installation : le changer
  ensuite passe par Grafana lui-même.
- **Les alertes partent par e-mail seulement**, sans astreinte ni escalade.

**Références** :
- Prometheus, règles d'alerte et tests unitaires : https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/
- Pushgateway, quand l'utiliser : https://prometheus.io/docs/practices/pushing/
- Prefect, crochets d'état : https://docs.prefect.io/v3/advanced/state-change-hooks
- Redpanda, métriques publiques : https://docs.redpanda.com/current/reference/public-metrics-reference/

**Prochaine étape** : OpenMetadata par-dessus Polaris (catalogue et lignage).

------------------------------------------------------------------------------
## 2026-11-30 (catalogue de données)

**Objectif du jour** : installer un catalogue de données, le connecter au lac et y intégrer les
métadonnées de chaque source (E7).

**Fait** :
- **OpenMetadata 2.1.1**, dans un fichier compose à part (`docker-compose.catalogue.yml`), démarré
  avec le reste du stack grâce à `COMPOSE_FILE`. Cinq services : base PostgreSQL, Elasticsearch,
  migration du schéma, serveur, et la génération d'une paire de clés propre à l'installation.
  **Sans Airflow** : les connecteurs sont lancés par Prefect.
- **Huit étapes de catalogage**, décrites par des fichiers versionnés sans aucun secret
  (`docker/openmetadata/connecteurs/`) :

  | Étape | Ce qu'elle apporte au catalogue |
  |---|---|
  | ClickHouse | Bronze (les tables Iceberg de Polaris), Silver, Gold et marts |
  | dbt | lignage de Bronze jusqu'aux marts, descriptions, propriétaires, tags, 168 résultats de tests |
  | Profil | nombre de lignes de chaque table et heure du passage |
  | RustFS | le bucket et un conteneur par table Bronze |
  | Redpanda | le topic, sa configuration et le schéma de ses messages |
  | Prefect | les flows et leurs derniers passages |
  | PostgreSQL | le référentiel et les comptes de l'API |
  | Compléments | métadonnées des objets hors dbt, et lignage en amont de Bronze |

- **Métadonnées de chaque source Bronze** dans `sources.yml` : description, propriétaire, source,
  fréquence de collecte, licence, sensibilité et colonnes clés.
  - Les modèles Silver, Gold et marts héritent de celles du projet dbt.
  - Une classification **Sensibilité** (Publique, Interne, Personnelle) et trois propriétés
    personnalisées (`source`, `frequenceCollecte`, `licence`) sont créées par la mise en place.
- **Lignage de bout en bout** : flow Prefect → topic → Bronze → Silver → Gold → marts.
- **Schéma des messages du topic** (30 champs) publié dans le registre de schémas de Redpanda.
- **Droits dans le catalogue**, donnés à deux équipes :
  - « Ingénierie des données » modifie descriptions et tags, mais ne supprime rien ;
  - « Analyse » est en lecture seule, et ne voit pas le contenu des tables marquées
    `Personnelle` (échantillons, profil). Seule `api.utilisateur`, les comptes de l'API, l'est.
- **Comptes techniques en lecture seule** pour le catalogue : ClickHouse (rôle `catalogage`),
  RustFS (groupe `lecture-lac`) et PostgreSQL (structure du schéma `api`, sans son contenu).
- **Mise à jour automatique** :
  - passage complet chaque jour, et après chaque flow météo (planifié sans être attendu) ;
  - profil des tables toutes les heures, pour suivre le flux temps réel.

  Le flow `pipeline-catalogue` est suivi par la supervision, comme les autres.
- **Supervision** : OpenMetadata a sa sonde de santé (13 cibles).
- **Tests** :
  - 295 tests Python, dont 62 ajoutés : configurations, lancement, compléments, droits,
    métadonnées de chaque source, schéma du topic. Quatre interrogent le vrai catalogue ;
  - 23 cas dans la matrice des accès aux sources (10 de plus) ;
  - `dbt build` inchangé : 181 réussites, 2 avertissements connus.

**Décisions prises** :
- **OpenMetadata plutôt qu'Apache Atlas ou DataHub** :
  - Atlas est centré sur l'écosystème Hadoop, sans connecteur pour ClickHouse, dbt ou Prefect ;
  - DataHub a un connecteur Iceberg REST direct, mais demande Kafka, un registre de schémas et
    davantage de mémoire ;
  - OpenMetadata a moins de composants, intègre le profilage et la qualité des données, et
    conditionne ses politiques par la sensibilité.
- **Prefect plutôt que l'Airflow d'OpenMetadata** : un seul orchestrateur pour les données et le
  catalogue, et des configurations de connecteurs versionnées au lieu d'être stockées dans la
  base d'OpenMetadata.
- **Le client d'OpenMetadata dans un environnement isolé (uvx)** : ses dépendances (Kubernetes,
  boto3, clients Azure…) ne touchent pas celles du projet. boto3 reste écarté du projet lui-même.
- **Les métadonnées des tables dans les fichiers YAML de dbt** (`meta.openmetadata`), versionnées
  avec les modèles, plutôt que saisies dans l'interface.
- **Une paire de clés propre à l'installation** pour signer les jetons : celle livrée dans l'image
  est publique, et permettrait de forger un jeton d'administrateur.
- **Profil des tables sans métriques par colonne** : le nombre de lignes suffit à dater la
  dernière alimentation, sans relire les 2,8 millions de lignes d'éCO2mix à chaque passage.

**Difficultés rencontrées** :
- **Le connecteur Iceberg a disparu** d'OpenMetadata (absent des versions 1.13.4, 2.0.10 et
  2.1.1) : les tables Iceberg passent désormais par un moteur de requêtes. Le catalogue lit donc Polaris à travers ClickHouse,
  à condition que celui-ci expose les tables Iceberg dans ses tables système
  (`show_data_lake_catalogs_in_system_tables`).
- **Les noms de tables Bronze contiennent un point** (`bronze.registre` dans la base `polaris`) :
  le connecteur dbt ne retrouve pas leurs colonnes. Leurs descriptions sont reportées par l'API.
- **Plusieurs défauts du client 2.1.1**, contournés :
  - une propriété à choix unique doit être une valeur simple, une liste est ignorée sans erreur ;
  - le connecteur Prefect échoue sans chaîne d'authentification, même pour un serveur qui n'en
    demande pas ;
  - le schéma JSON du topic ne doit utiliser que des types simples.
- **Le registre de schémas refuse une version non rétrocompatible** : la première version publiée,
  erronée, a été supprimée avant la publication de la bonne.
- **Un PUT sur une équipe remplace aussi ses membres** : la mise en place les conserve pour rester
  idempotente.

**Limites** :
- **Le catalogue ne lit pas Polaris directement** : il voit les tables Bronze telles que ClickHouse
  les expose. Les snapshots et l'historique d'Iceberg n'y apparaissent pas.
- **Le profil horaire** date les alimentations à l'heure près, et non au lot près.
- **Les droits du catalogue ne protègent que le catalogue** : ils ne remplacent pas les droits des
  sources (ClickHouse, PostgreSQL), qui restent la vraie barrière.
- **Version 2.1.1 récente** (24 novembre 2026) : en cas de défaut bloquant, la branche 2.0 (2.0.10)
  sert de repli.

**Références** :
- OpenMetadata, déploiement Docker : https://docs.open-metadata.org/v2.0.x/quick-start/local-docker-deployment
- OpenMetadata, tables Iceberg par les moteurs de requêtes : https://docs.open-metadata.org/v2.0.x/connectors/database/iceberg
- OpenMetadata, connecteur ClickHouse : https://docs.open-metadata.org/v2.0.x/connectors/database/clickhouse
- OpenMetadata, connecteur S3 : https://docs.open-metadata.org/v2.0.x/connectors/storage/s3
- Redpanda, registre de schémas : https://docs.redpanda.com/current/manage/schema-reg/

**Prochaine étape** : le cycle de vie des données (expiration des snapshots, compactage,
suppression) et le registre des traitements (RGPD).

------------------------------------------------------------------------------
## 2026-12-01 (cycle de vie des données et RGPD)

**Objectif du jour** : définir et programmer le cycle de vie des données, et mettre le lac en
conformité avec le RGPD : registre des traitements, procédure de tri, droit à l'effacement (E7).

**Fait** :
- **Un fichier unique pour les durées** (`docker/maintenance/cycle_de_vie.yml`). Pour chaque table
  Bronze, il donne la durée de conservation, la durée d'historique (time travel), le nombre minimal
  de snapshots et la justification. Il couvre aussi le délai des fichiers orphelins, les journaux et
  les comptes de l'API. Il est lu par la maintenance, par le tri des comptes et par le catalogue,
  qui affiche une nouvelle propriété « Durée de conservation ».
- **Maintenance du lac** (`maintenance.py`), en simulation par défaut. Quatre opérations par table :
  - purge des lignes au-delà de leur durée (temps réel : 13 mois) ;
  - compactage des partitions passées trop fragmentées ;
  - expiration des snapshots, sauf les plus récents et ceux qu'un tag protège ;
  - suppression des fichiers orphelins de plus de 3 jours.

  Premier passage : les 7 fichiers du 30 novembre du temps réel n'en font plus qu'un (153 → 147,
  mêmes lignes), et 2 fichiers orphelins d'un commit échoué ont été retirés de la météo.
- **Procédure d'effacement**, démontrée sur une table témoin de personnes fictives
  (`bronze.temoin_effacement`), avec la commande `chercher` comme preuve :

  | Après… | Table | Historique | Fichiers du stockage |
  |---|---|---|---|
  | une suppression (`delete`) | absente | présente | présente |
  | l'expiration des snapshots | absente | absente | présente |
  | la suppression des orphelins | absente | absente | absente |

- **Donnée encore utilisée** : la version annuelle du registre est taguée (`registre-2026`) à chaque
  chargement. Le tag la protège de l'expiration, et la procédure d'effacement refuse de s'exécuter
  sur une table qui a un tag.
- **Principal Polaris `maintenance`**, distinct de l'ingestion, qui ne crée aucune table.
- **Comptes de l'API** :
  - dates de dernière connexion et de désactivation ;
  - suppression sur demande ;
  - tri mensuel : désactivation après 12 mois sans connexion, suppression 3 mois après.

  Le rôle de l'API n'écrit que la date de connexion, par un droit limité à cette colonne.
- **Deux flows Prefect**, suivis par la supervision :
  - `pipeline-maintenance`, chaque dimanche à 3 h, qui relance ensuite le profil du catalogue ;
  - `pipeline-rgpd`, le 1er du mois, qui ne journalise que des nombres, jamais d'identifiant.
- **Journaux de ClickHouse** : durées de conservation de 90 jours pour les requêtes (utilisateur,
  adresse IP, texte) et de 30 jours pour les journaux techniques. Il n'y en avait aucune : 1,7 Go de
  journaux accumulés depuis novembre ont été supprimés.
- **Le compte du catalogue ne lit plus les journaux de requêtes** : son accès aux tables système est
  limité aux métadonnées (bases, tables, colonnes).
- **Documents RGPD versionnés** :
  - `docs/rgpd/registre_traitements.md` : trois traitements (comptes de l'API, comptes nominatifs,
    journaux d'accès), et ce qui n'en est pas un ;
  - `docs/rgpd/procedure_tri.md` : 9 tris, avec le traitement, la fréquence, et le mode automatisé
    ou manuel.
- **Démarrage à froid de Polaris** : son délai de démarrage passe de 10 à 60 secondes. Après un
  redémarrage de la machine, Polaris mettait plus de 25 secondes, et Compose abandonnait ClickHouse.
- **Tests** :
  - 341 tests Python, dont 46 ajoutés : expiration et tags, compactage, purge, orphelins, tri des
    comptes, flows, durées des journaux ;
  - deux tests sur le vrai stack : l'effacement complet d'une personne fictive, et le tri réel des
    comptes, en simulation, sur des comptes d'essai ;
  - 28 cas dans la matrice des accès aux sources (5 de plus) ;
  - `dbt build` inchangé (181 réussites, 2 avertissements connus).

**Décisions prises** :
- **Aucune règle de cycle de vie sur le bucket** (expiration S3) : RustFS supprimerait des fichiers
  encore référencés par Iceberg, et la table serait corrompue. Sur un lac Iceberg, c'est le
  catalogue qui décide de ce qui peut être supprimé, jamais le stockage.
- **Un délai de 3 jours avant de supprimer un orphelin** : un fichier tout juste écrit peut
  appartenir à une écriture pas encore validée dans le catalogue.
- **Pas de compactage de la partition du jour** : le consommateur temps réel y écrit encore, et l'un
  des deux commits échouerait.
- **13 mois de conservation pour le temps réel** : une année complète pour comparer les saisons,
  plus une marge. Au-delà, la donnée consolidée la remplace.
- **Les fichiers de métadonnées (`.metadata.json`) sont gardés** : ils ne contiennent aucune valeur
  des données, et ils retracent l'historique des modifications.
- **Le lac ne contient aucune donnée personnelle**, ce que le registre justifie table par table. Le
  registre des installations est publié agrégé sous un seuil de confidentialité. La procédure
  d'effacement est prête pour le jour où le lac en recevrait.

**Difficultés rencontrées** :
- **PyIceberg 0.12 ne compacte pas et ne supprime pas les orphelins** :
  - le compactage réécrit la partition avec son propre contenu ;
  - les orphelins sont la différence entre les fichiers du dossier de la table et ceux que les
    snapshots restants référencent.
- **L'expiration des snapshots ne supprime aucun fichier** : sans la suppression des orphelins, une
  ligne effacée resterait lisible dans le stockage. C'est le point central du droit à l'effacement
  sur un lakehouse.
- **Polaris ne sépare pas « écrire » et « réécrire l'historique »** : il ne fournit des identifiants
  d'écriture sur le stockage qu'avec `TABLE_WRITE_DATA`, et ce privilège permet aussi d'expirer des
  snapshots et de poser des tags. Un rôle aux privilèges fins (`TABLE_ADD_SNAPSHOT` sans
  `TABLE_REMOVE_SNAPSHOTS`) ne peut plus écrire un seul fichier. L'ingestion peut donc, elle aussi,
  réécrire l'historique.
- **Les identifiants fournis par Polaris sont limités au dossier de la table** : ils permettent d'y
  lister et d'y supprimer, et sont refusés sur une autre table. C'est ce qui permet de supprimer les
  orphelins sans compte d'administration du stockage.
- **Restreindre le compte du catalogue** fait échouer, dans le journal du connecteur ClickHouse,
  l'étape de test facultative « GetQueries » (lecture du journal des requêtes, pour l'analyse
  d'usage). Le connecteur réussit quand même à 100 %.
- **Donner une durée aux journaux de ClickHouse** renomme les anciennes tables (`query_log_0`…),
  qui restent sans durée. Elles ont été supprimées à la main, et les requêtes de moins de 90 jours
  qu'elles contenaient sont parties avec. En production, il aurait fallu les recopier avant.

**Limites** :
- **La séparation entre ingestion et maintenance est organisationnelle**, et non technique (voir
  plus haut).
- **Les snapshots gardés au minimum** peuvent conserver une donnée purgée au-delà de sa durée sur une
  table rarement modifiée. Pour une donnée personnelle, c'est la procédure d'effacement qui
  s'applique, et non la maintenance.
- **L'effacement suppose que personne n'écrit dans la table**, car les orphelins sont supprimés sans
  délai.
- **Silver et Gold ne sont nettoyés qu'au `dbt build` suivant** un effacement en Bronze.
- **Les comptes nominatifs de ClickHouse et d'OpenMetadata sont revus à la main**, une fois par an
  et à chaque départ.

**Références** :
- CNIL, le registre des activités de traitement : https://www.cnil.fr/fr/RGPD-le-registre-des-activites-de-traitement
- RGPD, article 17 (droit à l'effacement) : https://www.cnil.fr/fr/reglement-europeen-protection-donnees/chapitre3#Article17
- Apache Iceberg, maintenance des tables : https://iceberg.apache.org/docs/latest/maintenance/
- PyIceberg, expiration des snapshots : https://py.iceberg.apache.org/api/#expire-snapshots
- Apache Polaris, contrôle d'accès : https://polaris.apache.org/in-dev/unreleased/managing-security/access-control/
- ClickHouse, durée de conservation des journaux système : https://clickhouse.com/docs/operations/server-configuration-parameters/settings#query_log

**Prochaine étape** : la rédaction des livrables E4, E5 et E7, puis la mise à jour du portable.

------------------------------------------------------------------------------
## 2026-12-01 (documentation)

**Objectif du jour** : réunir dans le dépôt toute la documentation que demandent les rapports
(installation, architecture, modèles, requêtes, agrégation), avant leur rédaction.

**Fait** :
- **Procédure d'installation** (`docs/installation.md`) : de la machine neuve à la vérification
  finale, en 12 étapes, avec une vérification à la fin de chacune, le tableau des services et de
  leurs adresses, et un dépannage des causes connues.
- **Générateur de `.env`** (`docker/generer-env.py`) : il remplace chaque mot de passe, secret et
  clé de `.env.example` par une valeur aléatoire, laisse vides les 7 valeurs produites par
  l'installation, n'affiche rien et refuse d'écraser un `.env` existant.
- **Architecture** (`docs/architecture.md`) : schéma des flux, sources analysées selon le volume,
  la vitesse et la variété, zones du lac et de l'entrepôt, nommage, partitionnement, choix
  techniques et alternatives écartées.
- **Modèles** (`docs/modeles.md`) : MCD, MLD et MPD de la base de référence (MERISE), et modèle
  en constellation de l'entrepôt, justifié.
- **Requêtes** (`docs/requetes.md`) : requêtes d'extraction de PostgreSQL, du lac et des
  datamarts, avec leurs choix et leurs optimisations. Mesure de l'élagage des partitions Iceberg :
  filtrée sur un mois, une requête n'ouvre qu'un fichier Parquet sur 165.
- **Agrégation** (`docs/agregation.md`) : dépendances, commandes, enchaînement des modèles dbt,
  règles de nettoyage et d'homogénéisation, contrôles de qualité et volumes.
- **README** : section des scripts (dépendances, commandes, sources et destinations) et index de
  la documentation.
- **Accessibilité** : un sommaire et des titres hiérarchisés dans chaque document, et une
  description en texte sous chaque schéma.
- **Tests** : 368 tests Python. Les tests ajoutés vérifient le générateur de `.env` (aucun secret
  oublié, aucun écrasement), que chaque lien relatif et chaque ancre de la documentation mènent
  quelque part, et que les coordonnées arrivent en flottants dans le lac.

**Décisions prises** :
- **Schémas en Mermaid**, dans les documents eux-mêmes : GitHub les affiche, ils sont versionnés
  avec le texte, et ils s'exportent en image pour les rapports.
- **Une seule procédure d'installation pour tous les usages** : la base de données et l'API (E4),
  l'entrepôt (E5) et le lac (E7) s'installent ensemble, dans le même ordre.
- **Coordonnées des départements en `numeric(9,6)`**, au lieu de `double precision` : une valeur
  exacte, dont la précision (6 décimales, environ 11 cm) est déclarée dans le schéma. Pas de type
  géographique (PostGIS) : la base ne fait aucun calcul spatial. L'extraction vers le lac les
  convertit en flottants, que le schéma Bronze et la météo attendent.
- **Tables de faits renommées en `fact_*`** (`fact_energie_horaire`, `fact_energie_journaliere`,
  `fact_parc_installe`), au lieu de `fait_*` : le vocabulaire de Kimball, cohérent avec `dim_*`. Les
  tables ont été renommées dans ClickHouse avant le `dbt build`, ce qui préserve l'historique
  incrémental du parc installé (2 versions du registre). Le catalogue a marqué les anciennes tables
  comme supprimées, et repris les nouvelles avec leurs métadonnées et leur lignage.

**Difficultés rencontrées** :
- **Quatre services écoutaient sur toutes les interfaces réseau** (ClickHouse, Polaris, RustFS et
  Prefect, sur `0.0.0.0`), alors que tout le reste était lié à la machine locale. Ils sont
  maintenant liés à `127.0.0.1`, et les tests comme les matrices d'accès restent conformes.
- **Un commentaire de la base de référence était faux** : la longitude d'un département y était
  décrite comme pondérée par la population des communes, alors que le calcul est une moyenne
  simple de leurs centres. Le commentaire est corrigé.

**Limites** :
- **Les schémas MERISE restent à dessiner** dans un outil au formalisme MERISE : la
  documentation les décrit en tableaux et en notation textuelle.

**Prochaine étape** : la rédaction du rapport E4.

------------------------------------------------------------------------------
## 2026-12-01 (tableaux de bord des indicateurs)

**Objectif du jour** : présenter le projet par ses indicateurs : ceux que publie l'observatoire, et
ceux qui mesurent les objectifs du projet.

**Fait** :
- **Tableau « Indicateurs de l'observatoire »** (11 panneaux, par région et par période) :
  - taux de couverture renouvelable, mois par mois, et part de chaque filière (B1) ;
  - classement annuel des régions ;
  - consommation et DJU jour par jour, et consommation selon le type de jour (B2) ;
  - puissance installée par filière et par région (B3) ;
  - heures suspectes de la source.
- **Tableau « Pilotage du projet »** : les objectifs O1 à O8, mesurés par les traitements eux-mêmes
  quand c'est possible.

  | Objectif | Mesure | Valeur au 1er décembre |
  |---|---|---|
  | O2 écarts avec RTE au-delà de 0,1 point | test de réconciliation, à chaque `dbt test` | 0 |
  | O3 tests réussis | `run_results.json`, à chaque `dbt test` | 100 % (173 réussis, 2 avertissements connus) |
  | O4 retard du temps réel | consommateur, à chaque lot | 45 minutes |
  | O7 tables Bronze documentées | catalogue, à chaque passage | 9 sur 9 |
  | O8 comptes inactifs encore actifs | tri RGPD, chaque mois | 0 |

  O1 (temps de préparation) et O5 (demandes par e-mail) ne se mesurent pas automatiquement : leur
  cible est affichée, et O6 (délai d'alerte) reprend la mesure faite avec la supervision.
- **Grafana lit les datamarts avec le compte `clickhouseGrafana`** (rôle `analyste`), par le plugin
  ClickHouse. La source de données et les tableaux sont provisionnés, donc versionnés.
- **Un compte de démonstration en lecture seule** (`analyste.demo`, rôle Viewer), créé au démarrage
  par l'API de Grafana.
- **Nouveau datamart `mart_parc_installe`** (besoin B3), avec ses tests, dont une réconciliation avec
  le fait : `fact_parc_installe` n'était lisible que par dbt.
- **Tests** : 395 tests Python (27 ajoutés) et 175 tests dbt (7 de plus) ; 16 cas dans la matrice
  des accès de ClickHouse (4 de plus).

**Décisions prises** :
- **Grafana plutôt que Metabase** : déjà installé pour la supervision, il couvre les deux tableaux
  sans service de plus. Metabase reste prévu en version 2, pour l'exploration libre par les
  analystes.
- **Les indicateurs du projet sont envoyés par les traitements**, au moment où ils se produisent,
  plutôt que lus par Grafana dans Silver ou dans le catalogue : Grafana n'a besoin d'aucun droit de
  plus que ceux d'un analyste.

**Difficultés rencontrées** :
- **Les résultats des tests dbt étaient perdus après chaque chargement** : le flow météo lançait
  `dbt test` puis `dbt docs generate`, qui réécrit `run_results.json`. L'ordre est maintenant `run`,
  `docs generate`, puis `test`, dans le flow comme dans la procédure d'installation.
- **Une fois ces résultats conservés, le connecteur dbt du catalogue échouait** : il ne retrouve pas
  les 28 tests rattachés aux tables Bronze (le même défaut des noms qui contiennent un point), et
  passe sous son seuil de 90 % de réussite. Ces 28 résultats sont retirés de la copie qui lui est
  transmise, et les 147 autres sont enregistrés.
- **Les tests unitaires envoyaient des mesures au vrai Pushgateway** dès qu'ils exerçaient un
  traitement réel : une fixture commune les retient désormais en mémoire.

**Limites** :
- **Prometheus garde 15 jours** : le tableau du projet montre l'état des indicateurs et leur
  évolution sur deux semaines, pas un historique long.
- **Les résultats des tests rattachés aux tables Bronze n'apparaissent pas dans le catalogue** : ils
  restent visibles dans dbt et dans le tableau du projet.

**Prochaine étape** : la rédaction du rapport E4.

------------------------------------------------------------------------------
## 2026-12-02 (gouvernance des accès)

**Objectif du jour** : réunir dans un seul document les groupes d'accès, leurs droits et les
procédures pour les faire évoluer, jusque-là dispersés dans les scripts de chaque outil.

**Fait** :
- **`docs/acces.md`** :
  - les principes (droits donnés aux rôles, moindre privilège, secrets hors du dépôt) ;
  - les cinq groupes (administration, ingénierie des données, analyse, partenaires, applications),
    avec leurs besoins, ce qu'ils obtiennent et ce qui leur est refusé ;
  - les droits outil par outil : Polaris, RustFS, ClickHouse, PostgreSQL, API, OpenMetadata,
    Grafana, et les services sans authentification ;
  - les comptes individuels, et la protection de la seule donnée personnelle ;
  - les procédures : ajouter un analyste ou un partenaire, retirer un accès, modifier les droits
    d'un groupe, ajouter une application, renouveler un secret, revue annuelle ;
  - les contrôles et les limites connues.
- **Un test garde le document à jour** : chaque rôle, compte, groupe ou équipe créé par les scripts
  de droits (28 aujourd'hui) doit y figurer.

**Décisions prises** :
- **Les scripts font foi, le document les décrit** : toute modification de droits passe par le
  script de l'outil, rejoué, puis par un cas ajouté à la matrice d'accès.

**Limites** :
- **Pas d'annuaire commun** : les comptes nominatifs sont créés et retirés dans chaque outil.

**Prochaine étape** : la rédaction du rapport E4.

------------------------------------------------------------------------------
## 2026-12-02 (finalisation de la documentation)

**Objectif du jour** : finir le projet avant la rédaction des rapports, pour que chaque critère
trouve sa preuve dans le dépôt.

**Fait** :
- **`docs/sources.md`** :
  - chaque source en un tableau (type, format, volume, table Bronze, besoins servis) ;
  - sa **méthode d'alimentation justifiée** : temps réel, micro-batch, batch planifié, à l'arrivée
    du fichier, ponctuel ;
  - une fiche par source (accès, licence, grain, script) ;
  - les problèmes de qualité constatés et leur traitement ;
  - les données disponibles mais non retenues.
- **`docs/modeles.md`** : la liste des données nécessaires à chaque besoin d'analyse, jusqu'à la
  colonne source, et la **justification de l'approche bottom-up**, appuyée sur l'ordre réel de
  construction de l'entrepôt.
- **`docs/architecture.md`** : la **comparaison des catalogues de données** (OpenMetadata, DataHub,
  Apache Atlas) selon les fonctionnalités, les connecteurs, les ressources (5 Go de mémoire
  mesurés pour OpenMetadata), les droits d'accès et l'exploitabilité.
- **La feuille de route** retrace les étapes réalisées, datées, et les dépendances réellement
  utilisées.
- **Le README** décrit le pipeline réalisé, et non plus prévu, ainsi que les tests et
  l'intégration continue tels qu'ils existent.

**Décisions prises** :
- **Le guide utilisateur reste hors du périmètre de la version 1**, avec Metabase. La
  documentation couvre l'installation, l'architecture, les données et les accès.

**Prochaine étape** : la recette sur une machine neuve, puis la rédaction du rapport E4.

------------------------------------------------------------------------------
