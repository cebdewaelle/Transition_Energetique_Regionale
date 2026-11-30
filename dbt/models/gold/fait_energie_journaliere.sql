{{ config(
    engine='MergeTree()',
    order_by='(code_region, date_jour)',
    partition_by='toYear(date_jour)'
) }}

-- Une ligne par région et par jour local (Europe/Paris) : énergie du jour, DJU et
-- précipitations.
-- Puissance moyenne de chaque heure, comme dans fait_energie_horaire : une demi-heure sans
-- valeur prend celle de l'autre demi-heure, au lieu de faire perdre son énergie au jour.
with energie_horaire as (
    select
        code_region,
        toStartOfHour(horodatage) as heure,
        avg(consommation) as consommation_mw,
        avg(eolien) as eolien_mw,
        avg(solaire) as solaire_mw,
        avg(hydraulique) as hydraulique_mw,
        avg(bioenergies) as bioenergies_mw,
        count() as nb_releves
    from {{ ref('silver_eco2mix') }}
    where horodatage >= toDateTime64('{{ var("debut_periode") }} 00:00:00', 6, 'Europe/Paris')
        and horodatage < toDateTime64('{{ var("fin_periode") }} 00:00:00', 6, 'Europe/Paris')
    group by code_region, heure
),

-- Une heure à X MW représente X MWh.
energie as (
    select
        code_region,
        toDate(toTimeZone(heure, 'Europe/Paris')) as date_jour,
        sum(consommation_mw) as consommation_mwh,
        sum(eolien_mw) as eolien_mwh,
        sum(solaire_mw) as solaire_mwh,
        sum(hydraulique_mw) as hydraulique_mwh,
        sum(bioenergies_mw) as bioenergies_mwh,
        sum(nb_releves) as nb_releves
    from energie_horaire
    group by code_region, date_jour
),

-- Les DJU sont calculés par département avant d'être pondérés : à cause du seuil à 0,
-- la moyenne des DJU n'est pas le DJU de la température moyenne.
dju_departement as (
    select
        code_departement,
        toDate(toTimeZone(horodatage, 'Europe/Paris')) as date_jour,
        min(temperature_2m) as temperature_min,
        max(temperature_2m) as temperature_max,
        greatest(0, 18 - (temperature_min + temperature_max) / 2) as dju
    from {{ ref('silver_meteo_horaire') }}
    group by code_departement, date_jour
),

dju_region as (
    select
        p.code_region as code_region,
        d.date_jour as date_jour,
        sum(d.temperature_min * p.poids_population) as temperature_min,
        sum(d.temperature_max * p.poids_population) as temperature_max,
        sum(d.dju * p.poids_population) as dju
    from dju_departement as d
    inner join {{ ref('silver_poids_departement') }} as p
        on p.code_departement = d.code_departement
    group by code_region, date_jour
),

precipitations as (
    select
        code_region,
        toDate(toTimeZone(horodatage, 'Europe/Paris')) as date_jour,
        sum(precipitation) as precipitation_mm
    from {{ ref('silver_meteo_regionale') }}
    group by code_region, date_jour
)

select
    e.code_region as code_region,
    e.date_jour as date_jour,
    e.consommation_mwh as consommation_mwh,
    e.eolien_mwh as eolien_mwh,
    e.solaire_mwh as solaire_mwh,
    e.hydraulique_mwh as hydraulique_mwh,
    e.bioenergies_mwh as bioenergies_mwh,
    e.eolien_mwh + e.solaire_mwh + e.hydraulique_mwh + e.bioenergies_mwh as production_enr_mwh,
    100 * production_enr_mwh / nullIf(e.consommation_mwh, 0) as taux_couverture_enr,
    e.nb_releves as nb_releves,
    d.temperature_min as temperature_min,
    d.temperature_max as temperature_max,
    d.dju as dju,
    p.precipitation_mm as precipitation_mm
from energie as e
inner join dju_region as d
    on d.code_region = e.code_region
    and d.date_jour = e.date_jour
inner join precipitations as p
    on p.code_region = e.code_region
    and p.date_jour = e.date_jour
