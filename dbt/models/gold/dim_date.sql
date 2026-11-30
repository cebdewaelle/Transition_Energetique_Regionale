{{ config(engine='MergeTree()', order_by='date_jour') }}

-- Un jour local (Europe/Paris) par ligne, sur la période d'analyse, avec les jours fériés
-- issus du scraping de Wikipédia (via Bronze).
with jours as (
    select toDate('{{ var("debut_periode") }}') + number as date_jour
    from numbers(dateDiff('day', toDate('{{ var("debut_periode") }}'), toDate('{{ var("fin_periode") }}')))
),

feries as (
    select
        date_ferie,
        anyIf(nom, portee = 'nationale') as nom_ferie,
        countIf(portee = 'nationale') > 0 as est_ferie,
        countIf(portee = 'alsace_moselle') > 0 as est_ferie_alsace_moselle_seul
    from {{ source('bronze', 'ref_jours_feries') }}
    group by date_ferie
)

select
    j.date_jour as date_jour,
    toYear(j.date_jour) as annee,
    toQuarter(j.date_jour) as trimestre,
    toMonth(j.date_jour) as mois,
    toDayOfWeek(j.date_jour) as jour_semaine,
    toDayOfWeek(j.date_jour) >= 6 as est_weekend,
    multiIf(
        mois in (12, 1, 2), 'hiver',
        mois in (3, 4, 5), 'printemps',
        mois in (6, 7, 8), 'été',
        'automne'
    ) as saison,
    mois in (10, 11, 12, 1, 2, 3, 4, 5) as est_periode_chauffe,
    coalesce(f.est_ferie, false) as est_ferie,
    -- Fériés en Alsace-Moselle : les fériés nationaux, plus le Vendredi saint et la Saint-Étienne.
    coalesce(f.est_ferie or f.est_ferie_alsace_moselle_seul, false) as est_ferie_alsace_moselle,
    nullIf(f.nom_ferie, '') as nom_ferie,
    -- Type de jour pour l'analyse de la consommation : un jour férié se consomme comme un dimanche.
    multiIf(est_ferie, 'férié', jour_semaine = 7, 'dimanche', jour_semaine = 6, 'samedi', 'ouvré') as type_jour
from jours as j
left join feries as f on f.date_ferie = j.date_jour
