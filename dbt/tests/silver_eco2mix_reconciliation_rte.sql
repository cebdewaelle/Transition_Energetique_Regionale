-- Le taux de couverture par les renouvelables, recalculé à partir des productions, retrouve
-- la somme des taux publiés par RTE (tco_*), aux arrondis près. Valide la formule utilisée
-- en Gold. Renvoie les demi-heures où l'écart dépasse 0,1 point.
select code_region, horodatage, taux_calcule, taux_rte
from (
    select
        code_region,
        horodatage,
        100 * (coalesce(eolien, 0) + solaire + hydraulique + bioenergies) / consommation as taux_calcule,
        tco_eolien + tco_solaire + tco_hydraulique + tco_bioenergies as taux_rte
    from {{ ref('silver_eco2mix') }}
    where consommation > 0
        and tco_solaire is not null
)
where abs(taux_calcule - taux_rte) > 0.1
