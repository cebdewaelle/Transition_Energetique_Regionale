#!/bin/bash
#
# Matrice des accès aux sources du lac (Polaris et RustFS) : identifiants de lecture de
# ClickHouse et principal d'écriture de l'ingestion. À lancer depuis la racine du projet,
# stack démarré :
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

# --- RustFS, utilisateur de lecture de ClickHouse (politique lecture-lakehouse) ---
R="http://localhost:9000/$BUCKET_NAME"
rustfs() {
  curl -s -o /dev/null -w '%{http_code}' --aws-sigv4 "aws:amz:$AWS_REGION:s3" \
    --user "$RUSTFS_CLICKHOUSE_ACCESS_KEY:$RUSTFS_CLICKHOUSE_SECRET_KEY" -X "$1" ${3:+--data "$3"} "$R/$2"
}
verifier "lister le bucket" autorisé "$(rustfs GET '?list-type=2&max-keys=1')" RustFS
verifier "écrire un objet" refusé "$(rustfs PUT essai_acces.txt essai)" RustFS
verifier "supprimer un objet (inexistant)" refusé "$(rustfs DELETE essai_objet_inexistant.txt)" RustFS

# --- ClickHouse ne détient aucun identifiant d'administration ---
nb=$(docker compose exec -T clickhouse bash -c 'env | grep -c -E "^(POLARIS_ADMIN_[A-Z_]*|RUSTFS_ACCESS_KEY|RUSTFS_SECRET_KEY)="' 2>/dev/null)
verifier "identifiants d'administration dans son conteneur" refusé "$([ "$nb" = "0" ] && echo 403 || echo 200)" ClickHouse

echo
if [ "$echecs" -eq 0 ]; then echo "Tous les cas sont conformes."; else echo "$echecs cas non conformes."; exit 1; fi
