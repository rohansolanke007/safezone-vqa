"""Replay mode: reproduce a saved real-model evaluation with NO API key and NO network.

    python -m src.replay                         # uses evidence/gemini_run/scored_responses.jsonl
    python -m src.replay --evidence path/to/scored_responses.jsonl

What it does
  1. Regenerates scenes, images, questions and verification locally (offline, deterministic).
  2. Loads the saved model answers (the real Gemini run we committed as evidence).
  3. DRIFT CHECK: re-scores every saved answer against the freshly generated tasks and
     compares with the saved correct/incorrect flag. If even one differs, the dataset is not
     the one that was evaluated, so we STOP instead of showing misleading numbers.
  4. Re-computes metrics and rebuilds results/report.html from the saved answers.

Exit codes: 0 = replayed OK, 2 = dataset drift detected, 3 = evidence file missing.
"""
import argparse
import sys

from .common import ROOT
from .pipeline import (DATA, RES, load_cfg, read_jsonl, stage_generate, stage_questions,
                       stage_report, stage_score, stage_verify, write_jsonl)
from .score import parse_answer

DEFAULT_EVIDENCE = ROOT / "evidence" / "gemini_run" / "scored_responses.jsonl"
RESPONSE_KEYS = ("task_id", "model", "model_id", "mode", "status", "raw", "error")


def check_drift(tasks, saved):
    """Returns (ids_missing_from_current_tasks, ids_whose_correctness_changed)."""
    by_id = {t["task_id"]: t for t in tasks}
    missing = [r["task_id"] for r in saved if r["task_id"] not in by_id]
    changed = []
    for r in saved:
        t = by_id.get(r["task_id"])
        if t is None or r["status"] != "ok":
            continue
        parsed = parse_answer(r["raw"], t["answer_format"])
        if (parsed is not None and parsed == t["answer"]) != bool(r["correct"]):
            changed.append(r["task_id"])
    return missing, changed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--evidence", default=str(DEFAULT_EVIDENCE))
    args = ap.parse_args()
    evidence = ROOT / args.evidence if not args.evidence.startswith("/") else __import__("pathlib").Path(args.evidence)
    if not evidence.exists():
        print(f"Evidence file not found: {evidence}\nCommit the real run to evidence/gemini_run/ first.")
        sys.exit(3)

    cfg = load_cfg()
    stage_generate(cfg); stage_questions(cfg); stage_verify(cfg)      # all local, no key
    tasks, saved = read_jsonl(DATA / "tasks.jsonl"), read_jsonl(evidence)

    missing, changed = check_drift(tasks, saved)
    if missing or changed:
        print(f"\nREPLAY REFUSED: the regenerated dataset differs from the evaluated one "
              f"({len(missing)} saved answers have no matching task, {len(changed)} change correctness).\n"
              "Do not trust numbers from a mismatched dataset. Use the committed evidence folder "
              "as-is, or re-run the live evaluation with your own key.")
        sys.exit(2)

    not_covered = len(tasks) - len({r["task_id"] for r in saved})
    write_jsonl(RES / "responses.jsonl", [{k: r[k] for k in RESPONSE_KEYS} for r in saved])
    stage_score(cfg); stage_report(cfg)
    print(f"\nReplay OK: {len(saved)} saved answers re-scored against freshly generated tasks "
          f"(drift check passed; {not_covered} current tasks have no saved answer). Open results/report.html")


if __name__ == "__main__":
    main()
