"""Module 6: Scoring. Responses + tasks -> metrics.json (accuracy with Wilson 95% CI).

Rules (stated openly so the numbers can be trusted):
  * `errors`      = API/network failures. They are EXCLUDED from accuracy and reported.
  * `unparseable` = the model answered but no valid answer could be extracted.
                    They COUNT AS INCORRECT and are also reported separately.
"""
import math
import re
from collections import Counter, defaultdict


NUMBER_WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen".split())}
# A standalone integer: digits NOT attached to letters, so the "1" in "Z1" or "W2" is ignored.
_INT = re.compile(r"(?<![A-Za-z0-9])(-?\d+)(?![A-Za-z0-9])|\b(" + "|".join(NUMBER_WORDS) + r")\b", re.I)


def parse_answer(raw: str | None, fmt: str):
    """Strict parser. Returns the parsed value or None (= unparseable)."""
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if fmt == "int":
        m = _INT.search(text)
        if not m:
            return None
        return int(m.group(1)) if m.group(1) else NUMBER_WORDS[m.group(2).lower()]
    if fmt == "yes_no":
        m = re.search(r"\b(yes|no)\b", text, re.I)
        return m.group(1).lower() if m else None
    if fmt == "worker_id":
        m = re.search(r"\bW\d+\b", text, re.I)
        return m.group().upper() if m else None
    if fmt == "zone_id":
        m = re.search(r"\bZ\d+\b", text, re.I)
        return m.group().upper() if m else None
    return None


def wilson(correct, n, z=1.96):
    """Wilson 95% confidence interval for a proportion (honest for small n)."""
    if n == 0:
        return (0.0, 0.0)
    p = correct / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    lo = 0.0 if correct == 0 else min(p, max(0.0, centre - half))
    hi = 1.0 if correct == n else max(p, min(1.0, centre + half))
    return (lo, hi)


def _summ(rows):
    answered = [r for r in rows if r["status"] == "ok"]
    n = len(answered)
    c = sum(r["correct"] for r in answered)
    lo, hi = wilson(c, n)
    return {"n": n, "correct": c, "accuracy": (c / n if n else None), "ci_low": lo, "ci_high": hi,
            "unparseable": sum(r["parsed"] is None for r in answered),
            "unparseable_rate": (sum(r["parsed"] is None for r in answered) / n if n else None),
            "errors": len(rows) - n}


def score(tasks, responses):
    by_id = {t["task_id"]: t for t in tasks}
    scored = []
    for r in responses:
        t = by_id[r["task_id"]]
        parsed = parse_answer(r["raw"], t["answer_format"]) if r["status"] == "ok" else None
        scored.append({**r, "parsed": parsed, "correct": parsed is not None and parsed == t["answer"],
                       "question_type": t["question_type"], "tier": t["tier"]})
    groups = defaultdict(list)
    for s in scored:
        groups[(s["model"], s["mode"])].append(s)

    metrics = {
        "n_tasks": len(tasks),
        "n_evaluated_tasks": len({r["task_id"] for r in responses}),
        "models": {},
        "majority_baseline_by_type": {},
        "chance_baseline_by_type": {"violation_yes_no": 0.5},
    }
    for (model, mode), rows in groups.items():
        entry = metrics["models"].setdefault(model, {})
        entry[mode] = {"overall": _summ(rows), "by_type": {}, "by_tier": {}}
        for key, field in (("by_type", "question_type"), ("by_tier", "tier")):
            for v in sorted({r[field] for r in rows}):
                entry[mode][key][v] = _summ([r for r in rows if r[field] == v])
    # Majority-class baseline: always guess the most common answer for that question type.
    for qt in sorted({t["question_type"] for t in tasks}):
        ans = Counter(str(t["answer"]) for t in tasks if t["question_type"] == qt)
        n = sum(ans.values())
        metrics["majority_baseline_by_type"][qt] = {"n": n, "accuracy": ans.most_common(1)[0][1] / n,
                                                    "most_common_answer": ans.most_common(1)[0][0]}
    return metrics, scored
