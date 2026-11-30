{{ config(severity='warn') }}

-- Les agrégats regroupent des installations de moins de 36 kW : une puissance moyenne
-- supérieure signale une probable erreur de la source. Ces lignes sont conservées, mais
-- signalées, car elles pèsent sur les poids par département.
select code_departement, code_commune, code_filiere, nb_installations, puissance_mw,
    puissance_mw / nb_installations as puissance_moyenne_mw
from {{ ref('silver_registre') }}
where est_agregee
    and puissance_mw / nb_installations > 0.036
