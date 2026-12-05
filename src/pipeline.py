"""Pipeline CLI:  python -m src.pipeline all   (or one stage at a time)

Stages: generate -> questions -> verify -> run-models -> score -> report
Every stage reads files from the previous one, so you can re-run any stage alone.
"""
import argparse
import json
import shutil
from collections import Counter

import yaml

from .common import ROOT
from .models import run_models
from .questions import make_questions
from .render import render, save_png
from .report import build_report
from .scene import generate_scene
from .score import score
from .verify import verify_all, selftest

DATA, RES = ROOT / "data", ROOT / "results"
SCENES, IMAGES = DATA / "scenes", DATA / "images"


def load_cfg():
    return yaml.safe_load((ROOT / "configs" / "default.yaml").read_text(encoding="utf-8"))


def read_jsonl(p):
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def write_jsonl(p, rows):
    p.write_text("".join(json.dumps(r) + "\n" for r in rows))


def update_stats(**kw):
    RES.mkdir(exist_ok=True)
    f = RES / "pipeline_stats.json"
    s = json.loads(f.read_text()) if f.exists() else {}
    s.update(kw)
    f.write_text(json.dumps(s, indent=2))


def stage_generate(cfg):
    for d in (SCENES, IMAGES):                      # wipe old files so re-runs are clean
        shutil.rmtree(d, ignore_errors=True); d.mkdir(parents=True)
    n = 0
    for ti, tier in enumerate(cfg["tiers"]):
        for i in range(cfg["scenes_per_tier"]):
            scene = generate_scene(cfg["seed"] + ti * 100000 + i, tier)
            (SCENES / f"{scene['scene_id']}.json").write_text(json.dumps(scene))
            save_png(render(scene), IMAGES / f"{scene['scene_id']}.png")
            n += 1
    update_stats(scenes=n)
    print(f"generated {n} scenes + images")


def stage_questions(cfg):
    tasks, skipped = [], Counter()
    for f in sorted(SCENES.glob("*.json")):
        t, sk = make_questions(json.loads(f.read_text()))
        tasks += t
        skipped.update(sk)
    write_jsonl(DATA / "tasks_raw.jsonl", tasks)
    update_stats(tasks_generated=len(tasks), skipped_questions=dict(skipped))
    print(f"generated {len(tasks)} candidate tasks ({sum(skipped.values())} questions skipped as ambiguous)")


def stage_verify(cfg):
    kept, rejected = verify_all(read_jsonl(DATA / "tasks_raw.jsonl"))
    write_jsonl(DATA / "tasks.jsonl", kept)
    write_jsonl(RES / "rejected.jsonl", rejected)
    st = selftest(DATA / "tasks.jsonl", SCENES)
    update_stats(tasks_verified=len(kept), tasks_rejected=len(rejected), verifier_selftest=st,
                 tasks_by_type=dict(Counter(t["question_type"] for t in kept)))
    print(f"verified {len(kept)}, rejected {len(rejected)}; self-test: caught {st['caught']}/{st['corrupted']} corrupted labels")


def stage_run_models(cfg, limit=None):
    rows = run_models(read_jsonl(DATA / "tasks.jsonl"), cfg, limit)
    write_jsonl(RES / "responses.jsonl", rows)
    print(f"collected {len(rows)} responses ({sum(r['status'] == 'error' for r in rows)} errors)")


def stage_score(cfg):
    tasks = read_jsonl(DATA / "tasks.jsonl")
    metrics, scored = score(tasks, read_jsonl(RES / "responses.jsonl"))
    (RES / "metrics.json").write_text(json.dumps(metrics, indent=2))
    write_jsonl(RES / "scored_responses.jsonl", scored)
    print("wrote results/metrics.json")


def stage_report(cfg):
    build_report(cfg)
    print("wrote results/report.html")


STAGES = {"generate": stage_generate, "questions": stage_questions, "verify": stage_verify,
          "run-models": stage_run_models, "score": stage_score, "report": stage_report}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=list(STAGES) + ["all"])
    ap.add_argument("--limit", type=int, default=None, help="only ask the first N tasks (smoke test)")
    a = ap.parse_args()
    cfg = load_cfg()
    for name in (STAGES if a.stage == "all" else [a.stage]):
        STAGES[name](cfg, a.limit) if name == "run-models" else STAGES[name](cfg)
