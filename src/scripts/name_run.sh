#!/usr/bin/env bash
set -euo pipefail

COMMIT=${1:?usage: name_run.sh <commit> [<launch>]}
LAUNCH=${2:-}
LAST_DIGITS=${LAUNCH: -5}
LAST_DIGITS=${LAST_DIGITS:-$LAUNCH}
STARTED=$(date -u +%Y%m%d-%H%M)

printf '%s-%s%s\n' "$STARTED" "${COMMIT:0:7}" "${LAST_DIGITS:+-$LAST_DIGITS}"
