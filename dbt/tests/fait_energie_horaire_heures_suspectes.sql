{{ config(severity='warn') }}

-- À l'heure, le taux calculé (rapport des moyennes) et la moyenne des taux de RTE ne
-- s'écartent que de quelques dixièmes de point, sauf quand les deux demi-heures se
-- contredisent : une consommation aberrante sur une demi-heure, par exemple. Ces heures sont
-- conservées, mais signalées. La formule elle-même est vérifiée à la demi-heure en Silver.
select code_region, horodatage, consommation_mw, taux_couverture_enr, taux_couverture_enr_rte
from {{ ref('fait_energie_horaire') }}
where taux_couverture_enr_rte is not null
    and abs(taux_couverture_enr - taux_couverture_enr_rte) > 0.02 * taux_couverture_enr_rte + 0.1
