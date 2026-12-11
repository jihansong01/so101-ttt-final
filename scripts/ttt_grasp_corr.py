"""Grasp corrections recorded with ttt_grasp_correct.py: where the robot PLANNED to grip vs where a person moved the
claw to grip correctly. The planners add the interpolated correction for a new grasp point (inverse-distance weighting
of the recordings within RADIUS_M; no correction far from any recording).
File: .local-data/grasp_corrections/{X,O}.json  (list of {"planned_xy", "true_xy", "planned_roll", "true_roll", ...})
"""
import json, pathlib
import numpy as np

REPO = pathlib.Path(__file__).resolve().parent.parent
DIR = REPO / ".local-data/grasp_corrections"
RADIUS_M, MAX_CORR_M = 0.06, 0.03
# O corrections are OFF: 10 recordings (2026-12-09) did not predict each other (leave-one-out 19 -> 24 mm; radial part
# 14 -> 16 mm, mixed signs). Any point on a ring wall is a valid grip, so the recordings mix choice with error.
# X corrections are ON: steady shift about (-18, -6) mm, leave-one-out 22 -> 14 mm.
USE = {"X": True, "O": False}
PRIOR_M = 0.03       # one recording counts fully at its spot, about a third at 3 cm, nothing beyond RADIUS_M
_cache = {}


def load(kind):
    f = DIR / f"{kind}.json"
    if not f.exists():
        return []
    m = f.stat().st_mtime
    if _cache.get(kind, (None,))[0] != m:
        _cache[kind] = (m, json.load(open(f)))
    return _cache[kind][1]


def correction(kind, xy):
    """(dxy in metres, droll in degrees) to add to a planned grasp at table point xy."""
    rec = load(kind) if USE.get(kind, True) else []
    if not rec:
        return np.zeros(2), 0.0
    P = np.array([r["planned_xy"] for r in rec])
    D = np.array([np.subtract(r["true_xy"], r["planned_xy"]) for r in rec])
    R = np.array([((r["true_roll"] - r["planned_roll"] + 90) % 180) - 90 for r in rec])
    d = np.linalg.norm(P - np.asarray(xy), axis=1)
    m = d < RADIUS_M
    if not m.any():
        return np.zeros(2), 0.0
    w = 1.0 / (d[m] + 0.01) ** 2 * (1 - d[m] / RADIUS_M)        # fades to zero at RADIUS_M
    w0 = 1.0 / (PRIOR_M + 0.01) ** 2                            # a "no correction" prior: far from recordings -> 0
    dxy = (w[:, None] * D[m]).sum(0) / (w.sum() + w0)
    n = np.linalg.norm(dxy)
    if n > MAX_CORR_M:
        dxy = dxy * MAX_CORR_M / n
    return dxy, float((w * R[m]).sum() / (w.sum() + w0))


def add(kind, entry):
    DIR.mkdir(parents=True, exist_ok=True)
    rec = load(kind) + [entry]
    json.dump(rec, open(DIR / f"{kind}.json", "w"), indent=1)
    return len(rec)
