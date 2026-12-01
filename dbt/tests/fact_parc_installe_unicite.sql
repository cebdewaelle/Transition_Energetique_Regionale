-- Une seule ligne par région, filière et version du registre. Renvoie les doublons.
select code_region, code_filiere, date_extraction, count() as nb_lignes
from {{ ref('fact_parc_installe') }}
group by code_region, code_filiere, date_extraction
having nb_lignes > 1
