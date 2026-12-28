#!/usr/bin/env bash
# Run focused backend tests.
# Usage: scripts/test_focused.sh [manage.py test labels...]
# With no labels, uses changed test files from git.
set -euo pipefail

# Keep test requests from being redirected to HTTPS.
export DJANGO_DEBUG="${DJANGO_DEBUG:-true}"
export DJANGO_SECURE_SSL="${DJANGO_SECURE_SSL:-false}"

cd "$(dirname "$0")/../backend"
PYTHON="${AEGIS_PYTHON:-../../.venv/Scripts/python.exe}"

if [ "$#" -gt 0 ]; then
  exec "$PYTHON" manage.py test "$@"
fi

labels=$(git diff --name-only HEAD -- tests \
  | sed -E 's#^tests/##; s#\.py$##; s#/#.#g' \
  | tr '\n' ' ')
labels="${labels//__init__/}"
labels="$(echo "$labels" | xargs)"

if [ -z "$labels" ]; then
  echo "No changed test files. Pass labels explicitly."
  exit 0
fi

echo "Running focused tests: $labels"
exec "$PYTHON" manage.py test $labels
