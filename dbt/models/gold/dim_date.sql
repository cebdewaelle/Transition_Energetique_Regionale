{{ config(engine='MergeTree()', order_by='date_jour') }}

-- Un jour local (Europe/Paris) par ligne, sur la période d'analyse.
select
    date_jour,
    toYear(date_jour) as annee,
    toQuarter(date_jour) as trimestre,
    toMonth(date_jour) as mois,
    toDayOfWeek(date_jour) as jour_semaine,
    toDayOfWeek(date_jour) >= 6 as est_weekend,
    multiIf(
        mois in (12, 1, 2), 'hiver',
        mois in (3, 4, 5), 'printemps',
        mois in (6, 7, 8), 'été',
        'automne'
    ) as saison,
    mois in (10, 11, 12, 1, 2, 3, 4, 5) as est_periode_chauffe
from (
    select toDate('{{ var("debut_periode") }}') + number as date_jour
    from numbers(dateDiff('day', toDate('{{ var("debut_periode") }}'), toDate('{{ var("fin_periode") }}')))
)
