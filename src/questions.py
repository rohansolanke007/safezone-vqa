"""Module 3: Question engine.

Input : a scene dict
Output: (tasks, skipped). Reference answers come from geometry on the scene data
        ("scene_graph_geometry"). Ambiguous questions are skipped, not guessed.
"""
import math

from .scene import point_in_rect

QUESTION_TYPES = ["count_in_zone", "count_no_helmet", "nearest_worker_to_forklift",
                  "zone_with_most_workers", "violation_yes_no"]

NEAREST_GAP_PX = 25   # nearest worker must beat the 2nd nearest by at least this much


def _workers(scene):
    return [o for o in scene["objects"] if o["kind"] == "worker"]


def _in_zone_count(scene, zone):
    return sum(point_in_rect(w["pos"], zone["rect"]) for w in _workers(scene))


def _task(scene, qtype, question, answer, fmt, ref):
    sid = scene["scene_id"]
    return {"task_id": f"{sid}__{qtype}", "scene_id": sid, "image": f"data/images/{sid}.png",
            "question_type": qtype, "question": question, "answer": answer,
            "answer_format": fmt, "answer_ref": ref,
            "gt_method": "scene_graph_geometry", "tier": scene["tier"]}


def make_questions(scene: dict):
    tasks, skipped = [], []
    zones, workers = scene["zones"], _workers(scene)
    forklifts = [o for o in scene["objects"] if o["kind"] == "forklift"]

    # 1) how many workers are inside one specific zone (zone chosen from the seed)
    z = zones[scene["seed"] % len(zones)]
    tasks.append(_task(scene, "count_in_zone",
                       f"How many workers are inside the red restricted zone {z['id']}? "
                       "Answer with a single whole number only.",
                       _in_zone_count(scene, z), "int", {"zone_rect": z["rect"]}))

    # 2) how many workers have no helmet
    tasks.append(_task(scene, "count_no_helmet",
                       "How many workers are NOT wearing a helmet? "
                       "Answer with a single whole number only.",
                       sum(not w["helmet"] for w in workers), "int", {}))

    # 3) which worker is closest to forklift F1
    if forklifts:
        f1 = forklifts[0]
        dists = sorted((math.hypot(w["pos"][0] - f1["pos"][0], w["pos"][1] - f1["pos"][1]), w)
                       for w in workers) if len(workers) >= 2 else []
        if len(dists) >= 2 and dists[1][0] - dists[0][0] >= NEAREST_GAP_PX:
            best = dists[0][1]
            tasks.append(_task(scene, "nearest_worker_to_forklift",
                               "Which worker is closest to forklift F1? "
                               "Answer with the worker ID only (for example W3).",
                               best["id"], "worker_id",
                               {"worker_pos": best["pos"], "forklift_pos": f1["pos"]}))
        else:
            skipped.append("nearest_worker_to_forklift: nearest two workers too close in distance")
    else:
        skipped.append("nearest_worker_to_forklift: no forklift")

    # 4) which zone holds the most workers (needs >= 2 zones and a unique maximum)
    if len(zones) >= 2:
        counts = [(_in_zone_count(scene, zz), zz) for zz in zones]
        top = max(c for c, _ in counts)
        winners = [zz for c, zz in counts if c == top]
        if len(winners) == 1:
            tasks.append(_task(scene, "zone_with_most_workers",
                               "Which restricted zone contains the most workers? "
                               "Answer with the zone ID only (for example Z2).",
                               winners[0]["id"], "zone_id", {"zone_rect": winners[0]["rect"]}))
        else:
            skipped.append("zone_with_most_workers: tie")
    else:
        skipped.append("zone_with_most_workers: only one zone")

    # 5) is any helmet-less worker inside any restricted zone
    viol = any((not w["helmet"]) and any(point_in_rect(w["pos"], zz["rect"]) for zz in zones)
               for w in workers)
    tasks.append(_task(scene, "violation_yes_no",
                       "Is there any worker without a helmet standing inside a restricted zone? "
                       "Answer yes or no.", "yes" if viol else "no", "yes_no", {}))
    return tasks, skipped
