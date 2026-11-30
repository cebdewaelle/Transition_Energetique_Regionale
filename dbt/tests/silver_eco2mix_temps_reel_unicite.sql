-- Une seule ligne par région et par quart d'heure, malgré les doublons du flux. Renvoie les doublons.
select code_region, horodatage, count() as nb_lignes
from {{ ref('silver_eco2mix_temps_reel') }}
group by code_region, horodatage
having nb_lignes > 1
