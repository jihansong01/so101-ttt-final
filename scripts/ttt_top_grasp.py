"""Plan an X grasp from the (angled) top camera.

Pixel -> table position: a homography of the table plane, fitted on the fingertip clicks in the recorded pre-grab pictures
(.local-data/grasp_demos/tip_clicks.json) against the recorded pre-grab claw positions (forward kinematics). This is only
valid on the table plane near the X tray, which is where it was fitted.

    import ttt_top_grasp as TG
    xs = TG.detect(top_bgr)                       # X pieces in the tray: centre, leg directions (base frame, metres)
    plan = TG.plan(xs, claw_xy, q_now)            # grasp point and the joint poses for above / contact / lift
Run as a script for an offline check on the recorded samples:  .venv/bin/python scripts/ttt_top_grasp.py [image.jpg]
"""
import glob, json, pathlib, sys
import cv2
import numpy as np
import ttt_kin as K

REPO = pathlib.Path(__file__).resolve().parent.parent
DEMOS = REPO / ".local-data/grasp_demos"
J = K.JOINTS
TRAY_PX = np.int32([[0, 60], [240, 60], [198, 212], [0, 212]])   # to y 60: X's lying across the top border are seen whole   # X tray outline in the top image (with a margin)
FIXED_FINGER_M = 0.011       # leg centre line 11 mm from the closed-claw point toward the moving finger (X demos: median
#                              -11.0 mm along the claw y axis in 15 aligned demos), so the fixed finger lands beside the leg
MIN_R95_M = 0.020            # smallest X (95th-percentile radius on the table); pixel size depends on distance
LEG_OUT_M = 0.012            # grasp this far out from the X centre along a leg (demos 4-38 mm; nearer the centre tolerates more aiming error)
CONTACT_DZ_M = -0.002        # fingertips this far from CONTACT_Z at the grasp (median of the demo pre-grab poses)
ABOVE_M, LIFT_M = 0.040, 0.030
TILT_W = 0.0                # no straight-down bias: the IK stays near the demo seed pose (demo tilt 7-13 deg)
MAX_TILT = 15.0             # above this tilt, re-solve with a straight-down bias
HOLD_RANGE = (3.0, 30.0)     # after the lift: one leg reads 4.5-5.6, a wider grip on the X 12-21 (it WAS held, 2026-12-10);
#                              empty closed claw 1.2-1.4; open claw 35. Anything not fully closed counts as holding
OPEN_JAW = 35.0              # open claw (demos opened 13-30); wider gives more sideways tolerance


def _samples():
    clicks = json.load(open(DEMOS / "tip_clicks.json"))
    out = []
    for n, p in sorted(clicks.items()):
        if p:
            s = json.load(open(DEMOS / n / "sample.json"))
            out.append((n, p, s))
    return out


TRAY_CAL = REPO / ".local-data/tray_calib"
TRAY_CAL2 = REPO / ".local-data/tray_calib2"     # second tray calibration (both fingertips visible, whole tray)


def _n_clicked(d):
    f = d / "clicks.json"
    return sum(1 for v in json.load(open(f)).values() if v) if f.exists() else 0


MAP_V2 = _n_clicked(TRAY_CAL2) >= 10          # use only the new calibration once it has enough clicked points
if MAP_V2:
    TRAY_CAL = TRAY_CAL2


def _tray_points():
    """(name, pixel, table xy) from ttt_tray_calib.py + its clicks, if done."""
    f = TRAY_CAL / "clicks.json"
    if not f.exists():
        return []
    out = []
    for n, p in sorted(json.load(open(f)).items()):
        if p and (TRAY_CAL / n / "point.json").exists():
            jj = json.load(open(TRAY_CAL / n / "point.json"))["joints"]
            out.append((n, p, K.tip([jj[k] for k in J])[:2]))           # from the joints: current fingertip model
    return out


def fit_homography(skip=None, samples=None):
    """Pixel -> table homography on the tray calibration points and (optionally) the grasp-sample clicks."""
    if samples is None:
        samples = not MAP_V2          # the old demo clicks often had a fingertip hidden: not mixed into the new map
    pts = [(n, p, K.tip([s["pre"]["joints"][k] for k in J])[:2]) for n, p, s in _samples()] if samples else []
    pts = [x for x in pts + _tray_points() if x[0] != skip]
    px = np.float32([p for _, p, _ in pts])
    xy = np.float32([q for _, _, q in pts])
    return cv2.findHomography(px, xy, 0)[0]


H = fit_homography()
SEEDS = [(np.array(K.tip([s["pre"]["joints"][j] for j in J])[:2]), [s["pre"]["joints"][j] for j in J]) for _, _, s in _samples()]
# with no policy hand-off, prefer the X nearest the middle of the demo grasps (best calibrated, comfortable reach)
PREFERRED_XY = np.median([s[0] for s in SEEDS], axis=0)


def to_table(px, h=None):
    return cv2.perspectiveTransform(np.float32(px).reshape(-1, 1, 2), H if h is None else h).reshape(-1, 2)


def red_mask(bgr):
    h = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    return (((h[..., 0] < 10) | (h[..., 0] > 170)) & (h[..., 1] > 110) & (h[..., 2] > 80)).astype(np.uint8)


def detect(bgr, h=None):
    """X pieces inside the tray. Each: c (xy m), th (leg angle, rad; legs at th + k*90 deg), px (pixel centroid), fit_mm."""
    m = red_mask(bgr)
    roi = np.zeros_like(m)
    cv2.fillPoly(roi, [TRAY_PX], 1)
    m &= roi
    out = []
    for yy, xx in _pieces(m):
        P = to_table(np.c_[xx, yy], h)
        c = P.mean(0)
        d = P - c
        if np.percentile(np.linalg.norm(d, axis=1), 95) < MIN_R95_M:
            continue                         # a fragment (single X's measure 25-40 mm, fragments 12-16 mm, on the table)
        best = None
        for th in np.radians(np.arange(0, 90, 2)):
            u = np.array([np.cos(th), np.sin(th)])
            v = np.array([-u[1], u[0]])
            cost = np.minimum(abs(d @ v), abs(d @ u)).mean()
            if best is None or cost < best[0]:
                best = (cost, th)
        out.append(dict(c=c, th=best[1], px=(float(xx.mean()), float(yy.mean())), fit_mm=best[0] * 1000))
    return out


def _pieces(m, max_side=75, min_area=200):
    """Pixel sets of single X pieces. X's that touch in the angled view form one blob: erode it until it falls apart,
    then give every pixel of the blob to the nearest seed (watershed)."""
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if a < min_area:
            continue
        comp = (lab == i).astype(np.uint8)
        if max(w, h) <= max_side:
            yield np.nonzero(comp)
            continue
        seeds = None
        for it in range(1, 12):
            er = cv2.erode(comp, np.ones((3, 3), np.uint8), iterations=it)
            k, sl, ss, _ = cv2.connectedComponentsWithStats(er)
            big = [j for j in range(1, k) if ss[j][4] >= 15]
            if len(big) >= 2:
                seeds = np.zeros(comp.shape, np.int32)
                for c, j in enumerate(big, 1):
                    seeds[sl == j] = c
                break
            if k <= 1:
                break
        if seeds is None:
            continue                                     # one big blob that does not split: not a single X, skip it
        seeds[(comp == 0)] = len(big) + 1                # background marker
        ws = cv2.watershed(cv2.merge([comp * 255] * 3), seeds)
        for c in range(1, len(big) + 1):
            part = (ws == c) & (comp == 1)
            ys, xs_ = np.nonzero(part)
            if len(ys) >= min_area and max(np.ptp(xs_), np.ptp(ys)) <= max_side + 10:
                yield ys, xs_


def legs(x):
    return [np.array([np.cos(x["th"] + k * np.pi / 2), np.sin(x["th"] + k * np.pi / 2)]) for k in range(4)]


def _roll_for(q, u):
    """wrist_roll that puts the claw's x axis along leg direction u (either sign), closest to q's roll, within the
    wrist's real travel (K.ROLL_LIM). Returns (roll, remaining angle error in deg)."""
    def score(r):
        v = K.fk(list(q[:4]) + [r])[:3, 0][:2]
        v = v / (np.linalg.norm(v) + 1e-9)
        return np.degrees(np.arccos(min(1.0, abs(float(v @ u)))))

    lo, hi = K.ROLL_LIM
    coarse = [(score(r), r) for r in np.arange(lo, hi + 0.5, 6.0)]        # coarse, then 1-deg steps near the minima
    starts = sorted(coarse)[:3]
    best = None
    for _, r0 in starts:
        for r in np.arange(max(lo, r0 - 6), min(hi, r0 + 6) + 0.5, 1.0):
            err = score(r)
            key = (round(err), abs(r - q[4]))
            if best is None or key < best[0]:
                best = (key, r, err)
    return best[1], best[2]


def solve(xy, u, q_seed, z, tilt_w=None):
    tilt_w = TILT_W if tilt_w is None else tilt_w
    """Joints for the claw tip at (xy, z), jaws closing across leg u. Returns (q5, tip_err_m, roll_err_deg, tilt_deg)."""
    q = np.array(q_seed[:5], float)
    tgt = np.r_[xy, z]
    for _ in range(3):                       # the roll moves the tip a little (tip is off the roll axis): alternate
        q[4], rerr = _roll_for(q, u)
        q4, err, tilt = K.ik_down(q, tgt, tilt_weight=tilt_w)
        q[:4] = q4[:4]
    q[4], rerr = _roll_for(q, u)
    if K.tilt_deg(q) > MAX_TILT and tilt_w == TILT_W:     # demo seed posture too tilted here: bias toward straight down
        return solve(xy, u, q_seed, z, tilt_w=0.01)
    err = float(np.linalg.norm(K.fk(q)[:3, 3] - tgt))
    return q, err, rerr, K.tilt_deg(q)


def poses(kind, g, u, seed, z0):
    """Grasp, above and lift poses at grasp point g (jaws across u), with the recorded correction for this area
    (ttt_grasp_corr.py) applied. Also returns the uncorrected point and roll, which the correction tool records against."""
    import ttt_grasp_corr as GC
    q_raw = solve(g, u, seed, z0)[0]
    # corrections were measured against the first tray map; paused once the new map is in use
    dxy, droll = (np.zeros(2), 0.0) if (kind == "X" and MAP_V2) else GC.correction(kind, g)
    g2 = g + dxy
    q_pre, err, rerr, tilt = solve(g2, u, seed, z0)
    if kind == "X" and FIXED_FINGER_M:
        # only the moving finger opens: put the claw so the leg lies FIXED_FINGER_M from the closed-claw point toward the
        # moving finger (beside the fixed finger), not under it. Same offset in the claw frame at every wrist angle.
        T = K.fk(list(q_pre[:5]))
        n = T[:2, 1] / np.linalg.norm(T[:2, 1])
        g2 = g2 + FIXED_FINGER_M * n
        sol, err, _ = K.ik_down(list(q_pre[:5]), np.r_[g2, z0], tilt_weight=0.0)
        q_pre = list(sol[:4]) + [q_pre[4]]
    out = []
    for z in (z0, z0 + ABOVE_M, z0 + LIFT_M):
        q = list(q_pre)
        q[4] += droll
        sol, e, _ = K.ik_down(q, np.r_[g2, z], tilt_weight=0.0)
        out.append((list(sol[:4]) + [q[4]], e))
    return dict(point=g2, raw_point=g, raw_roll=float(q_raw[4]), corr_mm=float(np.linalg.norm(dxy) * 1000), corr_roll=droll,
                q_pre=out[0][0], q_above=out[1][0], q_lift=out[2][0], tip_err_mm=1000 * max(e for _, e in out),
                roll_err_deg=rerr, tilt_deg=K.tilt_deg(out[0][0]))


def plan(xs, claw_xy, q_now=None, exclude=()):
    """Pick the X nearest the claw (skipping indexes in exclude) and its leg pointing toward the claw."""
    cand = [(i, x) for i, x in enumerate(xs) if i not in exclude]
    if not cand:
        return None
    i, x = min(cand, key=lambda t: np.linalg.norm(t[1]["c"] - claw_xy))
    v = claw_xy - x["c"]
    best = None
    for u in sorted(legs(x), key=lambda u: -float(u @ v)):      # the leg facing the claw first, then the others
        g = x["c"] + LEG_OUT_M * u
        seed = min(SEEDS, key=lambda s: np.linalg.norm(s[0] - g))[1]
        if q_now is not None:
            seed = list(seed[:4]) + [q_now[4]]
        z0 = K.contact_z(g) + CONTACT_DZ_M
        d = dict(index=i, x=x, leg=u, **poses("X", g, u, seed, z0))
        if d["roll_err_deg"] <= 5.0 and d["tip_err_mm"] <= 3.0:
            return d                                             # jaws can be turned across this leg
        if best is None or (d["roll_err_deg"], d["tip_err_mm"]) < (best["roll_err_deg"], best["tip_err_mm"]):
            best = d
    return best


def overlay(bgr, xs, p=None, path=None):
    im = bgr.copy()
    cv2.polylines(im, [TRAY_PX], True, (255, 255, 0), 1)
    Hi = np.linalg.inv(H)
    back = lambda xy: tuple(int(v) for v in cv2.perspectiveTransform(np.float32([[xy]]), Hi)[0, 0])
    for k, x in enumerate(xs):
        for u in legs(x):
            cv2.line(im, back(x["c"]), back(x["c"] + 0.03 * u), (0, 255, 0), 1)
        cv2.putText(im, str(k), back(x["c"]), 0, 0.5, (0, 255, 0), 1)
    if p:
        cv2.circle(im, back(p["point"]), 5, (255, 0, 255), 2)
        a, b = p["point"] - 0.012 * np.array([-p["leg"][1], p["leg"][0]]), p["point"] + 0.012 * np.array([-p["leg"][1], p["leg"][0]])
        cv2.line(im, back(a), back(b), (255, 0, 255), 2)             # jaw closing line, across the leg
    if path:
        cv2.imwrite(str(path), im)
    return im


if __name__ == "__main__":
    if len(sys.argv) > 1:
        im = cv2.imread(sys.argv[1])
        xs = detect(im)
        claw = np.array(K.tip(SEEDS[0][1])[:2])
        p = plan(xs, claw)
        print(f"{len(xs)} X in the tray; plan: {None if p is None else {k: p[k] for k in ('index', 'tip_err_mm', 'roll_err_deg', 'tilt_deg')}}")
        overlay(im, xs, p, REPO / ".local-data/cam/top_grasp_overlay.jpg")
        print("wrote .local-data/cam/top_grasp_overlay.jpg")
        sys.exit()
    # offline check: for each clicked sample, leave it out of the homography, plan on its hover picture for the X the person
    # grabbed, and compare with the person's pre-grab: distance to the leg line, wrist roll (mod 180), reachability.
    rows = []
    for n, p_click, s in _samples():
        h = fit_homography(skip=n)
        xs = detect(cv2.imread(str(DEMOS / n / "hover_top.jpg")), h)
        pre = np.array(K.tip([s["pre"]["joints"][j] for j in J])[:2])
        if not xs:
            print(n, "no X detected")
            continue
        x = min(xs, key=lambda x: np.linalg.norm(x["c"] - pre))
        r = pre - x["c"]
        u = max(legs(x), key=lambda u: float(u @ r))
        off = abs(float(r @ np.array([-u[1], u[0]]))) * 1000
        qh = [s["pre"]["joints"][j] for j in J]
        q, err, rerr, tilt = solve(x["c"] + LEG_OUT_M * u, u, qh, K.CONTACT_Z + CONTACT_DZ_M)
        droll = (q[4] - qh[4] + 90) % 180 - 90
        rows.append((off, abs(droll), err * 1000))
        print(f"{n}: person's grasp {off:3.0f} mm off the detected leg line | planned roll vs person's {droll:+4.0f} deg "
              f"| IK tip err {err * 1000:.1f} mm, tilt {tilt:.0f} deg")
    a = np.array(rows)
    print(f"median: off-leg {np.median(a[:, 0]):.0f} mm, roll diff {np.median(a[:, 1]):.0f} deg, IK err {np.median(a[:, 2]):.1f} mm; "
          f"off-leg <=10 mm in {np.mean(a[:, 0] <= 10) * 100:.0f}%, roll diff <=20 deg in {np.mean(a[:, 1] <= 20) * 100:.0f}%")
