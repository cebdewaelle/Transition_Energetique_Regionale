-- Un relevé toutes les 30 minutes, sauf le trou de la source au changement d'heure d'octobre :
-- 00:00 et 00:30 UTC manquent le dernier dimanche du mois. Renvoie les autres écarts.
with ecarts as (
    select
        code_region,
        horodatage,
        lagInFrame(horodatage) over (
            partition by code_region
            order by horodatage
            rows between unbounded preceding and unbounded following
        ) as precedent
    from {{ ref('silver_eco2mix') }}
)

select code_region, precedent, horodatage
from ecarts
where toYear(precedent) != 1970
    and dateDiff('minute', precedent, horodatage) != 30
    and not (
        dateDiff('minute', precedent, horodatage) = 90
        and toMonth(horodatage) = 10
        and toDayOfWeek(horodatage) = 7
        and toDayOfMonth(horodatage) >= 25
        and toHour(horodatage) = 1
        and toMinute(horodatage) = 0
    )
