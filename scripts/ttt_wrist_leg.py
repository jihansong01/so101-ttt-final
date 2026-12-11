"""Final X alignment with the wrist camera, just before the grab.

At the hover (fingertips HOVER_M over the table, above the planned leg) the leg being gripped shows as a roughly vertical
red band rising through the gap between the jaws. leg_line() scans image rows above the gap, takes on each row the red
run nearest the expected position (runs wider than one leg are the crossing leg and are skipped) and fits a line through
the run centres: x at row Y_REF, slope dx/dy, width.
The reference (.local-data/wrist_ref_X.json, recorded with ttt_wrist_ref.py) is where that line is when a person has
aligned the claw at the hover. align() measures the offset, probes how a 4 mm side move and a 5 deg wrist turn shift the
line, and corrects (up to MAX_ITERS) until the leg is within TOL_MM and TOL_DEG of the reference.
"""
import json, pathlib, time
import cv2
import numpy as np
import ttt_kin as K

REPO = pathlib.Path(__file__).resolve().parent.parent
REF = REPO / ".local-data/wrist_ref_X.json"
HOVER_M = 0.030
Y_REF, ROWS = 300, np.arange(170, 381, 10)      # scan rows (640x480 wrist image); the jaws are below about y 380
GAP_X = 340                                      # jaw gap column (default search centre before a reference exists)
PROBE_MM, PROBE_DEG = 4.0, 5.0
COARSE_PX, COARSE_DONE_PX, COARSE_PROBE_MM, COARSE_MAX_MM = 60, 35, 6.0, 30.0   # (old probe-based coarse stage, off)
from collections import Counter as _Counter
STATS = _Counter()          # counters for test runs (bottom-check shifts)
COARSE_Z_M = 0.095          # coarse look: claw this high over the table, the whole X in the wrist view
IMG_CENTRE = np.array([320.0, 240.0])
CAL = REPO / ".local-data/wrist_cal_X.json"
TOL_MM, TOL_DEG, MAX_ITERS, MAX_SHIFT_MM = 2.0, 4.0, 4, 15.0


def red(bgr):
    h = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    return ((h[..., 0] < 8) | (h[..., 0] > 172)) & (h[..., 1] > 75) & (h[..., 2] > 90)   # pale (washed-out) red too


GAP_PT = np.array([GAP_X, 420.0])                # point between the jaw tips in the wrist image


def leg_line(bgr, ref=None):
    """The gripped leg as a line {x at Y_REF, slope dx/dy, width, rows}: fit the whole X nearest the jaw gap (centre +
    two leg directions, each fitted separately because the angled view skews them), take the leg pointing to the gap."""
    m = red(bgr).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, lab, st, cen = cv2.connectedComponentsWithStats(m)
    best = None
    for i in range(1, n):
        if st[i][4] < 1500:
            continue
        ys, xs = np.nonzero(lab == i)
        d = np.min(np.hypot(xs - GAP_PT[0], ys - GAP_PT[1]))
        if best is None or d < best[0]:
            best = (d, xs, ys)
    if best is None or best[0] > 200:
        return None
    _, xs, ys = best
    P = np.c_[xs, ys].astype(float)
    if len(P) > 6000:
        P = P[np.random.default_rng(0).choice(len(P), 6000, replace=False)]
    c = np.median(P, axis=0)
    d = P - c
    r = np.hypot(d[:, 0], d[:, 1])
    far = r > 0.25 * np.percentile(r, 95)            # the arms, not the hub
    ang = np.degrees(np.arctan2(d[far, 1], d[far, 0])) % 180
    hist = np.bincount(np.round(ang).astype(int) % 180, minlength=180).astype(float)
    hist = np.convolve(np.r_[hist[-6:], hist, hist[:6]], np.ones(7) / 7, "same")[6:-6]
    p1 = int(np.argmax(hist))
    h2 = hist.copy()
    for k in range(-35, 36):
        h2[(p1 + k) % 180] = 0
    p2 = int(np.argmax(h2))
    to_gap = GAP_PT - c
    cands = []
    for pk in (p1, p2):
        v = np.array([np.cos(np.radians(pk)), np.sin(np.radians(pk))])
        if v @ to_gap < 0:
            v = -v
        cands.append((float(v @ to_gap / (np.linalg.norm(to_gap) + 1e-9)), v, pk))
    score, v, pk = max(cands, key=lambda t: t[0])
    if abs(v[1]) < 0.3:                              # the leg must run toward the jaws, not sideways
        return None
    slope = v[0] / v[1]
    x_ref = c[0] + slope * (Y_REF - c[1])
    on = np.abs((P[:, 0] - c[0]) * v[1] - (P[:, 1] - c[1]) * v[0])     # distance to the leg line
    width = float(2 * np.percentile(on[(on < 60) & ((P - c) @ v > 0)], 75)) if np.any((on < 60) & ((P - c) @ v > 0)) else 0.0
    return {"x": float(x_ref), "slope": float(slope), "width": width, "rows": int(far.sum()),
            "cx": float(c[0]), "cy": float(c[1])}


def hub(bgr, target=None):
    """Pixel centre (x, y) of the X nearest the target point (default: the jaw gap), any distance; or None."""
    m = red(bgr).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, lab, st, cen = cv2.connectedComponentsWithStats(m)
    t = GAP_PT if target is None else np.asarray(target, float)
    cands = [i for i in range(1, n) if st[i][4] >= 800]
    if not cands:
        return None
    i = min(cands, key=lambda i: np.hypot(*(cen[i] - t)))
    ys, xs = np.nonzero(lab == i)
    return np.array([np.median(xs), np.median(ys)])


def load_ref():
    if not REF.exists():
        return None
    recs = json.load(open(REF))
    if len(recs) < 3:
        return None
    ref = {k: float(np.median([r["line"][k] for r in recs])) for k in ("x", "slope", "width")}
    if all("cx" in r["line"] for r in recs):
        ref["hub"] = [float(np.median([r["line"]["cx"] for r in recs])), float(np.median([r["line"]["cy"] for r in recs]))]
    return ref


def draw(bgr, line, ref=None, path=None):
    im = bgr.copy()
    for L, col in ((ref, (255, 255, 0)), (line, (0, 255, 0))):
        if L:
            p1 = (int(L["x"] + L["slope"] * (ROWS[0] - Y_REF)), int(ROWS[0]))
            p2 = (int(L["x"] + L["slope"] * (ROWS[-1] - Y_REF)), int(ROWS[-1]))
            cv2.line(im, p1, p2, col, 2)
    if path:
        cv2.imwrite(str(path), im)
    return im


def _side_dir(q):
    """Table direction across the leg = the claw's closing direction (claw y axis, jaws close across the leg)."""
    v = K.fk(q[:5])[:3, 1][:2]
    return v / (np.linalg.norm(v) + 1e-9)


def _along_dir(q):
    v = K.fk(q[:5])[:3, 0][:2]
    return v / (np.linalg.norm(v) + 1e-9)


def _goto(io, q, xy, z, roll):
    sol, e, _ = K.ik_down(list(q[:4]) + [roll], np.r_[xy, z], tilt_weight=0.0)
    if e > 0.003:
        return None
    qq = list(sol[:4]) + [roll]
    io.move(qq, None, 0.5)
    return qq


def align(io, q_hover, ref, log=print, snap=None):
    """Servo the claw at the hover until the leg matches the reference. Returns the aligned hover pose, or None
    (leg not seen / out of reach: the caller grabs at the top-camera plan)."""
    z = K.tip(q_hover[:5])[2]
    q = list(q_hover[:5])
    xy = K.tip(q)[:2]

    def look(tag):
        f = io.wrist(0.35)
        L = None if f is None else leg_line(f, ref)
        if snap is not None and f is not None:
            draw(f, L, ref, snap.parent / f"{snap.name}_{tag}.jpg")
        return L

    # coarse stage: the X can be several cm from the plan; steer its centre to where it is in the references first
    if ref.get("hub") is not None:
        tgt = np.array(ref["hub"])

        def hub_at(tag):
            f = io.wrist(0.35)
            if f is None:
                return None
            hb = hub(f, tgt)
            if snap is not None:
                im = f.copy()
                cv2.circle(im, tuple(int(v) for v in tgt), 8, (255, 255, 0), 2)
                if hb is not None:
                    cv2.circle(im, tuple(int(v) for v in hb), 8, (0, 255, 0), 2)
                cv2.imwrite(str(snap.parent / f"{snap.name}_coarse_{tag}.jpg"), im)
            return hb

        h0 = hub_at("0")
        if h0 is None:
            log("  wrist: no X in the wrist view; using the top-camera plan")
            return None
        if np.linalg.norm(tgt - h0) > COARSE_PX:
            n_, a_ = _side_dir(q), _along_dir(q)
            qa = _goto(io, q, xy + n_ * COARSE_PROBE_MM / 1000, z, q[4]); ha = hub_at("probe_n") if qa else None
            qb = _goto(io, q, xy + a_ * COARSE_PROBE_MM / 1000, z, q[4]); hb_ = hub_at("probe_a") if qb else None
            q = _goto(io, q, xy, z, q[4]) or q
            if ha is None or hb_ is None:
                log("  wrist: coarse probes lost the X; using the top-camera plan")
                return None
            Jm = np.c_[(ha - h0) / COARSE_PROBE_MM, (hb_ - h0) / COARSE_PROBE_MM]      # px per mm, columns n, a
            if abs(np.linalg.det(Jm)) < 1.0:
                log("  wrist: coarse probes did not move the image; using the top-camera plan")
                return None
            h = h0
            for it in range(1, 4):
                d = np.linalg.solve(Jm, tgt - h)                                       # mm along n, a
                if np.linalg.norm(d) > COARSE_MAX_MM:
                    d = d * COARSE_MAX_MM / np.linalg.norm(d)
                xy = xy + _side_dir(q) * d[0] / 1000 + _along_dir(q) * d[1] / 1000
                q2 = _goto(io, q, xy, z, q[4])
                if q2 is None:
                    log("  wrist: X is out of reach from here; using the top-camera plan")
                    return None
                q = q2
                h = hub_at(str(it))
                if h is None:
                    log("  wrist: lost the X while centring; using the top-camera plan")
                    return None
                log(f"  wrist coarse {it}: moved {np.linalg.norm(d):.0f} mm, X centre {np.linalg.norm(tgt - h):.0f} px from target")
                if np.linalg.norm(tgt - h) <= COARSE_DONE_PX:
                    break
    L0 = look("0")
    if L0 is None:
        log("  wrist: leg not seen at the hover; using the top-camera plan")
        return None
    # probe 1: side move -> pixels per mm (sign included)
    n = _side_dir(q)
    qa = _goto(io, q, xy + n * PROBE_MM / 1000, z, q[4])
    La = look("probe_side") if qa else None
    # probe 2: wrist turn -> slope change per degree
    qb = _goto(io, q, xy, z, q[4] + (PROBE_DEG if q[4] + PROBE_DEG <= K.ROLL_LIM[1] else -PROBE_DEG))
    Lb = look("probe_roll") if qb else None
    q = _goto(io, q, xy, z, q[4]) or q
    if La is None or abs(La["x"] - L0["x"]) < 3:
        log("  wrist: side probe gave no usable image shift; using the top-camera plan")
        return None
    g_side = (La["x"] - L0["x"]) / PROBE_MM                       # px per mm along n
    pdeg = PROBE_DEG if (qb and qb[4] > q[4]) else -PROBE_DEG
    g_roll = None if Lb is None else (np.degrees(np.arctan(Lb["slope"])) - np.degrees(np.arctan(L0["slope"]))) / pdeg
    if g_roll is not None and abs(g_roll) < 0.3:
        g_roll = None                                             # turning the wrist hardly changes the image angle
    L = L0
    for it in range(1, MAX_ITERS + 1):
        side_mm = (ref["x"] - L["x"]) / g_side
        dang = np.degrees(np.arctan(ref["slope"])) - np.degrees(np.arctan(L["slope"]))
        dang = ((dang + 45) % 90) - 45                            # the X's legs are 90 deg apart: either leg will do
        droll = 0.0 if g_roll is None else dang / g_roll
        log(f"  wrist {it}: leg {side_mm:+.1f} mm to the side, {droll:+.1f} deg turn needed")
        if abs(side_mm) <= TOL_MM and abs(droll) <= TOL_DEG:
            return q
        side_mm = float(np.clip(side_mm, -MAX_SHIFT_MM, MAX_SHIFT_MM))
        droll = float(np.clip(droll, -20, 20))
        if not K.ROLL_LIM[0] <= q[4] + droll <= K.ROLL_LIM[1]:
            alt = droll - 90 if droll > 0 else droll + 90               # the X's other leg, 90 deg the other way
            if K.ROLL_LIM[0] <= q[4] + alt <= K.ROLL_LIM[1]:
                log(f"  wrist {it}: turn would pass the wrist's stop; lining up on the next leg instead ({alt:+.0f} deg)")
                droll = alt
            else:
                droll = float(np.clip(q[4] + droll, *K.ROLL_LIM) - q[4])
        xy = xy + _side_dir(q) * side_mm / 1000
        q2 = _goto(io, q, xy, z, q[4] + droll)
        if q2 is None:
            log("  wrist: correction out of reach; using the top-camera plan")
            return None
        q = q2
        L = look(str(it))
        if L is None:
            log("  wrist: lost the leg; grabbing where it is now")
            return q
    return q


# ---- coarse look from COARSE_Z_M with the calibrated wrist map (ttt_wrist_cal.py) --------------------------------------
def red_blobs(bgr, min_area=800):
    """Red shapes in the wrist image: pixel centre (median), pixels, area."""
    if bgr is None:
        return []
    m = red(bgr).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)
    out = []
    for i in range(1, n):
        if st[i][4] >= min_area:
            ys, xs = np.nonzero(lab == i)
            out.append({"px": np.array([np.median(xs), np.median(ys)]), "xs": xs, "ys": ys, "area": int(st[i][4])})
    return out


def load_cal():
    try:
        c = json.load(open(CAL))
        return np.array(c["H"]), c
    except (OSError, ValueError, KeyError):
        return None, None


def to_table_from_wrist(px, q, H):
    """Wrist pixels -> table xy, with the claw at pose q at COARSE_Z_M."""
    T = K.fk(q[:5])
    p, a, n = T[:2, 3], T[:2, 0] / np.linalg.norm(T[:2, 0]), T[:2, 1] / np.linalg.norm(T[:2, 1])
    uv = cv2.perspectiveTransform(np.float32(px).reshape(-1, 1, 2), H).reshape(-1, 2)
    return p + np.outer(uv[:, 0], a) + np.outer(uv[:, 1], n)


def coarse_look(io, x_plan, roll, zone_poly_xy, log=print, snap=None, max_dist=0.06):
    """Hover COARSE_Z_M over the planned X centre, find the red X-sized shape inside the zone nearest the plan, and
    return it as an X {c, th} in table coordinates (legs fitted on the whole X), or None."""
    H, _ = load_cal()
    if H is None:
        return None
    c0 = np.asarray(x_plan["c"], float)
    z = K.contact_z(c0) + COARSE_Z_M
    seed = io.q()
    sol, e, _ = K.ik_down(seed, np.r_[c0, z], tilt_weight=0.0)
    if e > 0.003:
        return None
    q = list(sol[:4]) + [roll]
    sol, e, _ = K.ik_down(q, np.r_[c0, z], tilt_weight=0.0)
    q = list(sol[:4]) + [roll]
    io.move_z(q, z, None, 1.2)
    f = io.wrist(0.5)
    qm = io.q()
    best = None
    for b in red_blobs(f):
        P = to_table_from_wrist(np.c_[b["xs"], b["ys"]], qm, H)
        c = np.median(P, axis=0)
        r95 = np.percentile(np.linalg.norm(P - c, axis=1), 95)
        inside = cv2.pointPolygonTest(np.float32(zone_poly_xy), (float(c[0]), float(c[1])), False) >= 0
        d = np.linalg.norm(c - c0)
        ok = inside and 0.018 <= r95 <= 0.07 and d <= max_dist
        if ok and (best is None or d < best[0]):
            best = (d, c, P)
    if snap is not None and f is not None:
        cv2.imwrite(str(snap.parent / f"{snap.name}_coarse.jpg"), f)
    if best is None:
        log("  wrist coarse: no X-sized red shape in the tray near the plan")
        return None
    d, c, P = best
    dd = P - c
    bt = None
    for th in np.radians(np.arange(0, 90, 1)):
        u = np.array([np.cos(th), np.sin(th)])
        v = np.array([-u[1], u[0]])
        cost = np.minimum(abs(dd @ v), abs(dd @ u)).mean()
        if bt is None or cost < bt[0]:
            bt = (cost, th)
    dth = (np.degrees(bt[1] - x_plan["th"]) + 45) % 90 - 45
    log(f"  wrist coarse: X is {d * 1000:.0f} mm from the top-camera estimate, legs turned {dth:+.0f} deg")
    return {"c": c, "th": bt[1], "px": x_plan.get("px"), "fit_mm": bt[0] * 1000}


# ---- final check at the bottom, jaws open, just before closing --------------------------------------------------------
# In the wrist image the FIXED finger is the left one (it does not move between open and closed photos); its inner edge
# sits at x ~ 242 px (231-254 in 23 demo pre-grab photos). A good grasp: the leg's left edge 21-47 px right of that edge,
# and the leg running down past the fingertips (red down to row ~430). About 4 px per mm at this height.
BOTTOM_ROWS = range(360, 431, 10)
GAP_OK, GAP_GOAL, LEG_END_OK, LEG_END_GOAL, PX_PER_MM = (-5, 90), 28, 380, 415, 4.0   # limits pass 86% of the
# demo grasps (gaps 11-134 px, ends at rows 370-430): only clear misses are corrected, toward the goal values


def fixed_finger_edge(bgr):
    v = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)[..., 2]
    xs = []
    for y in range(380, 450, 5):
        dark = np.flatnonzero(v[y, :330] < 50)
        if len(dark):
            r = max(np.split(dark, np.flatnonzero(np.diff(dark) > 3) + 1), key=len)
            if len(r) > 15:
                xs.append(r[-1])
    return float(np.median(xs)) if len(xs) >= 5 else None


def bottom_view(bgr):
    """{finger x, gap from finger to the leg's left edge (px), lowest leg row, leg width} or None."""
    xf = fixed_finger_edge(bgr)
    if xf is None:
        return None
    m = red(bgr)
    rows = []
    for y in BOTTOM_ROWS:
        lo = int(xf) - 30
        xs = np.flatnonzero(m[y, lo:int(xf) + 220]) + lo
        if len(xs):
            runs = np.split(xs, np.flatnonzero(np.diff(xs) > 3) + 1)
            r = min(runs, key=lambda r: abs(r[0] - xf))
            if r[-1] - r[0] >= 10:
                rows.append((y, r[0], r[-1]))
    if len(rows) < 2:
        return {"xf": xf, "gap": None, "end": None, "width": None}
    return {"xf": xf, "gap": float(np.median([l for _, l, _ in rows]) - xf), "end": max(y for y, _, _ in rows),
            "width": float(np.median([r - l for _, l, r in rows]))}


def image_dirs(q, H):
    """Table directions in which the claw must move to shift the scene LEFT and UP in the wrist image."""
    c = np.float32([[[320, 300]], [[330, 300]], [[320, 290]]])
    uv = cv2.perspectiveTransform(c, H).reshape(-1, 2)
    T = K.fk(q[:5])
    a, n = T[:2, 0] / np.linalg.norm(T[:2, 0]), T[:2, 1] / np.linalg.norm(T[:2, 1])
    to_t = lambda d: d[0] * a + d[1] * n
    ex, eup = to_t(uv[1] - uv[0]), to_t(uv[2] - uv[0])
    # moving the claw along +ex moves the scene toward -x (left); along +eup moves it down (toward the jaws)
    return ex / (np.linalg.norm(ex) + 1e-9), eup / (np.linalg.norm(eup) + 1e-9)


def final_check(io, q, z, log=print, snap=None, rounds=2):
    """At the bottom with the jaws open: make sure the leg is beside the fixed finger and reaches past the fingertips.
    Lifts 12 mm, shifts and comes back down if not (up to `rounds` times). Returns the pose to close at."""
    H, _ = load_cal()
    if H is None:
        return q
    for k in range(rounds + 1):
        f = io.wrist(0.4)
        v = None if f is None else bottom_view(f)
        if snap is not None and f is not None:
            cv2.imwrite(str(snap.parent / f"{snap.name}_bottom_{k}.jpg"), f)
        if v is None or v["gap"] is None:
            log("  bottom check: cannot see the leg by the fixed finger; closing anyway")
            return q
        d_side = 0.0 if GAP_OK[0] <= v["gap"] <= GAP_OK[1] else (v["gap"] - GAP_GOAL) / PX_PER_MM
        d_along = 0.0 if v["end"] >= LEG_END_OK else (LEG_END_GOAL - v["end"]) / PX_PER_MM
        log(f"  bottom check {k}: leg {v['gap']:.0f} px from the fixed finger, reaches row {v['end']}"
            + ("  -> OK" if d_side == 0 and d_along == 0 else f"  -> shift {d_side:+.0f} mm sideways, {d_along:+.0f} mm along"))
        if (d_side == 0 and d_along == 0) or k == rounds:
            return q
        STATS["bottom_shifts"] += 1
        ex, eup = image_dirs(q, H)
        shift = (np.clip(d_side, -12, 12) * ex + np.clip(d_along, 0, 15) * eup) / 1000
        xy = K.tip(q[:5])[:2] + shift
        up = K.raise_to(q, z + 0.012)
        io.move(up, None, 0.5)
        sol, e, _ = K.ik_down(up, np.r_[xy, z + 0.012], tilt_weight=0.0)
        if e > 0.003:
            log("  bottom check: shift out of reach; closing where it was")
            io.move(q, None, 0.5)
            return q
        q_up = list(sol[:4]) + [q[4]]
        io.move(q_up, None, 0.5)
        sol, e, _ = K.ik_down(q_up, np.r_[xy, z], tilt_weight=0.0)
        q = list(sol[:4]) + [q[4]]
        io.move_z(q, z, None, 0.8)
    return q
