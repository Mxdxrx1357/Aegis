#!/usr/bin/env bash
# Regenerate the Python SDK from the backend OpenAPI schema.
#
# Schema source: set AEGIS_SCHEMA_FILE to an existing schema file (offline), or
# set AEGIS_SCHEMA_URL (default: a running backend).
set -euo pipefail

cd "$(dirname "$0")/.."
OUT_DIR="${SDK_OUT_DIR:-${PWD}/sdk/python/generated}"
SCHEMA_FILE="${AEGIS_SCHEMA_FILE:-/tmp/aegis-schema.json}"

mkdir -p "${OUT_DIR}"

if [ -n "${AEGIS_SCHEMA_FILE:-}" ]; then
  if [ ! -f "${SCHEMA_FILE}" ]; then
    echo "Schema file not found: ${SCHEMA_FILE}" >&2
    exit 1
  fi
elif [ -n "${AEGIS_SCHEMA_URL:-}" ]; then
  curl -sS "${AEGIS_SCHEMA_URL}" -o "${SCHEMA_FILE}"
else
  SCHEMA_URL="http://127.0.0.1:8000/api/schema/"
  curl -sS "${SCHEMA_URL}" -o "${SCHEMA_FILE}"
fi

npx --yes @openapitools/openapi-generator-cli generate \
  -i "${SCHEMA_FILE}" \
  -g python \
  -o "${OUT_DIR}" \
  --additional-properties=packageName=aegis_generated,projectName=aegis-sdk

echo "SDK regenerated into ${OUT_DIR}"
