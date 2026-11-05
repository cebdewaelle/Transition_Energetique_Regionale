-- Valeurs plausibles pour une région. Avant 2024, la production descend à quelques MW sous zéro.
-- Renvoie les lignes hors plage.
select code_region, horodatage, consommation, eolien, solaire, hydraulique, bioenergies
from {{ ref('silver_eco2mix') }}
where consommation not between 300 and 20000
    or eolien not between -50 and 10000
    or solaire not between -50 and 10000
    or hydraulique not between -50 and 12000
    or bioenergies not between 0 and 3000
    or (
        horodatage >= toDateTime64('2024-01-01 00:00:00', 6, 'UTC')
        and (eolien < 0 or solaire < 0 or hydraulique < 0)
    )
