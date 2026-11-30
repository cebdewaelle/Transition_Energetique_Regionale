-- Chaque région doit avoir de la puissance installée dans les trois filières qui servent à
-- pondérer la météo : sans elle, la moyenne régionale n'aurait pas de dénominateur.
with regions as (
    select distinct code_region from {{ source('bronze', 'ref_departements') }}
),

filieres as (
    select arrayJoin(['SOLAI', 'EOLIE', 'HYDLQ']) as code_filiere
),

puissances as (
    select code_region, code_filiere, sum(puissance_mw) as puissance_mw
    from {{ ref('silver_registre') }}
    group by code_region, code_filiere
)

select regions.code_region, filieres.code_filiere
from regions
cross join filieres
left join puissances
    on puissances.code_region = regions.code_region
    and puissances.code_filiere = filieres.code_filiere
where coalesce(puissances.puissance_mw, 0) <= 0
