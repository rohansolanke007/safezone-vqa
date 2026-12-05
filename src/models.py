"""Module 5: Model runner.

Providers: mock (offline, chance-level), gemini and openrouter (HTTP APIs).
STATUS: `mock` is executed offline; `gemini` and `openrouter` HTTP payloads and retry
logic are verified with mocked HTTP tests, and await real API keys for live runs.

Every successful call goes through a disk cache, so re-running costs no API calls.
"""
import base64
import hashlib
import json
import os
import random
import time
from pathlib import Path

import requests

from .common import ROOT, IMAGE_CONTEXT, BLIND_CONTEXT

CACHE_DIR = ROOT / "results" / "cache"


def load_dotenv(env_path: Path | None = None) -> None:
    """Load KEY=VALUE pairs from .env without overriding existing environment variables."""
    path = env_path or (ROOT / ".env")
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, val)


def build_prompt(task, use_image: bool) -> str:
    return f"{IMAGE_CONTEXT if use_image else BLIND_CONTEXT}\n\nQuestion: {task['question']}"


def _is_placeholder_model(model_id: str) -> bool:
    upper = model_id.strip().upper()
    return not upper or upper.startswith("REPLACE") or upper.startswith("VERIFY")


class MockProvider:
    """Chance-level baseline. It sees only the prompt text (never the answer or the image)."""

    def __init__(self, cfg):
        self.model_id = cfg.get("model", "mock-v1")

    def ask(self, prompt, image_path, seed_key=""):
        # seed_key = task id, so different scenes get different random guesses
        rng = random.Random(int(hashlib.sha256((prompt + "|" + seed_key).encode()).hexdigest(), 16))
        if "whole number" in prompt:
            return str(rng.randint(0, 8))
        if "yes or no" in prompt:
            return rng.choice(["yes", "no"])
        if "worker ID" in prompt:
            return f"W{rng.randint(1, 10)}"
        if "zone ID" in prompt:
            return f"Z{rng.randint(1, 3)}"
        return "unknown"


def _retry_delay(attempt: int, base_delay: float, retry_after: str | None = None) -> float:
    """Compute bounded exponential backoff (honoring numeric Retry-After when present)."""
    if retry_after is not None:
        try:
            return min(max(0.0, float(retry_after)), 60.0)
        except ValueError:
            pass
    return min(base_delay * (2 ** attempt), 60.0)


def _post_with_retry(url, headers, payload, retries, backoff_base: float = 2.0):
    """POST with exponential backoff on rate limits (429), 5xx, and network errors."""
    last = "no attempt made"
    attempts = max(1, int(retries))
    for attempt in range(attempts):
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=90)
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
            last = f"network error: {type(e).__name__}"
            if attempt + 1 < attempts:
                time.sleep(_retry_delay(attempt, backoff_base))
            continue
        if r.status_code == 429 or r.status_code >= 500:
            last = f"status {r.status_code}: {r.text[:200]}"
            if attempt + 1 < attempts:
                time.sleep(_retry_delay(attempt, backoff_base, r.headers.get("Retry-After")))
            continue
        if r.status_code >= 400:
            raise RuntimeError(f"HTTP {r.status_code}: {r.text[:250]}")
        return r.json()
    raise RuntimeError(f"gave up after {attempts} attempts (last: {last})")


def _b64(path) -> str:
    return base64.b64encode(Path(path).read_bytes()).decode("ascii")


class GeminiProvider:
    """Google AI Studio Gemini REST provider (reads key from env)."""

    def __init__(self, cfg):
        load_dotenv()
        self.model_id = cfg["model"]
        self.retries = cfg.get("max_retries", 5)
        self.backoff_base = cfg.get("backoff_base_seconds", 2.0)
        self.key = os.environ.get(cfg["env_key"])
        if not self.key or _is_placeholder_model(self.model_id):
            raise RuntimeError(
                f"set {cfg['env_key']} and a verified Gemini model id in configs/default.yaml"
            )

    def ask(self, prompt, image_path, seed_key=""):
        parts = [{"text": prompt}]
        if image_path:
            # Gemini REST API requires camelCase inlineData / mimeType fields
            parts.insert(0, {"inlineData": {"mimeType": "image/png", "data": _b64(image_path)}})
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_id}:generateContent"
        payload = {
            "contents": [{"parts": parts}],
            "generationConfig": {"temperature": 0.0},
        }
        data = _post_with_retry(
            url,
            {"x-goog-api-key": self.key},
            payload,
            self.retries,
            backoff_base=self.backoff_base,
        )
        candidates = data.get("candidates") or []
        if not candidates:
            raise RuntimeError(f"Gemini returned no candidates: {str(data)[:250]}")
        content_parts = candidates[0].get("content", {}).get("parts") or []
        # Skip internal thinking parts if a thinking-capable Gemini model emits them
        text = "".join(p.get("text", "") for p in content_parts if not p.get("thought"))
        if not text.strip():
            reason = candidates[0].get("finishReason", "unknown")
            raise RuntimeError(f"Gemini returned empty text (finishReason={reason})")
        return text


class OpenRouterProvider:
    """OpenRouter OpenAI-compatible multimodal chat completions provider."""

    def __init__(self, cfg):
        load_dotenv()
        self.model_id = cfg["model"]
        self.retries = cfg.get("max_retries", 5)
        self.backoff_base = cfg.get("backoff_base_seconds", 2.0)
        self.key = os.environ.get(cfg["env_key"])
        if not self.key or _is_placeholder_model(self.model_id):
            raise RuntimeError(
                f"set {cfg['env_key']} and a verified OpenRouter model id in configs/default.yaml"
            )

    def ask(self, prompt, image_path, seed_key=""):
        content = [{"type": "text", "text": prompt}]
        if image_path:
            content.append({
                "type": "image_url",
                "image_url": {"url": "data:image/png;base64," + _b64(image_path)},
            })
        payload = {
            "model": self.model_id,
            "temperature": 0.0,
            "messages": [{"role": "user", "content": content}],
        }
        data = _post_with_retry(
            "https://openrouter.ai/api/v1/chat/completions",
            {"Authorization": f"Bearer {self.key}"},
            payload,
            self.retries,
            backoff_base=self.backoff_base,
        )
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError(f"OpenRouter returned no choices: {str(data)[:250]}")
        msg_content = choices[0].get("message", {}).get("content")
        if isinstance(msg_content, list):
            text = "".join(
                block.get("text", "") for block in msg_content
                if isinstance(block, dict) and block.get("type") == "text"
            )
        elif isinstance(msg_content, str):
            text = msg_content
        else:
            text = ""
        if not text.strip():
            raise RuntimeError("OpenRouter returned empty message content")
        return text


PROVIDERS = {"mock": MockProvider, "gemini": GeminiProvider, "openrouter": OpenRouterProvider}


def select_tasks_for_limit(tasks: list[dict], limit: int | None) -> list[dict]:
    """Select up to `limit` tasks balanced across tiers and question types."""
    if limit is None or limit >= len(tasks):
        return tasks
    if limit <= 0:
        return []
    tiers = ["easy", "medium", "hard"]
    qtypes = sorted({t["question_type"] for t in tasks})
    buckets: dict[tuple[str, str], list[dict]] = {}
    for t in tasks:
        buckets.setdefault((t["tier"], t["question_type"]), []).append(t)

    # First pass: guarantee one per question_type across rotating tiers (for limit >= 5)
    selected: list[dict] = []
    seen_ids: set[str] = set()
    for idx, qt in enumerate(qtypes):
        if len(selected) >= limit:
            break
        pref = tiers[idx % len(tiers)]
        match = next(
            (t for t in buckets.get((pref, qt), []) if t["task_id"] not in seen_ids),
            None,
        ) or next((t for t in tasks if t["question_type"] == qt and t["task_id"] not in seen_ids), None)
        if match:
            selected.append(match)
            seen_ids.add(match["task_id"])

    # Round-robin across (tier, question_type) buckets so subsets stay tier-balanced
    cycle = [(tier, qt) for qt in qtypes for tier in tiers]
    while len(selected) < limit:
        added_any = False
        for key in cycle:
            if len(selected) >= limit:
                break
            nxt = next((t for t in buckets.get(key, []) if t["task_id"] not in seen_ids), None)
            if nxt:
                selected.append(nxt)
                seen_ids.add(nxt["task_id"])
                added_any = True
        if not added_any:
            break
    return selected


def ask_cached(provider, task, use_image):
    """Returns {"status": "ok"|"error", "raw": str, "error": str, "cached": bool}.
    Errors are recorded as errors and are never cached or silently counted as wrong."""
    prompt = build_prompt(task, use_image)
    img_path = ROOT / task["image"] if use_image else None
    h = hashlib.sha256()
    h.update(provider.model_id.encode())
    h.update(prompt.encode())
    h.update(task["task_id"].encode())      # every task gets its own call (also in blind mode)
    if img_path:
        h.update(img_path.read_bytes())
    f = CACHE_DIR / f"{h.hexdigest()}.json"
    if f.exists():
        return {**json.loads(f.read_text(encoding="utf-8")), "cached": True}
    try:
        out = {"status": "ok", "raw": provider.ask(prompt, img_path, seed_key=task["task_id"]), "error": ""}
    except Exception as e:                      # record and carry on with the next task
        return {"status": "error", "raw": "", "error": str(e)[:300], "cached": False}
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(out), encoding="utf-8")
    return {**out, "cached": False}


def run_models(tasks, cfg, limit=None):
    """Ask every enabled model every task (with image, and optionally blind)."""
    load_dotenv()
    rows = []
    chosen_tasks = select_tasks_for_limit(tasks, limit)
    modes = [True] + ([False] if cfg.get("run_blind_baseline", True) else [])
    for mcfg in [m for m in cfg["models"] if m.get("enabled")]:
        env_key = mcfg.get("env_key")
        if mcfg["kind"] != "mock" and env_key and not os.environ.get(env_key):
            print(f"[warn] skipping provider '{mcfg['name']}': {env_key} is not set")
            continue
        provider = PROVIDERS[mcfg["kind"]]({
            **mcfg,
            "max_retries": mcfg.get("max_retries", cfg.get("max_retries", 5)),
            "backoff_base_seconds": mcfg.get(
                "backoff_base_seconds", cfg.get("backoff_base_seconds", 2.0)
            ),
        })
        delay = float(mcfg.get("delay_seconds", cfg.get("delay_seconds", 0.0)))
        for use_image in modes:
            for t in chosen_tasks:
                res = ask_cached(provider, t, use_image)
                if not res["cached"] and mcfg["kind"] != "mock" and delay > 0:
                    time.sleep(delay)
                rows.append({
                    "task_id": t["task_id"],
                    "model": mcfg["name"],
                    "model_id": provider.model_id,
                    "mode": "image" if use_image else "no_image",
                    "status": res["status"],
                    "raw": res["raw"],
                    "error": res["error"],
                })
    return rows
