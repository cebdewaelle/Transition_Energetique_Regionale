#!/bin/bash
#
# Rôles et utilisateurs de ClickHouse. Les droits sont donnés aux rôles, et chaque
# utilisateur reçoit un rôle. Le script est idempotent : il peut être relancé pour
# appliquer une évolution des droits ou un changement de mot de passe.
#
# Il demande CLICKHOUSE_DEFAULT_ACCESS_MANAGEMENT=1 pour l'administrateur.
#
set -e

clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --multiquery <<SQL
-- Rôle de dbt : lecture des sources Iceberg, écriture dans les couches qu'il construit.
CREATE ROLE IF NOT EXISTS transformation;
GRANT SELECT ON polaris.* TO transformation;
GRANT CREATE DATABASE, SELECT, INSERT, ALTER, CREATE TABLE, CREATE VIEW, DROP TABLE, DROP VIEW, TRUNCATE, SHOW
    ON silver.* TO transformation;
GRANT CREATE DATABASE, SELECT, INSERT, ALTER, CREATE TABLE, CREATE VIEW, DROP TABLE, DROP VIEW, TRUNCATE, SHOW
    ON gold.* TO transformation;
GRANT CREATE DATABASE, SELECT, INSERT, ALTER, CREATE TABLE, CREATE VIEW, DROP TABLE, DROP VIEW, TRUNCATE, SHOW
    ON marts.* TO transformation;
-- Tables Iceberg de Polaris visibles dans system.columns : dbt docs generate documente ainsi
-- les colonnes des sources Bronze, reprises par le catalogue de données.
CREATE SETTINGS PROFILE IF NOT EXISTS profil_transformation
    SETTINGS show_data_lake_catalogs_in_system_tables = 1 TO transformation;

-- Rôle des analystes : lecture des seuls datamarts.
CREATE ROLE IF NOT EXISTS analyste;
GRANT SELECT ON marts.* TO analyste;

-- Rôle du catalogue de données (OpenMetadata) : lecture des métadonnées et des tables, pour le
-- profilage. Le profil rend visibles les tables Iceberg de Polaris dans system.tables, et
-- interdit toute écriture (readonly = 2 laisse le client régler ses paramètres de session).
CREATE ROLE IF NOT EXISTS catalogage;
-- Les seules tables système de métadonnées, et non tout system.* comme le propose la documentation
-- d'OpenMetadata (pour l'analyse d'usage, non utilisée) : query_log garde l'utilisateur, l'adresse
-- IP et le texte de chaque requête (registre des traitements, T3).
REVOKE ALL ON system.* FROM catalogage;
GRANT SELECT ON system.databases TO catalogage;
GRANT SELECT ON system.tables TO catalogage;
GRANT SELECT ON system.columns TO catalogage;
GRANT SELECT ON system.functions TO catalogage;
GRANT SELECT ON system.data_skipping_indices TO catalogage;
GRANT SELECT ON system.parts TO catalogage;
GRANT SELECT, SHOW ON polaris.* TO catalogage;
GRANT SELECT, SHOW ON silver.* TO catalogage;
GRANT SELECT, SHOW ON gold.* TO catalogage;
GRANT SELECT, SHOW ON marts.* TO catalogage;
CREATE SETTINGS PROFILE IF NOT EXISTS profil_catalogage
    SETTINGS show_data_lake_catalogs_in_system_tables = 1, readonly = 2 TO catalogage;

-- Utilisateur technique de dbt.
CREATE USER IF NOT EXISTS $CLICKHOUSE_DBT_USER;
ALTER USER $CLICKHOUSE_DBT_USER IDENTIFIED BY '$CLICKHOUSE_DBT_PASSWORD';
GRANT transformation TO $CLICKHOUSE_DBT_USER;
SET DEFAULT ROLE transformation TO $CLICKHOUSE_DBT_USER;

-- Utilisateur technique de l'API REST : il voit exactement ce que voit un analyste.
CREATE USER IF NOT EXISTS $CLICKHOUSE_API_USER;
ALTER USER $CLICKHOUSE_API_USER IDENTIFIED BY '$CLICKHOUSE_API_PASSWORD';
GRANT analyste TO $CLICKHOUSE_API_USER;
SET DEFAULT ROLE analyste TO $CLICKHOUSE_API_USER;

-- Utilisateur technique d'OpenMetadata.
CREATE USER IF NOT EXISTS $CLICKHOUSE_OPENMETADATA_USER;
ALTER USER $CLICKHOUSE_OPENMETADATA_USER IDENTIFIED BY '$CLICKHOUSE_OPENMETADATA_PASSWORD';
GRANT catalogage TO $CLICKHOUSE_OPENMETADATA_USER;
SET DEFAULT ROLE catalogage TO $CLICKHOUSE_OPENMETADATA_USER;

-- Utilisateur technique des tableaux de bord (Grafana) : il voit ce que voit un analyste.
CREATE USER IF NOT EXISTS $CLICKHOUSE_GRAFANA_USER;
ALTER USER $CLICKHOUSE_GRAFANA_USER IDENTIFIED BY '$CLICKHOUSE_GRAFANA_PASSWORD';
GRANT analyste TO $CLICKHOUSE_GRAFANA_USER;
SET DEFAULT ROLE analyste TO $CLICKHOUSE_GRAFANA_USER;

-- Utilisateur nominatif d'un analyste.
CREATE USER IF NOT EXISTS $CLICKHOUSE_CEB_USER;
ALTER USER $CLICKHOUSE_CEB_USER IDENTIFIED BY '$CLICKHOUSE_CEB_PASSWORD';
GRANT analyste TO $CLICKHOUSE_CEB_USER;
SET DEFAULT ROLE analyste TO $CLICKHOUSE_CEB_USER;
SQL
