#!/bin/bash
set -e

BROKER="${KAFKA_BOOTSTRAP_SERVERS:-redpanda:9092}"

echo "Creating Kafka topics on $BROKER..."

topics=(
  "transactions.raw:6:1"
  "transactions.scored:6:1"
  "transactions.review:3:1"
  "labels.feedback:3:1"
  "transactions.dlq:3:1"
)

for entry in "${topics[@]}"; do
  IFS=':' read -r topic partitions replication <<< "$entry"
  rpk topic create "$topic" \
    --brokers "$BROKER" \
    --partitions "$partitions" \
    --replicas "$replication" \
    --topic-config retention.ms=604800000 \
    2>&1 | grep -v "already exists" || true
  echo "  [+] $topic (partitions=$partitions)"
done

echo "Done. Topics:"
rpk topic list --brokers "$BROKER"
