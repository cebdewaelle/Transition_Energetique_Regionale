# Les sources de données

Toutes les données de la plateforme, d'où elles viennent, comment elles sont collectées, ce qu'elles
valent et à quoi elles servent. Les données disponibles mais non retenues sont à la fin, avec la
raison de leur mise de côté.

## Sommaire

1. [Vue d'ensemble](#1-vue-densemble)
2. [Méthode d'alimentation de chaque source](#2-méthode-dalimentation-de-chaque-source)
3. [Fiches des sources](#3-fiches-des-sources)
4. [Qualité : ce que révèlent les sources, et ce qui en est fait](#4-qualité--ce-que-révèlent-les-sources-et-ce-qui-en-est-fait)
5. [Données disponibles non retenues](#5-données-disponibles-non-retenues)

## 1. Vue d'ensemble

| Source | Type | Format | Volume | Table Bronze | Besoins servis |
|---|---|---|---|---|---|
| éCO2mix consolidé (RTE, par l'ODRE) | fichier de données | Parquet | 2,9 millions de lignes depuis 2013 (export de 93 Mo) | `bronze.eco2mix_regional` | B1, B2 |
| éCO2mix temps réel (RTE, par l'ODRE) | service web, puis flux | JSON | 1 152 relevés par jour ; 105 000 sur 3 mois | `bronze.eco2mix_temps_reel` | B4 |
| Météo historique (Open-Meteo) | service web | JSON | 2,3 millions de lignes horaires | `bronze.meteo_horaire` | B2, et la météo de B1 |
| Registre des installations (RTE, par l'ODRE) | fichier de données | Parquet | 142 000 lignes par version | `bronze.registre` | B3, et la pondération de la météo |
| Départements et régions (API Géo) | service web | JSON | 94 départements, à partir d'environ 35 000 communes | base de référence, puis `bronze.ref_departements` et `bronze.ref_regions` | toutes les analyses régionales |
| Filières et variables météo | fichiers CSV versionnés | CSV | 10 filières, 4 variables | base de référence, puis `bronze.ref_filieres` | B1, B3 |
| Base de référence | base de données | PostgreSQL | 4 tables | `bronze.ref_*` | toutes |
| Jours fériés (Wikipédia) | page web (scraping) | HTML | 52 dates, de 2023 à 2026 | `bronze.ref_jours_feries` | B2 |

Les cinq types de sources sont représentés : service web (API REST), fichier de données, page web
(scraping), base de données, et système de données massives (le flux Redpanda et le lac Iceberg).

## 2. Méthode d'alimentation de chaque source

Les catégories : **temps réel** (chaque message est traité dès son arrivée, en flux continu) ;
**micro-batch** (de petits lots à intervalle court et régulier) ; **batch planifié** (un lot à une
date fixe) ; **batch à l'arrivée du fichier** (dès qu'une nouvelle version paraît) ; **batch
ponctuel** (lancé à la demande, au démarrage puis lors d'un changement).

| Source | Méthode | Déclenchement | Pourquoi |
|---|---|---|---|
| éCO2mix temps réel | **micro-batch** pour la collecte, **temps réel** pour le traitement | le producteur interroge l'API tous les quarts d'heure (Prefect) ; le consommateur lit le topic en continu et écrit par lots de 500 messages ou toutes les 60 secondes | la source n'est pas un flux : c'est une API mise à jour tous les quarts d'heure, avec environ 25 minutes de retard. Le flux commence dans Redpanda, qui découple la collecte de l'écriture et garantit qu'aucun relevé ne se perd. L'écriture par lots évite un fichier par message dans le lac. |
| Météo historique | **batch planifié**, mensuel | le 10 de chaque mois, à 6 h (flow `pipeline-meteo`), pour le mois écoulé | les archives d'Open-Meteo sont publiées avec quelques jours de retard, et les analyses sont mensuelles : un passage par mois suffit, chaque mois remplaçant sa seule partition |
| éCO2mix consolidé | **batch ponctuel** | à la demande, à chaque mise à jour publiée par RTE | les données consolidées puis définitives changent rarement, et l'export complet prend 8 minutes : un rechargement planifié chaque jour serait du gaspillage |
| Registre des installations | **batch à l'arrivée du fichier** | à chaque nouvelle version publiée ; la version de l'année est taguée (`registre-AAAA`) | le registre paraît en versions successives ; chacune s'ajoute à l'historique du parc (`fact_parc_installe`) |
| Départements et régions | **batch ponctuel** | à l'installation, puis lors d'une réforme territoriale | référentiel stable : la carte des régions date de 2016 |
| Filières et variables météo | **batch ponctuel** | à l'installation, puis à chaque modification des fichiers CSV | définitions internes, qui changent par décision |
| Base de référence vers Bronze | **batch ponctuel** | après chaque import du référentiel | le lac reçoit une copie du référentiel, lue par l'entrepôt |
| Jours fériés | **batch ponctuel** | une fois par an, pour ajouter l'année suivante | la liste des fériés ne change qu'à l'échelle de l'année |

## 3. Fiches des sources

### éCO2mix régional consolidé et définitif

| | |
|---|---|
| Producteur | RTE, publié sur l'ODRE (Open Data Réseaux Énergies) |
| Accès | export Parquet : `https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/eco2mix-regional-cons-def/exports/parquet` |
| Licence | Licence Ouverte 2.0 (Etalab) |
| Grain | une ligne par région et par demi-heure, en UTC (`date_heure`) |
| Périmètre | 12 régions de métropole, sans la Corse ; depuis le 1er janvier 2013 |
| Contenu | consommation ; production par filière (thermique, nucléaire, éolien, solaire, hydraulique, pompage, bioénergies) ; échanges ; stockage ; taux de couverture (`tco_*`) et taux de charge (`tch_*`) calculés par RTE |
| Script | `eco2mix.py` : téléchargement sans reprise possible, contrôle (nombre de lignes, régions attendues, même nombre de lignes par région), puis remplacement de la table |

Les taux de couverture publiés par RTE servent de référence : le test de réconciliation recalcule
le taux à partir des productions et retrouve celui de RTE, à 0,1 point près.

### éCO2mix régional temps réel

| | |
|---|---|
| Producteur | RTE, publié sur l'ODRE |
| Accès | API : `https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/eco2mix-regional-tr/exports/json` |
| Licence | Licence Ouverte 2.0 (Etalab) |
| Grain | une ligne par région et par quart d'heure, environ 25 minutes après le quart d'heure |
| Fenêtre | glissante, de 3 mois : elle commence là où s'arrêtent les données consolidées |
| Scripts | `temps_reel_producteur.py` (les 3 dernières heures, un message JSON par relevé, clé : la région) ; `temps_reel_consommateur.py` (écriture par lots, position validée après l'écriture) |
| Contrat du message | schéma JSON publié dans le registre de schémas de Redpanda (30 champs) |

### Météo historique

| | |
|---|---|
| Producteur | Open-Meteo, API d'archives : `https://archive-api.open-meteo.com/v1/archive` |
| Licence | CC BY 4.0 |
| Grain | une ligne par département et par heure, en UTC |
| Point de mesure | le point de grille le plus proche du centre du département (moyenne des centres de ses communes) |
| Variables | température à 2 m, vent à 100 m (hauteur des nacelles d'éoliennes), rayonnement solaire, précipitations, neige |
| Script | `open_meteo.py` : un appel par département et par mois, contrôle du nombre de lignes attendu, une partition par mois |

### Registre national des installations

| | |
|---|---|
| Producteur | RTE et les gestionnaires de réseau, publié sur l'ODRE |
| Accès | export Parquet : `https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/registre-national-installation-production-stockage-electricite-agrege/exports/parquet` |
| Licence | Licence Ouverte 2.0 (Etalab) |
| Grain | une installation, ou un regroupement communal des petites installations (sous le seuil de confidentialité) |
| Contenu | localisation (commune, département, région), filière, technologie, puissance installée, nombre d'installations, dates de raccordement et de mise en service |
| Script | `registre.py` : contrôle (nombre de lignes, régions attendues), remplacement de la table, puis tag de la version |

### Départements et régions

| | |
|---|---|
| Producteur | IGN et Insee, par l'API Géo : `https://geo.api.gouv.fr` |
| Licence | Licence Ouverte 2.0 (Etalab) |
| Calcul | pour chaque département : la population (somme de celles de ses communes) et le centre (moyenne des centres de ses communes) |
| Script | `referentiel.py` : import dans la base de référence, rejouable sans doublon |

### Filières et variables météo

Fichiers versionnés `donnees_reference/filieres.csv` et `donnees_reference/variables_meteo.csv` :
les filières de production, renouvelables ou non, et pour chaque variable météo son unité et son
critère de pondération régionale (population, puissance solaire, éolienne ou hydraulique).

### Base de référence

PostgreSQL, modélisée selon MERISE ([docs/modeles.md](modeles.md)). Lue par
`bronze_referentiel.py` avec un rôle en lecture seule, et copiée dans le lac
([docs/requetes.md](requetes.md)).

### Jours fériés

| | |
|---|---|
| Producteur | Wikipédia, page « Fêtes et jours fériés en France » |
| Licence | CC BY-SA 4.0 |
| Accès | scraping d'une **version figée** de la page (lien permanent), pour que le résultat ne change pas avec les modifications de l'article |
| Contenu | les jours fériés nationaux, et les deux jours propres à l'Alsace-Moselle |
| Script | `jours_feries.py` : extraction des tableaux, conversion des dates ; une entrée est écartée si sa date est illisible, si le jour de la semaine écrit ne correspond pas à la date, ou si une fête mobile ne respecte pas la date de Pâques, recalculée ; chaque année doit avoir tous ses fériés |

## 4. Qualité : ce que révèlent les sources, et ce qui en est fait

| Source | Constat | Traitement |
|---|---|---|
| éCO2mix consolidé | **336 doublons** : le jour du passage à l'heure d'été, deux lignes pour le même instant UTC | Silver garde celle dont l'heure locale est la plus tardive |
| éCO2mix consolidé | **trous d'octobre** : au passage à l'heure d'hiver, des demi-heures n'existent pas dans la source | gardés tels quels, et admis par le test de continuité |
| éCO2mix consolidé | l'éolien est publié **en texte**, avec 108 valeurs `-` et 12 `ND` | converti en nombre en Silver ; les valeurs illisibles deviennent vides |
| éCO2mix consolidé | **24 consommations manquantes** ou à zéro | converties en valeurs manquantes, que les moyennes ignorent |
| éCO2mix consolidé | une colonne sans nom (`column_30`), **entièrement vide** | conservée en Bronze, retirée en Silver |
| éCO2mix consolidé | des **heures dont les deux demi-heures se contredisent** | gardées et signalées (`est_suspecte`), comptées dans les datamarts |
| éCO2mix temps réel | les quarts d'heure à venir de la journée existent déjà, **sans valeur** | écartés par le producteur |
| éCO2mix temps réel | un même quart d'heure arrive **plusieurs fois** (relecture, garantie « au moins une fois », corrections de RTE) | Silver garde la dernière valeur reçue |
| Registre | **1 402 installations** hors des 12 régions, déraccordées, ou sans puissance ni département | exclues en Silver |
| Registre | des **regroupements suspects** | signalés par un test en avertissement |
| Météo | la position renvoyée est **recalée sur la grille** du modèle | conservée (`longitude_grille`, `latitude_grille`) pour la traçabilité |

## 5. Données disponibles non retenues

| Donnée | Source | Raison |
|---|---|---|
| Consommation par secteur (résidentiel, tertiaire, industrie) | portail de l'Agence ORE | hors des besoins de la version 1 |
| Débits des rivières | Hub'Eau, API hydrométrie | meilleur indicateur de l'hydraulique, mais une source de plus et un rattachement des stations aux régions : version ultérieure |
| Données infrarégionales (IRIS, communes) | Enedis, Insee | le projet compare des régions ; ce niveau amènerait les changements de codes géographiques et le secret statistique |
| éCO2mix national et des métropoles | ODRE | hors du périmètre régional |
| DJU selon la méthode des professionnels de l'énergie (COSTIC) | calcul à partir des mêmes températures | méthode « météo » retenue, plus simple à expliquer ; la comparaison des deux est une piste d'analyse |
| Remplissage des lacs de barrage | — | aucune donnée régionale publiée |
