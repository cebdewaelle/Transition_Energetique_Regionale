-- Chaque moyenne régionale intègre tous les départements de la région, et chaque région a
-- autant d'heures que la météo départementale. Sinon, les poids ne font plus 1 et la moyenne
-- est faussée. Renvoie les régions et les heures en défaut.
with departements as (
    select code_region, count() as nb_attendu
    from {{ source('bronze', 'ref_departements') }}
    group by code_region
),

heures as (
    select uniqExact(horodatage) as nb_heures from {{ ref('silver_meteo_horaire') }}
),

par_region as (
    select code_region, count() as nb_heures
    from {{ ref('silver_meteo_regionale') }}
    group by code_region
)

select m.code_region, m.horodatage, m.nb_departements, d.nb_attendu, null as nb_heures
from {{ ref('silver_meteo_regionale') }} as m
inner join departements as d on d.code_region = m.code_region
where m.nb_departements != d.nb_attendu

union all

select d.code_region, null, null, null, coalesce(r.nb_heures, 0)
from departements as d
cross join heures as h
left join par_region as r on r.code_region = d.code_region
where coalesce(r.nb_heures, 0) != h.nb_heures
