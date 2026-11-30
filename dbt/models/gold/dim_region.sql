{{ config(engine='MergeTree()', order_by='code_region') }}

-- Une ligne par région métropolitaine couverte par éCO2mix.
select
    p.code_region as code_region,
    n.nom_region as nom_region,
    count() as nb_departements,
    sum(p.population) as population
from {{ ref('silver_poids_departement') }} as p
inner join (
    select code_region, any(nom_region) as nom_region
    from {{ ref('silver_eco2mix') }}
    group by code_region
) as n on n.code_region = p.code_region
group by p.code_region, n.nom_region
