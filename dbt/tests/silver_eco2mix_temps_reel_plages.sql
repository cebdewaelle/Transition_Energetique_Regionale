-- Valeurs plausibles pour une région, comme pour les données consolidées. Renvoie les lignes hors plage.
select code_region, horodatage, consommation, eolien, solaire, hydraulique, bioenergies
from {{ ref('silver_eco2mix_temps_reel') }}
where consommation not between 300 and 20000
    or eolien not between -50 and 10000
    or solaire not between -50 and 10000
    or hydraulique not between -50 and 12000
    or bioenergies not between 0 and 3000
