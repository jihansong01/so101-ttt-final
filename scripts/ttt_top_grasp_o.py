"""Plan an O (white ring) grasp from the angled top camera. Same interface as ttt_top_grasp.py (the X planner).

Rings: the white top faces stand about 1.5 cm above the table, so their outline is shifted in this angled view. The ring's
LOWER outline in the image is where the ring meets the table (camera side): fit fixed-radius circles (R = 21.2 mm,
measured on 59 single rings) to those edge points with RANSAC, which also separates rings that touch.
Pixel -> table: homography on the O-zone calibration (.local-data/o_calib, ttt_tray_calib.py o + ttt_click_tips.py o).
Grip: on the ring wall, on the side facing the robot base, jaws closing across the wall (one finger inside, one outside).
Numbers from 20 hand-guided demos (.local-data/o_demos): grip 25.6 mm from the fitted centre (median), jaw open ~20,
holding reads 3.8-4.7, fingertips about 3 mm below CONTACT_Z at the grip.
"""
import glob, json, pathlib, sys
import cv2
import numpy as np
import ttt_kin as K
import ttt_top_grasp as TG          # reuses solve() (IK with the jaws across a direction) and the conventions

REPO = pathlib.Path(__file__).resolve().parent.parent
CAL = REPO / ".local-data/o_calib"
_CAL2 = REPO / ".local-data/o_calib2"          # second O-zone calibration (both fingertips visible, whole box)
if (_CAL2 / "clicks.json").exists() and sum(1 for v in json.load(open(_CAL2 / "clicks.json")).values() if v) >= 10:
    CAL = _CAL2
DEMOS = REPO / ".local-data/o_demos"
J = K.JOINTS
ZONE_PX = np.int32([[418, 84], [604, 84], [640, 194], [455, 202]])   # O box (red outline) in the top image
RING_R = 0.0212              # ring radius at the table (lower outline)
GRIP_R = 0.0245              # grip point distance from the fitted centre (demos: median 25.6 mm)
REACH_M = 0.360              # sanity bound only; the IK (with the measured elbow limit) decides what is reachable
CONTACT_DZ_M = -0.003
ABOVE_M, LIFT_M = 0.040, 0.030
OPEN_JAW = 14.0              # halved from 28 (2026-12-10): wider put the moving finger outside the ring; demos opened 17-30
PLACE_Z_M = 0.045            # O release 4.5 cm over the table at that reach (X: 3 cm)
DROP_SHIFT_M = np.array([0.0, 0.003])   # released O's land a little to the LEFT in the top camera: aim 3 mm right (+y)
HOLD_RANGE = (2.2, 9.5)      # holding a ring wall reads 3.3 with the stronger squeeze (demos 3.8-4.7); empty reads 1.2


def _fit_h():
    cl = json.load(open(CAL / "clicks.json"))
    px, xy = [], []
    for n, p in cl.items():
        f = CAL / n / "point.json"
        if p and f.exists():
            jj = json.load(open(f))["joints"]
            t = K.tip([jj[k] for k in J])                      # from the joints: current fingertip model
            if t[2] - K.CONTACT_Z > -0.004:          # skip points where the fingers were pushed into the table
                px.append(p)
                xy.append(t[:2])
    xy = np.float32(xy)
    if CAL == _CAL2 and SHIFT_FILE.exists():
        # the second O pass pressed into the table at most points, which shifted the arm by about 2.4 cm: its positions
        # are moved onto the first O calibration (median offset, 4.3 mm scatter), keeping the new pass's full coverage
        xy = xy + np.float32(json.load(open(SHIFT_FILE))["shift_m"])
    return cv2.findHomography(np.float32(px), xy, 0)[0]


SHIFT_FILE = REPO / ".local-data/o_calib2_shift.json"
H = _fit_h()
SEEDS = [(np.array(K.tip([json.load(open(f))["pre"]["joints"][j] for j in J])[:2]), [json.load(open(f))["pre"]["joints"][j] for j in J])
         for f in sorted(glob.glob(str(DEMOS / "sample_*/sample.json")))]
PREFERRED_XY = np.median([s[0] for s in SEEDS], axis=0) if SEEDS else np.array([0.12, 0.15])


def to_table(px):
    return cv2.perspectiveTransform(np.float32(px).reshape(-1, 1, 2), H).reshape(-1, 2)


def _white(bgr):
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    m = ((hsv[..., 1] < 60) & (hsv[..., 2] > 170)).astype(np.uint8)
    roi = np.zeros_like(m)
    cv2.fillPoly(roi, [ZONE_PX], 1)
    return cv2.morphologyEx(m & roi, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))


def _bottom_edge(m):
    below = np.zeros_like(m)
    below[:-3] = m[1:-2] | m[2:-1] | m[3:]
    ys, xs = np.nonzero((m == 1) & (below == 0))
    return np.c_[xs, ys]


def detect(bgr, tol=0.0025, min_in=25, iters=400):
    """Rings in the O zone within reach. Each: c (centre xy m), r, n (edge points supporting it)."""
    P = to_table(_bottom_edge(_white(bgr)))
    rng = np.random.default_rng(0)
    out = []
    while len(P) >= min_in:
        best = None
        for _ in range(iters):
            a, b = P[rng.choice(len(P), 2, replace=False)]
            d = np.linalg.norm(b - a)
            if d < 0.01 or d > 2 * RING_R:
                continue
            mid, h = (a + b) / 2, np.sqrt(max(RING_R ** 2 - (d / 2) ** 2, 0))
            n = np.array([-(b - a)[1], (b - a)[0]]) / d
            for c in (mid + h * n, mid - h * n):
                k = (np.abs(np.linalg.norm(P - c, axis=1) - RING_R) < tol) & ((P - c)[:, 0] > -0.3 * RING_R)
                if best is None or k.sum() > best[0]:
                    best = (k.sum(), c, k)
        if best is None or best[0] < min_in:
            break
        c, k = best[1], best[2]
        for _ in range(3):
            v = P[k] - c
            c = c + np.mean(v - RING_R * v / np.linalg.norm(v, axis=1, keepdims=True), 0)
        out.append(dict(c=c, r=RING_R, n=int(k.sum()), in_reach=bool(np.linalg.norm(c) <= REACH_M)))
        P = P[np.linalg.norm(P - c, axis=1) > RING_R + 0.006]
    return out


def plan(rings, pref_xy, q_now=None, exclude=()):
    """Ring nearest pref_xy; grip on its wall on the side facing the robot base."""
    cand = [(i, r) for i, r in enumerate(rings) if i not in exclude and r.get("in_reach", True)]
    if not cand:
        return None
    i, r = min(cand, key=lambda t: np.linalg.norm(t[1]["c"] - pref_xy))
    base_dir = -r["c"] / np.linalg.norm(r["c"])                   # from the ring centre toward the robot base
    best = None
    for da in (0, 15, -15, 30, -30, 45, -45):                    # grip on the base side; move around the ring if the
        c_, s_ = np.cos(np.radians(da)), np.sin(np.radians(da))  # wrist cannot turn far enough for that spot
        radial = np.array([c_ * base_dir[0] - s_ * base_dir[1], s_ * base_dir[0] + c_ * base_dir[1]])
        g = r["c"] + GRIP_R * radial
        tangent = np.array([-radial[1], radial[0]])               # claw x axis along the wall: jaws close across it
        seed = min(SEEDS, key=lambda s: np.linalg.norm(s[0] - g))[1] if SEEDS else (q_now or [0] * 5)
        z0 = K.contact_z(g) + CONTACT_DZ_M
        d = TG.poses("O", g, tangent, seed, z0)
        out = dict(index=i, x=r, leg=tangent, centre=r["c"] + (d["point"] - g), **d)   # the ring moves with the grasp shift
        if d["roll_err_deg"] <= 5.0 and d["tip_err_mm"] <= 3.0:
            return out
        if best is None or (d["roll_err_deg"], d["tip_err_mm"]) < (best["roll_err_deg"], best["tip_err_mm"]):
            best = out
    return best


def release_offset(p, taught_q):
    """The held ring's centre is beside the fingertips. Keep that offset fixed in the claw frame (from the grasp pose) and
    return the fingertip shift that puts the ring centre on the cell centre at the taught release pose."""
    Tg = K.fk(p["q_pre"][:5])
    v_local = Tg[:3, :3].T @ np.r_[p["centre"] - Tg[:2, 3], 0.0]
    v_rel = K.fk(taught_q[:5])[:3, :3] @ v_local
    return -v_rel[:2] + DROP_SHIFT_M


def overlay(bgr, rings, p=None, path=None):
    im = bgr.copy()
    cv2.polylines(im, [ZONE_PX], True, (255, 255, 0), 1)
    Hi = np.linalg.inv(H)
    back = lambda xy: tuple(int(v) for v in cv2.perspectiveTransform(np.float32([[xy]]), Hi)[0, 0])
    for k, r in enumerate(rings):
        pts = [back(r["c"] + RING_R * np.array([np.cos(a), np.sin(a)])) for a in np.linspace(0, 2 * np.pi, 40)]
        cv2.polylines(im, [np.int32(pts)], True, (0, 255, 0), 1)
        cv2.putText(im, str(k), back(r["c"]), 0, 0.5, (0, 255, 0), 1)
    if p:
        cv2.circle(im, back(p["point"]), 5, (255, 0, 255), 2)
        rad = np.array([p["leg"][1], -p["leg"][0]])
        cv2.line(im, back(p["point"] - 0.012 * rad), back(p["point"] + 0.012 * rad), (255, 0, 255), 2)   # jaw closing line
    if path:
        cv2.imwrite(str(path), im)
    return im


if __name__ == "__main__":
    # offline check on the demos: distance and side of the person's grip vs the planned grip, and IK
    rows = []
    for f in sorted(glob.glob(str(DEMOS / "sample_*/sample.json"))):
        d = pathlib.Path(f).parent
        s = json.load(open(f))
        rings = detect(cv2.imread(str(d / "start_top.jpg")))
        pre = np.array(K.tip([s["pre"]["joints"][j] for j in J])[:2])
        if not rings:
            print(d.name, "no ring")
            continue
        r = min(rings, key=lambda r: np.linalg.norm(r["c"] - pre))
        p = plan([r], pre)
        rows.append((np.linalg.norm(p["point"] - pre) * 1000, p["tip_err_mm"]))
        print(f"{d.name}: {len(rings)} rings | person's grip {np.linalg.norm(pre - r['c']) * 1000:4.1f} mm from centre | "
              f"planned grip {rows[-1][0]:4.1f} mm from the person's | IK err {p['tip_err_mm']:.1f} mm, tilt {p['tilt_deg']:.0f}")
    a = np.array(rows)
    print(f"planned vs person's grip: median {np.median(a[:, 0]):.0f} mm (the person gripped anywhere on the wall; this is not an error)")
    if len(sys.argv) > 1:
        im = cv2.imread(sys.argv[1])
        rings = detect(im)
        p = plan(rings, PREFERRED_XY)
        overlay(im, rings, p, REPO / ".local-data/cam/top_grasp_o_overlay.jpg")
        print(f"{len(rings)} rings; wrote .local-data/cam/top_grasp_o_overlay.jpg")
