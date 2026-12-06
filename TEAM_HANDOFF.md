# SafeZone-VQA — Team Handoff, Results & Next Steps

**Repository:** https://github.com/rohansolanke007/safezone-vqa (`main`, commit `74e3073`)  
**Track:** Innodata Frontier AI Hackathon 2026 — Track 2 (Visual Task Factory)  
**Code Status:** Implementation **100% complete & locally tested** (only Docker verification, Team section, and demo video remain before submission)

---

## 1. How Much Work Is Done

| Area | Status | What Is Complete |
|---|---|---|
| Core Pipeline (`src/`) | **100% Done & Tested** | `scene.py`, `render.py`, `questions.py`, `verify.py`, `models.py`, `score.py`, `report.py`, `pipeline.py` |
| Dataset & Pixel Verifier | **100% Done & Tested** | `60` scenes (`20` easy, `20` medium, `20` hard), `242` verified tasks, `58` ambiguous skipped, `0` rejected, `--selftest` `13/13` caught |
| Automated Test Suite | **100% Done & Tested** | `42 / 42` pytest tests passing (`6.12s`), including Phase 4 HTTP/retry/cache/parser regression tests |
| Live VLM Evaluation | **Done (`gemini-3.5-flash-lite`)** | All `242` tasks evaluated across `gemini` (`image` + `no_image` blind baseline) and `mock-v1` |
| HTML Report & Charts | **100% Done & Tested** | `results/report.html` (`167 KB`), `results/metrics.json`, `results/figures/accuracy_by_tier.png`, `accuracy_by_type.png` |
| GitHub Repo & Security | **100% Done** | Pushed cleanly to GitHub (`152` files); `.env` (API keys) and `results/cache/` excluded by `.gitignore` |
| Docker Verification | **Pending (needs Docker host)** | `Dockerfile` & `.dockerignore` written, `run_all.sh` tested; Docker CLI not installed on this Mac |
| Final Submission Polish | **Pending (Team)** | Fill in `Team` names in `README.md`, confirm `DECLARATIONS.md`, record walkthrough demo video |

---

## 2. What We Built & Fixed

1. **Deterministic Floor-Plan Factory (`scene.py` + `render.py`):** Uses isolated `np.random.RandomState(seed)` and `1-bit` non-anti-aliased rendering (`1024x768`, reserved bottom `40 px` legend) so identical seeds produce byte-identical PNGs. Balanced `violation_yes_no` ~50/50 across tiers.
2. **Spatial-Safety Question Engine (`questions.py`):** Generates 5 task types (`count_in_zone`, `count_no_helmet`, `nearest_worker_to_forklift`, `zone_with_most_workers`, `violation_yes_no`), skipping ties and `< 25 px` near-equal distances.
3. **Independent Pixel-Only Verifier (`verify.py`):** Never reads scene JSON. Uses OpenCV exact-color connected components, `5x5` red-border dilation, and black-pixel template IoU (`>= 0.9`) to verify counts and ID labels (`W#`, `Z#`), plus SHA-256 duplicate image detection and `--selftest`.
4. **Resilient Model Runner & Scoring (`models.py` + `score.py` + `report.py`):**
   - Fixed Gemini REST payload (`inlineData` / `mimeType` camelCase), `"thought"` block filtering, and updated retired `gemini-2.5-flash` -> active `gemini-3.5-flash-lite`.
   - Fixed integer parser to ignore digits in `Z1`/`W2`/`F1`, support number words and `-?\d+`, and guard against `None`.
   - Added SHA-256 disk cache, `no_image` blind baseline, `.env` loading, `Retry-After` / timeout backoff, graceful key-less fallback (`mock` only), Wilson 95% CIs (fixing `wilson(60, 60)` negative `yerr` crash), and `50%` yes/no chance baseline.

---

## 3. Observed Evaluation Results (`242` Tasks)

| Model | Mode | Accuracy | n | 95% Wilson CI | Unparseable | API Errors |
|---|---|---|---|---|---|---|
| `gemini-3.5-flash-lite` | `image` | **93.0%** (`225/242`) | 242 | 89.0% – 95.6% | 0 (0.0%) | 0 |
| `gemini-3.5-flash-lite` | `no_image` (blind) | **23.2%** (`56/241`) | 241 | 18.3% – 29.0% | 0 (0.0%) | 1 (`429` quota on `sz_200061__violation_yes_no`) |
| `mock-v1` | `image` | **23.1%** (`56/242`) | 242 | 18.3% – 28.8% | 0 (0.0%) | 0 |
| `mock-v1` | `no_image` (blind) | **24.8%** (`60/242`) | 242 | 19.8% – 30.6% | 0 (0.0%) | 0 |

- **By Difficulty Tier (`gemini`, `image`):** `easy` **98.6%** (`73/74`) &rarr; `medium` **94.9%** (`75/79`) &rarr; `hard` **86.5%** (`77/89`).
- **By Question Type (`gemini`, `image`):**
  - `violation_yes_no`: **100.0%** (`60/60`)
  - `zone_with_most_workers`: **100.0%** (`19/19`)
  - `count_in_zone`: **95.0%** (`57/60` — `3` misses in `hard`)
  - `count_no_helmet`: **86.7%** (`52/60` — `8` misses: `2` medium, `6` hard)
  - `nearest_worker_to_forklift`: **86.0%** (`37/43` — `6` misses: `1` easy, `2` medium, `3` hard)

---

## 4. The #1 Thing to Increase Accuracy

All **17 of 17 Gemini failures** come from just three tasks—**14 of them (`82%`)** are in `count_no_helmet` (`8` misses, e.g., counting `7` instead of `9` orange circles in dense `hard` scenes) and `nearest_worker_to_forklift` (`6` misses, e.g., picking `W2` in open white space instead of `W10` inside zone `Z2` in `sz_200042.png`).

**Single highest-impact change (without modifying the dataset or cheating):**  
Switch from single-token direct answering (`"Answer with a single whole number only"`) to **2-Step "Identify-Then-Answer" structured prompting + `Final Answer:` parsing**:
1. Update `build_prompt()` in `src/models.py` (and `IMAGE_CONTEXT` in `src/common.py` / prompt suffix handling for `task["question"]` from `src/questions.py`) so the image prompt instructs: *"First list the matching worker IDs (or nearest candidates to F1) in one short line, then end with `Final Answer: <answer>`."*
2. Update `parse_answer()` in `src/score.py` to check for `Final Answer:` first before falling back to the start of the text.

Why this helps most: forcing a fast `"lite"` model to output `"7"` immediately causes visual undercounting and region-bias mistakes; letting it enumerate `W1, W5, W6, ...` first grounds counting and spatial comparison before emitting the final label/number. *(As a complementary experiment, you can also add a non-lite model like `gemini-3.5-flash` in `configs/default.yaml` to compare two real model tiers side by side.)*

---

## 5. What Teammates Should Do Next

1. **Docker Verification (Person 1):** Clone `https://github.com/rohansolanke007/safezone-vqa.git` on a machine with Docker installed and test:
   - Offline clean clone: `docker build -t safezone-vqa . && docker run -v "$PWD/results:/app/results" safezone-vqa`
   - With key: `docker run -e GOOGLE_API_KEY=... -v "$PWD/results:/app/results" safezone-vqa`
2. **Optional Accuracy / Second-Model Experiment (Person 2):** Test either `"Identify-Then-Answer"` structured prompting OR enable a second real model (`gemini-3.5-flash` or OpenRouter vision slug) in `configs/default.yaml`, re-run `score` & `report`, and compare numbers in `results/report.html`.
3. **Final Team & Declarations Polish (Person 3):** Fill in `[TEAM: names and contributions]` in `README.md`, confirm `DECLARATIONS.md`, and push updates to `main`.
4. **Walkthrough Demo Video (All / Presenter):** Record a 3–5 minute video showing: repo layout, `./run_all.sh` / Docker run, pixel-only `verify.py --selftest`, `results/report.html` charts & failure gallery, and key findings (`93.0%` vs `23.2%` blind).
