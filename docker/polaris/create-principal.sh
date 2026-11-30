#!/bin/sh
#
# Crée un principal Polaris et lui attribue un rôle de principal. À lancer une seule fois,
# à la main : Polaris ne rend le secret qu'à la création, et ce script l'affiche dans le
# terminal (jamais dans les logs du conteneur), prêt à être recopié dans .env.
#
#   docker compose exec polaris-setup sh /polaris/create-principal.sh clickhouse lecture_source POLARIS_CLICKHOUSE
#
# En cas de perte du secret : POST /api/management/v1/principals/<nom>/rotate.
#
set -e

nom=${1:?nom du principal manquant}
role=${2:?rôle de principal manquant}
prefixe=${3:?préfixe des variables .env manquant}

. /polaris/obtain-token.sh POLARIS > /dev/null 2>&1

API="http://polaris:8181/api/management/v1"
code=$(curl -s -o /tmp/principal.json -w '%{http_code}' -X POST \
  -H "Authorization: Bearer $TOKEN" -H "Polaris-Realm: POLARIS" -H 'Content-Type: application/json' \
  -d "{\"principal\": {\"name\": \"$nom\"}}" "$API/principals")

if [ "$code" = "409" ]; then
  echo "Le principal $nom existe déjà : utiliser /principals/$nom/rotate pour un nouveau secret." >&2
  exit 1
fi
[ "$code" = "201" ] || { cat /tmp/principal.json >&2; exit 1; }

curl --fail-with-body -s -o /dev/null -X PUT \
  -H "Authorization: Bearer $TOKEN" -H "Polaris-Realm: POLARIS" -H 'Content-Type: application/json' \
  -d "{\"principalRole\": {\"name\": \"$role\"}}" "$API/principals/$nom/principal-roles"

echo "${prefixe}_CLIENT_ID=$(jq -r .credentials.clientId /tmp/principal.json)"
echo "${prefixe}_CLIENT_SECRET=$(jq -r .credentials.clientSecret /tmp/principal.json)"
rm -f /tmp/principal.json
