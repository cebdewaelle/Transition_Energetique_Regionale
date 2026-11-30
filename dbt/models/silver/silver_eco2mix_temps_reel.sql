{{ config(
    engine='MergeTree()',
    order_by='(code_region, horodatage)',
    partition_by='toYear(horodatage)'
) }}

-- Une ligne par région et par quart d'heure : la valeur reçue en dernier. Le producteur relit
-- les dernières heures à chaque passage, et le consommateur garantit « au moins une fois » :
-- les doublons, et les valeurs corrigées par RTE, sont réglés ici.
select
    assumeNotNull(code_insee_region) as code_region,
    libelle_region as nom_region,
    assumeNotNull(date_heure) as horodatage,
    nature,
    consommation,
    thermique,
    nucleaire,
    eolien,
    solaire,
    hydraulique,
    toInt64OrNull(pompage) as pompage,
    bioenergies,
    ech_physiques,
    toInt64OrNull(stockage_batterie) as stockage_batterie,
    toInt64OrNull(destockage_batterie) as destockage_batterie,
    tco_thermique,
    tch_thermique,
    tco_nucleaire,
    tch_nucleaire,
    tco_eolien,
    tch_eolien,
    tco_solaire,
    tch_solaire,
    tco_hydraulique,
    tch_hydraulique,
    tco_bioenergies,
    tch_bioenergies,
    date_publication,
    date_reception
from {{ source('bronze', 'eco2mix_temps_reel') }}
order by date_reception desc, offset_kafka desc
limit 1 by code_insee_region, date_heure
