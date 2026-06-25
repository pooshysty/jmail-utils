#!/usr/bin/env bash
# Validate the repo against a real parquet corpus.
#
# Usage:
#   scripts/validate_real_parquet.sh
#   scripts/validate_real_parquet.sh /path/to/emails.parquet
#
# Optional environment variables:
#   PYTHON_BIN=/path/to/python
#   ENTITY_TABLES=maps
#   OVERRIDES_DIR=review/overrides
#   LINKED_DOCUMENT_CLUSTERS=maps/linked_document_clusters.jsonl
#   PARITY_OUT=parity_maps_real.json

set -euo pipefail

REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$REPO_ROOT"

PYTHON_BIN=${PYTHON_BIN:-python3}
PARQUET_PATH=${1:-${PARQUET_PATH:-.workspace/data/emails.parquet}}
ENTITY_TABLES=${ENTITY_TABLES:-maps}
OVERRIDES_DIR=${OVERRIDES_DIR:-review/overrides}
LINKED_DOCUMENT_CLUSTERS=${LINKED_DOCUMENT_CLUSTERS:-${ENTITY_TABLES}/linked_document_clusters.jsonl}
PARITY_OUT=${PARITY_OUT:-parity_maps_real.json}

if [[ ! -f "$PARQUET_PATH" ]]; then
  echo "missing parquet file: $PARQUET_PATH" >&2
  echo "put the local corpus at .workspace/data/emails.parquet or pass an explicit path" >&2
  exit 2
fi

PYTHONPATH="$REPO_ROOT${PYTHONPATH:+:$PYTHONPATH}" "$PYTHON_BIN" - <<'PY'
import duckdb

print("duckdb", duckdb.__version__)
print("query", duckdb.connect().execute("select 42").fetchall())
PY

PYTHONPATH="$REPO_ROOT${PYTHONPATH:+:$PYTHONPATH}" "$PYTHON_BIN" -m pytest -q

PYTHONPATH="$REPO_ROOT${PYTHONPATH:+:$PYTHONPATH}" "$PYTHON_BIN" -m jmail_utils.cli parity maps \
  --file "$PARQUET_PATH" \
  --entity-tables "$ENTITY_TABLES" \
  --overrides-dir "$OVERRIDES_DIR" \
  --linked-document-clusters "$LINKED_DOCUMENT_CLUSTERS" \
  --out "$PARITY_OUT" \
  --fail-on-diff
