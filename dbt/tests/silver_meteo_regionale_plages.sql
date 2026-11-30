-- Les moyennes régionales restent dans les mêmes plages que les valeurs départementales.
-- Renvoie les lignes hors plage.
select *
from {{ ref('silver_meteo_regionale') }}
where temperature_2m not between -40 and 55
    or wind_speed_100m not between 0 and 70
    or shortwave_radiation not between 0 and 1400
    or precipitation not between 0 and 200
    or snowfall not between 0 and 100
    or snow_depth not between 0 and 20
