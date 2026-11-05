-- Les seules valeurs vides admises sont celles constatées dans la source :
-- - le premier relevé de chaque fichier annuel, à minuit locale le 1er janvier ;
-- - l'éolien sur une partie de 2013 ;
-- - la consommation à 0 en Île-de-France, le 23 août 2026.
with lignes as (
    select
        *,
        toMonth(horodatage) = 12 and toDayOfMonth(horodatage) = 31
            and toHour(horodatage) = 23 and toMinute(horodatage) = 0 as debut_de_fichier
    from {{ ref('silver_eco2mix') }}
)

select code_region, horodatage, consommation, eolien, solaire, hydraulique, bioenergies
from lignes
where not debut_de_fichier
    and (
        solaire is null
        or hydraulique is null
        or bioenergies is null
        or (eolien is null and toYear(horodatage) != 2013)
        or (
            consommation is null
            and not (code_region = '11' and horodatage = toDateTime64('2026-08-23 16:00:00', 6, 'UTC'))
        )
    )
