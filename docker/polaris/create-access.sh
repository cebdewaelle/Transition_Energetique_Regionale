#!/bin/sh
#
# Rôles Polaris sur le namespace bronze :
#   - lecture_bronze / lecture_source : lecture seule, pour ClickHouse ;
#   - ecriture_bronze / alimentation_source : écriture, pour les scripts d'ingestion ;
#   - maintenance_bronze / maintenance_source : expiration, compactage, purge et effacement.
# Modèle de droits de Polaris : privilèges -> rôle de catalogue -> rôle de principal -> principal.
# https://polaris.apache.org/in-dev/unreleased/managing-security/access-control/
#
# Idempotent : un objet déjà créé renvoie 409, ce qui est accepté.
# Les principaux eux-mêmes sont créés à part, une seule fois, par create-principal.sh.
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

# Cibles des tests de refus (docker/tester-acces-sources.sh) : Polaris vérifie qu'un objet
# existe avant de vérifier les droits, un refus ne se prouve donc que sur un objet réel.
#   - bronze.sentinelle_controle : table vide, que personne ne doit pouvoir supprimer ;
#   - controle_acces : namespace vide, sur lequel aucun principal n'a de droit.
# Si un droit était accordé par erreur, seuls ces objets sans valeur seraient touchés.
appel POST "/catalog/v1/$CATALOG_NAME/namespaces" '{"namespace": ["controle_acces"]}'
appel POST "/catalog/v1/$CATALOG_NAME/namespaces/bronze/tables" \
  '{"name": "sentinelle_controle", "schema": {"type": "struct", "fields": [{"id": 1, "name": "controle", "type": "int", "required": false}]}}'

# Table témoin de la procédure d'effacement (droit à l'effacement) : des personnes fictives,
# écrites puis effacées par la démonstration. Le lac ne contient aucune donnée personnelle.
appel POST "/catalog/v1/$CATALOG_NAME/namespaces/bronze/tables" \
  '{"name": "temoin_effacement", "schema": {"type": "struct", "fields": [
     {"id": 1, "name": "personne_id", "type": "string", "required": false},
     {"id": 2, "name": "nom", "type": "string", "required": false},
     {"id": 3, "name": "commune", "type": "string", "required": false},
     {"id": 4, "name": "consommation_annuelle_kwh", "type": "long", "required": false},
     {"id": 5, "name": "date_collecte", "type": "date", "required": false}]}}'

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

# --- Écriture dans bronze, pour l'ingestion ---
# Ni TABLE_DROP ni NAMESPACE_CREATE : l'ingestion ne supprime aucune table et n'écrit que
# dans bronze, créé plus haut.
GRANTS_ECRITURE="/management/v1/catalogs/$CATALOG_NAME/catalog-roles/ecriture_bronze/grants"

appel POST "/management/v1/catalogs/$CATALOG_NAME/catalog-roles" '{"catalogRole": {"name": "ecriture_bronze"}}'

for privilege in NAMESPACE_LIST TABLE_LIST; do
  appel PUT "$GRANTS_ECRITURE" "{\"grant\": {\"type\": \"catalog\", \"privilege\": \"$privilege\"}}"
done

# Créer, partitionner (TABLE_WRITE_PROPERTIES), écrire et relire les tables de bronze.
for privilege in NAMESPACE_READ_PROPERTIES TABLE_CREATE TABLE_READ_PROPERTIES TABLE_WRITE_PROPERTIES TABLE_READ_DATA TABLE_WRITE_DATA; do
  appel PUT "$GRANTS_ECRITURE" "{\"grant\": {\"type\": \"namespace\", \"namespace\": [\"bronze\"], \"privilege\": \"$privilege\"}}"
done

appel POST "/management/v1/principal-roles" '{"principalRole": {"name": "alimentation_source"}}'
appel PUT "/management/v1/principal-roles/alimentation_source/catalog-roles/$CATALOG_NAME" \
  '{"catalogRole": {"name": "ecriture_bronze"}}'

# --- Maintenance de bronze : expiration, compactage, purge et effacement ---
# Mêmes droits que l'ingestion, sans TABLE_CREATE : la maintenance ne crée aucune table.
# Polaris 1.8 ne fournit des identifiants d'écriture sur le stockage qu'avec TABLE_WRITE_DATA, et
# ce privilège permet aussi de retirer des snapshots : l'ingestion le peut donc également. Le
# principal distinct sépare les usages et les traces, sans être une barrière technique.
GRANTS_MAINTENANCE="/management/v1/catalogs/$CATALOG_NAME/catalog-roles/maintenance_bronze/grants"

appel POST "/management/v1/catalogs/$CATALOG_NAME/catalog-roles" '{"catalogRole": {"name": "maintenance_bronze"}}'

for privilege in NAMESPACE_LIST TABLE_LIST; do
  appel PUT "$GRANTS_MAINTENANCE" "{\"grant\": {\"type\": \"catalog\", \"privilege\": \"$privilege\"}}"
done

for privilege in NAMESPACE_READ_PROPERTIES TABLE_READ_PROPERTIES TABLE_WRITE_PROPERTIES TABLE_READ_DATA TABLE_WRITE_DATA; do
  appel PUT "$GRANTS_MAINTENANCE" "{\"grant\": {\"type\": \"namespace\", \"namespace\": [\"bronze\"], \"privilege\": \"$privilege\"}}"
done

appel POST "/management/v1/principal-roles" '{"principalRole": {"name": "maintenance_source"}}'
appel PUT "/management/v1/principal-roles/maintenance_source/catalog-roles/$CATALOG_NAME" \
  '{"catalogRole": {"name": "maintenance_bronze"}}'
