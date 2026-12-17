#!/bin/bash
# usage: render.sh <template.yml> <scenario> [now]
# Renders one policy template against one gen.py scenario and prints the result.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
WORK=${HARNESS_WORK:-${TMPDIR:-/tmp}/cluster-upgrades-harness}
mkdir -p "$WORK"
python3 "$HERE/gen.py" "$2" > "$WORK/fix-$2.yml"
echo "=== $2"
"$WORK/hbin" "$1" "$WORK/fix-$2.yml" "${3:-2026-12-01T00:00:00Z}" | grep -v '^\s*$'
