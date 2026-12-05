#!/usr/bin/env bash
# Runs the project. Safe to re-run. Exits non-zero on any failure.
#
#   ./run_all.sh              DEFAULT: regenerate everything locally, then replay our saved real-model
#                             (Gemini) answers. Needs NO API key and NO network. Same numbers as ours.
#   LIVE=1 ./run_all.sh       Ask the models live (needs GOOGLE_API_KEY; ~35 min on a free tier).
#   RUN_TESTS=1 ./run_all.sh  Run the tests first.
set -euo pipefail
cd "$(dirname "$0")"

if [ "${RUN_TESTS:-0}" = "1" ]; then python -m pytest -q; fi

EVIDENCE="evidence/gemini_run/scored_responses.jsonl"
if [ "${LIVE:-0}" = "1" ]; then
  echo "[mode] LIVE evaluation (models are called; results may differ slightly from our saved run)"
  python -m src.pipeline all
elif [ -f "$EVIDENCE" ]; then
  echo "[mode] REPLAY of saved real-model results (no key needed)"
  python -m src.replay
else
  echo "[mode] MOCK ONLY: no saved evidence found, so only the offline mock model runs"
  python -m src.pipeline all
fi
echo "Done. Open results/report.html"
