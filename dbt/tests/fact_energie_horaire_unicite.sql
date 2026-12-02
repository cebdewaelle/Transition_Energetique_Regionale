-- Une seule ligne par région et par heure. Renvoie les doublons.
select code_region, horodatage, count() as nb_lignes
from {{ ref('fact_energie_horaire') }}
group by code_region, horodatage
having nb_lignes > 1
