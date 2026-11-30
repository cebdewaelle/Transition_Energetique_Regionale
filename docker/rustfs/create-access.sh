#!/bin/sh
#
# Utilisateurs RustFS en lecture seule (ClickHouse, OpenMetadata), par l'API d'administration
# de RustFS (requêtes signées en SigV4 avec la clé d'administration) :
# https://docs.rustfs.com/en/security-compliance/iam/policies
#
# La politique est rattachée au groupe lecture-lac, et non aux utilisateurs : un nouveau
# lecteur n'a qu'à rejoindre le groupe.
#
# Idempotent : chaque appel crée ou remplace l'objet visé.
#
set -e

API="http://rustfs:9000/rustfs/admin/v3"

appel() {
  echo "  $1 ${2%%\?*}"
  curl --fail-with-body -s -o /dev/null \
    --aws-sigv4 "aws:amz:$AWS_REGION:s3" --user "$RUSTFS_ACCESS_KEY:$RUSTFS_SECRET_KEY" \
    -X "$1" -H 'Content-Type: application/json' ${3:+--data "$3"} "$API/$2"
}

echo "Utilisateurs $RUSTFS_CLICKHOUSE_ACCESS_KEY et $RUSTFS_OPENMETADATA_ACCESS_KEY..."
appel PUT "add-user?accessKey=$RUSTFS_CLICKHOUSE_ACCESS_KEY" \
  "{\"secretKey\": \"$RUSTFS_CLICKHOUSE_SECRET_KEY\", \"status\": \"enabled\"}"
appel PUT "add-user?accessKey=$RUSTFS_OPENMETADATA_ACCESS_KEY" \
  "{\"secretKey\": \"$RUSTFS_OPENMETADATA_SECRET_KEY\", \"status\": \"enabled\"}"

# La politique readonly intégrée ne permet pas de lister le bucket : politique sur mesure.
echo "Politique lecture-lakehouse..."
appel PUT "add-canned-policy?name=lecture-lakehouse" "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [
    {\"Effect\": \"Allow\", \"Action\": [\"s3:GetBucketLocation\", \"s3:ListBucket\"], \"Resource\": [\"arn:aws:s3:::$BUCKET_NAME\"]},
    {\"Effect\": \"Allow\", \"Action\": [\"s3:GetObject\"], \"Resource\": [\"arn:aws:s3:::$BUCKET_NAME/*\"]}
  ]}"

echo "Groupe lecture-lac..."
appel PUT "update-group-members" "{\"group\": \"lecture-lac\", \"isRemove\": false, \"groupStatus\": \"enabled\",
  \"members\": [\"$RUSTFS_CLICKHOUSE_ACCESS_KEY\", \"$RUSTFS_OPENMETADATA_ACCESS_KEY\"]}"
appel PUT "set-user-or-group-policy?policyName=lecture-lakehouse&userOrGroup=lecture-lac&isGroup=true"

# Les versions précédentes rattachaient la politique directement à l'utilisateur de ClickHouse.
echo "Retrait des politiques rattachées aux utilisateurs..."
appel PUT "set-user-or-group-policy?policyName=&userOrGroup=$RUSTFS_CLICKHOUSE_ACCESS_KEY&isGroup=false"

echo "Done."
