"""Shared constants. Every module imports drawing/layout rules from here so that
the renderer, the question engine and the verifier always agree on them."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # repo root, works from any cwd

# ---- Canvas ----------------------------------------------------------------
CANVAS_W, CANVAS_H = 1024, 768
STRIP_H = 40                      # bottom legend strip (nothing is ever placed here)
SCENE_H = CANVAS_H - STRIP_H      # usable scene area height

# ---- Colours: each colour is used for exactly ONE thing, so pixels can be classified exactly
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)                 # only text is black
LEGEND_BG = (235, 235, 235)
ZONE_FILL = (255, 200, 200)
ZONE_BORDER = (220, 0, 0)
WORKER_HELMET = (0, 0, 255)       # blue circle
WORKER_NO_HELMET = (255, 140, 0)  # orange circle
FORKLIFT = (128, 0, 128)          # purple square

# ---- Sizes -----------------------------------------------------------------
WORKER_R = 10
FORKLIFT_HALF = 12
MIN_GAP = 40                      # minimum centre-to-centre distance between objects

# ---- Text label layout (object label sits to the right of the object) ------
LABEL_DX, LABEL_DY = 14, -6
ZONE_LABEL_DX, ZONE_LABEL_DY = 6, 4
TEXT_W, TEXT_H = 26, 14           # generous box used when placing objects

# ---- Prompt context sent with every question (the "legend" in words) -------
IMAGE_CONTEXT = (
    "You are looking at a top-down factory floor plan. Red rectangles are restricted "
    "zones labelled Z1, Z2, ... Blue circles are workers wearing helmets, orange circles "
    "are workers without helmets, and purple squares are forklifts. Every object has a "
    "label such as W1 or F1 next to it."
)
BLIND_CONTEXT = (
    "No image is available for this question. Give your best guess anyway, "
    "in exactly the requested format."
)
