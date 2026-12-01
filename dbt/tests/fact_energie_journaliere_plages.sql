-- Valeurs plausibles pour une région et un jour. Renvoie les lignes hors plage.
select code_region, date_jour, consommation_mwh, taux_couverture_enr, dju,
    temperature_min, temperature_max, precipitation_mm
from {{ ref('fact_energie_journaliere') }}
where consommation_mwh <= 0
    or production_enr_mwh < 0
    or taux_couverture_enr not between 0 and 400
    or dju not between 0 and 30
    or temperature_min > temperature_max
    or temperature_min < -30
    or temperature_max > 50
    or precipitation_mm not between 0 and 200
