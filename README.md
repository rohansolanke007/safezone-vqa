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
./run_all.sh                 # runs offline with the mock model, no keys needed
RUN_TESTS=1 ./run_all.sh     # run the tests first
# or with Docker
docker build -t safezone-vqa . && docker run -v "$PWD/results:/app/results" safezone-vqa
```
Open `results/report.html`. To evaluate real models, set keys (see `.env.example`), then edit
`configs/default.yaml`: put a real model id and set `enabled: true`. Raise `delay_seconds` for free tiers.

## Pipeline
```
seed -> scene.py (scene.json) -> render.py (PNG) -> questions.py (tasks) -> verify.py (pixels only)
     -> models.py (ask models, cached) -> score.py (metrics + Wilson CI) -> report.py (HTML)
```
Run one stage: `python -m src.pipeline generate|questions|verify|run-models|score|report`.
Smoke test an API: `python -m src.pipeline run-models --limit 5`.

## Question types
count_in_zone, count_no_helmet, nearest_worker_to_forklift, zone_with_most_workers, violation_yes_no.
Ambiguous questions (ties, near-equal distances) are skipped and counted in the report, not guessed.

## Difficulty tiers
| Tier | Workers | Zones | Min distance from zone edge |
|------|---------|-------|-----------------------------|
| easy | 2-4 | 1 | 30 px |
| medium | 5-8 | 1-2 | 20 px |
| hard | 9-14 | 2-3 | 14 px |

## How reference answers are verified
1. The generator computes each answer by geometry on the scene data.
2. `verify.py` then re-derives it from the PNG pixels only (exact-colour blobs, zone borders from the
   red border colour, label text by pixel-mask match). It never reads the scene JSON.
3. Tasks that disagree are rejected and logged in `results/rejected.jsonl`.
4. Self-test: corrupted labels must be caught (see below).

**Honest scope of "independent":** independent of the evaluated models and of the generator's data,
but it shares our design conventions (colours, what "inside a zone" means). Answer pointers in
`answer_ref` tell the verifier *which* object a question refers to; the *decision* is recomputed from pixels.

## Validation & evaluation evidence (measured by running the pipeline)
| Check | Result |
|---|---|
| Unit and integration tests | 42 passed (`pytest -q`) |
| Verifier agreement with generator | 425 / 425 tasks (102 scenes) |
| Verifier self-test: every label deliberately corrupted | 247 / 247 wrong labels caught |
| Determinism: same seed -> identical scenes and PNG bytes | tested |
| Idempotence: two full runs -> identical tasks and images | tested |
| Default dataset | 60 scenes, 242 verified tasks, 0 rejected, 58 ambiguous questions skipped |
| `violation_yes_no` balance (default run) | 34 yes / 26 no; per tier within 31-69% yes (tested over 180 scenes) |
| Mock model (`mock-v1`), image vs no image | 23.1% (`56/242`) vs 24.8% (`60/242`), 0 errors, 0 unparseable |
| Gemini (`gemini-3.5-flash-lite`), image vs no image | **93.0%** (`225/242`, CI 89.0%–95.6%, 0 errors) vs **23.2%** (`56/241`, CI 18.3%–29.0%, 1 rate-limit 429 error) |
| Gemini (`gemini-3.5-flash-lite`) by tier (image) | easy **98.6%** (`73/74`), medium **94.9%** (`75/79`), hard **86.5%** (`77/89`) |
| Gemini (`gemini-3.5-flash-lite`) by type (image) | `violation_yes_no` **100.0%** (`60/60`), `zone_with_most_workers` **100.0%** (`19/19`), `count_in_zone` **95.0%** (`57/60`), `count_no_helmet` **86.7%** (`52/60`), `nearest_worker_to_forklift` **86.0%** (`37/43`) |

All numbers above come from running `src/pipeline.py` and `results/metrics.json` (plus `results/report.html`).

## Bugs found and fixed
An independent comparison and subsequent Phase 4 full-run testing caught these defects (each reproduced, fixed, and covered by regression tests):
- The integer parser read the "1" in "Z1" as the answer. Fixed; IDs are now ignored, and `None`/negative inputs are handled safely.
- `violation_yes_no` was lopsided (68% yes overall, 95% yes in the hard tier). The earlier README wrongly said most answers were "no". The generator is now balanced.
- The mock model gave one constant answer per question text. It is now seeded per task.
- Network timeouts and connection errors were not retried. They now are (along with numeric `Retry-After` on `429`).
- `GeminiProvider` used snake_case `inline_data`/`mime_type` instead of Google AI Studio REST's camelCase `inlineData`/`mimeType`, and `gemini-2.5-flash` returned HTTP 404 (retired for new keys). Fixed payload, added `"thought"` filtering, and updated config to active `gemini-3.5-flash-lite`.
- `wilson(60, 60)` returned `0.9999999999999999` (`1.0 - 1.11e-16`), causing Matplotlib `bar(..., yerr=...)` to raise `ValueError: 'yerr' must not contain negative values` on `100%` bars. Clamped exact endpoints in `wilson()` and `max(0.0, ...)` in `_acc_chart()`.

## Known limitations
- Images are schematic drawings, not photographs.
- Balancing `violation_yes_no` is approximate (a scene with no worker inside a zone cannot be a violation),
  and the report still prints the majority-class baseline for every question type.
- Forklifts are purple (128,0,128) and appear in all tiers. This is deliberate: a unique colour that can
  never be confused with black text, and the nearest-worker question needs a forklift in every tier.
- The verifier uses `answer_ref` pointer coordinates to know *which* object a question is about; the
  *decision* is recomputed from pixels. Removing the pointers is possible future work.
- OpenRouter provider HTTP/retry logic is unit-tested with mocked responses, while live OpenRouter evaluation awaits an `OPENROUTER_API_KEY` and verified vision model slug.
- `sz_200061__violation_yes_no` (`no_image` blind mode) hit an HTTP `429` quota limit after 5 retries and is accurately excluded from the `no_image` denominator (`n=241`, `errors=1`).
- Dockerfile has not been executed yet in this environment (`docker` is not installed locally).

## Status
| Component | Status |
|---|---|
| scene, render, questions, verify, score, report, pipeline | implemented and tested |
| mock provider, cache, retries, `.env` loader, `--limit` balancer | implemented and tested |
| gemini provider (`gemini-3.5-flash-lite`) & blind baseline | **implemented and live-evaluated** (`242` image + `241` blind) |
| openrouter provider | implemented & mocked-HTTP tested; **live API untested** (needs key + model ID) |
| Dockerfile | written, **untested** (`docker not found` locally) |
| Demo video & team section | **not done** |

## Layout
`src/` code, `configs/` settings, `data/` scenes, images and tasks, `results/` metrics and report, `tests/`.

## Team
[TEAM: names and contributions]
