-- Valeurs plausibles pour une installation ou un agrégat. Renvoie les lignes hors plage.
-- La plus grande installation de la métropole (Grand-Maison) fait 1 690 MW.
select code_eic, code_departement, code_filiere, puissance_mw, nb_installations, date_mise_en_service
from {{ ref('silver_registre') }}
where puissance_mw <= 0
    or puissance_mw > 2000
    or nb_installations < 1
    or date_mise_en_service > date_extraction
