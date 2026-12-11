"""Wrist-camera calibration for the coarse X look (no clicking).
    .venv/bin/python scripts/ttt_wrist_cal.py
Put exactly ONE X in the middle of the X tray. The arm hovers its claw COARSE_Z_M over the table above the X and visits
15 poses: 5 positions (centre and +-20 mm) x 3 wrist turns (-30, 0, +30 deg). In each wrist photo it measures the X's
centre pixel. The X stays put, so the photos fix a map from wrist-image pixels to table offsets in the CLAW frame (the
camera is fixed to the claw): a homography, plus the X's table position, fitted together.
Saves .local-data/wrist_cal_X.json, used by ttt_wrist_leg.coarse_look() at every X pickup.
"""
import json, pathlib, sys, time
import cv2
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ttt_kin as K
import ttt_pick_place as PP
import ttt_wrist_leg as WL

M = PP.piece_module("X")
OUT = PP.REPO / ".local-data/wrist_cal_X.json"
IMG = PP.REPO / ".local-data/wrist_cal"


def claw_axes(q):
    T = K.fk(q[:5])
    a, n = T[:2, 0], T[:2, 1]
    return T[:2, 3], a / np.linalg.norm(a), n / np.linalg.norm(n)


def fit(samples, c0, iters=15):
    """samples: [(pixel, p, a, n)]. Returns (H pixel->claw-frame offset m, X table xy, residual mm per sample)."""
    c = np.array(c0, float)
    px = np.float32([s[0] for s in samples])
    for _ in range(iters):
        uv = np.float32([[a @ (c - p), n @ (c - p)] for _, p, a, n in samples])
        H = cv2.findHomography(px, uv, 0)[0]
        off = cv2.perspectiveTransform(px.reshape(-1, 1, 2), H).reshape(-1, 2)
        c = np.mean([p + a * o[0] + n * o[1] for (_, p, a, n), o in zip(samples, off)], axis=0)
    est = np.array([p + a * o[0] + n * o[1] for (_, p, a, n), o in zip(samples, off)])
    return H, c, np.linalg.norm(est - c, axis=1) * 1000


if __name__ == "__main__":
    if input("Exactly ONE X in the middle of the X tray, arm area clear, power cut in reach? Type GO: ").strip() != "GO":
        sys.exit("Cancelled; nothing moved.")
    io = PP.ArmIO()
    samples = []
    try:
        io.home(M.OPEN_JAW)
        xs = M.detect(io.top(0.6))
        if len(xs) != 1:
            sys.exit(f"Expected one X in the tray, the top camera sees {len(xs)}.")
        p0 = M.plan(xs, M.PREFERRED_XY, io.q())
        c_top = xs[0]["c"]
        z = K.contact_z(c_top) + WL.COARSE_Z_M
        base, _, _ = K.ik_down(p0["q_above"], np.r_[c_top, z], tilt_weight=0.0)
        base = list(base[:4]) + [p0["q_above"][4]]
        io.move(K.raise_to(base, K.CONTACT_Z + PP.CARRY_Z_M), None, 2.0)
        IMG.mkdir(parents=True, exist_ok=True)
        last = None
        for droll in (0.0, -30.0, 30.0):
            for d in ((0, 0), (0.02, 0), (-0.02, 0), (0, 0.02), (0, -0.02)):
                if not K.ROLL_LIM[0] <= base[4] + droll <= K.ROLL_LIM[1]:
                    continue                                   # past the wrist's stop
                tgt = c_top + np.array(d)
                q, e, _ = K.ik_down(list(base[:4]) + [base[4] + droll], np.r_[tgt, z], tilt_weight=0.0)
                if e > 0.003:
                    continue
                q = list(q[:4]) + [base[4] + droll]
                io.move_z(q, z, None, 1.0)
                f = io.wrist(0.5)
                blobs = WL.red_blobs(f)
                if not blobs:
                    print(f"  pose {len(samples)}: no X in the wrist view")
                    continue
                b = min(blobs, key=lambda b: np.hypot(*(b["px"] - (last if last is not None else WL.IMG_CENTRE))))
                last = b["px"]
                st = io.read()
                p, a, n = claw_axes([st[k] for k in PP.KEYS])
                samples.append((b["px"], p, a, n))
                cv2.imwrite(str(IMG / f"cal_{len(samples):02d}.jpg"), f)
                print(f"  pose {len(samples):2d}: wrist turn {droll:+.0f}, X centre at pixel {np.round(b['px'])}")
        io.move(K.raise_to(io.q(), K.CONTACT_Z + PP.CARRY_Z_M), None, 1.0)
    finally:
        io.close()
    if len(samples) < 8:
        sys.exit(f"Only {len(samples)} usable poses; need 8 or more. Nothing saved.")
    H, c, res = fit(samples, c_top)
    print(f"{len(samples)} poses | X at ({c[0] * 1000:.0f}, {c[1] * 1000:.0f}) mm (top camera said "
          f"({c_top[0] * 1000:.0f}, {c_top[1] * 1000:.0f})) | residual median {np.median(res):.1f} mm, max {res.max():.1f} mm")
    json.dump({"H": H.tolist(), "coarse_z_m": WL.COARSE_Z_M, "x_table_m": [float(v) for v in c],
               "residual_mm_median": float(np.median(res)), "time": time.strftime("%Y-%m-%d %H:%M:%S")},
              open(OUT, "w"), indent=1)
    print(f"Saved {OUT}")
