#!/usr/bin/env bash
set -euo pipefail

COMMIT=${1:?usage: name_run.sh <commit>}
STARTED=$(date -u +%Y%m%d-%H%M)
LAUNCH=${GITHUB_RUN_ID:-}

printf '%s-%s%s\n' "$STARTED" "${COMMIT:0:7}" "${LAUNCH:+-${LAUNCH: -5}}"
