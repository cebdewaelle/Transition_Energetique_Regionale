#!/bin/bash
#
# Matrice des accès aux sources du lac (Polaris et RustFS) : identifiants de lecture de
# ClickHouse, principaux d'écriture de l'ingestion et de la maintenance, comptes en lecture seule du catalogue de
# données (ClickHouse, RustFS, PostgreSQL). À lancer depuis la racine du projet, stack démarré :
#
#   bash docker/tester-acces-sources.sh
#
# Polaris vérifie qu'un objet existe avant de vérifier les droits : un refus ne se prouve que
# sur un objet réel. Les suppressions visent donc bronze.sentinelle_controle, une table vide
# créée par la mise en place, et l'écriture hors de bronze vise le namespace vide
# controle_acces. Côté RustFS, la suppression vise un objet inexistant (RustFS vérifie les
# droits d'abord). Code de sortie 1 si un cas n'est pas conforme.
#
set -u
set -a; . ./.env; set +a

echecs=0
verifier() {
  local description="$1" attendu="$2" code="$3" obtenu statut
  case "$code" in
    2??) obtenu="autorisé" ;;
    401|403) obtenu="refusé" ;;
    *) obtenu="erreur $code" ;;
  esac
  if [ "$obtenu" = "$attendu" ]; then statut="OK"; else statut="ÉCHEC"; echecs=$((echecs + 1)); fi
  printf '%-10s %-52s attendu %-9s obtenu %-10s %s\n' "$4" "$description" "$attendu" "$obtenu" "$statut"
}

# --- Polaris, principal clickhouse (rôle lecture_source) ---
P="http://localhost:8181/api/catalog/v1"
jeton_polaris() {
  curl -s "$P/oauth/tokens" -d grant_type=client_credentials -d scope=PRINCIPAL_ROLE:ALL \
    -d client_id="$1" -d client_secret="$2" \
    | python3 -c 'import json, sys; print(json.load(sys.stdin).get("access_token", ""))'
}
JETON=$(jeton_polaris "$POLARIS_CLICKHOUSE_CLIENT_ID" "$POLARIS_CLICKHOUSE_CLIENT_SECRET")
polaris() {
  curl -s -o /dev/null -w '%{http_code}' -X "$1" -H "Authorization: Bearer $JETON" \
    -H 'Content-Type: application/json' ${3:+-d "$3"} "$P/$CATALOG_NAME/$2"
}
verifier "lister les tables de bronze" autorisé "$(polaris GET namespaces/bronze/tables)" Polaris
verifier "charger la table bronze.registre" autorisé "$(polaris GET namespaces/bronze/tables/registre)" Polaris
verifier "créer un namespace" refusé "$(polaris POST namespaces '{"namespace": ["essai_acces"]}')" Polaris
verifier "créer une table dans bronze" refusé \
  "$(polaris POST namespaces/bronze/tables '{"name": "essai_acces", "schema": {"type": "struct", "fields": [{"id": 1, "name": "x", "type": "int", "required": false}]}}')" Polaris
verifier "supprimer une table (sentinelle)" refusé "$(polaris DELETE namespaces/bronze/tables/sentinelle_controle)" Polaris

# --- Polaris, principal ingestion (rôle alimentation_source) ---
JETON=$(jeton_polaris "$POLARIS_INGESTION_CLIENT_ID" "$POLARIS_INGESTION_CLIENT_SECRET")
verifier "ingestion : charger la table bronze.registre" autorisé "$(polaris GET namespaces/bronze/tables/registre)" Polaris
verifier "ingestion : créer un namespace" refusé "$(polaris POST namespaces '{"namespace": ["essai_acces"]}')" Polaris
verifier "ingestion : supprimer une table (sentinelle)" refusé "$(polaris DELETE namespaces/bronze/tables/sentinelle_controle)" Polaris
verifier "ingestion : écrire hors de bronze (controle_acces)" refusé \
  "$(polaris POST namespaces/controle_acces/tables '{"name": "essai_acces", "schema": {"type": "struct", "fields": [{"id": 1, "name": "x", "type": "int", "required": false}]}}')" Polaris

# --- Polaris, principal maintenance (rôle maintenance_source) ---
JETON=$(jeton_polaris "$POLARIS_MAINTENANCE_CLIENT_ID" "$POLARIS_MAINTENANCE_CLIENT_SECRET")
verifier "maintenance : charger la table bronze.registre" autorisé "$(polaris GET namespaces/bronze/tables/registre)" Polaris
verifier "maintenance : créer une table dans bronze" refusé \
  "$(polaris POST namespaces/bronze/tables '{"name": "essai_acces", "schema": {"type": "struct", "fields": [{"id": 1, "name": "x", "type": "int", "required": false}]}}')" Polaris
verifier "maintenance : supprimer une table (sentinelle)" refusé "$(polaris DELETE namespaces/bronze/tables/sentinelle_controle)" Polaris
verifier "maintenance : écrire hors de bronze (controle_acces)" refusé \
  "$(polaris POST namespaces/controle_acces/tables '{"name": "essai_acces", "schema": {"type": "struct", "fields": [{"id": 1, "name": "x", "type": "int", "required": false}]}}')" Polaris

# --- RustFS, utilisateurs de lecture (groupe lecture-lac, politique lecture-lakehouse) ---
R="http://localhost:9000/$BUCKET_NAME"
CLE_RUSTFS="$RUSTFS_CLICKHOUSE_ACCESS_KEY:$RUSTFS_CLICKHOUSE_SECRET_KEY"
rustfs() {
  curl -s -o /dev/null -w '%{http_code}' --aws-sigv4 "aws:amz:$AWS_REGION:s3" \
    --user "$CLE_RUSTFS" -X "$1" ${3:+--data "$3"} "$R/$2"
}
verifier "lister le bucket" autorisé "$(rustfs GET '?list-type=2&max-keys=1')" RustFS
verifier "écrire un objet" refusé "$(rustfs PUT essai_acces.txt essai)" RustFS
verifier "supprimer un objet (inexistant)" refusé "$(rustfs DELETE essai_objet_inexistant.txt)" RustFS
CLE_RUSTFS="$RUSTFS_OPENMETADATA_ACCESS_KEY:$RUSTFS_OPENMETADATA_SECRET_KEY"
verifier "catalogue : lister le bucket" autorisé "$(rustfs GET '?list-type=2&max-keys=1')" RustFS
verifier "catalogue : écrire un objet" refusé "$(rustfs PUT essai_acces.txt essai)" RustFS

# --- ClickHouse, utilisateur du catalogue (rôle catalogage) ---
clickhouse_catalogue() {
  docker compose exec -T clickhouse clickhouse-client --user "$CLICKHOUSE_OPENMETADATA_USER" \
    --password "$CLICKHOUSE_OPENMETADATA_PASSWORD" -q "$1" > /dev/null 2>&1 && echo 200 || echo 403
}
verifier "catalogue : voir les tables Iceberg de Polaris" autorisé \
  "$([ "$(docker compose exec -T clickhouse clickhouse-client --user "$CLICKHOUSE_OPENMETADATA_USER" \
       --password "$CLICKHOUSE_OPENMETADATA_PASSWORD" -q "SELECT count() FROM system.tables WHERE database = 'polaris'")" -gt 0 ] \
     && echo 200 || echo 403)" ClickHouse
verifier "catalogue : lire une table Gold" autorisé "$(clickhouse_catalogue 'SELECT count() FROM gold.dim_region')" ClickHouse
verifier "catalogue : écrire dans une table Gold" refusé \
  "$(clickhouse_catalogue 'INSERT INTO gold.dim_region SELECT * FROM gold.dim_region LIMIT 0')" ClickHouse
verifier "catalogue : créer une table" refusé "$(clickhouse_catalogue 'CREATE TABLE silver.essai_acces (x Int8) ENGINE = Memory')" ClickHouse
verifier "catalogue : lire le journal des requêtes (RGPD)" refusé "$(clickhouse_catalogue 'SELECT count() FROM system.query_log')" ClickHouse

# --- PostgreSQL, rôle du catalogue : le référentiel, et seulement la structure du schéma api ---
postgres_catalogue() {
  docker compose exec -T -e PGPASSWORD="$REFERENTIEL_CATALOGUE_PASSWORD" postgres psql -v ON_ERROR_STOP=1 \
    -U "$REFERENTIEL_CATALOGUE_USER" -d "$REFERENTIEL_DB" -tAc "$1" > /dev/null 2>&1 && echo 200 || echo 403
}
verifier "catalogue : lire le référentiel" autorisé "$(postgres_catalogue 'SELECT count(*) FROM region')" PostgreSQL
verifier "catalogue : voir la structure des comptes de l'API" autorisé \
  "$(postgres_catalogue "SELECT count(*) FROM pg_attribute WHERE attrelid = 'api.utilisateur'::regclass")" PostgreSQL
verifier "catalogue : lire les comptes de l'API" refusé "$(postgres_catalogue 'SELECT count(*) FROM api.utilisateur')" PostgreSQL
verifier "catalogue : modifier le référentiel" refusé "$(postgres_catalogue "UPDATE region SET nom_region = nom_region WHERE false")" PostgreSQL

# --- ClickHouse ne détient aucun identifiant d'administration ---
nb=$(docker compose exec -T clickhouse bash -c 'env | grep -c -E "^(POLARIS_ADMIN_[A-Z_]*|RUSTFS_ACCESS_KEY|RUSTFS_SECRET_KEY)="' 2>/dev/null)
verifier "identifiants d'administration dans son conteneur" refusé "$([ "$nb" = "0" ] && echo 403 || echo 200)" ClickHouse

echo
if [ "$echecs" -eq 0 ]; then echo "Tous les cas sont conformes."; else echo "$echecs cas non conformes."; exit 1; fi
