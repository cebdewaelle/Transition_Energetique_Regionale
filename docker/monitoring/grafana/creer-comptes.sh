#!/bin/sh
#
# Compte de démonstration en lecture seule dans Grafana (rôle Viewer de l'organisation) : il voit
# les tableaux de bord, sans pouvoir les modifier. Les droits viennent du rôle, et non du compte.
# Grafana ne provisionne pas les utilisateurs par fichier : ils passent par son API.
#
# Idempotent : un compte qui existe déjà (412) est laissé tel quel.
set -e

API="http://grafana:3000/api"
code=$(curl -s -o /tmp/reponse.json -w '%{http_code}' -u "$GRAFANA_ADMIN_USER:$GRAFANA_ADMIN_PASSWORD" \
  -H 'Content-Type: application/json' -X POST "$API/admin/users" \
  -d "{\"name\": \"Analyste de démonstration\", \"login\": \"$GRAFANA_DEMO_ANALYSTE\", \"email\": \"$GRAFANA_DEMO_ANALYSTE@transition-energetique.local\", \"password\": \"$GRAFANA_DEMO_ANALYSTE_PASSWORD\", \"OrgId\": 1}")
case "$code" in
  200) echo "Compte $GRAFANA_DEMO_ANALYSTE créé" ;;
  412) echo "Compte $GRAFANA_DEMO_ANALYSTE déjà présent" ;;
  *) cat /tmp/reponse.json >&2; exit 1 ;;
esac

# Rôle Viewer dans l'organisation, réappliqué à chaque passage.
id=$(curl -s -u "$GRAFANA_ADMIN_USER:$GRAFANA_ADMIN_PASSWORD" "$API/users/lookup?loginOrEmail=$GRAFANA_DEMO_ANALYSTE" | sed -n 's/.*"id":\([0-9]*\).*/\1/p')
curl --fail-with-body -s -o /dev/null -u "$GRAFANA_ADMIN_USER:$GRAFANA_ADMIN_PASSWORD" \
  -H 'Content-Type: application/json' -X PATCH "$API/org/users/$id" -d '{"role": "Viewer"}'
echo "Rôle Viewer appliqué. Done."
