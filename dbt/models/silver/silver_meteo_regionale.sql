{{ config(
    engine='MergeTree()',
    order_by='(code_region, horodatage)',
    partition_by='toYear(horodatage)'
) }}

-- Moyenne pondérée des départements de chaque région, pour chaque heure (UTC).
select
    p.code_region as code_region,
    m.horodatage as horodatage,
    sum(m.temperature_2m * p.poids_population) as temperature_2m,
    sum(m.wind_speed_100m * p.poids_eolien) as wind_speed_100m,
    sum(m.shortwave_radiation * p.poids_solaire) as shortwave_radiation,
    sum(m.precipitation * p.poids_hydraulique) as precipitation,
    sum(m.snowfall * p.poids_hydraulique) as snowfall,
    sum(m.snow_depth * p.poids_hydraulique) as snow_depth,
    count() as nb_departements
from {{ ref('silver_meteo_horaire') }} as m
inner join {{ ref('silver_poids_departement') }} as p
    on p.code_departement = m.code_departement
group by p.code_region, m.horodatage
