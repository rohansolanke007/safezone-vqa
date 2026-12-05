"""Module 7: HTML report. Everything shown is read from files produced by earlier stages."""
import base64
import html
import io
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image

from .common import ROOT


def _fig_b64(fig, name):
    (ROOT / "results" / "figures").mkdir(parents=True, exist_ok=True)
    fig.savefig(ROOT / "results" / "figures" / f"{name}.png", dpi=110, bbox_inches="tight")
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight")
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode()


def _pct(x):
    return "n/a" if x is None else f"{100 * x:.1f}%"


def _acc_chart(metrics, key, title, order, name):
    """Grouped bar chart: accuracy per category for every model/mode, with CI error bars."""
    series = [(f"{m} ({mode})", d[mode]) for m, d in metrics["models"].items() for mode in d]
    if not series:
        return ""
    fig, ax = plt.subplots(figsize=(8, 3.6))
    w = 0.8 / len(series)
    for i, (label, d) in enumerate(series):
        xs, ys, errs = [], [], [[], []]
        for j, cat in enumerate(order):
            s = d[key].get(cat)
            if s and s["accuracy"] is not None:
                xs.append(j + i * w); ys.append(s["accuracy"])
                errs[0].append(max(0.0, s["accuracy"] - s["ci_low"]))
                errs[1].append(max(0.0, s["ci_high"] - s["accuracy"]))
        ax.bar(xs, ys, w, yerr=errs, capsize=2, label=label)
    ax.set_xticks([j + 0.4 - w / 2 for j in range(len(order))])
    ax.set_xticklabels(order, rotation=15, ha="right", fontsize=8)
    ax.set_ylim(0, 1.05); ax.set_ylabel("accuracy"); ax.set_title(title); ax.legend(fontsize=7)
    return f'<img src="data:image/png;base64,{_fig_b64(fig, name)}">'


def _table(metrics, key):
    cats = sorted({c for d in metrics["models"].values() for m in d.values() for c in m[key]})
    head = "".join(f"<th>{html.escape(c)}</th>" for c in cats)
    rows = ""
    for model, d in metrics["models"].items():
        for mode, m in d.items():
            cells = "".join(
                f"<td>{_pct(m[key][c]['accuracy'])}<br><small>n={m[key][c]['n']}, "
                f"CI {_pct(m[key][c]['ci_low'])}-{_pct(m[key][c]['ci_high'])}</small></td>"
                if c in m[key] else "<td>-</td>" for c in cats)
            rows += f"<tr><th>{html.escape(model)} ({mode})</th>{cells}</tr>"
    return f"<table><tr><th></th>{head}</tr>{rows}</table>"


def build_report(cfg):
    res = ROOT / "results"
    metrics = json.loads((res / "metrics.json").read_text(encoding="utf-8"))
    stats = json.loads((res / "pipeline_stats.json").read_text(encoding="utf-8"))
    scored = [json.loads(l) for l in (res / "scored_responses.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    tasks = {t["task_id"]: t for t in (json.loads(l) for l in (ROOT / "data" / "tasks.jsonl").read_text(encoding="utf-8").splitlines() if l.strip())}
    only_mock = set(metrics["models"]) <= {"mock"}

    banner = ""
    if only_mock:
        banner = ('<p class="warn"><b>These results come from the offline MOCK model (random guessing). '
                  'They test that the pipeline works; they are NOT an evaluation of any real AI model.</b></p>')
    n_eval = metrics.get("n_evaluated_tasks", metrics.get("n_tasks", 0))
    n_total = stats.get("tasks_verified", metrics.get("n_tasks", 0))
    if n_eval and n_total and n_eval < n_total:
        banner += (f'<p class="warn"><b>Smoke-test subset:</b> evaluated <b>{n_eval}</b> of '
                   f'<b>{n_total}</b> verified tasks (--limit {n_eval}).</p>')

    overall = "".join(
        f"<tr><th>{html.escape(m)} ({mode})</th><td>{_pct(s['overall']['accuracy'])}</td>"
        f"<td>{s['overall']['n']}</td><td>{_pct(s['overall']['ci_low'])} - {_pct(s['overall']['ci_high'])}</td>"
        f"<td>{s['overall']['unparseable']} ({_pct(s['overall'].get('unparseable_rate'))})</td><td>{s['overall']['errors']}</td></tr>"
        for m, d in metrics["models"].items() for mode, s in d.items())

    chance_by_type = metrics.get("chance_baseline_by_type", {})
    base = "".join(
        f"<tr><th>{qt}</th><td>{_pct(b['accuracy'])}</td><td>always '{html.escape(b['most_common_answer'])}'</td>"
        f"<td>{_pct(chance_by_type.get(qt)) if qt in chance_by_type else 'varies by scene'}</td></tr>"
        for qt, b in metrics["majority_baseline_by_type"].items()
    )

    # failure gallery: wrong, parseable, image-mode answers (prefer non-mock models first)
    wrong_items = [
        s for s in scored
        if s["mode"] == "image" and s["status"] == "ok" and s["parsed"] is not None and not s["correct"]
    ]
    wrong_items.sort(key=lambda s: (s["model"] == "mock", s["task_id"]))
    gallery = ""
    for s in wrong_items[:8]:
        t = tasks[s["task_id"]]
        with Image.open(ROOT / t["image"]) as im:
            img = im.convert("RGB").resize((512, 384))
        buf = io.BytesIO(); img.save(buf, format="PNG")
        gallery += (f'<div class="card"><img src="data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}">'
                    f'<p><b>{html.escape(t["question"])}</b><br>Expected: <code>{html.escape(str(t["answer"]))}</code> '
                    f'| {html.escape(s["model"])} said: <code>{html.escape(str(s["raw"])[:80])}</code> '
                    f'(parsed: <code>{html.escape(str(s["parsed"]))}</code>)</p></div>')
    if len(wrong_items) > 8:
        gallery = f'<p><small>Showing 8 of {len(wrong_items)} parseable image-mode failures (real models shown first).</small></p>' + gallery

    skip_rows = "".join(f"<tr><td>{html.escape(k)}</td><td>{v}</td></tr>"
                        for k, v in sorted(stats.get("skipped_questions", {}).items()))
    qt_rows = "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in sorted(stats.get("tasks_by_type", {}).items()))

    page = f"""<!doctype html><html><head><meta charset="utf-8"><title>SafeZone-VQA report</title>
<style>body{{font-family:system-ui,sans-serif;max-width:980px;margin:2em auto;padding:0 1em;color:#222}}
table{{border-collapse:collapse;margin:1em 0}}td,th{{border:1px solid #ccc;padding:5px 9px;text-align:left}}
.warn{{background:#fff3cd;padding:10px;border-radius:6px}}.card{{display:inline-block;width:300px;vertical-align:top;margin:6px;font-size:12px}}
.card img{{width:100%}}img{{max-width:100%}}</style></head><body>
<h1>SafeZone-VQA: evaluation report</h1>{banner}
<h2>1. Pipeline summary</h2>
<p>Scenes generated: <b>{stats.get('scenes')}</b> &middot; questions generated: <b>{stats.get('tasks_generated')}</b>
&middot; verified and kept: <b>{stats.get('tasks_verified')}</b> &middot; rejected by verifier: <b>{stats.get('tasks_rejected')}</b></p>
<table><tr><th>Question type</th><th>Verified tasks</th></tr>{qt_rows}</table>
<p>Questions skipped as ambiguous (by design):</p><table>{skip_rows}</table>
<h2>2. Overall accuracy</h2>
<table><tr><th></th><th>Accuracy</th><th>n answered</th><th>95% CI (Wilson)</th><th>Unparseable</th><th>API errors</th></tr>{overall}</table>
<p><small>Unparseable answers count as incorrect. API errors are excluded from accuracy.</small></p>
<h2>3. By difficulty tier</h2>{_acc_chart(metrics, 'by_tier', 'Accuracy by difficulty tier', ['easy','medium','hard'], 'accuracy_by_tier')}{_table(metrics, 'by_tier')}
<h2>4. By question type</h2>{_acc_chart(metrics, 'by_type', 'Accuracy by question type', sorted(metrics['majority_baseline_by_type']), 'accuracy_by_type')}{_table(metrics, 'by_type')}
<h2>5. Reference points</h2><p>Accuracy of always guessing the most common answer (no image, no intelligence):</p>
<table><tr><th>Question type</th><th>Majority-class accuracy</th><th>Strategy</th><th>Random chance</th></tr>{base}</table>
<p>The no_image rows above are the blind baseline. A model that does much better WITH the image than WITHOUT it is genuinely using the image.</p>
<h2>6. Failure gallery</h2>{gallery or '<p>No wrong parseable answers to show.</p>'}
<h2>7. Limitations</h2><ul>
<li>Images are schematic top-down drawings, not camera photos: this tests spatial reasoning, not real-world photo robustness.</li>
<li>The verifier is independent of the models and of the generator's data, but shares our design conventions (colours, definition of "inside").</li>
<li>Sample sizes are small; compare the confidence intervals before claiming a model difference.</li>
<li>Free-tier models may change or be rate-limited; see DECLARATIONS.md for exactly what was run.</li></ul>
</body></html>"""
    (res / "report.html").write_text(page, encoding="utf-8")
