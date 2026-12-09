#!/usr/bin/env bash
# Cohort loop for the seamount discovery pipeline.
# Usage: scripts/run_pipeline.sh [cohort] [workers]
set -euo pipefail
cd "$(dirname "$0")/.."
COHORT="${1:-200}"
WORKERS="${2:-8}"
while true; do
  PYTHONPATH=src .venv/bin/python -m server.pipeline run \
    --cohort "$COHORT" --workers "$WORKERS"
  sleep 5
done
