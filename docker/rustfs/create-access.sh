#!/bin/sh
#
# Utilisateur RustFS en lecture seule pour ClickHouse, par l'API d'administration de RustFS
# (requêtes signées en SigV4 avec la clé d'administration) :
# https://docs.rustfs.com/en/security-compliance/iam/policies
#
# Idempotent : les trois appels créent ou remplacent l'objet visé.
#
set -e

API="http://rustfs:9000/rustfs/admin/v3"

appel() {
  echo "  $1 ${2%%\?*}"
  curl --fail-with-body -s -o /dev/null \
    --aws-sigv4 "aws:amz:$AWS_REGION:s3" --user "$RUSTFS_ACCESS_KEY:$RUSTFS_SECRET_KEY" \
    -X "$1" -H 'Content-Type: application/json' ${3:+--data "$3"} "$API/$2"
}

echo "Utilisateur $RUSTFS_CLICKHOUSE_ACCESS_KEY..."
appel PUT "add-user?accessKey=$RUSTFS_CLICKHOUSE_ACCESS_KEY" \
  "{\"secretKey\": \"$RUSTFS_CLICKHOUSE_SECRET_KEY\", \"status\": \"enabled\"}"

# La politique readonly intégrée ne permet pas de lister le bucket : politique sur mesure.
echo "Politique lecture-lakehouse..."
appel PUT "add-canned-policy?name=lecture-lakehouse" "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [
    {\"Effect\": \"Allow\", \"Action\": [\"s3:GetBucketLocation\", \"s3:ListBucket\"], \"Resource\": [\"arn:aws:s3:::$BUCKET_NAME\"]},
    {\"Effect\": \"Allow\", \"Action\": [\"s3:GetObject\"], \"Resource\": [\"arn:aws:s3:::$BUCKET_NAME/*\"]}
  ]}"

echo "Rattachement de la politique..."
appel PUT "set-user-or-group-policy?policyName=lecture-lakehouse&userOrGroup=$RUSTFS_CLICKHOUSE_ACCESS_KEY&isGroup=false"

echo "Done."
