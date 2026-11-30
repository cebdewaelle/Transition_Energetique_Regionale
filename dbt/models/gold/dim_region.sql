{{ config(engine='MergeTree()', order_by='code_region') }}

-- Une ligne par région métropolitaine couverte par éCO2mix : nom issu de la base de
-- référence (via Bronze), nombre de départements et population issus des poids.
select
    p.code_region as code_region,
    assumeNotNull(r.nom_region) as nom_region,
    count() as nb_departements,
    sum(p.population) as population
from {{ ref('silver_poids_departement') }} as p
inner join {{ source('bronze', 'ref_regions') }} as r on r.code_region = p.code_region
group by p.code_region, r.nom_region
