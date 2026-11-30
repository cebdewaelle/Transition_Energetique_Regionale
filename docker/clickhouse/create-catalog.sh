#!/bin/bash
#
# Connexion de ClickHouse au catalogue Polaris, inspirée du guide officiel de ClickHouse :
# https://github.com/ClickHouse/ClickHouse/blob/fb4661a3478a/docs/guides/use-cases/data-warehousing/polaris-catalog.mdx
#
# ClickHouse lit les sources en lecture seule : principal Polaris clickhouse (rôle
# lecture_source) et utilisateur RustFS dédié (politique lecture-lakehouse).
#
# La base polaris ne contient aucune donnée : elle est recréée pour appliquer un changement
# d'identifiants quand le script est relancé à la main.
#
set -e

clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --multiquery <<SQL
SET allow_database_iceberg = 1;
DROP DATABASE IF EXISTS polaris;
CREATE DATABASE polaris
ENGINE = DataLakeCatalog('http://polaris:8181/api/catalog/v1')
SETTINGS
    catalog_type = 'rest',
    warehouse = '$CATALOG_NAME',
    catalog_credential = '$POLARIS_CLICKHOUSE_CLIENT_ID:$POLARIS_CLICKHOUSE_CLIENT_SECRET',
    auth_scope = 'PRINCIPAL_ROLE:ALL',
    oauth_server_uri = 'http://polaris:8181/api/catalog/v1/oauth/tokens',
    storage_endpoint = 'http://rustfs:9000/$BUCKET_NAME',
    vended_credentials = 0,
    aws_access_key_id = '$RUSTFS_CLICKHOUSE_ACCESS_KEY',
    aws_secret_access_key = '$RUSTFS_CLICKHOUSE_SECRET_KEY';
SQL
