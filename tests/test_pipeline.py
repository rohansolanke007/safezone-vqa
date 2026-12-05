"""Tests for SafeZone-VQA. Run with:  pytest -q -s"""
import hashlib
import json
import random
from pathlib import Path

import numpy as np
import pytest

from src.common import SCENE_H, CANVAS_W, MIN_GAP, TEXT_W, TEXT_H
from src.questions import make_questions
from src.render import render, save_png, label_template
from src.scene import generate_scene, edge_distance, point_in_rect, TIERS
from src.score import parse_answer, wilson
from src.verify import analyse_image, verify_task, verify_all, corrupt

TIER_LIST = ["easy", "medium", "hard"]


# ---------- determinism ----------
@pytest.mark.parametrize("tier", TIER_LIST)
def test_same_seed_same_scene_and_image_bytes(tier, tmp_path):
    a, b = generate_scene(123, tier), generate_scene(123, tier)
    assert json.dumps(a) == json.dumps(b)
    save_png(render(a), tmp_path / "a.png"); save_png(render(b), tmp_path / "b.png")
    assert (tmp_path / "a.png").read_bytes() == (tmp_path / "b.png").read_bytes()


def test_different_seeds_differ():
    assert generate_scene(1, "medium") != generate_scene(2, "medium")


# ---------- scene constraints ----------
@pytest.mark.parametrize("tier", TIER_LIST)
def test_scene_constraints(tier):
    cfg = TIERS[tier]
    for seed in range(40):
        s = generate_scene(seed, tier)
        objs = s["objects"]
        for o in objs:
            assert 0 < o["pos"][0] < CANVAS_W and 0 < o["pos"][1] < SCENE_H   # inside scene area
            for z in s["zones"]:                                               # margin respected
                assert edge_distance(o["pos"], z["rect"]) >= cfg["margin"]
        for i, a in enumerate(objs):                                           # no overlaps
            for b in objs[i + 1:]:
                assert np.hypot(a["pos"][0] - b["pos"][0], a["pos"][1] - b["pos"][1]) >= MIN_GAP
        assert cfg["workers"][0] <= s["difficulty"]["n_workers"] <= cfg["workers"][1]


def test_label_fits_assumed_text_box():
    for text in ["W1", "W14", "F2", "Z3"]:
        mask, _ = label_template(text)
        assert mask.shape[1] <= TEXT_W and mask.shape[0] <= TEXT_H


# ---------- geometry (hand-checked) ----------
def test_geometry_hand_checked():
    zone = [100, 50, 300, 250]
    assert point_in_rect([180, 120], zone) is True      # worker W1 from the README example
    assert point_in_rect([350, 200], zone) is False     # worker W2: x=350 > 300
    assert edge_distance([180, 120], zone) == 70.0      # nearest edge is the top: 120-50


def test_questions_hand_built_scene():
    scene = {"scene_id": "sz_hand", "seed": 0, "tier": "easy",
             "zones": [{"id": "Z1", "type": "restricted", "rect": [100, 50, 300, 250]}],
             "objects": [{"id": "W1", "kind": "worker", "pos": [180, 120], "helmet": True},
                         {"id": "W2", "kind": "worker", "pos": [350, 200], "helmet": False},
                         {"id": "F1", "kind": "forklift", "pos": [500, 400]}]}
    tasks = {t["question_type"]: t for t in make_questions(scene)[0]}
    assert tasks["count_in_zone"]["answer"] == 1
    assert tasks["count_no_helmet"]["answer"] == 1
    assert tasks["violation_yes_no"]["answer"] == "no"      # the helmetless worker is outside
    assert tasks["nearest_worker_to_forklift"]["answer"] == "W2"


# ---------- verifier agreement on 100 scenes ----------
def _build(tmp_path, n_per_tier, base=5000):
    (tmp_path / "data" / "images").mkdir(parents=True, exist_ok=True)
    tasks, scenes = [], {}
    for ti, tier in enumerate(TIER_LIST):
        for i in range(n_per_tier):
            s = generate_scene(base + ti * 1000 + i, tier)
            scenes[s["scene_id"]] = s
            save_png(render(s), tmp_path / "data" / "images" / f"{s['scene_id']}.png")
            tasks += make_questions(s)[0]
    return tasks, scenes


def test_verifier_agrees_with_generator_on_100_scenes(tmp_path):
    tasks, _ = _build(tmp_path, 34)                       # 34 x 3 = 102 scenes
    kept, rejected = verify_all(tasks, root=tmp_path)
    rate = len(kept) / len(tasks)
    print(f"\nVERIFIER AGREEMENT: {len(kept)}/{len(tasks)} tasks = {rate:.1%}; rejected={len(rejected)}")
    for r in rejected[:5]:
        print("  rejected:", r["task_id"], r["reject_reason"])
    assert rate >= 0.99


def test_verifier_catches_every_corrupted_label(tmp_path):
    tasks, scenes = _build(tmp_path, 20)
    rng, caught, total = random.Random(0), 0, 0
    cache = {}
    for t in tasks:
        if t["image"] not in cache:
            cache[t["image"]] = analyse_image(tmp_path / t["image"])
        bad = corrupt(t, scenes[t["scene_id"]], rng)
        if bad["answer"] == t["answer"]:
            continue
        total += 1
        caught += verify_task(bad, cache[t["image"]])["status"] == "fail"
    print(f"\nSELF-TEST: caught {caught}/{total} deliberately wrong labels (100% of tasks corrupted)")
    assert caught == total


def test_verifier_detects_unrelated_image(tmp_path):
    """A task paired with the wrong picture must not pass by luck (most of the time)."""
    tasks, _ = _build(tmp_path, 10)
    ciz = [t for t in tasks if t["question_type"] == "count_in_zone"]
    a = analyse_image(tmp_path / ciz[0]["image"])
    fails = sum(verify_task(t, a)["status"] == "fail" for t in ciz[1:])
    assert fails >= len(ciz[1:]) * 0.8


# ---------- parser ----------
@pytest.mark.parametrize("raw,fmt,expected", [
    ("There are 3 workers inside.", "int", 3), ("Answer: 12", "int", 12), ("none", "int", None),
    ("Answer: Yes.", "yes_no", "yes"), ("no, nobody", "yes_no", "no"), ("maybe", "yes_no", None),
    ("The closest is w2.", "worker_id", "W2"), ("W10", "worker_id", "W10"), ("nobody", "worker_id", None),
    ("Zone z3 has most", "zone_id", "Z3"), ("Z1", "zone_id", "Z1"),
])
def test_parse_answer(raw, fmt, expected):
    assert parse_answer(raw, fmt) == expected


def test_wilson_interval_sane():
    lo, hi = wilson(50, 100)
    assert 0.40 < lo < 0.50 < hi < 0.60
    assert wilson(0, 0) == (0.0, 0.0)


# ---------- regression tests for bugs found in the Antigravity review ----------
@pytest.mark.parametrize("raw,expected", [
    ("In zone Z1, there are 3 workers.", 3),        # the "1" in Z1 must be ignored
    ("Zone Z1 has two workers and W2 is near F1", 2),
    ("W2 and W10 are outside; total 5", 5),
    ("Answer: 0", 0), ("There are none", None),
])
def test_int_parser_ignores_digits_inside_ids(raw, expected):
    assert parse_answer(raw, "int") == expected


def test_mock_gives_different_guesses_for_different_tasks():
    from src.models import MockProvider
    m = MockProvider({})
    prompt = "Answer with a single whole number only."
    answers = {m.ask(prompt, None, seed_key=f"task{i}") for i in range(50)}
    assert len(answers) > 3                         # not a constant guesser any more


def test_violation_question_is_balanced():
    counts = {"yes": 0, "no": 0}
    for ti, tier in enumerate(TIER_LIST):
        per_tier = {"yes": 0, "no": 0}
        for i in range(60):
            ans = next(t["answer"] for t in make_questions(generate_scene(9000 + ti * 1000 + i, tier))[0]
                       if t["question_type"] == "violation_yes_no")
            per_tier[ans] += 1; counts[ans] += 1
        print(f"\nviolation_yes_no balance {tier}: {per_tier}")
        assert 0.30 <= per_tier["yes"] / 60 <= 0.70   # no tier is lopsided
    assert 0.40 <= counts["yes"] / 180 <= 0.60


def test_retry_survives_network_timeouts(monkeypatch):
    import requests
    from src import models
    calls = {"n": 0}

    class FakeResp:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return {"ok": True}

    def fake_post(*a, **k):
        calls["n"] += 1
        if calls["n"] < 3:
            raise requests.exceptions.Timeout()
        return FakeResp()
    monkeypatch.setattr(models.requests, "post", fake_post)
    monkeypatch.setattr(models.time, "sleep", lambda s: None)
    assert models._post_with_retry("http://x", {}, {}, retries=5) == {"ok": True}
    assert calls["n"] == 3


# ---------- Phase 4 tests: providers, .env, cache, delay, limit=5, scoring ----------
def test_parse_answer_none_and_negative():
    assert parse_answer(None, "int") is None
    assert parse_answer(None, "yes_no") is None
    assert parse_answer("Answer: -1", "int") == -1


def test_load_dotenv_respects_existing_env(tmp_path, monkeypatch):
    from src.models import load_dotenv

    env_file = tmp_path / ".env"
    env_file.write_text('GOOGLE_API_KEY=from_dotenv\nOPENROUTER_API_KEY="or_dotenv"\n# comment\n', encoding="utf-8")
    monkeypatch.setenv("GOOGLE_API_KEY", "already_exported")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    load_dotenv(env_file)
    import os
    assert os.environ["GOOGLE_API_KEY"] == "already_exported"
    assert os.environ["OPENROUTER_API_KEY"] == "or_dotenv"


def test_gemini_provider_camelcase_payload_and_thought_filter(tmp_path, monkeypatch):
    from src import models

    img_path = tmp_path / "sample.png"
    img_path.write_bytes(b"fakepngbytes")
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")

    captured = {}

    class FakeResp:
        status_code = 200
        headers = {}
        text = "ok"
        def json(self):
            return {
                "candidates": [{
                    "content": {
                        "parts": [
                            {"text": "Step 1: I see zone Z1 with 9 workers.", "thought": True},
                            {"text": "2"},
                        ]
                    }
                }]
            }

    def fake_post(url, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers
        captured["payload"] = json
        return FakeResp()

    monkeypatch.setattr(models.requests, "post", fake_post)

    p = models.GeminiProvider({"model": "gemini-test-model", "env_key": "GOOGLE_API_KEY", "max_retries": 2})
    ans = p.ask("How many?", img_path)
    assert ans == "2"
    parts = captured["payload"]["contents"][0]["parts"]
    assert "inlineData" in parts[0] and "mimeType" in parts[0]["inlineData"]
    assert "inline_data" not in parts[0]
    assert captured["headers"]["x-goog-api-key"] == "test-key"

    # Blind mode (image_path=None) sends text only
    ans_blind = p.ask("How many?", None)
    assert ans_blind == "2"
    assert len(captured["payload"]["contents"][0]["parts"]) == 1

    with pytest.raises(RuntimeError):
        models.GeminiProvider({"model": "VERIFY_GEMINI_MODEL_ID", "env_key": "GOOGLE_API_KEY"})


def test_openrouter_provider_handles_list_and_empty_content(tmp_path, monkeypatch):
    from src import models

    img_path = tmp_path / "sample.png"
    img_path.write_bytes(b"fakepngbytes")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")

    responses = [
        {"choices": [{"message": {"content": [{"type": "text", "text": "W3"}]}}]},
        {"choices": [{"message": {"content": None}}]},
    ]

    class FakeResp:
        status_code = 200
        headers = {}
        text = "ok"
        def __init__(self, body): self._body = body
        def json(self): return self._body

    monkeypatch.setattr(models.requests, "post", lambda *a, **k: FakeResp(responses.pop(0)))
    p = models.OpenRouterProvider({"model": "org/vision-model", "env_key": "OPENROUTER_API_KEY"})
    assert p.ask("Which worker?", img_path) == "W3"
    with pytest.raises(RuntimeError):
        p.ask("Which worker?", None)


def test_retry_429_uses_retry_after_and_400_fails_fast(monkeypatch):
    from src import models

    sleeps = []
    calls = {"n": 0}

    class FakeResp:
        def __init__(self, code, headers=None, text="", body=None):
            self.status_code = code
            self.headers = headers or {}
            self.text = text
            self._body = body or {}
        def json(self): return self._body

    seq = [
        FakeResp(429, headers={"Retry-After": "3"}, text="rate limit"),
        FakeResp(200, body={"ok": True}),
    ]

    def fake_post(*a, **k):
        calls["n"] += 1
        return seq.pop(0)

    monkeypatch.setattr(models.requests, "post", fake_post)
    monkeypatch.setattr(models.time, "sleep", lambda s: sleeps.append(s))
    assert models._post_with_retry("http://x", {}, {}, retries=4) == {"ok": True}
    assert calls["n"] == 2
    assert sleeps == [3.0]

    # 400 should fail immediately without retrying
    calls["n"] = 0
    monkeypatch.setattr(
        models.requests,
        "post",
        lambda *a, **k: (calls.__setitem__("n", calls["n"] + 1) or FakeResp(400, text="bad model")),
    )
    with pytest.raises(RuntimeError, match="HTTP 400: bad model"):
        models._post_with_retry("http://x", {}, {}, retries=4)
    assert calls["n"] == 1


def test_run_models_limit5_cache_delay_and_error_isolation(tmp_path, monkeypatch):
    from src import models, score as score_mod

    tasks, _ = _build(tmp_path, 3)  # 3 scenes/tier = 9 scenes (>= 5 diverse tasks)
    monkeypatch.setattr(models, "ROOT", tmp_path)
    monkeypatch.setattr(models, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")

    call_log = []
    sleeps = []

    class FakeResp:
        def __init__(self, code, body=None, text=""):
            self.status_code = code
            self.headers = {}
            self.text = text
            self._body = body or {}
        def json(self): return self._body

    def fake_post(url, headers=None, json=None, timeout=None):
        call_log.append(url)
        # Fail the 2nd call with 400 so we test non-cached error isolation
        if len(call_log) == 2:
            return FakeResp(400, text="simulated error")
        prompt_text = json["contents"][0]["parts"][-1]["text"]
        if "worker ID" in prompt_text:
            reply = "W1"
        elif "zone ID" in prompt_text:
            reply = "Z1"
        elif "yes or no" in prompt_text:
            reply = "yes"
        else:
            reply = "1"
        return FakeResp(200, body={"candidates": [{"content": {"parts": [{"text": reply}]}}]})

    monkeypatch.setattr(models.requests, "post", fake_post)
    monkeypatch.setattr(models.time, "sleep", lambda s: sleeps.append(s))

    cfg = {
        "run_blind_baseline": True,
        "delay_seconds": 0.0,
        "max_retries": 2,
        "models": [{
            "name": "gemini",
            "kind": "gemini",
            "model": "gemini-smoke",
            "env_key": "GOOGLE_API_KEY",
            "delay_seconds": 1.25,
            "enabled": True,
        }],
    }

    rows1 = models.run_models(tasks, cfg, limit=5)
    # 5 tasks x 2 modes (image + no_image) = 10 rows
    assert len(rows1) == 10
    assert {r["mode"] for r in rows1} == {"image", "no_image"}
    assert sum(r["status"] == "error" for r in rows1) == 1
    assert sum(r["status"] == "ok" for r in rows1) == 9
    assert len(call_log) == 10
    assert len(sleeps) == 10 and all(s == 1.25 for s in sleeps)

    # Second run: the 9 ok calls hit disk cache; only the 1 uncached error call retries API
    rows2 = models.run_models(tasks, cfg, limit=5)
    assert len(call_log) == 11
    assert sum(r["status"] == "ok" for r in rows2) == 10

    # Check scoring isolates errors from accuracy & computes unparseable_rate
    rows1[0]["raw"] = "not an answer at all"
    metrics, _ = score_mod.score(tasks, rows1)
    img_summary = metrics["models"]["gemini"]["image"]["overall"]
    assert img_summary["errors"] == 1
    assert img_summary["n"] == 4
    assert img_summary["unparseable"] == 1
    assert img_summary["unparseable_rate"] == pytest.approx(0.25)
    assert metrics["chance_baseline_by_type"]["violation_yes_no"] == 0.5


def test_run_models_skips_remote_provider_when_key_missing(tmp_path, monkeypatch):
    from src import models

    tasks, _ = _build(tmp_path, 1)
    monkeypatch.setattr(models, "ROOT", tmp_path)
    monkeypatch.setattr(models, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    cfg = {
        "run_blind_baseline": True,
        "delay_seconds": 0.0,
        "models": [
            {"name": "mock", "kind": "mock", "model": "mock-v1", "enabled": True},
            {"name": "gemini", "kind": "gemini", "model": "gemini-3.5-flash-lite", "env_key": "GOOGLE_API_KEY", "enabled": True},
        ],
    }
    rows = models.run_models(tasks, cfg, limit=2)
    assert len(rows) == 4  # 2 tasks x 2 modes for mock only
    assert {r["model"] for r in rows} == {"mock"}


def test_wilson_and_chart_handle_perfect_scores(tmp_path, monkeypatch):
    from src import report

    monkeypatch.setattr(report, "ROOT", tmp_path)
    lo, hi = wilson(60, 60)
    assert hi == 1.0
    assert lo < 1.0
    lo0, hi0 = wilson(0, 60)
    assert lo0 == 0.0
    assert hi0 > 0.0

    # Regression: n=60/60 must never trigger ValueError("'yerr' must not contain negative values")
    metrics = {
        "models": {
            "gemini": {
                "image": {
                    "by_type": {
                        "violation_yes_no": {
                            "n": 60, "correct": 60, "accuracy": 1.0,
                            "ci_low": lo, "ci_high": 0.9999999999999999,
                        }
                    }
                }
            }
        }
    }
    html_img = report._acc_chart(metrics, "by_type", "Test", ["violation_yes_no"], "test_perfect")
    assert html_img.startswith('<img src="data:image/png;base64,')


def test_select_tasks_for_limit_balances_tiers(tmp_path):
    from src.models import select_tasks_for_limit

    tasks, _ = _build(tmp_path, 10)  # 30 scenes -> >60 tasks across all 3 tiers
    chosen = select_tasks_for_limit(tasks, 30)
    assert len(chosen) == 30
    tier_counts = {tier: sum(t["tier"] == tier for t in chosen) for tier in TIER_LIST}
    assert all(c >= 8 for c in tier_counts.values()), f"Unbalanced tiers: {tier_counts}"
