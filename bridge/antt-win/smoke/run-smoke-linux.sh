#!/usr/bin/env bash
# Runs the Linux (musl) smoke harness that build.sh --linux-smoke built, and compares its output with the
# Windows run byte for byte (cmp). usage: bash run-smoke-linux.sh [OUT]   (OUT: the out/antt-win folder, as /mnt/e/...)
set -euo pipefail
OUT=${1:-/mnt/e/agent-sandbox/rattle-win/out/antt-win}
BIN=${SMOKE_LINUX:-$OUT/smoke-linux}
CACHE=$(mktemp -d)
"$BIN" "$CACHE/cache" > "$OUT/smoke-linux.out" && code=0 || code=$?
cat "$OUT/smoke-linux.out"; echo "exit code: $code"
if [ -f "$OUT/smoke-windows.out" ]; then
  if cmp "$OUT/smoke-windows.out" "$OUT/smoke-linux.out"; then
    echo "windows and linux outputs are byte-identical: $(sha256sum < "$OUT/smoke-linux.out" | cut -c1-64)"
  else
    echo "OUTPUTS DIFFER" >&2; exit 1
  fi
fi
exit $code
