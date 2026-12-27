#!/usr/bin/env bash
# Runs the review-server and preview-hub tests. Exit 0 = all pass.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
python3 "$here/test_review_server.py"
python3 "$here/test_preview_hub.py"
if command -v node >/dev/null 2>&1; then
  node --check "$here/../scripts/review_layer.js"
  echo "review_layer.js: syntax OK"
fi
