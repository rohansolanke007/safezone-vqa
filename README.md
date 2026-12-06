# SafeZone-VQA

A reproducible pipeline that generates synthetic factory floor-plan images, spatial-safety
questions about them, and reference answers that are re-verified from the raw pixels. It then
scores multimodal AI models on those questions by difficulty tier and question type.

**Why it matters.** Safety-monitoring systems must decide where people are relative to hazards
(for example, "is anyone without a helmet inside a restricted zone?"). A missed violation can mean
an injury. This benchmark measures whether a vision model can do that spatial reasoning.

## Quick start
```bash
pip install -r requirements.txt
./run_all.sh                 # default: regenerates dataset locally, then replays saved Gemini + mock results (no API key needed)
RUN_TESTS=1 ./run_all.sh     # run pytest first, then replay
LIVE=1 ./run_all.sh          # ask enabled models live (needs GOOGLE_API_KEY; ~36 min on free tier)
# or with Docker (API keys are passed at run time, never baked into the image)
docker build -t safezone-vqa .
docker run --rm -v "$PWD/results:/app/results" safezone-vqa
docker run --rm -e LIVE=1 -e GOOGLE_API_KEY="your-key" -v "$PWD/results:/app/results" safezone-vqa
```
Open `results/report.html`. The default model configuration (`mock` + `gemini` with `gemini-3.5-flash-lite`
at `delay_seconds: 4.5`) is already enabled in `configs/default.yaml`; live answers from `LIVE=1` may
differ slightly from the committed `evidence/gemini_run/` snapshot.

## How to run the project (for judges)

Run everything from the project folder. Set up once (Python 3.10 or newer):

```bash
pip install -r requirements.txt
```

### Which command do I run?

| I want to... | Command | API key needed? | What I get |
|---|---|---|---|
| **See the full report with our real Gemini results (recommended)** | `./run_all.sh` | No | Scenes, images, questions and verification are regenerated locally, our saved Gemini + mock answers are replayed, and `results/report.html` is written |
| Same, if `.sh` files do not run on your system (Windows without Git Bash or WSL) | `python -m src.replay` | No | Identical to the row above |
| Same, inside Docker | `docker build -t safezone-vqa .` then `docker run --rm -v "$PWD/results:/app/results" safezone-vqa` | No | Identical to the row above; the report appears in `./results/report.html` |
| Run the tests | `python -m pytest -q` (or `RUN_TESTS=1 ./run_all.sh`) | No | All 46 tests pass (using offline mock responses and monkeypatched unit tests) |
| Ask Gemini again, live | `LIVE=1 ./run_all.sh` (or `python -m src.pipeline all`) with `GOOGLE_API_KEY` set | Yes | New live answers and a refreshed `results/report.html` |
| Try a model on 5 questions only | `python -m src.pipeline run-models --limit 5` | Yes, for a real model | 5 tier-balanced tasks per enabled model and mode, written to `results/responses.jsonl` (after `generate`/`questions`/`verify`) |

### What a judge will see

| Action | Outcome |
|---|---|
| Open `evidence/gemini_run/report.html` or `results/report.html` directly | Full pre-built HTML report for all 242 verified tasks (`gemini-3.5-flash-lite` + `mock-v1` + blind `no_image` baselines) |
| Run `./run_all.sh` with **no** API key | Prints `[mode] REPLAY of saved real-model results (no key needed)`, regenerates 60 scenes & 242 verified tasks locally, checks zero drift, ends with `Replay OK: 968 saved answers re-scored...`, exit code `0`, identical `results/metrics.json` |
| Run `./run_all.sh` with `GOOGLE_API_KEY` already set | **Still** runs replay mode (does not call Gemini or spend quota unless `LIVE=1` is set) |
| Run `LIVE=1 ./run_all.sh` with `GOOGLE_API_KEY` set | Prints `[mode] LIVE evaluation...` and calls Gemini (`gemini-3.5-flash-lite`) + `mock-v1` directly |

### Reproducing our real-model results without an API key (replay mode)

`./run_all.sh` (default) and `python -m src.replay` need no API key and no network. Replay does four things:

1. Regenerates the 60 scenes, images and questions locally from the seed in `configs/default.yaml`.
2. Re-verifies every answer from the image pixels (`verify.py`).
3. Loads our committed saved answers (`968` rows covering `242` tasks × `2` models × `2` modes) from `evidence/gemini_run/scored_responses.jsonl`.
4. **Drift check & re-score:** Re-scores every saved answer against the freshly generated tasks and compares its correctness against the saved `correct` flag. If even one task is missing or changes correctness, replay refuses (`exit 2`) instead of showing misleading numbers. Otherwise it writes `results/metrics.json` and rebuilds `results/report.html`.

Replay reproduces **saved** answers; it does not call any model. Exit codes of `python -m src.replay`: `0` = replay OK, `2` = dataset drift detected and replay refused, `3` = evidence file missing.

If `evidence/gemini_run/scored_responses.jsonl` is deleted, `./run_all.sh` prints `[mode] MOCK ONLY` and runs `python -m src.pipeline all` (running only `mock` unless keys are set); the resulting mock-only report displays a yellow banner warning that it is not an evaluation of any real AI model.

### With Gemini (your own API key)

Gemini is called only when you opt in with `LIVE=1` (or run `python -m src.pipeline all`). A plain `./run_all.sh` always replays the saved results even when a key is set.

```bash
# Mac or Linux
export GOOGLE_API_KEY="your-key"
LIVE=1 ./run_all.sh

# Windows PowerShell
$env:GOOGLE_API_KEY="your-key"
python -m src.pipeline all

# Docker (the key is passed at run time and is never stored in the image)
docker run --rm -e LIVE=1 -e GOOGLE_API_KEY="your-key" -v "$PWD/results:/app/results" safezone-vqa
```

Instead of exporting the key, you can copy `.env.example` to `.env` and fill in `GOOGLE_API_KEY=` (never commit `.env`).

- **Model:** `gemini-3.5-flash-lite`, set in `configs/default.yaml` (`delay_seconds: 4.5`). If your key has no access to it, change `model` there.
- **Time:** a live run asks 484 Gemini queries (242 with the image and 242 without it). At `delay_seconds: 4.5`, pacing alone is `484 × 4.5s = 2,178s` (~36.3 minutes), plus scene generation and retries — expect roughly **35 to 40 minutes** on a free tier. Responses are cached in `results/cache/` (excluded from Git), so re-runs are instant.
- **Numbers may differ slightly** from our saved run because live model outputs can vary slightly across calls/time.
- **Rate-limit errors** (HTTP 429) are retried up to `max_retries: 5` with `Retry-After` / exponential backoff, recorded as `status: "error"`, and excluded from accuracy denominators rather than counted as wrong.
- **If Gemini is unavailable or rate-limited**, run `./run_all.sh` (without `LIVE=1`) to replay the committed results cleanly.

### Where is the report?

- `results/report.html` is written by every run (`./run_all.sh`, `python -m src.replay`, or `python -m src.pipeline all`). Open it in a browser.
- `evidence/gemini_run/report.html` is the permanent snapshot of our original Gemini run (`pipeline_stats.json`, `responses.jsonl`, `scored_responses.jsonl`, `metrics.json`, and `report.html`). No pipeline command overwrites `evidence/gemini_run/`.

The Docker commands above match `Dockerfile` (`CMD ["./run_all.sh"]`); see Known limitations below for Docker execution status on this host.

## Pipeline
```
seed -> scene.py (scene.json) -> render.py (PNG) -> questions.py (tasks) -> verify.py (pixels only)
     -> models.py (ask models, cached) -> score.py (metrics + Wilson CI) -> report.py (HTML)
```
Run one stage: `python -m src.pipeline generate|questions|verify|run-models|score|report`.
Smoke test an API: `python -m src.pipeline run-models --limit 5`.

## Question types
`count_in_zone`, `count_no_helmet`, `nearest_worker_to_forklift`, `zone_with_most_workers`, `violation_yes_no`.
Ambiguous questions (ties, nearest two workers within `25 px`, or single-zone layouts) are skipped and logged in `results/pipeline_stats.json`.

## Difficulty tiers
| Tier | Workers | Zones | Min distance from zone edge |
|------|---------|-------|-----------------------------|
| easy | 2-4 | 1 | 30 px |
| medium | 5-8 | 1-2 | 20 px |
| hard | 9-14 | 2-3 | 14 px |

## How reference answers are verified
1. The generator computes each answer by geometry on the scene data.
2. `verify.py` re-derives every answer from the PNG pixels only (exact-colour blobs, zone borders from the red border colour, label text by pixel-mask template matching). It never reads the scene JSON.
3. Any disagreement is rejected and logged in `results/rejected.jsonl`.
4. Self-test: `python -m src.verify --selftest` corrupts labels and verifies they are caught.

**Honest scope of "independent":** independent of the evaluated models and of the generator's scene JSON,
but it shares our design conventions (colours, definition of "inside a zone") and uses `answer_ref`
pointers to know *which* object or zone a question asks about; the *decision* is recomputed from pixels.

## Validation & evaluation evidence (measured on 2026-12-05)
The verifier self-test, verifier agreement, replay checks, and test suite below were all measured directly on this repository's code on **2026-12-05**:

| Check | Measured Result |
|---|---|
| Unit and integration tests (`python -m pytest -q`) | **46 passed** (`6.31s`: 42 pipeline/provider tests + 4 replay drift tests) |
| Verifier agreement with generator (`pytest -s -k verifier`) | **425 / 425** tasks (`100.0%`, `102` scenes, `rejected=0`) |
| Verifier self-test (`python -m src.verify --selftest`, 5% sample) | **13 / 13** corrupted labels caught |
| Verifier exhaustive self-test (`pytest -s -k verifier`) | **247 / 247** deliberately corrupted tasks caught (`60` test scenes) |
| Determinism (cross-machine & same seed) | **Tested:** identical scenes, tasks, and **PNG pixels** across runs (`test_pipeline.py` also checks same-machine byte identity; compressed PNG file bytes can differ across machines/Pillow versions, so cross-machine comparison checks pixels and task contents, not `.png` hashes) |
| Replay verification (`/tmp` clean run, keys unset) | `./run_all.sh` exited `0`, printed `Replay OK: 968 saved answers re-scored...`, regenerated `results/metrics.json` identical to `evidence/gemini_run/metrics.json` |
| Replay drift check (`/tmp`, `seed: 42 -> 43`) | Refused with **exit code `2`** (`REPLAY REFUSED: the regenerated dataset differs...`, `52` saved answers unmatched) |
| Missing evidence check (`python -m src.replay --evidence ...`) | Exited cleanly with **exit code `3`** |
| Default dataset (`seed: 42`, `20` scenes/tier) | **60** scenes (`20` easy, `20` medium, `20` hard), **242** verified tasks, **0** rejected, **58** ambiguous skipped (`17` nearest-worker proximity, `31` single-zone, `10` zone ties) |
| `violation_yes_no` balance | **34 `yes` / 26 `no`** on default run (`56.7%` yes); `180`-scene check confirms `30%–70%` per tier (`40%–60%` overall) |

## Results (`evidence/gemini_run/metrics.json`, `242` verified tasks)

### Overall accuracy (with image vs blind `no_image` & mock)

| Model | Mode | Accuracy | n | 95% Wilson CI | Unparseable | API Errors |
|---|---|---|---:|---|---|---:|
| `gemini-3.5-flash-lite` | `image` | **93.0%** (`225/242`) | 242 | 89.0% – 95.6% | 0 (0.0%) | 0 |
| `gemini-3.5-flash-lite` | `no_image` (blind) | **23.2%** (`56/241`) | 241 | 18.3% – 29.0% | 0 (0.0%) | 1 (HTTP 429) |
| `mock-v1` | `image` | **23.1%** (`56/242`) | 242 | 18.3% – 28.8% | 0 (0.0%) | 0 |
| `mock-v1` | `no_image` (blind) | **24.8%** (`60/242`) | 242 | 19.8% – 30.6% | 0 (0.0%) | 0 |

Without the image, Gemini scores near random/mock guessing (**23.2%** vs `mock` **23.1%–24.8%**) and below every per-type majority-class baseline (`30.0%–57.9%`), showing the benchmark genuinely requires visual inspection.

### By difficulty tier

| Tier | `gemini` (`image`) | `gemini` (`no_image`) | `mock` (`image`) |
|---|---|---|---|
| `easy` | **98.6%** (`73/74`, CI 92.7%–99.8%) | 28.4% (`21/74`, CI 19.4%–39.5%) | 18.9% (`14/74`) |
| `medium` | **94.9%** (`75/79`, CI 87.7%–98.0%) | 24.1% (`19/79`, CI 16.0%–34.5%) | 19.0% (`15/79`) |
| `hard` | **86.5%** (`77/89`, CI 77.9%–92.1%) | 18.2% (`16/88`, CI 11.5%–27.5%) | 30.3% (`27/89`) |

### By question type & baselines

| Question type | `gemini` (`image`) | `gemini` (`no_image`) | Majority-class baseline | Random chance |
|---|---|---|---|---|
| `violation_yes_no` | **100.0%** (`60/60`, CI 94.0%–100.0%) | 54.2% (`32/59`, 1 error) | 56.7% (`n=60`, `'yes'`) | 50.0% |
| `zone_with_most_workers` | **100.0%** (`19/19`, CI 83.2%–100.0%) | 36.8% (`7/19`) | 57.9% (`n=19`, `'Z2'`) | varies by scene |
| `count_in_zone` | **95.0%** (`57/60`, CI 86.3%–98.3%) | 8.3% (`5/60`) | 30.0% (`n=60`, `'2'`) | varies by scene |
| `count_no_helmet` | **86.7%** (`52/60`, CI 75.8%–93.1%) | 10.0% (`6/60`) | 35.0% (`n=60`, `'1'`) | varies by scene |
| `nearest_worker_to_forklift` | **86.0%** (`37/43`, CI 72.7%–93.4%) | 14.0% (`6/43`) | 16.3% (`n=43`, `'W4'`) | varies by scene |

## Key findings
- Accuracy fell monotonically from **easy (`98.6%`)** to **medium (`94.9%`)** to **hard (`86.5%`)**, and **12 of Gemini's 17 errors (`71%`)** occurred in the `hard` tier (`1` easy, `4` medium, `12` hard).
- Errors concentrated in `count_no_helmet` (`8` misses) and `nearest_worker_to_forklift` (`6` misses), with `3` remaining misses in `count_in_zone`. **`10` of `11` (`91%`) counting errors were off by `±1`** (one `hard` scene, `sz_200048`, was off by `-2`: predicted `7` vs ground truth `9`).
- All `6` nearest-worker errors named a plausible candidate worker present in the scene (`3/6` picked the 2nd-closest worker and `3/6` picked ranks `#3–#4`), and failed tasks had much smaller separation between the closest and 2nd-closest workers (`mean 60.2 px` gap vs `153.3 px` on passes).
- In crowded `hard` scenes with `3–4` helmetless workers inside zones, Gemini tended to undercount (`5/5` hard `count_no_helmet` misses and `3/3` hard `count_in_zone` misses were undercounts, whereas all `3` overcounts happened when `0` helmetless workers were inside zones); this remains a hypothesis because worker crowding and orange-on-pink zone fill contrast are confounded in this sample.

## Bugs found and fixed
An independent comparison and subsequent full-run / replay testing caught these issues (each covered by regression tests):
- The integer parser read the `"1"` in `"Z1"` as the answer. Fixed; IDs are now ignored, and `None`/negative inputs are handled safely.
- `violation_yes_no` was lopsided (`68%` yes overall, `95%` yes in `hard`). The generator is now balanced (`34` yes / `26` no on the default dataset).
- The mock model returned one constant answer per prompt string. It is now deterministically seeded per `(prompt, seed_key)`.
- Network timeouts and connection errors were not retried. Requests now retry with numeric `Retry-After` / exponential backoff, and fast-fail non-retryable 4xx errors.
- `GeminiProvider` used snake_case `inline_data`/`mime_type` instead of Google AI Studio REST's camelCase `inlineData`/`mimeType`, and `gemini-2.5-flash` returned HTTP `404` (retired). Fixed payload, added `"thought"` block filtering, and updated config to active `gemini-3.5-flash-lite`.
- `wilson(60, 60)` returned `0.9999999999999999` (`1.0 - 1.11e-16`), raising `ValueError: 'yerr' must not contain negative values` in Matplotlib on `100%` accuracy bars. Clamped exact endpoints in `wilson()` and `_acc_chart()`.

## Known limitations
- Images are schematic top-down drawings, not camera photographs.
- Only one real model (`gemini-3.5-flash-lite`) was live-evaluated; `mock-v1` is a seeded random baseline, and OpenRouter HTTP/retry logic is unit-tested with mocks while awaiting an `OPENROUTER_API_KEY` and verified vision slug.
- Possible ceiling effect at `93.0%` overall (`100%` on `violation_yes_no` and `zone_with_most_workers`) leaves modest headroom on those two tasks, while subgroup sample sizes (e.g., `n=19` on `zone_with_most_workers`) are small.
- Multiple questions come from the same `60` scenes (~4 questions per scene), so tasks within a scene are correlated and Wilson CIs that treat `n=242` as independent observations are slightly optimistic.
- The verifier is independent of the evaluated models and of the generator's scene JSON, but shares our design conventions (exact colour map and definition of "inside a zone") and uses `answer_ref` pointers to identify *which* object a question refers to before recomputing the answer from pixels.
- Replay mode (`./run_all.sh` / `python -m src.replay`) reproduces our **saved** answers from `evidence/gemini_run/` rather than re-asking Gemini (use `LIVE=1 ./run_all.sh` for live inference).
- `sz_200061__violation_yes_no` (`no_image` blind mode) hit HTTP `429` after 5 retries and is accurately excluded from the `no_image` denominator (`n=241`, `errors=1`).
- The `Dockerfile` was built and run successfully by a team member on December 6, 2026.

## Status
| Component | Status |
|---|---|
| `scene`, `render`, `questions`, `verify`, `score`, `report`, `pipeline` | implemented and tested |
| `replay` mode (`src/replay.py`, `tests/test_replay.py`, `evidence/gemini_run/`, 3-mode `run_all.sh`) | **implemented and tested** (replay parity verified; seed-drift exit `2` and missing-evidence exit `3` tested) |
| `mock` provider, cache, retries, `.env` loader, `--limit` balancer | implemented and tested |
| `gemini` provider (`gemini-3.5-flash-lite`) & blind baseline | **implemented and live-evaluated** (`242` image + `241` blind) |
| `openrouter` provider | implemented & mocked-HTTP tested; **live API untested** (needs key + verified model slug) |
| `Dockerfile` | built and run successfully by a team member (December 6, 2026) |
| Demo video & team section | **done** (demo video recorded; team listed below) |

## Layout
`src/` code (`pipeline.py`, `replay.py`, modules), `configs/` settings, `evidence/gemini_run/` saved real-model benchmark snapshot, `data/` generated scenes, images and tasks, `results/` metrics and report, `tests/`.

## Team
- Rihan Mulani
- Rhutvika Patil
- Rohan Solanke
- Sanvi Pandey
