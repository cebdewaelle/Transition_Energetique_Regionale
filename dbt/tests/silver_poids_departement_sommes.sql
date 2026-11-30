-- Les poids de chaque région font 1 au total, et chacun est compris entre 0 et 1.
-- Renvoie les régions en défaut.
select
    code_region,
    sum(poids_population) as somme_population,
    sum(poids_solaire) as somme_solaire,
    sum(poids_eolien) as somme_eolien,
    sum(poids_hydraulique) as somme_hydraulique,
    min(least(poids_population, poids_solaire, poids_eolien, poids_hydraulique)) as poids_min,
    max(greatest(poids_population, poids_solaire, poids_eolien, poids_hydraulique)) as poids_max
from {{ ref('silver_poids_departement') }}
group by code_region
having abs(somme_population - 1) > 1e-9
    or abs(somme_solaire - 1) > 1e-9
    or abs(somme_eolien - 1) > 1e-9
    or abs(somme_hydraulique - 1) > 1e-9
    or poids_min < 0
    or poids_max > 1
