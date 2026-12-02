{{ config(
    engine='MergeTree()',
    order_by='(code_region, horodatage)',
    partition_by='toYear(horodatage)'
) }}

-- Une ligne par région et par heure UTC : moyenne des deux demi-heures d'éCO2mix,
-- croisée avec la météo régionale pondérée.
with energie as (
    select
        code_region,
        toStartOfHour(horodatage) as horodatage,
        avg(consommation) as consommation_mw,
        avg(eolien) as eolien_mw,
        avg(solaire) as solaire_mw,
        avg(hydraulique) as hydraulique_mw,
        avg(bioenergies) as bioenergies_mw,
        avg(nucleaire) as nucleaire_mw,
        avg(thermique) as thermique_mw,
        avg(pompage) as pompage_mw,
        avg(ech_physiques) as ech_physiques_mw,
        avg(tco_eolien + tco_solaire + tco_hydraulique + tco_bioenergies) as taux_couverture_enr_rte,
        count() as nb_releves
    from {{ ref('silver_eco2mix') }}
    where horodatage >= toDateTime64('{{ var("debut_periode") }} 00:00:00', 6, 'Europe/Paris')
        and horodatage < toDateTime64('{{ var("fin_periode") }} 00:00:00', 6, 'Europe/Paris')
    group by code_region, horodatage
)

select
    e.code_region as code_region,
    e.horodatage as horodatage,
    toDate(toTimeZone(e.horodatage, 'Europe/Paris')) as date_jour,
    toHour(toTimeZone(e.horodatage, 'Europe/Paris')) as heure_locale,
    e.consommation_mw as consommation_mw,
    e.eolien_mw as eolien_mw,
    e.solaire_mw as solaire_mw,
    e.hydraulique_mw as hydraulique_mw,
    e.bioenergies_mw as bioenergies_mw,
    e.nucleaire_mw as nucleaire_mw,
    e.thermique_mw as thermique_mw,
    e.pompage_mw as pompage_mw,
    e.ech_physiques_mw as ech_physiques_mw,
    e.eolien_mw + e.solaire_mw + e.hydraulique_mw + e.bioenergies_mw as production_enr_mw,
    100 * production_enr_mw / nullIf(e.consommation_mw, 0) as taux_couverture_enr,
    e.taux_couverture_enr_rte as taux_couverture_enr_rte,
    e.nb_releves as nb_releves,
    -- Heure dont les deux demi-heures se contredisent (valeur aberrante dans la source) :
    -- le taux calculé s'écarte alors de la moyenne des taux publiés par RTE.
    coalesce(
        e.taux_couverture_enr_rte is not null
        and abs(taux_couverture_enr - e.taux_couverture_enr_rte) > 0.02 * e.taux_couverture_enr_rte + 0.1,
        false
    ) as est_suspecte,
    m.temperature_2m as temperature_2m,
    m.wind_speed_100m as wind_speed_100m,
    m.shortwave_radiation as shortwave_radiation,
    m.precipitation as precipitation
from energie as e
inner join {{ ref('silver_meteo_regionale') }} as m
    on m.code_region = e.code_region
    and m.horodatage = e.horodatage
