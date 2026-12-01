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
