{{ config(
    engine='MergeTree()',
    order_by='(code_region, horodatage)',
    partition_by='toYear(horodatage)'
) }}

select
    assumeNotNull(code_insee_region) as code_region,
    libelle_region as nom_region,
    assumeNotNull(date_heure) as horodatage,
    nature,
    nullIf(consommation, 0) as consommation,
    thermique,
    nucleaire,
    toInt64OrNull(eolien) as eolien,
    solaire,
    hydraulique,
    pompage,
    bioenergies,
    ech_physiques,
    stockage_batterie,
    destockage_batterie,
    eolien_terrestre,
    eolien_offshore,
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
    date_extraction
from {{ source('bronze', 'eco2mix_regional') }}
-- Changement d'heure de mars : on garde la ligne dont l'heure locale est la plus tardive.
order by heure desc
limit 1 by code_insee_region, date_heure
