-- Pour chaque doublon de la source, la ligne gardée est celle de l'heure locale la plus tardive.
with doublons as (
    select
        assumeNotNull(code_insee_region) as code_region,
        assumeNotNull(date_heure) as horodatage,
        argMax(consommation, heure) as consommation_attendue
    from {{ source('bronze', 'eco2mix_regional') }}
    group by code_region, horodatage
    having count() > 1
)

select doublons.code_region, doublons.horodatage, silver.consommation, doublons.consommation_attendue
from doublons
inner join {{ ref('silver_eco2mix') }} as silver
    on doublons.code_region = silver.code_region
    and doublons.horodatage = silver.horodatage
where silver.consommation != doublons.consommation_attendue
