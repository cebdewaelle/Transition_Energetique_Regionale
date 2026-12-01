-- Une seule ligne par région et par jour. Renvoie les doublons.
select code_region, date_jour, count() as nb_lignes
from {{ ref('fact_energie_journaliere') }}
group by code_region, date_jour
having nb_lignes > 1
