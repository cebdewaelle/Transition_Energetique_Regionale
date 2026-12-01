-- Le datamart retrouve chaque ligne et la puissance totale du fait : aucune ligne n'est perdue
-- par les jointures aux dimensions. Renvoie les versions dont les totaux diffèrent.
with mart as (
    select date_version, count() as nb_lignes, sum(puissance_mw) as puissance_mw
    from {{ ref('mart_parc_installe') }}
    group by date_version
),

faits as (
    select date_extraction, count() as nb_lignes, sum(puissance_mw) as puissance_mw
    from {{ ref('fact_parc_installe') }}
    group by date_extraction
)

select f.date_extraction, f.nb_lignes, m.nb_lignes as nb_lignes_mart
from faits as f
left join mart as m on m.date_version = f.date_extraction
where coalesce(m.nb_lignes, 0) != f.nb_lignes
    or abs(coalesce(m.puissance_mw, 0) - coalesce(f.puissance_mw, 0)) > 0.001
