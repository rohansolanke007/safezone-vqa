"""Module 1: Scene generator.

Input : a seed (int) and a difficulty tier ("easy" | "medium" | "hard")
Output: a scene dict (see README for the schema) - pure data, no pixels.

Everything random comes from numpy RandomState(seed), so the same seed always
produces the same scene.
"""
import numpy as np

from .common import (CANVAS_W, SCENE_H, WORKER_R, FORKLIFT_HALF, MIN_GAP,
                     LABEL_DX, LABEL_DY, TEXT_W, TEXT_H, ZONE_LABEL_DX, ZONE_LABEL_DY)

# Difficulty tiers. `margin` = how far (px) every object centre must stay from every
# zone edge. A small margin means objects sit closer to zone borders = harder to judge.
TIERS = {
    "easy":   dict(workers=(2, 4),  zones=(1, 1), forklifts=(1, 1), margin=30),
    "medium": dict(workers=(5, 8),  zones=(1, 2), forklifts=(1, 1), margin=20),
    "hard":   dict(workers=(9, 14), zones=(2, 3), forklifts=(1, 2), margin=14),
}


class _PlacementError(Exception):
    """Raised when random placement fails; the caller simply retries."""


# ---- small geometry helpers -------------------------------------------------
def _intersects(a, b):
    """Do boxes [x0,y0,x1,y1] a and b overlap?"""
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def _contained(a, b):
    """Is box a completely inside box b?"""
    return a[0] >= b[0] and a[1] >= b[1] and a[2] <= b[2] and a[3] <= b[3]


def edge_distance(p, rect):
    """Distance from point p to the border of rect (inside or outside)."""
    x, y = p
    x0, y0, x1, y1 = rect
    if x0 <= x <= x1 and y0 <= y <= y1:                 # inside: nearest edge
        return float(min(x - x0, x1 - x, y - y0, y1 - y))
    dx = max(x0 - x, 0, x - x1)                          # outside: distance to rectangle
    dy = max(y0 - y, 0, y - y1)
    return float(np.hypot(dx, dy))


def point_in_rect(p, rect):
    return rect[0] <= p[0] <= rect[2] and rect[1] <= p[1] <= rect[3]


def _footprint(kind, pos):
    half = (WORKER_R if kind == "worker" else FORKLIFT_HALF) + 2
    return [pos[0] - half, pos[1] - half, pos[0] + half, pos[1] + half]


def _textbox(pos):
    x, y = pos
    return [x + LABEL_DX, y + LABEL_DY, x + LABEL_DX + TEXT_W, y + LABEL_DY + TEXT_H]


def _zone_label_box(zone):
    x0, y0 = zone["rect"][0], zone["rect"][1]
    bx, by = x0 + ZONE_LABEL_DX, y0 + ZONE_LABEL_DY
    return [bx - 4, by - 4, bx + TEXT_W + 4, by + TEXT_H + 4]


def _text_hits_border(box, rect):
    """True if a text box touches the zone's 2px border (it would cut the border)."""
    outer = [rect[0] - 3, rect[1] - 3, rect[2] + 3, rect[3] + 3]
    inner = [rect[0] + 3, rect[1] + 3, rect[2] - 3, rect[3] - 3]
    return _intersects(box, outer) and not _contained(box, inner)


def _valid(kind, pos, placed, zones, margin):
    """Can an object of this kind be put at pos without any visual ambiguity?"""
    fp, tb = _footprint(kind, pos), _textbox(pos)
    if fp[0] < 5 or fp[1] < 5 or fp[3] > SCENE_H - 5 or tb[2] > CANVAS_W - 5:
        return False
    for z in zones:
        if edge_distance(pos, z["rect"]) < margin:
            return False
        if _text_hits_border(tb, z["rect"]):
            return False
        lb = _zone_label_box(z)
        if _intersects(fp, lb) or _intersects(tb, lb):
            return False
    for o in placed:
        if np.hypot(pos[0] - o["pos"][0], pos[1] - o["pos"][1]) < MIN_GAP:
            return False
        if (_intersects(fp, _footprint(o["kind"], o["pos"])) or
                _intersects(fp, _textbox(o["pos"])) or
                _intersects(tb, _footprint(o["kind"], o["pos"])) or
                _intersects(tb, _textbox(o["pos"]))):
            return False
    return True


def _rect_gap(a, b):
    dx = max(a[0] - b[2], b[0] - a[2], 0)
    dy = max(a[1] - b[3], b[1] - a[3], 0)
    return float(np.hypot(dx, dy))


# ---- generation -------------------------------------------------------------
def _make_zones(rng, n):
    zones, tries = [], 0
    while len(zones) < n:
        tries += 1
        if tries > 500:
            raise _PlacementError("zones")
        w, h = int(rng.randint(160, 321)), int(rng.randint(120, 221))
        x0 = int(rng.randint(20, CANVAS_W - w - 20))
        y0 = int(rng.randint(20, SCENE_H - h - 20))
        rect = [x0, y0, x0 + w, y0 + h]
        if all(_rect_gap(rect, z["rect"]) >= 40 for z in zones):   # zones never touch
            zones.append({"id": f"Z{len(zones) + 1}", "type": "restricted", "rect": rect})
    return zones


def _place(rng, kind, placed, zones, margin, prefer_zone):
    for _ in range(2000):
        if prefer_zone and zones:
            r = zones[int(rng.randint(len(zones)))]["rect"]
            pos = [int(rng.randint(r[0], r[2] + 1)), int(rng.randint(r[1], r[3] + 1))]
        else:
            pos = [int(rng.randint(30, CANVAS_W - 60)), int(rng.randint(30, SCENE_H - 30))]
        if _valid(kind, pos, placed, zones, margin):
            return pos
    raise _PlacementError(kind)


def _try_generate(rng, seed, tier, cfg):
    n_zones = int(rng.randint(cfg["zones"][0], cfg["zones"][1] + 1))
    n_workers = int(rng.randint(cfg["workers"][0], cfg["workers"][1] + 1))
    n_forks = int(rng.randint(cfg["forklifts"][0], cfg["forklifts"][1] + 1))
    zones = _make_zones(rng, n_zones)
    objects = []
    for i in range(n_workers):
        # about half of the workers are deliberately placed inside a zone
        # the first worker always goes in a zone (so violations are possible); others ~50%
        pos = _place(rng, "worker", objects, zones, cfg["margin"], i == 0 or rng.rand() < 0.5)
        objects.append({"id": f"W{i + 1}", "kind": "worker", "pos": pos,
                        "helmet": bool(rng.rand() < 0.6)})
    # Balance the yes/no "violation" question: half the scenes get a helmet-less worker
    # inside a zone, half get none. (Without this, crowded scenes are almost always "yes".)
    inside = [w for w in objects if any(point_in_rect(w["pos"], z["rect"]) for z in zones)]
    if rng.rand() < 0.5:
        if inside:
            inside[int(rng.randint(len(inside)))]["helmet"] = False
    else:
        for w in inside:
            w["helmet"] = True
    for i in range(n_forks):
        pos = _place(rng, "forklift", objects, zones, max(cfg["margin"], 16), False)
        objects.append({"id": f"F{i + 1}", "kind": "forklift", "pos": pos})
    return {
        "scene_id": f"sz_{seed:06d}", "seed": int(seed), "tier": tier,
        "canvas": [CANVAS_W, SCENE_H + 40], "zones": zones, "objects": objects,
        "difficulty": {"tier": tier, "n_workers": n_workers, "n_zones": n_zones,
                       "n_forklifts": n_forks, "margin_px": cfg["margin"]},
    }


def generate_scene(seed: int, tier: str) -> dict:
    """Public entry point: deterministic scene for (seed, tier)."""
    cfg, rng = TIERS[tier], np.random.RandomState(seed)
    for _ in range(20):
        try:
            return _try_generate(rng, seed, tier, cfg)
        except _PlacementError:
            continue
    raise RuntimeError(f"could not generate a valid scene for seed={seed}, tier={tier}")
