-- Une seule ligne par région et par instant. Renvoie les doublons.
select code_region, horodatage, count() as nb_lignes
from {{ ref('silver_eco2mix') }}
group by code_region, horodatage
having nb_lignes > 1
