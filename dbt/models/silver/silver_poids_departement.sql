{{ config(
    engine='MergeTree()',
    order_by='code_departement'
) }}

-- Part de chaque département dans sa région, pour chaque critère de pondération de la météo.
with puissances as (
    select
        code_departement,
        sumIf(puissance_mw, code_filiere = 'SOLAI') as solaire_mw,
        sumIf(puissance_mw, code_filiere = 'EOLIE') as eolien_mw,
        sumIf(puissance_mw, code_filiere = 'HYDLQ') as hydraulique_mw
    from {{ ref('silver_registre') }}
    group by code_departement
),

departements as (
    select
        assumeNotNull(d.code_departement) as code_departement,
        assumeNotNull(d.code_region) as code_region,
        assumeNotNull(d.population) as population,
        coalesce(p.solaire_mw, 0) as solaire_mw,
        coalesce(p.eolien_mw, 0) as eolien_mw,
        coalesce(p.hydraulique_mw, 0) as hydraulique_mw
    from {{ source('bronze', 'ref_departements') }} as d
    left join puissances as p on p.code_departement = d.code_departement
)

select
    code_region,
    code_departement,
    population,
    solaire_mw,
    eolien_mw,
    hydraulique_mw,
    population / sum(population) over (partition by code_region) as poids_population,
    solaire_mw / sum(solaire_mw) over (partition by code_region) as poids_solaire,
    eolien_mw / sum(eolien_mw) over (partition by code_region) as poids_eolien,
    hydraulique_mw / sum(hydraulique_mw) over (partition by code_region) as poids_hydraulique
from departements
