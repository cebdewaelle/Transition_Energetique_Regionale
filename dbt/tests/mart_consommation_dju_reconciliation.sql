-- Une ligne par région et par jour, sans perte ni doublon par rapport aux faits journaliers.
-- Renvoie les écarts.
with mart as (
    select code_region, date_jour, count() as nb_lignes, sum(consommation_mwh) as consommation_mwh
    from {{ ref('mart_consommation_dju') }}
    group by code_region, date_jour
)

select f.code_region, f.date_jour, m.nb_lignes, m.consommation_mwh, f.consommation_mwh as consommation_faits
from {{ ref('fact_energie_journaliere') }} as f
left join mart as m on m.code_region = f.code_region and m.date_jour = f.date_jour
where coalesce(m.nb_lignes, 0) != 1
    or abs(m.consommation_mwh - f.consommation_mwh) > 0.001
