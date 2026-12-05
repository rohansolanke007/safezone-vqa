#!/usr/bin/env bash
# Runs the whole pipeline. Safe to re-run (idempotent). Exits non-zero on any failure.
# Works with no API keys: only the offline mock model runs unless you enable others
# in configs/default.yaml. Set RUN_TESTS=1 to run the test-suite first.
set -euo pipefail
cd "$(dirname "$0")"
if [ "${RUN_TESTS:-0}" = "1" ]; then python -m pytest -q; fi
python -m src.pipeline all
echo "Done. Open results/report.html"
