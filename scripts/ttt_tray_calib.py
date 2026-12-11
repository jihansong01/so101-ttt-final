"""Tray calibration for the top-camera grasp. CLEAR THE X TRAY FIRST.
The arm moves its closed fingertips to a grid of points over the whole tray, 5 mm above the table, and takes a top-camera
photo at each. Afterwards click the fingertips in each photo:
    .venv/bin/python scripts/ttt_click_tips.py tray          (then open http://localhost:8092)
Saves .local-data/tray_calib/pt_NN/{top.jpg, point.json}. ttt_top_grasp.py then fits its pixel -> table map on these
points together with the recorded grasp samples.
    .venv/bin/python scripts/ttt_tray_calib.py [--dry]       (--dry: plan and print the points, do not move)
    .venv/bin/python scripts/ttt_tray_calib.py o [--dry]     the O zone instead (clear the O box first);
                                                             photos to .local-data/o_calib, click with  ttt_click_tips.py o
"""
import json, pathlib, sys, time
import cv2
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ttt_kin as K
import ttt_top_grasp as TG
from ttt_pick_place import MAX_REL     # per-joint command caps strong enough for the stretched arm

REPO = pathlib.Path(__file__).resolve().parent.parent
ZONE = sys.argv[1].lower() if len(sys.argv) > 1 and sys.argv[1].lower() in ("o", "board") else "tray"
ZONE_O, ZONE_B = ZONE == "o", ZONE == "board"
OUT = REPO / {"o": ".local-data/o_calib2", "board": ".local-data/board_calib", "tray": ".local-data/tray_calib2"}[ZONE]
OLD = REPO / ".local-data/o_calib"            # first O-zone calibration: used only to aim the new grid
cfg = json.load(open(REPO / ".local-data/ttt-hardware.linux.json"))
KEYS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"]
HOVER_M, TOUCH_M = 0.040, 0.010            # 10 mm: margin for the sag at long reach
if ZONE_B:
    HOVER_M = 0.060              # the grid bars stand above the table: come down only inside the cells
    TOUCH_M = 0.010              # extra margin: the far rows are at full stretch
START = json.load(open(REPO / "config/start_pose.json"))["start_pose"]


TRAY_INNER_PX = np.float32([[82, 88], [224, 86], [186, 204], [6, 205]])   # inside of the tray border (TL, TR, BR, BL)
O_INNER_PX = np.float32([[424, 89], [604, 88], [636, 192], [458, 198]])   # inside of the red O-box outline (TL, TR, BR, BL)


def board_map():
    """Rough pixel -> table map for the O zone (no calibration there yet): board grid clicks + the taught cell poses."""
    pts = json.load(open(REPO / ".local-data/board_cells.json"))["center_cell_corners_tl_tr_bl_br"]
    hg = cv2.getPerspectiveTransform(np.float32(pts), np.float32([[1, 1], [2, 1], [1, 2], [2, 2]]))
    cp = json.load(open(REPO / ".local-data/cell_poses.json"))["top_camera_cell"]
    G, XY = [], []
    for n in range(1, 10):
        r, c = divmod(n - 1, 3)
        G.append([c + .5, r + .5, 1])
        XY.append(K.tip([cp[str(n)][k] for k in KEYS])[:2])
    A = np.linalg.lstsq(np.array(G), np.array(XY), rcond=None)[0]

    def f(px):
        g = cv2.perspectiveTransform(np.float32(px).reshape(-1, 1, 2), hg).reshape(-1, 2)
        return np.c_[g, np.ones(len(g))] @ A
    return f


BASE_COL_PX = float(cv2.perspectiveTransform(np.float32([[[0, 0]]]), np.linalg.inv(TG.H))[0, 0, 0])  # robot base column


def mirror_map(px):
    """Rough guess for the O zone (not calibrated yet): it lies about mirror-symmetric to the X tray across the robot's
    centre line, so mirror the pixel to the tray side, use the tray map, and mirror the table y back."""
    px = np.float32(px).reshape(-1, 2).copy()
    px[:, 0] = 2 * BASE_COL_PX - px[:, 0]
    xy = TG.to_table(px)
    xy[:, 1] = -xy[:, 1]
    return xy


def pass_map():
    """Pixel -> table map fitted on the points already clicked in this zone (a second pass retargets with it)."""
    src = OLD if ZONE_O else OUT
    f = src / "clicks.json"
    if not f.exists():
        return None
    px, xy = [], []
    for n, p in json.load(open(f)).items():
        if p and (src / n / "point.json").exists():
            px.append(p)
            xy.append(json.load(open(src / n / "point.json"))["tip_xyz_m"][:2])
    if len(px) < 6:
        return None
    h = cv2.findHomography(np.float32(px), np.float32(xy), 0)[0]
    return lambda q: TG.to_table(q, h)


def sight_dir(to_table, px):
    """Table direction of the camera's line of sight at pixel px (image 'down' mapped onto the table)."""
    a, b = to_table(np.float32([px]))[0], to_table(np.float32([[px[0], px[1] + 20]]))[0]
    d = b - a
    return d / (np.linalg.norm(d) + 1e-9)


def seeds():
    if not (ZONE_O or ZONE_B):
        return TG.SEEDS
    if ZONE_B:
        cp = json.load(open(REPO / ".local-data/cell_poses.json"))["top_camera_cell"]
        return [(np.array(K.tip([cp[str(n)][k] for k in KEYS])[:2]), [cp[str(n)][k] for k in KEYS]) for n in range(1, 10)]
    cp = json.load(open(REPO / ".local-data/cell_poses.json"))["top_camera_cell"]
    return [(np.array(K.tip([cp[str(n)][k] for k in KEYS])[:2]), [cp[str(n)][k] for k in KEYS]) for n in (3, 6, 9)]


def board_points():
    """Two points inside each of the 9 cells (from the board clicks), well clear of the bars, mapped with the taught poses."""
    import ttt_board
    cells = ttt_board.load_cells()
    f = board_map()
    px = []
    for q in cells:
        c = q.mean(0)
        for corner in (q[0], q[2]):                      # toward the cell's top-left and bottom-right corners
            px.append(c + 0.28 * (corner - c))
    px = np.float32(px)
    xy = [f(np.float32([p]))[0] for p in px]
    return xy, list(px), [np.array([1.0, 0.0])] * len(px)


def grid_points(n=5, margin=0.08):
    if ZONE_B:
        return board_points()
    """n x n grid inside the tray border, laid out in the IMAGE (the table map is not trusted away from the old samples),
    then mapped to the table. The arm lands near each point; the true position is what gets recorded and clicked."""
    tl, tr, br, bl = O_INNER_PX if ZONE_O else TRAY_INNER_PX
    to_table = (pass_map() or mirror_map) if ZONE_O else TG.to_table
    pts = []
    for a in np.linspace(margin, 1 - margin, n):
        for b in np.linspace(margin, 1 - margin, n):
            top, bot = tl + (tr - tl) * a, bl + (br - bl) * a
            q = top + (bot - top) * b
            if ZONE_O or not (q[0] < 70 and q[1] > 175):   # the black C-shaped holder covers the X tray's bottom-left corner
                pts.append(q)
    return [to_table(np.float32([q]))[0] for q in pts], pts, [sight_dir(to_table, q) for q in pts]


def _flip(q, p, z):
    """Same fingertip point with the wrist turned 180 deg (the wrist camera on the other side), or None."""
    r = q[4] - 180 if q[4] > 0 else q[4] + 180
    if not K.ROLL_LIM[0] <= r <= K.ROLL_LIM[1]:
        return None                                   # the wrist cannot turn that far (travel -75 .. +85 deg)
    sol, e, _ = K.ik_down(list(q[:4]) + [r], np.r_[p, z], tilt_weight=0.0)
    return (list(sol[:4]) + [r]) if e < 0.003 else None


def plan():
    """(target, hover pose, touch pose, tilt, tag) per photo: two photos per point (a, and b = wrist turned 180 deg)."""
    out = []
    xy, _, sight = grid_points()
    for p, d in zip(xy, sight):
        seed = min(seeds(), key=lambda s: np.linalg.norm(s[0] - p))[1]
        if ZONE_B:      # keep the taught cell pose's claw angle and roll (the far rows need the claw tilted to reach)
            q_t, e1, t1 = K.ik_down(seed, np.r_[p, K.contact_z(p) + TOUCH_M], tilt_weight=0.0)
            q_h, e2, _ = K.ik_down(q_t, np.r_[p, K.contact_z(p) + HOVER_M], tilt_weight=0.0)
            q_t, q_h = list(q_t[:4]) + [seed[4]], list(q_h[:4]) + [seed[4]]
            if max(e1, e2) < 0.003:
                out.append((p, q_h, q_t, t1, ""))
            continue
        # claw x axis along the line of sight: the jaws close across it, so the fingers sit side by side in the view
        q_t, e1, _, t1 = TG.solve(p, d, seed, K.contact_z(p) + TOUCH_M)
        q_h, e2, _, _ = TG.solve(p, d, q_t, K.contact_z(p) + HOVER_M)
        if max(e1, e2) >= 0.003:
            continue
        out.append((p, list(q_h), list(q_t), t1, "a"))
        fh, ft = _flip(q_h, p, K.contact_z(p) + HOVER_M), _flip(q_t, p, K.contact_z(p) + TOUCH_M)
        if fh and ft:
            out.append((p, fh, ft, K.tilt_deg(ft), "b"))
    return out


P = plan()
FIRST = len(list(OUT.glob("pt_*"))) if OUT.exists() else 0      # keep earlier passes; number new points after them
print(f"{len(P)} reachable points over the tray (table xy, mm):")
for i, (p, _, _, t, tag) in enumerate(P):
    print(f"  {i:2d}{tag}: ({p[0] * 1000:4.0f}, {p[1] * 1000:4.0f})  tilt {t:.0f} deg")
if "--dry" in sys.argv:
    sys.exit()
if input(f"Is the {'O box' if ZONE_O else 'BOARD (all 9 cells)' if ZONE_B else 'X tray'} EMPTY and the arm area clear? Type GO: ").strip() != "GO":
    sys.exit("Cancelled; nothing moved.")

import ttt_camera_wake
from lerobot.robots.so_follower import SOFollower, SOFollowerRobotConfig
print("Camera brightness after wake-up:", ttt_camera_wake.wake_all([cfg["top_camera"]]))
cap = cv2.VideoCapture(str(pathlib.Path(cfg["top_camera"]).resolve()))
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 3)
robot = SOFollower(SOFollowerRobotConfig(
    port=cfg["robot_port"], id=cfg["robot_id"], max_relative_target=MAX_REL,
    calibration_dir=REPO / cfg["calibration_dir"], disable_torque_on_disconnect=True))
robot.connect(calibrate=False)


def read():
    o = robot.get_observation()
    return {k: float(o[k + ".pos"]) for k in KEYS + ["gripper"]}


def move(goal5, grip=None, speed=20.0, hz=30, min_s=0.6):
    cur = read()
    goal = dict(zip(KEYS, goal5))
    g0, g1 = cur["gripper"], cur["gripper"] if grip is None else grip
    steps = max(int(max(max(abs(goal[k] - cur[k]) for k in KEYS) / speed, min_s) * hz), 1)
    for i in range(1, steps + 1):
        r = i / steps
        r = r * r * (3 - 2 * r)
        a = {k + ".pos": cur[k] * (1 - r) + goal[k] * r for k in KEYS}
        a["gripper.pos"] = g0 * (1 - r) + g1 * r
        robot.send_action(a)
        time.sleep(1 / hz)
    t_end = time.time() + 2.0                          # wait for the (loaded) shoulder to catch up before going on
    while time.time() < t_end and max(abs(read()[k] - goal[k]) for k in KEYS) > 2.5:
        time.sleep(0.05)


def frame():
    for _ in range(6):
        cap.read()
    ok, f = cap.read()
    return f if ok else None


rest = read()
try:
    print("Moving to the start pose...")
    move(START[:5], grip=3.0, speed=15.0)
    OUT.mkdir(parents=True, exist_ok=True)
    for i, (p, q_h, q_t, _, tag) in enumerate(P):
        move(q_h, grip=3.0)
        move(q_t, speed=8.0)
        time.sleep(1.0)
        st = read()
        q = [st[k] for k in KEYS]
        tip = K.tip(q)
        f = frame()
        d = OUT / f"pt_{i + FIRST:02d}{tag}"
        d.mkdir(exist_ok=True)
        if f is not None:
            cv2.imwrite(str(d / "top.jpg"), f)
        json.dump({"target_xy_m": [float(v) for v in p], "joints": st, "tip_xyz_m": [float(v) for v in tip]},
                  open(d / "point.json", "w"), indent=1)
        print(f"  point {i:2d}: tip ({tip[0] * 1000:4.0f}, {tip[1] * 1000:4.0f}) mm, "
              f"{(tip[2] - K.CONTACT_Z) * 1000:+.0f} mm over contact{'' if f is not None else '  (NO CAMERA FRAME)'}")
        move(q_h)
    print("Done. Returning to the start pose, then the rest pose.")
finally:
    move(START[:5], speed=15.0)
    move([rest[k] for k in KEYS], speed=15.0)
    robot.disconnect()
    cap.release()
print(f"Now click the fingertips:  .venv/bin/python scripts/ttt_click_tips.py {ZONE}   (http://localhost:8092)")
