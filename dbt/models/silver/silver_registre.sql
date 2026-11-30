{{ config(
    engine='MergeTree()',
    order_by='(code_departement, code_filiere)'
) }}

-- Une ligne par installation, ou par agrégat communal des installations de moins de 36 kW.
-- Exclues : hors métropole, installations déraccordées, puissance ou département inconnus.
select
    codeeicresourceobject as code_eic,
    codeeicresourceobject is null as est_agregee,
    assumeNotNull(coderegion) as code_region,
    assumeNotNull(codedepartement) as code_departement,
    codeinseecommune as code_commune,
    assumeNotNull(codefiliere) as code_filiere,
    filiere,
    codetechnologie as code_technologie,
    technologie,
    puismaxinstallee / 1000 as puissance_mw,
    nbinstallations as nb_installations,
    datemiseenservice_date as date_mise_en_service,
    date_extraction
from {{ source('bronze', 'registre') }}
where coderegion in (select distinct code_region from {{ source('bronze', 'ref_departements') }})
    and datederaccordement is null
    and puismaxinstallee is not null
    and codedepartement is not null
