#!/bin/bash
#
# Base de référence (régions, départements, filières, variables météo) et ses rôles :
#   - REFERENTIEL_IMPORT_USER : écriture, pour le script d'import ;
#   - REFERENTIEL_LECTURE_USER : lecture seule, pour l'extraction vers Bronze ;
#   - API_PG_USER : lecture des seuls comptes de l'API (schéma api) ;
#   - REFERENTIEL_CATALOGUE_USER : catalogue de données (OpenMetadata). Lecture du référentiel,
#     mais seulement de la structure du schéma api : jamais le contenu des comptes.
#
# Lancé par Postgres à l'initialisation d'un volume vide. Rejouable à la main :
#   docker compose exec postgres bash /docker-entrypoint-initdb.d/02-create-referentiel.sh
#
set -e

psql_admin() {
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" \
    -v base="$REFERENTIEL_DB" -v admin_base="$POSTGRES_DB" \
    -v import_user="$REFERENTIEL_IMPORT_USER" -v import_pass="$REFERENTIEL_IMPORT_PASSWORD" \
    -v lecture_user="$REFERENTIEL_LECTURE_USER" -v lecture_pass="$REFERENTIEL_LECTURE_PASSWORD" \
    -v api_user="$API_PG_USER" -v api_pass="$API_PG_PASSWORD" \
    -v catalogue_user="$REFERENTIEL_CATALOGUE_USER" -v catalogue_pass="$REFERENTIEL_CATALOGUE_PASSWORD" \
    "$@"
}

echo "Base et rôles..."
psql_admin --dbname "$POSTGRES_DB" <<'SQL'
SELECT format('CREATE DATABASE %I', :'base')
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = :'base') \gexec

SELECT format('CREATE ROLE %I LOGIN', :'import_user')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'import_user') \gexec
SELECT format('CREATE ROLE %I LOGIN', :'lecture_user')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'lecture_user') \gexec
SELECT format('CREATE ROLE %I LOGIN', :'api_user')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'api_user') \gexec
SELECT format('CREATE ROLE %I LOGIN', :'catalogue_user')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'catalogue_user') \gexec

ALTER ROLE :"import_user" PASSWORD :'import_pass';
ALTER ROLE :"lecture_user" PASSWORD :'lecture_pass';
ALTER ROLE :"api_user" PASSWORD :'api_pass';
ALTER ROLE :"catalogue_user" PASSWORD :'catalogue_pass';

-- Seuls les deux rôles du référentiel (et l'administrateur) s'y connectent.
REVOKE ALL ON DATABASE :"base" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"base" TO :"import_user", :"lecture_user", :"api_user", :"catalogue_user";

-- Par défaut, tout rôle peut se connecter à toute base (droit CONNECT de PUBLIC) : les
-- rôles du référentiel n'ont rien à faire dans la base de Polaris ni dans postgres.
-- Polaris se connecte avec l'administrateur et n'est pas concerné.
REVOKE CONNECT ON DATABASE :"admin_base" FROM PUBLIC;
REVOKE CONNECT ON DATABASE postgres FROM PUBLIC;
SQL

echo "Tables..."
psql_admin --dbname "$REFERENTIEL_DB" -f /referentiel/referentiel.sql
psql_admin --dbname "$REFERENTIEL_DB" -f /referentiel/api.sql

echo "Droits..."
psql_admin --dbname "$REFERENTIEL_DB" <<'SQL'
GRANT USAGE ON SCHEMA public TO :"import_user", :"lecture_user";
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO :"import_user";
GRANT SELECT ON ALL TABLES IN SCHEMA public TO :"lecture_user", :"catalogue_user";

-- Les tables créées plus tard par l'administrateur reçoivent les mêmes droits.
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO :"import_user";
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT ON TABLES TO :"lecture_user", :"catalogue_user";

-- Comptes de l'API : lus par l'API seulement. Les rôles du référentiel n'ont pas accès au
-- schéma api, et les comptes sont gérés par l'administrateur.
REVOKE ALL ON SCHEMA api FROM PUBLIC;
GRANT USAGE ON SCHEMA api TO :"api_user";
GRANT SELECT ON api.utilisateur TO :"api_user";
-- Seule écriture de l'API : la date de dernière connexion, pour le tri RGPD.
GRANT UPDATE (derniere_connexion) ON api.utilisateur TO :"api_user";

-- Le catalogue voit la structure du schéma api (tables, colonnes, commentaires, lue dans
-- pg_catalog), sans aucun droit sur ses données.
GRANT USAGE ON SCHEMA api TO :"catalogue_user";
SQL

echo "Done."
