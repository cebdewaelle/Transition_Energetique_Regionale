-- Chaque jour férié national de la source qui tombe dans la période est marqué dans
-- dim_date, et chaque année de la période a ses jours fériés dans la source.
-- Renvoie les jours fériés oubliés et les années sans jours fériés.
with source as (
    select date_ferie
    from {{ source('bronze', 'ref_jours_feries') }}
    where portee = 'nationale'
        and date_ferie >= toDate('{{ var("debut_periode") }}')
        and date_ferie < toDate('{{ var("fin_periode") }}')
)

select s.date_ferie as date_jour, 'férié absent de dim_date' as anomalie
from source as s
left join {{ ref('dim_date') }} as d on d.date_jour = s.date_ferie
where not coalesce(d.est_ferie, false)

union all

select toDate(concat(toString(annee), '-01-01')), 'année sans jour férié dans la source'
from (select distinct annee from {{ ref('dim_date') }})
where annee not in (select toYear(date_ferie) from source)
