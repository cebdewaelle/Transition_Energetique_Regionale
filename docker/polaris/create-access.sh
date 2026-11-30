#!/bin/sh
#
# Rôles Polaris en lecture seule sur le namespace bronze, pour ClickHouse.
# Modèle de droits de Polaris : privilèges -> rôle de catalogue -> rôle de principal -> principal.
# https://polaris.apache.org/in-dev/unreleased/managing-security/access-control/
#
# Idempotent : un objet déjà créé renvoie 409, ce qui est accepté.
# Le principal lui-même est créé à part, une seule fois, par create-principal.sh.
#
set -e

realm=${1:-"POLARIS"}
TOKEN=${2:?jeton Polaris manquant}
API="http://polaris:8181/api"

appel() {
  code=$(curl -s -o /tmp/reponse.json -w '%{http_code}' -X "$1" \
    -H "Authorization: Bearer $TOKEN" -H "Polaris-Realm: $realm" -H 'Content-Type: application/json' \
    -d "$3" "$API$2")
  echo "  $1 $2 -> $code"
  case "$code" in
    200|201|204|409) ;;
    *) cat /tmp/reponse.json >&2; exit 1 ;;
  esac
}

GRANTS="/management/v1/catalogs/$CATALOG_NAME/catalog-roles/lecture_bronze/grants"

# Le namespace doit exister pour recevoir des droits, dès une installation neuve.
appel POST "/catalog/v1/$CATALOG_NAME/namespaces" '{"namespace": ["bronze"]}'

appel POST "/management/v1/catalogs/$CATALOG_NAME/catalog-roles" '{"catalogRole": {"name": "lecture_bronze"}}'

# ClickHouse liste tout le catalogue au démarrage : ces deux droits ne donnent que des noms.
for privilege in NAMESPACE_LIST TABLE_LIST; do
  appel PUT "$GRANTS" "{\"grant\": {\"type\": \"catalog\", \"privilege\": \"$privilege\"}}"
done

# Lecture des métadonnées et des données, limitée au namespace bronze.
for privilege in NAMESPACE_READ_PROPERTIES TABLE_READ_PROPERTIES TABLE_READ_DATA; do
  appel PUT "$GRANTS" "{\"grant\": {\"type\": \"namespace\", \"namespace\": [\"bronze\"], \"privilege\": \"$privilege\"}}"
done

appel POST "/management/v1/principal-roles" '{"principalRole": {"name": "lecture_source"}}'
appel PUT "/management/v1/principal-roles/lecture_source/catalog-roles/$CATALOG_NAME" \
  '{"catalogRole": {"name": "lecture_bronze"}}'
