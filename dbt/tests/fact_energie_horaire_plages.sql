-- Valeurs plausibles pour une région. Renvoie les lignes hors plage.
select code_region, horodatage, consommation_mw, production_enr_mw, taux_couverture_enr, heure_locale
from {{ ref('fact_energie_horaire') }}
where consommation_mw not between 300 and 20000
    or production_enr_mw < 0
    or taux_couverture_enr not between 0 and 400
    or heure_locale not between 0 and 23
