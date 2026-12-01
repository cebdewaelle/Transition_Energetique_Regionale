-- Une ligne par région et par mois, et les totaux du datamart retrouvent ceux des faits
-- horaires (consommation, production et heures suspectes). Renvoie les écarts.
with mart as (
    select code_region, mois, count() as nb_lignes, sum(consommation_gwh) as consommation_gwh,
        sum(production_enr_gwh) as production_enr_gwh, sum(nb_heures_suspectes) as nb_suspectes
    from {{ ref('mart_couverture_mensuelle') }}
    group by code_region, mois
),

faits as (
    select code_region, toStartOfMonth(date_jour) as mois, sum(consommation_mw) / 1000 as consommation_gwh,
        sum(production_enr_mw) / 1000 as production_enr_gwh, countIf(est_suspecte) as nb_suspectes
    from {{ ref('fact_energie_horaire') }}
    group by code_region, mois
)

select f.code_region, f.mois, m.nb_lignes, m.consommation_gwh, f.consommation_gwh as consommation_faits
from faits as f
left join mart as m on m.code_region = f.code_region and m.mois = f.mois
where coalesce(m.nb_lignes, 0) != 1
    or abs(m.consommation_gwh - f.consommation_gwh) > 0.001
    or abs(m.production_enr_gwh - f.production_enr_gwh) > 0.001
    or m.nb_suspectes != f.nb_suspectes
