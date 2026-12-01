-- Chaque région a une ligne pour chaque jour de dim_date, et chaque jour compte 48
-- demi-heures, ou 46 le dernier dimanche de mars (passage à l'heure d'été).
-- Renvoie les anomalies.
select r.code_region, d.date_jour, f.nb_releves
from {{ ref('dim_region') }} as r
cross join {{ ref('dim_date') }} as d
left join {{ ref('fait_energie_journaliere') }} as f
    on f.code_region = r.code_region
    and f.date_jour = d.date_jour
where coalesce(f.nb_releves, 0) != if(
    toMonth(d.date_jour) = 3 and toDayOfWeek(d.date_jour) = 7 and toDayOfMonth(d.date_jour) >= 25,
    46,
    48
)
