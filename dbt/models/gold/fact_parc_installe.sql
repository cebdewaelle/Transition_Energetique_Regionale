{{ config(
    materialized='incremental',
    incremental_strategy='delete_insert',
    unique_key='code_region, code_filiere, date_extraction',
    engine='MergeTree()',
    order_by='(code_region, code_filiere, date_extraction)'
) }}

-- Photo périodique du parc installé : une ligne par région, filière et version du registre.
-- Le registre est remplacé à chaque chargement en Bronze et en Silver ; ici, chaque version
-- s'ajoute aux précédentes, ce qui permet de suivre l'évolution du parc. Une relance le même
-- jour remplace la version du jour.
select
    code_region,
    code_filiere,
    assumeNotNull(date_extraction) as date_extraction,
    sum(puissance_mw) as puissance_mw,
    sum(nb_installations) as nb_installations,
    count() as nb_lignes_registre
from {{ ref('silver_registre') }}
group by code_region, code_filiere, date_extraction
