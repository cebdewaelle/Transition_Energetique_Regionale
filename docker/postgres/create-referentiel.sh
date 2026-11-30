#!/bin/bash
#
# Base de référence (régions, départements, filières, variables météo) et ses deux rôles :
#   - REFERENTIEL_IMPORT_USER : écriture, pour le script d'import ;
#   - REFERENTIEL_LECTURE_USER : lecture seule, pour l'extraction vers Bronze.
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

ALTER ROLE :"import_user" PASSWORD :'import_pass';
ALTER ROLE :"lecture_user" PASSWORD :'lecture_pass';

-- Seuls les deux rôles du référentiel (et l'administrateur) s'y connectent.
REVOKE ALL ON DATABASE :"base" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"base" TO :"import_user", :"lecture_user";

-- Par défaut, tout rôle peut se connecter à toute base (droit CONNECT de PUBLIC) : les
-- rôles du référentiel n'ont rien à faire dans la base de Polaris ni dans postgres.
-- Polaris se connecte avec l'administrateur et n'est pas concerné.
REVOKE CONNECT ON DATABASE :"admin_base" FROM PUBLIC;
REVOKE CONNECT ON DATABASE postgres FROM PUBLIC;
SQL

echo "Tables..."
psql_admin --dbname "$REFERENTIEL_DB" -f /referentiel/referentiel.sql

echo "Droits..."
psql_admin --dbname "$REFERENTIEL_DB" <<'SQL'
GRANT USAGE ON SCHEMA public TO :"import_user", :"lecture_user";
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO :"import_user";
GRANT SELECT ON ALL TABLES IN SCHEMA public TO :"lecture_user";

-- Les tables créées plus tard par l'administrateur reçoivent les mêmes droits.
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO :"import_user";
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT ON TABLES TO :"lecture_user";
SQL

echo "Done."
