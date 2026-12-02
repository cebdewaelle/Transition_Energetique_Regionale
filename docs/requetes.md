# Requêtes d'extraction

Les requêtes SQL qui extraient les données de leurs systèmes de stockage : la base de référence
relationnelle (PostgreSQL), et le lac de données (tables Iceberg, lues par ClickHouse à travers
le catalogue Polaris). Pour chacune : ce qu'elle sélectionne et pourquoi, ses filtres et ses
jointures, puis les optimisations appliquées.

## Sommaire

1. [Base de référence (PostgreSQL)](#1-base-de-référence-postgresql)
2. [Lac de données (Iceberg, par ClickHouse)](#2-lac-de-données-iceberg-par-clickhouse)
3. [Datamarts, pour l'API REST (ClickHouse)](#3-datamarts-pour-lapi-rest-clickhouse)
4. [Optimisations, en résumé](#4-optimisations-en-résumé)

## 1. Base de référence (PostgreSQL)

Script : `src/transition_energetique_regionale/bronze_referentiel.py`. Il se connecte avec le
rôle `referentiel_lecture`, en lecture seule, et copie le référentiel dans le lac (`bronze.ref_*`).

### Régions

```sql
SELECT code_region, nom_region
FROM region
ORDER BY code_region
```

Toutes les régions, sans filtre : le référentiel ne contient déjà que les 12 régions
métropolitaines couvertes par éCO2mix (la Corse est exclue à l'import).

### Départements

```sql
SELECT d.code_departement, d.nom, d.code_region,
       d.longitude::double precision AS longitude,
       d.latitude::double precision AS latitude,
       d.population
FROM departement AS d
INNER JOIN region AS r ON r.code_region = d.code_region
ORDER BY d.code_departement
```

- **Conversion explicite** (`::double precision`) : les coordonnées sont exactes en base
  (`numeric(9,6)`) et deviennent des flottants pour le lac, dont le schéma et les lecteurs
  (météo, Silver) les attendent en `float64`.
- **Jointure interne** : un département sans région connue n'est pas extrait. La clé étrangère
  de la base l'interdit déjà ; la jointure garantit la même règle si la contrainte venait à
  manquer.
- **Colonnes nommées une à une**, dans l'ordre du schéma de la table Bronze : un ajout de
  colonne dans la base ne change pas la table du lac sans décision.

### Filières et variables météo

```sql
SELECT f.code_filiere, f.libelle, f.est_renouvelable, f.code_variable,
       v.libelle AS libelle_variable, v.unite, v.critere_ponderation
FROM filiere AS f
LEFT JOIN variable_meteo AS v ON v.code_variable = f.code_variable
ORDER BY f.code_filiere
```

- **Jointure externe gauche** : une filière sans variable météo (nucléaire, thermique) est
  gardée, avec des colonnes vides. Une jointure interne la ferait disparaître du lac.
- **Alias** (`libelle_variable`) : les deux tables ont une colonne `libelle`.

### Optimisations

- **Index** `departement_code_region_idx` sur la clé étrangère `departement.code_region` : il
  sert la jointure, et la vérification de la contrainte quand une région est modifiée. Sur
  94 départements, PostgreSQL peut préférer une lecture séquentielle, plus rapide à cette taille :
  l'index compte pour la croissance du référentiel, pas pour son volume actuel.
- **Rôle en lecture seule** : l'extraction ne peut rien modifier, et n'est pas bloquée par les
  verrous d'écriture.
- **Une requête par table, triée** : l'ordre de sortie est stable d'une extraction à l'autre, et
  la comparaison de deux extractions est directe.

## 2. Lac de données (Iceberg, par ClickHouse)

ClickHouse lit les tables Iceberg du lac sans les copier : sa base `polaris` est une connexion
au catalogue Polaris (moteur `DataLakeCatalog`). Les requêtes sont celles des modèles Silver de
dbt (`dbt/models/silver/`), exécutées avec le rôle `transformation`.

### éCO2mix consolidé : dédoublonnage du changement d'heure

```sql
SELECT assumeNotNull(code_insee_region) AS code_region,
       assumeNotNull(date_heure) AS horodatage,
       nullIf(consommation, 0) AS consommation,
       toInt64OrNull(eolien) AS eolien,
       ...
FROM polaris.`bronze.eco2mix_regional`
ORDER BY heure DESC
LIMIT 1 BY code_insee_region, date_heure
```

- **`LIMIT 1 BY`** garde une seule ligne par région et par instant. Le jour du passage à l'heure
  d'été, la source publie deux lignes pour le même instant UTC : `ORDER BY heure DESC` garde
  celle dont l'heure locale est la plus tardive, qui est la bonne.
- **`nullIf(consommation, 0)`** : une consommation nulle est une absence de mesure, pas une région
  qui ne consomme rien. Elle devient une valeur manquante, que les moyennes ignorent.
- **`toInt64OrNull(eolien)`** : la source publie l'éolien en texte. La conversion rend `NULL` sur
  une valeur illisible, au lieu d'arrêter la requête.

### éCO2mix temps réel : dernière valeur reçue

```sql
SELECT ...
FROM polaris.`bronze.eco2mix_temps_reel`
ORDER BY date_reception DESC, offset_kafka DESC
LIMIT 1 BY code_insee_region, date_heure
```

Le flux garantit « au moins une fois » : un même quart d'heure peut arriver plusieurs fois, et
RTE corrige parfois une valeur. La dernière reçue fait foi ; à heure de réception égale, la
position dans le topic (`offset_kafka`) départage.

### Registre des installations : filtres de périmètre

```sql
SELECT ...
FROM polaris.`bronze.registre`
WHERE coderegion IN (SELECT DISTINCT code_region FROM polaris.`bronze.ref_departements`)
  AND datederaccordement IS NULL
  AND puismaxinstallee IS NOT NULL
  AND codedepartement IS NOT NULL
```

- **Sous-requête `IN`** : seules les installations des 12 régions du référentiel sont gardées.
  Le périmètre est lu dans le référentiel, et non écrit en dur dans la requête.
- **`datederaccordement IS NULL`** : une installation déraccordée ne produit plus.
- **Puissance et département connus** : sans eux, une installation ne peut pas pondérer la météo.

### Optimisations

- **Élagage des partitions Iceberg** : les grandes tables Bronze (éCO2mix, météo, temps réel)
  sont partitionnées par mois ou par jour sur leur horodatage. Un filtre sur cet horodatage permet à ClickHouse d'écarter les fichiers
  hors période à partir des seules métadonnées. Mesure sur `bronze.eco2mix_regional`, filtrée
  sur un mois : **1 fichier Parquet lu sur 165**, les 164 autres écartés sans être ouverts
  (`use_iceberg_partition_pruning`, actif par défaut).
- **Lecture des seules colonnes utiles** : le format Parquet est en colonnes, et ClickHouse ne lit
  que celles que la requête cite.
- **Statistiques des métadonnées** : un comptage sans filtre est servi par les métadonnées
  Iceberg, sans lire aucun fichier.
- **`LIMIT 1 BY`** plutôt qu'une fonction de fenêtre (`row_number() OVER`) : un seul tri, sans
  matérialiser de colonne de rang.

## 3. Datamarts, pour l'API REST (ClickHouse)

Script : `src/transition_energetique_regionale/api/requetes.py`, avec l'utilisateur
`clickhouseApi` (rôle `analyste` : lecture des seuls datamarts).

### Requêtes paramétrées

Toutes les valeurs passent par des paramètres typés (`{code:String}`, `{debut:Date}`), liés par
ClickHouse, et ne sont jamais concaténées au texte SQL : une injection SQL est impossible.

```sql
SELECT mois, consommation_gwh, production_enr_gwh, taux_couverture_enr, ...
FROM marts.mart_couverture_mensuelle
WHERE code_region = {code:String}
  AND mois >= toStartOfMonth({debut:Date})
  AND mois <= toStartOfMonth({fin:Date})
ORDER BY mois
```

Une période absente devient l'intervalle le plus large que permet le type `Date`, ce qui évite
une variante de la requête par combinaison de filtres.

### Couverture annuelle : rapport des sommes

```sql
SELECT code_region, nom_region,
       conso AS consommation_gwh, enr AS production_enr_gwh,
       100 * enr / conso AS taux_couverture_enr, nb_mois
FROM (
    SELECT code_region, nom_region,
           sum(consommation_gwh) AS conso, sum(production_enr_gwh) AS enr, count() AS nb_mois
    FROM marts.mart_couverture_mensuelle
    WHERE toYear(mois) = {annee:UInt16}
    GROUP BY code_region, nom_region
)
ORDER BY code_region
```

- **Le taux annuel est le rapport des sommes**, et non la moyenne des taux mensuels : un mois
  d'hiver, où l'on consomme beaucoup, pèse plus qu'un mois d'été.
- **Sous-requête et alias distincts** (`conso`, `enr`) : dans ClickHouse, un alias identique au
  nom d'une colonne la masque dans le reste de la requête, et `sum(production_enr_gwh)`
  deviendrait une somme de somme (erreur rencontrée et corrigée).

### Pagination

```sql
SELECT count() AS total FROM marts.mart_consommation_dju WHERE ...;

SELECT date_jour, type_jour, nom_ferie, consommation_mwh, dju, ...
FROM marts.mart_consommation_dju
WHERE code_region = {code:String}
  AND date_jour >= {debut:Date} AND date_jour <= {fin:Date}
  AND ({type_jour:Nullable(String)} IS NULL OR type_jour = {type_jour:Nullable(String)})
ORDER BY date_jour
LIMIT {limite:UInt32} OFFSET {decalage:UInt32}
```

Le détail journalier peut compter près de 1 000 jours par région : il est renvoyé par pages
(100 jours par défaut, 1 000 au plus), avec le nombre total de jours pour que le client sache
combien de pages demander. Le filtre facultatif sur le type de jour garde une seule requête.

### Optimisations

- **Clé de tri des tables Gold** `(code_region, horodatage)` ou `(code_region, date_jour)` : le
  filtre sur la région, présent dans presque toutes les requêtes de l'API, utilise l'index
  primaire de ClickHouse, qui ne lit que les blocs de cette région.
- **Partitionnement par année** des faits : un filtre sur une année ne lit que sa partition.
- **Datamarts en vues** : les jointures sont écrites une fois, et les requêtes de l'API restent
  courtes. Les vues s'exécutent avec les droits de dbt (`SQL SECURITY DEFINER`) : l'analyste n'a
  besoin d'aucun droit sur les tables Gold.
- **Une connexion ouverte une seule fois** (`@cache`) et réutilisée par toutes les requêtes.

## 4. Optimisations, en résumé

| Optimisation | Où | Effet |
|---|---|---|
| Élagage des partitions Iceberg | lac (Bronze), par ClickHouse | 1 fichier lu sur 165 pour un mois d'éCO2mix |
| Format en colonnes (Parquet) | lac | seules les colonnes citées sont lues |
| Index primaire (clé de tri MergeTree) | entrepôt (Silver, Gold) | lecture des seuls blocs de la région demandée |
| Partitionnement par année | entrepôt | lecture des seules années demandées |
| `LIMIT 1 BY` | Silver | dédoublonnage en un seul tri |
| Index sur la clé étrangère | base de référence | jointure et contrôle de la contrainte |
| Requêtes paramétrées | API | aucune injection SQL possible |
| Pagination | API | réponses de taille bornée |
