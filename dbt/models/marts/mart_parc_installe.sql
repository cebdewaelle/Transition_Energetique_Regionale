-- Besoin B3 : comment évolue le parc installé, par filière et par région ? Une ligne par région,
-- filière et version du registre, avec les libellés, pour les analystes qui n'ont pas accès à gold.
select
    p.code_region as code_region,
    r.nom_region as nom_region,
    p.code_filiere as code_filiere,
    f.libelle as libelle_filiere,
    f.est_renouvelable as est_renouvelable,
    p.date_extraction as date_version,
    p.puissance_mw as puissance_mw,
    p.nb_installations as nb_installations
from {{ ref('fact_parc_installe') }} as p
inner join {{ ref('dim_region') }} as r on r.code_region = p.code_region
inner join {{ ref('dim_filiere') }} as f on f.code_filiere = p.code_filiere
