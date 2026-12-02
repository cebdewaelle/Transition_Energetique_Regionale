--
-- Modèle physique de la base de référence (MERISE).
--
-- MCD : une RÉGION compte un ou plusieurs DÉPARTEMENTS (association APPARTENIR, 1,n / 1,1) ;
-- une VARIABLE_MÉTÉO explique zéro, une ou plusieurs FILIÈRES (association EXPLIQUER,
-- 0,n / 0,1). Les deux associations deviennent des clés étrangères.
--
-- Rejouable : les tables ne sont créées que si elles n'existent pas.
--

CREATE TABLE IF NOT EXISTS region (
    code_region   varchar(2)  PRIMARY KEY,
    nom_region    text        NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS departement (
    code_departement varchar(3)       PRIMARY KEY,
    nom              text             NOT NULL,
    population       integer          NOT NULL CHECK (population > 0),
    longitude        numeric(9,6)     NOT NULL CHECK (longitude BETWEEN -6 AND 10),
    latitude         numeric(9,6)     NOT NULL CHECK (latitude BETWEEN 41 AND 52),
    code_region      varchar(2)       NOT NULL REFERENCES region (code_region)
);

-- Coordonnées en WGS 84 (celles de l'API Géo et d'Open-Meteo) : 6 décimales, soit environ 11 cm,
-- et une valeur exacte, sans décimales parasites. Les deux lignes suivantes convertissent une
-- base créée avant ce choix (en double precision) ; elles ne changent rien sinon.
ALTER TABLE departement ALTER COLUMN longitude TYPE numeric(9,6);
ALTER TABLE departement ALTER COLUMN latitude TYPE numeric(9,6);

-- Accélère les jointures département → région.
CREATE INDEX IF NOT EXISTS departement_code_region_idx ON departement (code_region);

CREATE TABLE IF NOT EXISTS variable_meteo (
    code_variable       text PRIMARY KEY,
    libelle             text NOT NULL,
    unite               text NOT NULL,
    critere_ponderation text NOT NULL CHECK (critere_ponderation IN
        ('population', 'puissance_solaire', 'puissance_eolienne', 'puissance_hydraulique'))
);

CREATE TABLE IF NOT EXISTS filiere (
    code_filiere     varchar(5) PRIMARY KEY,
    libelle          text       NOT NULL,
    est_renouvelable boolean    NOT NULL,
    code_variable    text       REFERENCES variable_meteo (code_variable)
);

COMMENT ON TABLE region IS 'Régions métropolitaines couvertes par éCO2mix (Corse exclue).';
COMMENT ON TABLE departement IS 'Départements métropolitains, avec le centre et la population calculés à partir des communes.';
COMMENT ON TABLE variable_meteo IS 'Variables météo relevées, et critère de pondération de leur moyenne régionale.';
COMMENT ON TABLE filiere IS 'Filières de production et de stockage du registre national des installations.';
COMMENT ON COLUMN departement.longitude IS 'Longitude du centre du département : moyenne des centres de ses communes.';
COMMENT ON COLUMN filiere.code_variable IS 'Variable météo qui explique la production de la filière, vide si aucune.';
