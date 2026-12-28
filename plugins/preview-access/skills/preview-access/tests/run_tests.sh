#!/usr/bin/env bash
# Runs the review-server, preview-hub and spreadsheet tests side by side (each uses its own temporary folder and a free
# port). test_browser.py is skipped where Playwright is absent; to run it:
#   uv run --with playwright python tests/test_browser.py
# Exit 0 = all pass.
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
log="$(mktemp -d)"
trap 'rm -rf "$log"' EXIT
pids=()
for t in review_server preview_hub xlsx_page browser; do
  python3 "$here/test_$t.py" >"$log/$t" 2>&1 &
  pids+=("$!:$t")
done
fail=0
for p in "${pids[@]}"; do
  wait "${p%%:*}" || fail=1
  echo "== test_${p#*:}.py"; cat "$log/${p#*:}"
done
if command -v node >/dev/null 2>&1; then
  node --check "$here/../scripts/review_layer.js" && echo "review_layer.js: syntax OK" || fail=1
fi
exit "$fail"
