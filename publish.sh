#!/usr/bin/env bash
# Regenerate docs/data.json from the local collector database and push it, every N seconds.
# Usage: ./publish.sh survival.db 1800
set -euo pipefail
db="${1:-survival.db}"; every="${2:-1800}"
while true; do
  python -m survival.report "$db" docs/data.json
  if ! git diff --quiet -- docs/data.json docs/pools.csv; then
    git add docs/data.json docs/pools.csv && git commit -qm "Refresh data" && git push -q || echo "push failed, will retry"
  fi
  sleep "$every"
done
