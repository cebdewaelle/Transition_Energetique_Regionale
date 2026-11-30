-- Besoin B2 : comment la température et les DJU expliquent-ils la consommation ?
-- Une ligne par région et par jour, avec les axes du calendrier.
select
    f.code_region as code_region,
    r.nom_region as nom_region,
    f.date_jour as date_jour,
    d.annee as annee,
    d.mois as mois,
    d.jour_semaine as jour_semaine,
    d.est_weekend as est_weekend,
    d.saison as saison,
    d.est_periode_chauffe as est_periode_chauffe,
    d.est_ferie as est_ferie,
    d.nom_ferie as nom_ferie,
    d.type_jour as type_jour,
    f.consommation_mwh as consommation_mwh,
    1000 * f.consommation_mwh / r.population as consommation_kwh_par_habitant,
    f.dju as dju,
    f.temperature_min as temperature_min,
    f.temperature_max as temperature_max,
    f.bioenergies_mwh as bioenergies_mwh
from {{ ref('fait_energie_journaliere') }} as f
inner join {{ ref('dim_region') }} as r on r.code_region = f.code_region
inner join {{ ref('dim_date') }} as d on d.date_jour = f.date_jour
