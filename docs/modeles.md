# Modèles de données

Deux bases, deux méthodes :
- la **base de référence** (PostgreSQL), modélisée selon MERISE : modèle conceptuel (MCD),
  logique (MLD) et physique (MPD) ;
- l'**entrepôt** (ClickHouse, couche Gold), modélisé en **constellation** : des tables de faits
  qui partagent des dimensions.

## Sommaire

1. [Base de référence : MCD](#1-base-de-référence--mcd)
2. [Base de référence : MLD](#2-base-de-référence--mld)
3. [Base de référence : MPD](#3-base-de-référence--mpd)
4. [Entrepôt : modèle en constellation](#4-entrepôt--modèle-en-constellation)
5. [Entrepôt : les données nécessaires à chaque besoin](#5-entrepôt--les-données-nécessaires-à-chaque-besoin)
6. [Entrepôt : une construction bottom-up](#6-entrepôt--une-construction-bottom-up)

## 1. Base de référence : MCD

**Entités** (identifiant souligné dans le schéma, ici en gras) :

| Entité | Propriétés |
|---|---|
| RÉGION | **code_region**, nom_region |
| DÉPARTEMENT | **code_departement**, nom, population, longitude, latitude |
| FILIÈRE | **code_filiere**, libelle, est_renouvelable |
| VARIABLE_MÉTÉO | **code_variable**, libelle, unite, critere_ponderation |
| UTILISATEUR | **identifiant**, hash_mot_de_passe, profil, actif, cree_le, derniere_connexion, desactive_le |

**Associations** :

| Association | Entités | Cardinalités | Lecture |
|---|---|---|---|
| APPARTENIR | DÉPARTEMENT — RÉGION | DÉPARTEMENT (1,1) — RÉGION (1,n) | un département appartient à une seule région ; une région compte au moins un département |
| EXPLIQUER | VARIABLE_MÉTÉO — FILIÈRE | FILIÈRE (0,1) — VARIABLE_MÉTÉO (0,n) | une filière est expliquée par au plus une variable météo (aucune pour le nucléaire ou le thermique) ; une variable explique zéro, une ou plusieurs filières |

UTILISATEUR (les comptes de l'API REST) n'est associé à aucune autre entité : il est rangé dans
un schéma séparé (`api`), avec ses propres droits, parce qu'il contient des données personnelles.

## 2. Base de référence : MLD

Notation : clé primaire en gras, clé étrangère précédée de `#`.

- REGION (**code_region**, nom_region)
- DEPARTEMENT (**code_departement**, nom, population, longitude, latitude, #code_region)
- VARIABLE_METEO (**code_variable**, libelle, unite, critere_ponderation)
- FILIERE (**code_filiere**, libelle, est_renouvelable, #code_variable)
- UTILISATEUR (**identifiant**, hash_mot_de_passe, profil, actif, cree_le, derniere_connexion, desactive_le)

Règles de passage : une association de cardinalités (1,1)–(1,n) ou (0,1)–(0,n) devient une clé
étrangère du côté de la cardinalité maximale 1. Elle est obligatoire (`NOT NULL`) quand la
cardinalité minimale est 1 (DÉPARTEMENT), facultative quand elle est 0 (FILIÈRE).

## 3. Base de référence : MPD

Le modèle physique est le script `docker/postgres/referentiel.sql` (référentiel) et
`docker/postgres/api.sql` (comptes), exécutés à la création de la base. Ses choix :

| Choix | Où | Raison |
|---|---|---|
| Codes en `varchar` | `code_region varchar(2)`, `code_departement varchar(3)` | les codes officiels gardent leur zéro initial (`01`) et peuvent contenir une lettre (`2A`) |
| Coordonnées en `numeric(9,6)` | `departement.longitude`, `departement.latitude` | valeur exacte et précision déclarée : 6 décimales, environ 11 cm, en WGS 84 (le système de l'API Géo et d'Open-Meteo). Pas de type géographique (PostGIS) : la base ne fait aucun calcul spatial |
| Contraintes de domaine (`CHECK`) | population positive ; longitude entre -6 et 10 ; latitude entre 41 et 52 ; critère de pondération parmi 4 valeurs ; identifiant au format `[a-z0-9_.-]` | une valeur aberrante est refusée à l'import, et non découverte à l'analyse |
| Clés étrangères | `departement.code_region`, `filiere.code_variable` | les associations du MCD ; un département sans région est impossible |
| Unicité | `region.nom_region` | deux régions ne portent pas le même nom |
| Index | `departement_code_region_idx` | jointures département → région, et contrôle de la clé étrangère |
| Hachage | `hash_mot_de_passe` commence par `$argon2` | aucun mot de passe en clair ne peut être enregistré |
| Schéma séparé | `api.utilisateur` | droits distincts : le rôle du référentiel n'y a pas accès |

Création et vérification : [docs/installation.md](installation.md), étape 4.

## 4. Entrepôt : modèle en constellation

Trois tables de faits, à trois grains différents, partagent trois dimensions. *Description du
schéma* : `dim_region` est reliée aux trois faits par `code_region` ; `dim_date` aux deux faits
d'énergie par `date_jour` ; `dim_filiere` au parc installé par `code_filiere`. Chaque relation
est de type « un à plusieurs ». Les colonnes de chaque table sont reprises dans le tableau qui
suit le schéma.

```mermaid
erDiagram
    dim_region ||--o{ fact_energie_horaire : code_region
    dim_region ||--o{ fact_energie_journaliere : code_region
    dim_region ||--o{ fact_parc_installe : code_region
    dim_date ||--o{ fact_energie_horaire : date_jour
    dim_date ||--o{ fact_energie_journaliere : date_jour
    dim_filiere ||--o{ fact_parc_installe : code_filiere

    dim_region {
        String code_region PK
        String nom_region
        Int64 population
        UInt64 nb_departements
    }
    dim_date {
        Date date_jour PK
        UInt16 annee
        UInt8 trimestre
        UInt8 mois
        UInt8 jour_semaine
        UInt8 est_weekend
        String saison
        UInt8 est_periode_chauffe
        UInt8 est_ferie
        UInt8 est_ferie_alsace_moselle
        String nom_ferie
        String type_jour
    }
    dim_filiere {
        String code_filiere PK
        String libelle
        Bool est_renouvelable
        String code_variable
        String critere_ponderation
    }
    fact_energie_horaire {
        String code_region FK
        DateTime horodatage
        Date date_jour FK
        UInt8 heure_locale
        Float64 consommation_mw
        Float64 production_enr_mw
        Float64 taux_couverture_enr
        UInt8 est_suspecte
        Float64 temperature_2m
        Float64 wind_speed_100m
        Float64 shortwave_radiation
    }
    fact_energie_journaliere {
        String code_region FK
        Date date_jour FK
        Float64 consommation_mwh
        Float64 production_enr_mwh
        Float64 taux_couverture_enr
        Float64 dju
        Float64 temperature_min
        Float64 temperature_max
    }
    fact_parc_installe {
        String code_region FK
        String code_filiere FK
        Date32 date_extraction
        Float64 puissance_mw
        Int64 nb_installations
    }
```

| Table | Grain | Mesures | Dimensions |
|---|---|---|---|
| `fact_energie_horaire` | région × heure (UTC) | puissances moyennes par filière (MW), taux de couverture, météo régionale | région, date |
| `fact_energie_journaliere` | région × jour local | énergies (MWh), DJU, températures, précipitations | région, date |
| `fact_parc_installe` | région × filière × version du registre | puissance installée (MW), nombre d'installations | région, filière |

**Pourquoi une constellation**, et non une étoile unique : les trois faits n'ont ni le même grain
(heure, jour, version annuelle du registre) ni les mêmes dimensions (la filière ne concerne que
le parc installé). Les réunir dans une seule table de faits multiplierait les lignes ou les
valeurs vides. Les dimensions partagées (région, date) gardent les analyses croisées cohérentes :
le taux de couverture d'un mois et la puissance installée de la même région se comparent sur
les mêmes clés.

**Pourquoi des dimensions dénormalisées** (et non un flocon) : `dim_date` porte directement les
jours fériés et les saisons, `dim_filiere` sa variable météo. Ces petites tables (974, 10 et
12 lignes) n'ont rien à gagner à être découpées, et une jointure de moins simplifie les requêtes
des analystes.

Les règles de calcul de chaque table sont détaillées dans [agregation.md](agregation.md).

## 5. Entrepôt : les données nécessaires à chaque besoin

Chaque besoin d'analyse, les indicateurs qu'il demande, et pour chacun la donnée source qui le
permet, jusqu'à la colonne. Une donnée qui ne sert aucun besoin n'est pas montée en Gold.

### B1 : quelle part de la consommation les renouvelables couvrent-elles, par région et par mois ?

| Indicateur | Données nécessaires | Source (table Bronze, colonnes) | Gold | Datamart |
|---|---|---|---|---|
| Consommation | consommation par région et par demi-heure | `eco2mix_regional` : `code_insee_region`, `date_heure`, `consommation` | `fact_energie_horaire.consommation_mw` | `mart_couverture_mensuelle.consommation_gwh` |
| Production renouvelable, par filière | éolien, solaire, hydraulique, bioénergies | `eco2mix_regional` : `eolien`, `solaire`, `hydraulique`, `bioenergies` | `fact_energie_horaire.*_mw`, `production_enr_mw` | `production_enr_gwh`, `part_eolien`, `part_solaire`, `part_hydraulique`, `part_bioenergies` |
| Taux de couverture | les deux précédents | — | `taux_couverture_enr` | `taux_couverture_enr` (rapport des sommes du mois) |
| Contrôle du taux | taux de couverture publiés par RTE | `eco2mix_regional` : `tco_eolien`, `tco_solaire`, `tco_hydraulique`, `tco_bioenergies` | `taux_couverture_enr_rte` | — (test de réconciliation) |
| Qualité | heures dont les demi-heures se contredisent | calculé | `est_suspecte` | `nb_heures_suspectes` |
| Libellé et regroupement | nom de la région | référentiel : `ref_regions.nom_region` | `dim_region` | `nom_region` |

### B2 : comment la température et les DJU expliquent-ils la consommation ?

| Indicateur | Données nécessaires | Source (table Bronze, colonnes) | Gold | Datamart |
|---|---|---|---|---|
| Consommation du jour | consommation horaire, ramenée au jour local | `eco2mix_regional` : `consommation`, `date_heure` | `fact_energie_journaliere.consommation_mwh` | `mart_consommation_dju.consommation_mwh` |
| Consommation par habitant | population de la région | référentiel : `ref_departements.population` | `dim_region.population` | `consommation_kwh_par_habitant` |
| Températures et DJU | température horaire par département ; poids de chaque département (population) | `meteo_horaire` : `code_departement`, `horodatage`, `temperature_2m` ; `ref_departements.population` | `temperature_min`, `temperature_max`, `dju` | `temperature_min`, `temperature_max`, `dju` |
| Type de jour | jours fériés, nationaux et d'Alsace-Moselle ; jour de la semaine | `ref_jours_feries` : `date_ferie`, `nom`, `portee` | `dim_date` : `est_ferie`, `est_weekend`, `type_jour` | `type_jour`, `nom_ferie` |
| Calendrier | saison, période de chauffe | calculé | `dim_date` : `saison`, `est_periode_chauffe` | `saison`, `est_periode_chauffe` |

### B3 : comment évolue le parc installé, par filière et par région ?

| Indicateur | Données nécessaires | Source (table Bronze, colonnes) | Gold | Datamart |
|---|---|---|---|---|
| Puissance installée | puissance de chaque installation, sa filière, sa région | `registre` : `puismaxinstallee`, `codefiliere`, `coderegion` | `fact_parc_installe.puissance_mw` | `mart_parc_installe.puissance_mw` |
| Nombre d'installations | nombre d'installations par ligne (regroupements communaux) | `registre` : `nbinstallations` | `nb_installations` | `nb_installations` |
| Évolution | date de la version du registre | `registre` : `date_extraction` | `date_extraction` | `date_version` |
| Filière | libellé, renouvelable ou non | référentiel : `ref_filieres` | `dim_filiere` | `libelle_filiere`, `est_renouvelable` |
| Périmètre | installations raccordées, de puissance et de département connus | `registre` : `datederaccordement`, `codedepartement` | filtre de `silver_registre` | — |

### La météo qui explique la production (B1, analyses à venir)

| Indicateur | Données nécessaires | Source | Gold |
|---|---|---|---|
| Vent, rayonnement, précipitations, par région | météo horaire par département, pondérée par la puissance installée de la filière qu'elle explique | `meteo_horaire` : `wind_speed_100m`, `shortwave_radiation`, `precipitation` ; `registre` : puissance par département et par filière | `fact_energie_horaire` : `wind_speed_100m`, `shortwave_radiation`, `precipitation` |

Ces colonnes sont prêtes dans Gold pour expliquer la production éolienne, solaire et hydraulique,
sans datamart dédié dans la version 1.

## 6. Entrepôt : une construction bottom-up

L'entrepôt a été construit **de bas en haut** (bottom-up, la démarche de Ralph Kimball) : un besoin
d'analyse après l'autre, chacun avec sa table de faits et son datamart, sur des dimensions
partagées dès le départ.

| Ordre | Étape | Besoin |
|---|---|---|
| 1 | Silver de chaque source : nettoyage, homogénéisation | — |
| 2 | `dim_region`, `dim_date`, puis `fact_energie_horaire` | B1 |
| 3 | `fact_energie_journaliere`, avec les DJU | B2 |
| 4 | `dim_filiere`, puis `fact_parc_installe` | B3 |
| 5 | `mart_couverture_mensuelle`, puis `mart_consommation_dju` | B1, B2 |
| 6 | jours fériés ajoutés à `dim_date`, sans rien changer aux faits | B2 |
| 7 | `mart_parc_installe` | B3 |

**Pourquoi bottom-up**, et non top-down (un entrepôt d'entreprise normalisé d'abord, à la manière de
Bill Inmon, dont on tire ensuite les datamarts) :

| Caractéristique du projet | Ce qu'elle impose |
|---|---|
| **Des besoins connus et peu nombreux** (B1 à B3), exprimés par les chargés d'études | partir des questions plutôt que d'un modèle général de toutes les données |
| **Une seule personne pour construire**, par sprints courts | livrer un besoin complet à chaque étape, utilisable aussitôt |
| **Un volume modeste** (moins d'un gigaoctet en Gold et Silver) | pas besoin d'une couche intermédiaire normalisée pour maîtriser la volumétrie |
| **Des sources homogènes et publiques**, déjà au grain régional | peu d'intégration entre systèmes, ce qui fait la force du top-down |
| **Des mises à jour mensuelles, ou ponctuelles** | un fait de plus s'ajoute sans reprendre les autres |

**Le risque du bottom-up**, des datamarts incohérents entre eux, est écarté par les **dimensions
conformes** : `dim_region` et `dim_date` sont partagées par tous les faits. L'étape 6 le montre :
les jours fériés se sont ajoutés à `dim_date`, et tous les faits qui l'utilisent en ont profité,
sans modification.

La couche Silver joue le rôle de zone de préparation commune : chaque source y est nettoyée une
seule fois, puis réutilisée par plusieurs faits (éCO2mix par les deux faits d'énergie, le registre
par le parc et par la pondération de la météo).

