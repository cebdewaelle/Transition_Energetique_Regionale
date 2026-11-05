-- Chaque mois présent contient toutes les régions du référentiel, avec le même nombre de lignes.
with attendu as (
    select uniqExact(code_region) as nb_attendu from {{ source('bronze', 'ref_departements') }}
),

par_region as (
    select toStartOfMonth(horodatage) as mois, code_region, count() as nb_lignes
    from {{ ref('silver_eco2mix') }}
    group by mois, code_region
),

par_mois as (
    select mois, count() as nb_regions, min(nb_lignes) as lignes_min, max(nb_lignes) as lignes_max
    from par_region
    group by mois
)

select par_mois.*
from par_mois
cross join attendu
where par_mois.nb_regions != attendu.nb_attendu
    or par_mois.lignes_min != par_mois.lignes_max
