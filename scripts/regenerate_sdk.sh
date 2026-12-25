#!/usr/bin/env bash
# Regenerate sdk/python from the backend OpenAPI schema.
# Requires the backend to be running on http://127.0.0.1:8000.
set -euo pipefail

cd "$(dirname "$0")/.."
SCHEMA_URL="${AEGIS_SCHEMA_URL:-http://127.0.0.1:8000/api/schema/}"
OUT_DIR="${PWD}/sdk/python/generated"

mkdir -p "${OUT_DIR}"
curl -sS "${SCHEMA_URL}" -o /tmp/aegis-schema.json

npx --yes @openapitools/openapi-generator-cli generate \
  -i /tmp/aegis-schema.json \
  -g python \
  -o "${OUT_DIR}" \
  --additional-properties=packageName=aegis_generated,projectName=aegis-sdk

echo "SDK regenerated into ${OUT_DIR}"