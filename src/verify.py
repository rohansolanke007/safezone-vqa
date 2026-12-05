"""Module 4: INDEPENDENT verifier.

It re-derives each answer from the PNG pixels ONLY. It never reads the scene JSON.
It is given a task (question, claimed answer, and a few pointer coordinates in
`answer_ref`) and must confirm the claim from what is actually drawn.

What "independent" means here (be honest in the write-up):
  * independent of the AI models being evaluated  -> yes, no model is involved
  * independent of the generator's data structures -> yes, pixels only
  * NOT independent of our design assumptions (colours, what "inside" means) -> shared

Run `python -m src.verify --selftest` to see how many deliberately corrupted labels
the verifier catches.
"""
import argparse
import hashlib
import json
import random

import cv2
import numpy as np
from PIL import Image

from .common import (ROOT, STRIP_H, ZONE_BORDER, WORKER_HELMET, WORKER_NO_HELMET, FORKLIFT)
from .render import label_template, object_label_origin, zone_label_origin

MIN_BLOB_AREA = 100   # ignore specks smaller than this many pixels
RECT_TOL = 3          # px tolerance when matching zone rectangles
POS_TOL = 4           # px tolerance when matching object centres


# ---- pixel analysis ---------------------------------------------------------
def _blobs(rgb, color):
    """Centres of all solid blobs of one exact colour."""
    mask = (rgb == np.array(color)).all(axis=2).astype(np.uint8)
    n, _, stats, cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
    return [(float(cents[i][0]), float(cents[i][1])) for i in range(1, n)
            if stats[i, cv2.CC_STAT_AREA] >= MIN_BLOB_AREA]


def _zones(rgb):
    """Zone rectangles = bounding boxes of the red border colour (grouped by proximity)."""
    mask = (rgb == np.array(ZONE_BORDER)).all(axis=2).astype(np.uint8)
    grown = cv2.dilate(mask, np.ones((5, 5), np.uint8))   # bridge tiny gaps made by text
    n, labels = cv2.connectedComponents(grown, connectivity=8)
    rects = []
    for i in range(1, n):
        ys, xs = np.where((labels == i) & (mask == 1))
        if len(xs) and xs.max() - xs.min() >= 40 and ys.max() - ys.min() >= 40:
            rects.append([int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())])
    return rects


def analyse_image(path):
    """PNG -> dict of detected workers / forklifts / zones (legend strip is cropped off)."""
    full = np.array(Image.open(path).convert("RGB"))
    rgb = full[:full.shape[0] - STRIP_H]
    return {"rgb": rgb, "helmet": _blobs(rgb, WORKER_HELMET),
            "no_helmet": _blobs(rgb, WORKER_NO_HELMET),
            "forklifts": _blobs(rgb, FORKLIFT), "zones": _zones(rgb)}


def _inside(p, rect):
    return rect[0] <= p[0] <= rect[2] and rect[1] <= p[1] <= rect[3]


def _near(a, b, tol):
    return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol


def _match_zone(ref_rect, zones):
    for z in zones:
        if all(abs(z[i] - ref_rect[i]) <= RECT_TOL for i in range(4)):
            return z
    return None


def _label_ok(rgb, text, origin, search=2):
    """Is `text` drawn at `origin`? Compares black-pixel masks (IoU), nothing else visible
    to the right of the text. Needed because label answers (W3, Z2) are text, not shapes."""
    tmpl, (ox, oy) = label_template(text)
    h, w = tmpl.shape
    black = (rgb == 0).all(axis=2)
    best = 0.0
    for dy in range(-search, search + 1):
        for dx in range(-search, search + 1):
            x, y = origin[0] + ox + dx, origin[1] + oy + dy
            x0, y0, x1, y1 = x - 1, y - 1, x + w + 8, y + h + 1
            if x0 < 0 or y0 < 0 or x1 > black.shape[1] or y1 > black.shape[0]:
                continue
            region = black[y0:y1, x0:x1]
            canvas = np.zeros_like(region)
            canvas[1:1 + h, 1:1 + w] = tmpl
            union = (region | canvas).sum()
            if union:
                best = max(best, (region & canvas).sum() / union)
    return best >= 0.9


# ---- one task ---------------------------------------------------------------
def verify_task(task, analysis):
    """Returns {"status": "pass"|"fail", "pixel_answer": ..., "reason": str}."""
    a, ref, qt = analysis, task.get("answer_ref", {}), task["question_type"]
    workers = a["helmet"] + a["no_helmet"]

    def result(ok, pixel_answer, reason=""):
        return {"method": "pixel_analysis", "status": "pass" if ok else "fail",
                "pixel_answer": pixel_answer, "reason": reason}

    if qt == "count_no_helmet":
        n = len(a["no_helmet"])
        return result(n == task["answer"], n)

    if qt == "violation_yes_no":
        v = "yes" if any(_inside(p, z) for p in a["no_helmet"] for z in a["zones"]) else "no"
        return result(v == task["answer"], v)

    if qt == "count_in_zone":
        z = _match_zone(ref["zone_rect"], a["zones"])
        if z is None:
            return result(False, None, "zone not found in pixels")
        n = sum(_inside(p, z) for p in workers)
        return result(n == task["answer"], n)

    if qt == "nearest_worker_to_forklift":
        f = next((p for p in a["forklifts"] if _near(p, ref["forklift_pos"], POS_TOL + 2)), None)
        if f is None or len(workers) < 2:
            return result(False, None, "forklift not found in pixels")
        nearest = min(workers, key=lambda p: np.hypot(p[0] - f[0], p[1] - f[1]))
        if not _near(nearest, ref["worker_pos"], POS_TOL):
            return result(False, [round(nearest[0]), round(nearest[1])], "pixel nearest worker differs")
        ok = _label_ok(a["rgb"], task["answer"], object_label_origin({"pos": ref["worker_pos"]}))
        return result(ok, [round(nearest[0]), round(nearest[1])], "" if ok else "label text mismatch")

    if qt == "zone_with_most_workers":
        counts = [(sum(_inside(p, z) for p in workers), z) for z in a["zones"]]
        top = max((c for c, _ in counts), default=-1)
        winners = [z for c, z in counts if c == top]
        if len(winners) != 1:
            return result(False, None, "no unique zone maximum in pixels")
        if _match_zone(ref["zone_rect"], [winners[0]]) is None:
            return result(False, winners[0], "pixel winner is a different zone")
        origin = zone_label_origin({"rect": winners[0]})
        ok = _label_ok(a["rgb"], task["answer"], origin)
        return result(ok, winners[0], "" if ok else "zone label mismatch")

    return result(False, None, f"unknown question type {qt}")


# ---- whole dataset ----------------------------------------------------------
def verify_all(tasks, root=ROOT):
    """Verify every task. Returns (kept, rejected). Also drops duplicate images."""
    cache, seen_hash, dup_images = {}, {}, set()
    for t in tasks:
        p = root / t["image"]
        if t["image"] not in cache:
            h = hashlib.sha256(p.read_bytes()).hexdigest()
            if h in seen_hash:
                dup_images.add(t["image"])
            seen_hash.setdefault(h, t["image"])
            cache[t["image"]] = analyse_image(p)
    kept, rejected = [], []
    for t in tasks:
        if t["image"] in dup_images:
            rejected.append({**t, "reject_reason": "duplicate image"})
            continue
        v = verify_task(t, cache[t["image"]])
        if v["status"] == "pass":
            kept.append({**t, "verification": {k: v[k] for k in ("method", "status", "pixel_answer")}})
        else:
            rejected.append({**t, "verification": v, "reject_reason": v["reason"] or "answer mismatch"})
    return kept, rejected


# ---- self-test: does the verifier really catch wrong labels? ------------------
def corrupt(task, scene, rng):
    """Make a deliberately WRONG version of a task's answer."""
    t, fmt = json.loads(json.dumps(task)), task["answer_format"]
    if fmt == "int":
        t["answer"] = task["answer"] + 1
    elif fmt == "yes_no":
        t["answer"] = "no" if task["answer"] == "yes" else "yes"
    elif fmt == "worker_id":
        others = [o["id"] for o in scene["objects"] if o["kind"] == "worker" and o["id"] != task["answer"]]
        t["answer"] = rng.choice(others)
    elif fmt == "zone_id":
        others = [z["id"] for z in scene["zones"] if z["id"] != task["answer"]]
        t["answer"] = rng.choice(others)
    return t


def selftest(tasks_path, scenes_dir, fraction=0.05, seed=0):
    rng = random.Random(seed)
    tasks = [json.loads(l) for l in tasks_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    picked = [t for t in tasks if rng.random() < fraction]
    caught, analyses = 0, {}
    for t in picked:
        scene = json.loads((scenes_dir / f"{t['scene_id']}.json").read_text(encoding="utf-8"))
        bad = corrupt(t, scene, rng)
        if t["image"] not in analyses:
            analyses[t["image"]] = analyse_image(ROOT / t["image"])
        caught += verify_task(bad, analyses[t["image"]])["status"] == "fail"
    return {"corrupted": len(picked), "caught": caught}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        print(selftest(ROOT / "data" / "tasks.jsonl", ROOT / "data" / "scenes"))
