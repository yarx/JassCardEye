set -euo pipefail

COMMIT=${1:?usage: name_run.sh <commit> [<launch>]}
LAUNCH=${2:-}
STARTED=$(date -u +%Y%m%d-%H%M)

printf '%s-%s%s\n' "$STARTED" "${COMMIT:0:7}" "${LAUNCH:+-${LAUNCH: -5}}"
