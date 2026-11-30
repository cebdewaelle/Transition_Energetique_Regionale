-- Chaque heure regroupe deux demi-heures, et toutes les régions ont les mêmes heures.
-- Seules manquent les heures des trous d'octobre d'éCO2mix (00:00 UTC du dernier dimanche).
-- Renvoie les anomalies.
with heures as (
    select horodatage, count() as nb_regions, min(nb_releves) as releves_min
    from {{ ref('fait_energie_horaire') }}
    group by horodatage
),

ecarts as (
    select
        horodatage,
        lagInFrame(horodatage) over (
            order by horodatage
            rows between unbounded preceding and unbounded following
        ) as precedente
    from heures
)

select horodatage, nb_regions, releves_min, 'heure incomplète' as anomalie
from heures
where nb_regions != (select count() from {{ ref('dim_region') }})
    or releves_min != 2

union all

select horodatage, null, null, 'heure manquante'
from ecarts
where toYear(precedente) != 1970
    and dateDiff('hour', precedente, horodatage) != 1
    and not (
        dateDiff('hour', precedente, horodatage) = 2
        and toMonth(horodatage) = 10
        and toDayOfWeek(horodatage) = 7
        and toDayOfMonth(horodatage) >= 25
        and toHour(horodatage) = 1
    )
