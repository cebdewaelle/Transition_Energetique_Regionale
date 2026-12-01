{{ config(severity='warn') }}

-- Signale les heures marquées est_suspecte : leurs deux demi-heures se contredisent dans la
-- source (une consommation aberrante sur une demi-heure, par exemple). Elles sont conservées
-- et comptées dans les datamarts. La formule du taux est vérifiée à la demi-heure en Silver.
select code_region, horodatage, consommation_mw, taux_couverture_enr, taux_couverture_enr_rte
from {{ ref('fact_energie_horaire') }}
where est_suspecte
