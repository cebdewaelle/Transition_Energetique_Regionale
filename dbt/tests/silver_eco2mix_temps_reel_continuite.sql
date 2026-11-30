-- Un relevé tous les quarts d'heure, sauf le trou de la source au changement d'heure d'octobre :
-- 00:00 à 00:45 UTC manquent le dernier dimanche du mois. Renvoie les autres écarts.
with ecarts as (
    select
        code_region,
        horodatage,
        lagInFrame(horodatage) over (
            partition by code_region
            order by horodatage
            rows between unbounded preceding and unbounded following
        ) as precedent
    from {{ ref('silver_eco2mix_temps_reel') }}
)

select code_region, precedent, horodatage
from ecarts
where toYear(precedent) != 1970
    and dateDiff('minute', precedent, horodatage) != 15
    and not (
        dateDiff('minute', precedent, horodatage) = 75
        and toMonth(horodatage) = 10
        and toDayOfWeek(horodatage) = 7
        and toDayOfMonth(horodatage) >= 25
        and toHour(horodatage) = 1
        and toMinute(horodatage) = 0
    )
