-- Liste des régions pour les utilisateurs des datamarts et de l'API, qui n'ont pas accès à gold.
select
    code_region,
    nom_region,
    population,
    nb_departements
from {{ ref('dim_region') }}
