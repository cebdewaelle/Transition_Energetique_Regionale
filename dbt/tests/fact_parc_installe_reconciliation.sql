-- La dernière version du parc retrouve exactement la puissance et le nombre de lignes de
-- silver_registre. Renvoie les écarts par filière.
with silver as (
    select code_filiere, sum(puissance_mw) as puissance_mw, count() as nb_lignes
    from {{ ref('silver_registre') }}
    group by code_filiere
),

gold as (
    select code_filiere, sum(puissance_mw) as puissance_mw, sum(nb_lignes_registre) as nb_lignes
    from {{ ref('fait_parc_installe') }}
    where date_extraction = (select max(date_extraction) from {{ ref('fait_parc_installe') }})
    group by code_filiere
)

select s.code_filiere, s.puissance_mw, g.puissance_mw as puissance_gold, s.nb_lignes, g.nb_lignes as nb_lignes_gold
from silver as s
left join gold as g on g.code_filiere = s.code_filiere
where abs(s.puissance_mw - coalesce(g.puissance_mw, 0)) > 0.001
    or s.nb_lignes != coalesce(g.nb_lignes, 0)
