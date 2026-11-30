-- Besoin B1 : quelle part de la consommation est couverte par les renouvelables, par région
-- et par mois ? Le taux est un rapport de sommes, pas une moyenne de taux horaires.
select
    f.code_region as code_region,
    r.nom_region as nom_region,
    toStartOfMonth(f.date_jour) as mois,
    sum(f.consommation_mw) / 1000 as consommation_gwh,
    sum(f.production_enr_mw) / 1000 as production_enr_gwh,
    100 * sum(f.production_enr_mw) / sum(f.consommation_mw) as taux_couverture_enr,
    100 * sum(f.eolien_mw) / sum(f.consommation_mw) as part_eolien,
    100 * sum(f.solaire_mw) / sum(f.consommation_mw) as part_solaire,
    100 * sum(f.hydraulique_mw) / sum(f.consommation_mw) as part_hydraulique,
    100 * sum(f.bioenergies_mw) / sum(f.consommation_mw) as part_bioenergies,
    count() as nb_heures,
    countIf(f.est_suspecte) as nb_heures_suspectes
from {{ ref('fait_energie_horaire') }} as f
inner join {{ ref('dim_region') }} as r on r.code_region = f.code_region
group by f.code_region, r.nom_region, mois
