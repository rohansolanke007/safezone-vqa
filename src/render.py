"""Module 2: Renderer. Scene dict -> PNG.

No anti-aliasing anywhere, so every pixel is either an exact known colour or
background. That is what lets verify.py classify pixels without any model.
"""
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .common import (CANVAS_W, CANVAS_H, SCENE_H, STRIP_H, WHITE, BLACK, LEGEND_BG,
                     ZONE_FILL, ZONE_BORDER, WORKER_HELMET, WORKER_NO_HELMET, FORKLIFT,
                     WORKER_R, FORKLIFT_HALF, LABEL_DX, LABEL_DY, ZONE_LABEL_DX, ZONE_LABEL_DY)


def _font():
    return ImageFont.load_default()


def object_label_origin(obj):
    return (obj["pos"][0] + LABEL_DX, obj["pos"][1] + LABEL_DY)


def zone_label_origin(zone):
    return (zone["rect"][0] + ZONE_LABEL_DX, zone["rect"][1] + ZONE_LABEL_DY)


def _text(draw, xy, text):
    draw.fontmode = "1"                       # 1-bit text: pure black pixels only
    draw.text(xy, text, fill=BLACK, font=_font())


def label_template(text):
    """Black-pixel mask of `text` plus the offset of its bounding box from the text origin.
    The verifier uses this to check that a label really is drawn where claimed."""
    img = Image.new("RGB", (120, 40), WHITE)
    _text(ImageDraw.Draw(img), (0, 0), text)
    black = (np.array(img) == 0).all(axis=2)
    ys, xs = np.where(black)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    return black[y0:y1 + 1, x0:x1 + 1], (int(x0), int(y0))


def render(scene: dict) -> Image.Image:
    img = Image.new("RGB", (CANVAS_W, CANVAS_H), WHITE)
    d = ImageDraw.Draw(img)

    # 1) zones: fill, then a 2px border
    for z in scene["zones"]:
        d.rectangle(z["rect"], fill=ZONE_FILL)
        d.rectangle(z["rect"], outline=ZONE_BORDER, width=2)

    # 2) objects
    for o in scene["objects"]:
        x, y = o["pos"]
        if o["kind"] == "worker":
            color = WORKER_HELMET if o["helmet"] else WORKER_NO_HELMET
            d.ellipse([x - WORKER_R, y - WORKER_R, x + WORKER_R, y + WORKER_R], fill=color)
        else:
            h = FORKLIFT_HALF
            d.rectangle([x - h, y - h, x + h, y + h], fill=FORKLIFT)

    # 3) text labels last, so no object can hide them
    for z in scene["zones"]:
        _text(d, zone_label_origin(z), z["id"])
    for o in scene["objects"]:
        _text(d, object_label_origin(o), o["id"])

    # 4) legend strip (ignored by the verifier: it only looks above y = SCENE_H)
    d.rectangle([0, SCENE_H, CANVAS_W, CANVAS_H], fill=LEGEND_BG)
    cy, x = SCENE_H + STRIP_H // 2, 20
    for color, shape, name in [(WORKER_HELMET, "c", "worker with helmet"),
                               (WORKER_NO_HELMET, "c", "worker without helmet"),
                               (FORKLIFT, "s", "forklift"),
                               (ZONE_BORDER, "z", "restricted zone")]:
        if shape == "c":
            d.ellipse([x - 8, cy - 8, x + 8, cy + 8], fill=color)
        elif shape == "s":
            d.rectangle([x - 8, cy - 8, x + 8, cy + 8], fill=color)
        else:
            d.rectangle([x - 10, cy - 8, x + 10, cy + 8], fill=ZONE_FILL, outline=color, width=2)
        _text(d, (x + 16, cy - 5), name)
        x += 240
    return img


def save_png(img: Image.Image, path) -> None:
    img.save(path, format="PNG", optimize=False, compress_level=6)
