-- L'énergie d'un jour est la somme des puissances moyennes de ses heures (1 h × MW = MWh).
-- Seul le premier jour de la période diffère : sa première heure locale n'a pas de météo et
-- manque donc aux faits horaires. Renvoie les jours où l'écart dépasse 0,01 %.
with horaire as (
    select code_region, date_jour, sum(consommation_mw) as consommation_mwh
    from {{ ref('fact_energie_horaire') }}
    group by code_region, date_jour
)

select j.code_region, j.date_jour, j.consommation_mwh, h.consommation_mwh as consommation_horaire_mwh
from {{ ref('fact_energie_journaliere') }} as j
inner join horaire as h
    on h.code_region = j.code_region
    and h.date_jour = j.date_jour
where j.date_jour != toDate('{{ var("debut_periode") }}')
    and abs(j.consommation_mwh - h.consommation_mwh) > 0.0001 * j.consommation_mwh
