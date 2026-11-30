{{ config(engine='MergeTree()', order_by='code_filiere') }}

-- Une ligne par filière, depuis la base de référence (via Bronze).
select
    assumeNotNull(code_filiere) as code_filiere,
    libelle,
    assumeNotNull(est_renouvelable) as est_renouvelable,
    code_variable,
    libelle_variable,
    critere_ponderation
from {{ source('bronze', 'ref_filieres') }}
