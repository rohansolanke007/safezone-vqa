# SafeZone-VQA (`safezone-vqa 2`) — Progress & Engineering Summary

**Date:** December 5, 2026  
**Project Directory:** `safezone-vqa 2/`  
**Overall Completion:** ~95% (Phases 1–4 complete with full 242-task live Gemini evaluation; only Docker verification, Team section, and demo video remain)

---

## 1. Current Pipeline Architecture & Completed Stages

| Stage / Module | File | Status | What It Does |
|---|---|---|---|
| Shared constants & prompts | `src/common.py` | Implemented & tested | Canvas (`1024x768`, bottom `40 px` legend strip), exact RGB palette, `IMAGE_CONTEXT` & `BLIND_CONTEXT` |
| Scene generator | `src/scene.py` | Implemented & tested | Deterministic `RandomState(seed)` floor plans across `easy`/`medium`/`hard` with balanced `violation_yes_no` |
| Renderer | `src/render.py` | Implemented & tested | Zero-anti-aliasing RGB PNG renderer (`fontmode="1"`), bottom legend strip, deterministic PNG saving |
| Question engine | `src/questions.py` | Implemented & tested | 5 spatial-safety question types, scene-graph geometry ground truth, skips & logs ambiguous ties/near-distances |
| Pixel-only verifier | `src/verify.py` | Implemented & tested | Verifies tasks from PNG pixels only (exact RGB connected components + black-pixel template IoU for `W#`/`Z#`), SHA-256 duplicate image check, `--selftest` |
| Model runner & cache | `src/models.py` | Implemented & tested (mock + Gemini 5-task live) | `MockProvider`, `GeminiProvider`, `OpenRouterProvider`, SHA-256 disk cache, exponential backoff (`429`/`5xx`/network), `.env` loader, `no_image` blind baseline |
| Scoring & parser | `src/score.py` | Implemented & tested | Regex + number-word parser (ignores `Z1`/`W2`/`F1` IDs), Wilson 95% CIs, majority + `50%` yes/no chance baselines, error vs unparseable isolation |
| HTML report & charts | `src/report.py` | Implemented & tested | Self-contained `results/report.html`, Matplotlib PNGs in `results/figures/`, failure gallery, limitations |
| CLI & run script | `src/pipeline.py`, `run_all.sh` | Implemented & tested | Stage-by-stage or `all` execution, `--limit`, idempotent runs |
| Containerization | `Dockerfile`, `.dockerignore` | Written, untested | `python:3.11-slim` image (`docker` CLI not installed on this Mac) |

---

## 2. Bugs Found & Fixed During Audit + Phase 4

1. **Gemini REST multimodal payload bug (`src/models.py`):** Switched `inline_data`/`mime_type` to Google AI Studio REST's required camelCase `inlineData`/`mimeType`, added `generationConfig: {"temperature": 0.0}`, filtered `"thought": True` parts, guarded against empty/safety-blocked `candidates`, and blocked placeholder model IDs (`VERIFY_*`/`REPLACE_*`).
2. **Retired Gemini model ID (`configs/default.yaml`):** Initial live test of `gemini-2.5-flash` returned HTTP 404 (`no longer available to new users`, recommending `gemini-3.5-flash-lite`). Verified active models via `GET /v1beta/models` and updated `gemini.model` to `gemini-3.5-flash-lite`.
3. **Parser crashes & negative numbers (`src/score.py`, `src/models.py`):** Guarded `parse_answer()` against `None`/non-string inputs, preserved negative signs (`-?\d+`) so `"-1"` does not parse as `1`, and made `OpenRouterProvider.ask()` normalize list content blocks and raise `RuntimeError` on `None`/empty content.
4. **`.env` loading & key-less fallback (`src/models.py`):** Added `load_dotenv()` (preserving explicit shell / Docker `-e` env vars) and made `run_models()` log a warning and skip remote providers when their env key is unset so clean-clone / no-key runs still succeed with `mock`.
5. **Retry, pacing, and `--limit` coverage (`src/models.py`, `configs/default.yaml`):** Added numeric `Retry-After` handling on HTTP `429`, fast-fail error bodies on `4xx`, per-model `delay_seconds` (`4.5s` Gemini, `2.0s` OpenRouter), `max(1, retries)` guard, config-driven `MockProvider.model_id`, and `select_tasks_for_limit()` so `--limit 5` spans all 5 question types and all 3 tiers.
6. **Reporting & file handles (`src/score.py`, `src/report.py`, `src/pipeline.py`, `src/verify.py`):** Added `chance_baseline_by_type` (`violation_yes_no: 0.5`), displayed `unparseable_rate` and smoke-test subset banners in `report.html`, restricted the failure gallery to parseable wrong answers (sorting real models first), and replaced unclosed `open(...)` calls.
7. **Floating-point CI bug in charts (`src/score.py`, `src/report.py`):** Clamped `wilson(n, n)` upper bound to `1.0` and `wilson(0, n)` lower bound to `0.0` (preventing `1.0 - 1.11e-16` causing `ValueError: 'yerr' must not contain negative values` in Matplotlib), clamped `max(0.0, ...)` in `_acc_chart()`, and balanced `select_tasks_for_limit()` across all 3 tiers.

---

## 3. Observed Test & Evaluation Evidence

- **Dataset generated & verified (`data/`):** `60` scenes (`20` easy, `20` medium, `20` hard), `60` PNGs, `242` verified tasks (`58` skipped as ambiguous, `0` rejected), `--selftest` caught `13/13` corrupted labels.
- **Full test suite (`tests/test_pipeline.py`):** `42 passed in 6.23s` (`../compare/venv_B/bin/pytest -v`).
- **Full `242`-task live evaluation (`gemini-3.5-flash-lite` vs `mock-v1`):**
  - `gemini-3.5-flash-lite` (`image`, `n=242`, `0` errors, `0` unparseable): **`93.0%` (`225/242`)**, 95% Wilson CI `89.0%–95.6%`.
    - By tier: `easy` **`98.6%`** (`73/74`), `medium` **`94.9%`** (`75/79`), `hard` **`86.5%`** (`77/89`).
    - By type: `violation_yes_no` **`100.0%`** (`60/60`), `zone_with_most_workers` **`100.0%`** (`19/19`), `count_in_zone` **`95.0%`** (`57/60`), `count_no_helmet` **`86.7%`** (`52/60`), `nearest_worker_to_forklift` **`86.0%`** (`37/43`).
  - `gemini-3.5-flash-lite` (`no_image` blind baseline, `n=241`, `1` HTTP 429 error on `sz_200061__violation_yes_no`, `0` unparseable): **`23.2%` (`56/241`)**, 95% Wilson CI `18.3%–29.0%`.
  - `mock-v1` (`image`, `n=242`): **`23.1%` (`56/242`)**; (`no_image`, `n=242`): **`24.8%` (`60/242`)**.

---

## 4. Remaining Work Before Submission

1. **Docker verification:** Run `docker build -t safezone-vqa . && docker run -v "$PWD/results:/app/results" safezone-vqa` from a clean clone on a machine with Docker installed (`docker not found` on current host).
2. **Optional OpenRouter model:** Add `OPENROUTER_API_KEY` + a verified vision model slug in `configs/default.yaml` if a second live VLM comparison is desired.
3. **Submission polish:** Fill in the `Team` section in `README.md`, confirm `DECLARATIONS.md`, and record the demo walkthrough video.
