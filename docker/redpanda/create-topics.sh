#!/bin/sh
#
# Topic du flux temps réel d'éCO2mix. Idempotent : un topic existant n'est pas recréé, mais sa
# rétention est réappliquée.
#
#   - 3 partitions : la clé des messages est le code de la région, l'ordre des relevés d'une
#     même région est donc conservé ;
#   - rétention de 7 jours : au-delà, l'historique est dans le lac (Iceberg).
#
set -e

TOPIC=eco2mix-temps-reel
RETENTION_MS=604800000

if rpk topic describe "$TOPIC" -X brokers=redpanda:9092 > /dev/null 2>&1; then
  echo "Topic $TOPIC déjà présent"
else
  rpk topic create "$TOPIC" -p 3 -r 1 -X brokers=redpanda:9092
fi
rpk topic alter-config "$TOPIC" --set retention.ms=$RETENTION_MS -X brokers=redpanda:9092
rpk topic describe "$TOPIC" -X brokers=redpanda:9092 --print-configs | grep -E "^retention.ms|PARTITIONS|NAME" || true
echo "Done."
