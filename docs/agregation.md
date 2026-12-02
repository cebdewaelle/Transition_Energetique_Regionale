# Agrégation, nettoyage et homogénéisation des données

Comment les données brutes du lac (Bronze) deviennent un jeu de données unique, propre et
cohérent : les modèles Silver nettoient et homogénéisent chaque source, les modèles Gold les
croisent dans un modèle en constellation, et les datamarts répondent aux besoins d'analyse.
Toutes les transformations sont des modèles dbt (`dbt/models/`), exécutés sur ClickHouse.

## Sommaire

1. [Dépendances et commandes](#1-dépendances-et-commandes)
2. [Enchaînement](#2-enchaînement)
3. [Silver : nettoyer et homogénéiser chaque source](#3-silver--nettoyer-et-homogénéiser-chaque-source)
4. [Gold : croiser les sources](#4-gold--croiser-les-sources)
5. [Datamarts : répondre aux besoins](#5-datamarts--répondre-aux-besoins)
6. [Contrôles de qualité](#6-contrôles-de-qualité)
7. [Volumes](#7-volumes)

## 1. Dépendances et commandes

- **Outils** : dbt-core 1.12 et dbt-clickhouse 1.10 (installés par `uv sync`), ClickHouse 26.8
  (stack Docker).
- **Connexion** : `dbt/profiles.yml`, avec l'utilisateur `clickhouseDbt` (rôle `transformation` :
  lecture du lac, écriture dans `silver`, `gold` et `marts`). Ses identifiants sont lus dans
  l'environnement.
- **Période d'analyse** : `vars` de `dbt/dbt_project.yml` (du 1er janvier 2024 au 1er septembre
  2026, en jours locaux), commune à toutes les sources.

```bash
set -a; . ./.env; set +a          # identifiants de ClickHouse dans l'environnement
cd dbt
uv run dbt build                  # modèles et tests, dans l'ordre des dépendances
uv run dbt build --select silver_eco2mix+   # un modèle et tout ce qui en dépend
uv run dbt docs generate && uv run dbt docs serve   # documentation et lignage
```

En exploitation, le flow Prefect `pipeline-meteo` lance `dbt run`, puis `dbt docs generate`, puis
`dbt test`, après chaque chargement mensuel de la météo : `dbt test` vient en dernier, pour que
`run_results.json` garde les résultats des tests.

## 2. Enchaînement

dbt déduit l'ordre des modèles de leurs références (`source()`, `ref()`) :

```
Bronze (Iceberg)            Silver (ClickHouse)            Gold (ClickHouse)           Datamarts (vues)
eco2mix_regional     ──►  silver_eco2mix          ──┬──►  fact_energie_horaire  ──►  mart_couverture_mensuelle
                                                    └──►  fact_energie_journaliere ─►  mart_consommation_dju
meteo_horaire        ──►  silver_meteo_horaire    ──┐
registre             ──►  silver_registre ──► silver_poids_departement
ref_departements     ──────────────────────────────┴──►  silver_meteo_regionale (pondérée)
registre             ──►  silver_registre         ──►  fact_parc_installe
ref_regions, ref_departements                      ──►  dim_region               ──►  mart_regions
ref_filieres                                       ──►  dim_filiere
ref_jours_feries                                   ──►  dim_date
eco2mix_temps_reel   ──►  silver_eco2mix_temps_reel
```

Le lignage complet, colonne par colonne, est aussi visible dans le catalogue de données
(OpenMetadata) et dans `dbt docs`.

## 3. Silver : nettoyer et homogénéiser chaque source

Une table Silver par source, au même grain que la source, avec des noms, des types et des
unités homogènes : `code_region`, `code_departement`, `horodatage` (UTC), puissances en MW.

| Modèle | Nettoyage | Homogénéisation |
|---|---|---|
| `silver_eco2mix` | **doublons du changement d'heure** : le jour du passage à l'heure d'été, deux lignes pour le même instant UTC ; celle dont l'heure locale est la plus tardive est gardée (`LIMIT 1 BY`). **Consommation à 0** : absence de mesure, convertie en valeur manquante. | `code_insee_region` → `code_region`, `date_heure` → `horodatage` (UTC) ; l'éolien, publié en texte, converti en entier (`NULL` si illisible) |
| `silver_eco2mix_temps_reel` | **doublons du flux** (« au moins une fois », et relecture des dernières heures par le producteur) : la dernière valeur reçue fait foi | mêmes noms et types qu'`silver_eco2mix` ; pompage et batteries, publiés en texte, convertis en entiers |
| `silver_meteo_horaire` | lignes sans département ni horodatage interdites (tests sur la source) | horodatage en UTC, unités d'Open-Meteo conservées et documentées (°C, m/s, W/m², mm, cm) |
| `silver_registre` | **hors périmètre** : installations hors des 12 régions ; **déraccordées** ; **sans puissance ni département** | puissance convertie de kW en MW ; une colonne `est_agregee` distingue une installation d'un regroupement communal de petites installations |
| `silver_poids_departement` | départements sans installation d'une filière : poids nul, et non absent (`coalesce`) | part de chaque département dans sa région, pour la population et pour la puissance solaire, éolienne et hydraulique |
| `silver_meteo_regionale` | — | météo des départements agrégée par région et par heure, chaque variable **pondérée par ce qu'elle doit expliquer** : la température par la population (on consomme là où l'on habite), le vent par la puissance éolienne, le rayonnement par la puissance solaire, les précipitations par la puissance hydraulique |

## 4. Gold : croiser les sources

Un modèle en constellation : trois dimensions partagées par trois tables de faits.

| Modèle | Grain | Règles |
|---|---|---|
| `dim_region` | une région | nom, population, nombre de départements |
| `dim_filiere` | une filière | libellé, renouvelable ou non, variable météo associée |
| `dim_date` | un jour local (Europe/Paris) | année, trimestre, mois, jour de la semaine, week-end, saison, période de chauffe, **jours fériés** issus du scraping de Wikipédia, nationaux et propres à l'Alsace-Moselle ; un jour férié se consomme comme un dimanche (`type_jour`) |
| `fact_energie_horaire` | région × heure UTC | **moyenne des deux demi-heures** d'éCO2mix, croisée avec la météo régionale de la même heure ; production renouvelable et taux de couverture calculés ; **heure suspecte** signalée quand le taux calculé s'écarte du taux publié par RTE |
| `fact_energie_journaliere` | région × jour local | **énergie** : la somme des puissances moyennes horaires (une heure à X MW représente X MWh) ; une demi-heure sans valeur prend celle de l'autre demi-heure de l'heure, au lieu de faire perdre son énergie au jour ; **DJU** calculés par département avant d'être pondérés |
| `fact_parc_installe` | région × filière × version du registre | **chargement incrémental** : chaque version du registre s'ajoute aux précédentes, ce qui permet de suivre l'évolution du parc ; une relance le même jour remplace la version du jour |

**Fuseaux horaires** : tout est stocké en UTC. Le jour local, l'heure locale et la journée d'énergie
sont calculés en heure de Paris, ce qui donne des journées de 23 ou 25 heures aux changements
d'heure, comme dans la réalité.

## 5. Datamarts : répondre aux besoins

Des vues sur Gold, exécutées avec les droits de dbt : l'analyste n'a accès qu'à elles.

| Datamart | Besoin | Contenu |
|---|---|---|
| `mart_couverture_mensuelle` | B1 : quelle part de la consommation les renouvelables couvrent-elles, par région et par mois ? | consommation, production renouvelable, taux de couverture (rapport des sommes), part de chaque filière, nombre d'heures suspectes |
| `mart_consommation_dju` | B2 : comment la température et les DJU expliquent-ils la consommation ? | consommation du jour, par habitant, DJU, températures, type de jour |
| `mart_parc_installe` | B3 : comment évolue le parc installé, par filière et par région ? | puissance installée et nombre d'installations, par région, filière et version du registre, avec les libellés |
| `mart_regions` | référentiel des régions pour les autres datamarts | code, nom, population, nombre de départements |

## 6. Contrôles de qualité

`dbt build` exécute 175 tests après chaque modèle. Un test en erreur arrête les modèles qui en
dépendent ; un test en avertissement signale une anomalie connue sans bloquer.

| Type de test | Nombre | Exemples |
|---|---|---|
| Valeurs obligatoires (`not_null`) | 111 | région, horodatage, consommation |
| Unicité (`unique`) | 9 | un code par région, par filière, par département |
| Intégrité référentielle (`relationships`) | 14 | chaque département de la météo existe dans le référentiel |
| Valeurs admises (`accepted_values`) | 5 | nature des données éCO2mix, code de filière, portée d'un jour férié, type de jour |
| Tests métier (requêtes SQL) | 36 | **unicité** sur plusieurs colonnes (une ligne par région et par heure), **complétude** (aucune heure manquante sur la période), **plages** de valeurs plausibles, **continuité** des séries, **réconciliation** avec les totaux publiés par RTE, sommes des poids égales à 1 |

Deux tests sont des avertissements, pour des anomalies de la source elle-même, gardées et
signalées plutôt que corrigées : des regroupements suspects dans le registre, et des heures
d'éCO2mix dont les deux demi-heures se contredisent (`est_suspecte`).

## 7. Volumes

| Couche | Table | Lignes | Taille |
|---|---|---|---|
| Bronze → Silver | éCO2mix consolidé | 2 874 816 → 2 874 480 (336 doublons du changement d'heure retirés) | 119 Mo |
| | Météo horaire | 2 334 960 → 2 334 960 | 24 Mo |
| | Registre | 141 589 → 140 187 (1 402 installations hors périmètre ou déraccordées) | 2,5 Mo |
| | éCO2mix temps réel | 104 860 → 104 448 (doublons du flux réglés) | 6 Mo |
| Silver | Météo régionale (pondérée) | 298 080 | 9 Mo |
| Gold | `fact_energie_horaire` | 280 464 | 17 Mo |
| | `fact_energie_journaliere` | 11 688 | 0,8 Mo |
| | `fact_parc_installe` | 273 | — |
| | `dim_date`, `dim_region`, `dim_filiere` | 974, 12, 10 | — |

Les volumes évoluent avec les mises à jour des sources : ceux-ci sont du 1er décembre 2026.
