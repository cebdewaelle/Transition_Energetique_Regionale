-- Pour chaque quart d'heure reçu plusieurs fois, Silver garde la valeur reçue en dernier.
-- Renvoie les quarts d'heure où ce n'est pas le cas.
with dernieres as (
    select
        assumeNotNull(code_insee_region) as code_region,
        assumeNotNull(date_heure) as horodatage,
        argMax(consommation, tuple(date_reception, offset_kafka)) as consommation_attendue
    from {{ source('bronze', 'eco2mix_temps_reel') }}
    group by code_region, horodatage
    having count() > 1
)

select d.code_region, d.horodatage, s.consommation, d.consommation_attendue
from dernieres as d
inner join {{ ref('silver_eco2mix_temps_reel') }} as s
    on s.code_region = d.code_region and s.horodatage = d.horodatage
where s.consommation != d.consommation_attendue
