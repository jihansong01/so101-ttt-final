"""Cell targets from the board calibration: pixel -> table homography on .local-data/board_calib (ttt_tray_calib.py board +
ttt_click_tips.py board), applied to each cell's centre in the top image (board clicks, .local-data/board_cells.json).
Writes .local-data/cell_targets.json, which ttt_pick_place.py uses as the release point of each cell.
Redo the board calibration (or at least the board clicks + this script) whenever the board or the camera moves.
    .venv/bin/python scripts/ttt_cell_targets.py
"""
import json, pathlib, sys
import cv2
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ttt_kin as K
import ttt_board

REPO = pathlib.Path(__file__).resolve().parent.parent
CAL = REPO / ".local-data/board_calib"
OUT = REPO / ".local-data/cell_targets.json"
KEYS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"]

clicks = json.load(open(CAL / "clicks.json"))
pts = [(n, p, K.tip([json.load(open(CAL / n / "point.json"))["joints"][k] for k in KEYS])[:2]) for n, p in sorted(clicks.items())
       if p and (CAL / n / "point.json").exists()]
if len(pts) < 6:
    sys.exit(f"Only {len(pts)} clicked points; need at least 6.")
px = np.float32([p for _, p, _ in pts])
xy = np.float32([q for _, _, q in pts])
err = []
for i in range(len(pts)):
    m = np.arange(len(pts)) != i
    h = cv2.findHomography(px[m], xy[m], 0)[0]
    err.append(np.linalg.norm(cv2.perspectiveTransform(px[i:i + 1].reshape(1, 1, 2), h)[0, 0] - xy[i]) * 1000)
H = cv2.findHomography(px, xy, 0)[0]
print(f"{len(pts)} board points | leave-one-out error median {np.median(err):.0f} mm, max {max(err):.0f} mm")

cells = ttt_board.load_cells()
taught = json.load(open(REPO / ".local-data/cell_poses.json"))["top_camera_cell"]
out = {}
for n, q in enumerate(cells, 1):
    t = cv2.perspectiveTransform(q.mean(0).reshape(1, 1, 2).astype(np.float32), H)[0, 0]
    old = K.tip([taught[str(n)][k] for k in KEYS])[:2]
    out[str(n)] = [float(t[0]), float(t[1])]
    print(f"  cell {n}: target ({t[0] * 1000:4.0f}, {t[1] * 1000:4.0f}) mm | taught pose was {np.linalg.norm(t - old) * 1000:3.0f} mm away")
json.dump({"cell_xy_m": out, "board_cells": json.load(open(REPO / ".local-data/board_cells.json")),
           "loo_median_mm": float(np.median(err))}, open(OUT, "w"), indent=1)
print(f"Wrote {OUT}")
