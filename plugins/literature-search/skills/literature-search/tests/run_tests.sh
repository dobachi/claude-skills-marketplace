#!/bin/bash
# run_tests.sh — offline tests for scripts/search.js (ranking, dedup). 0 = all passed
set -u
node "$(cd "$(dirname "$0")" && pwd)/test_search.js"
