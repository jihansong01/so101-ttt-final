"""Policy-free pick and place: the top camera finds the pieces, the arm grasps one and drops it into a board cell.
No policy server is needed.

    .venv/bin/python scripts/ttt_pick_place.py X 2          piece X into TOP-CAMERA cell 2 (1 = top-left ... 9 = bottom-right)
    .venv/bin/python scripts/ttt_pick_place.py X-8          same, in the policy's move naming (policy cell N = top-camera cell 10-N)

Flow: start pose -> find the pieces and read the board -> grasp (up to 3 tries, re-detecting from the start pose before each
retry) -> carry at 12 cm -> above the cell -> drop from 3.5 cm -> start pose -> verify the board -> rest pose, torque off.
Results go to .local-data/move_results.csv and .local-data/grasp_results.csv; photos to .local-data/cam/pp/.
Also importable: ArmIO and pick_and_place() are used by the game loop.
"""
import json, os, pathlib, sys, threading, time
from collections import Counter
import cv2
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ttt_kin as K
import ttt_board
import ttt_top_grasp as TG

REPO = pathlib.Path(__file__).resolve().parent.parent
CFG = json.load(open(REPO / ".local-data/ttt-hardware.linux.json"))
KEYS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"]
START = json.load(open(REPO / "config/start_pose.json"))["start_pose"]
SNAP = REPO / ".local-data/cam/pp"
NEAR_ROW_DZ_M = 0.0         # per-row compensation: no longer needed, the drop height is over the table height by reach
CARRY_Z_M, PLACE_ABOVE_M, PLACE_Z_M = 0.120, 0.100, 0.030   # X release 3 cm over the table (by reach; at the board the
# fingertips touched while the arm read +2..+9 mm, board calibration 2026-12-09, so the real drop is about 5 cm)
RISE_MIN_M = 0.120          # measured fingertip height required after the rise before moving to the ready pose
RISE_Z_M, RISE_MAX_DEG = 0.200, 45.0   # after a release: tilt the shoulder back until the fingertips are 20 cm up (max 45 deg)
TRIES = 3
from collections import Counter as _Counter
STATS = _Counter()           # event counters for test runs (ttt_selfplay.py); counting only, no effect on behaviour


def stat(key, n=1):
    STATS[key] += n
# per-command cap on (target - present position). The servo's push grows with that gap: a 5 deg cap leaves the shoulder too
# weak to lift the stretched arm (it stalled, joint log 2026-12-09 16:23). The moves themselves are smooth and speed-limited.
MAX_REL = {"shoulder_pan": 10.0, "shoulder_lift": 25.0, "elbow_flex": 20.0, "wrist_flex": 15.0, "wrist_roll": 15.0,
           "gripper": 15.0}
TRACK_TOL_DEG, TRACK_WAIT_S = 2.5, 2.0
MAX_DPS = 40.0


def piece_module(kind):
    if kind == "X":
        return TG
    import ttt_top_grasp_o as TGO          # built after the O-zone calibration
    return TGO


class ArmIO:
    """The arm and the top camera. Torque stays on until close(), which is only called at the rest pose."""

    def __init__(self):
        import ttt_camera_wake
        from lerobot.robots.so_follower import SOFollower, SOFollowerRobotConfig
        print("Camera brightness after wake-up:", ttt_camera_wake.wake_all([CFG["top_camera"], CFG["wrist_camera"]]))
        self.cap = self._open(CFG["top_camera"])
        self.wcap = self._open(CFG["wrist_camera"])
        self._frame, self._wframe, self._run = None, None, True
        threading.Thread(target=self._grab, daemon=True).start()
        threading.Thread(target=self._grab_wrist, daemon=True).start()
        self.robot = SOFollower(SOFollowerRobotConfig(
            port=CFG["robot_port"], id=CFG["robot_id"], max_relative_target=MAX_REL,
            calibration_dir=REPO / CFG["calibration_dir"], disable_torque_on_disconnect=True))
        for attempt in range(1, 4):                       # a single dropped servo reply must not end the run
            try:
                self.robot.connect(calibrate=False)
                break
            except ConnectionError as e:
                print(f"  arm connection attempt {attempt} failed ({e}); retrying" if attempt < 3 else "  arm connection failed 3 times")
                try:
                    self.robot.bus.disconnect(disable_torque=False)   # free the port, leave the torque as it is
                except Exception:
                    pass
                if attempt == 3:
                    self._run = False
                    raise
                time.sleep(1.0)
        self.rest = self.read()

    @staticmethod
    def _open(path):
        cap = cv2.VideoCapture(str(pathlib.Path(path).resolve()), cv2.CAP_V4L2)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 3)
        return cap

    def _grab_wrist(self):
        while self._run:
            ok, f = self.wcap.read()
            if ok:
                self._wframe = f

    def wrist(self, wait=0.35):
        time.sleep(wait)                    # a frame taken after the claw has settled
        return None if self._wframe is None else self._wframe.copy()

    def _grab(self):
        while self._run:
            ok, f = self.cap.read()
            if ok:
                self._frame = f

    def top(self, wait=0.4):
        time.sleep(wait)                    # a frame taken after the arm has settled
        return None if self._frame is None else self._frame.copy()

    def read(self):
        o = self.robot.get_observation()
        return {k: float(o[k + ".pos"]) for k in KEYS + ["gripper"]}

    def q(self):
        st = self.read()
        return [st[k] for k in KEYS]

    def move(self, goal5, grip=None, seconds=1.0, hz=30):
        """Eased joint move; no joint faster than MAX_DPS. grip=None keeps the gripper command."""
        cur = self.read()
        cmd = getattr(self, "_cmd", None)
        # continue from the LAST COMMAND, not the measured pose: at full stretch the arm sags below its command, and
        # restarting from the sagged reading makes every move first jump down (jerky up-and-down on small steps)
        if cmd is not None and max(abs(cmd[k] - cur[k]) for k in KEYS) < 10.0:
            cur = dict(cur, **cmd)
        goal = dict(zip(KEYS, goal5))
        g0 = cur["gripper"] if not hasattr(self, "_grip") else self._grip
        g1 = g0 if grip is None else grip
        self._grip = g1
        seconds = max(seconds, max(abs(goal[k] - cur[k]) for k in KEYS) / MAX_DPS)
        n = max(int(seconds * hz), 1)
        for i in range(1, n + 1):
            r = i / n
            r = r * r * (3 - 2 * r)
            a = {k + ".pos": cur[k] * (1 - r) + goal[k] * r for k in KEYS}
            a["gripper.pos"] = g0 * (1 - r) + g1 * r
            self.robot.send_action(a)
            if i % 3 == 0 or i == n:                          # trajectory log: commanded vs measured
                self.log_row(a)
            time.sleep(1 / hz)
        self._cmd = dict(goal)
        self.wait_tracking(goal)

    def move_z(self, q_plan, z_target, grip=None, seconds=1.0, tol=0.0015, max_down=0.003):
        """Move to q_plan, then correct for sag: the servos stop short under the arm's weight at long reach, so the
        measured fingertips sit lower than planned. Re-command (up to 2 times) so the MEASURED tip height is z_target.
        Downward corrections are capped at max_down (near the table we never push further than that)."""
        self.move(q_plan, grip, seconds)
        xy = K.tip(q_plan[:5])[:2]
        cmd_z = z_target
        for _ in range(2):
            z = K.tip(self.q())[2]
            err = z_target - z
            if abs(err) <= tol:
                break
            cmd_z = float(np.clip(cmd_z + err, z_target - max_down, z_target + 0.03))
            q, e, _ = K.ik_down(q_plan[:5], np.r_[xy, cmd_z], tilt_weight=0.0)
            if e > 0.003:
                break
            self.move(list(q[:4]) + [q_plan[4]], None, 0.5)
        return (K.tip(self.q())[2] - z_target) * 1000

    phase = "start"

    def torque(self, on):
        """Torque on/off motor by motor with retries; before switching ON, the current pose is written as the goal."""
        bus = self.robot.bus
        if on:
            st = self.read()
            self.robot.send_action({k + ".pos": st[k] for k in KEYS + ["gripper"]})
            self._grip, self._cmd = st["gripper"], {k: st[k] for k in KEYS}
        for name in bus.motors:
            for attempt in range(5):
                try:
                    (bus.enable_torque if on else bus.disable_torque)(name)
                    break
                except Exception:
                    time.sleep(0.2)
                    if attempt == 4:
                        raise

    def wait_tracking(self, goal, tol=TRACK_TOL_DEG, timeout=TRACK_WAIT_S):
        """Wait until the MEASURED arm joints are within tol of goal (or timeout), so the next move never starts while a
        joint (usually the loaded shoulder) is still lagging behind."""
        t_end = time.time() + timeout
        while True:
            m = self.read()
            lag = max(abs(m[k] - goal[k]) for k in KEYS)
            if lag <= tol or time.time() >= t_end:
                return lag
            time.sleep(0.05)

    def log_row(self, a):
        try:
            m = self.read()
        except Exception:
            return
        if not hasattr(self, "_rows"):
            self._rows, self._t0 = [], time.time()
        self._rows.append([f"{time.time() - self._t0:.2f}", self.phase] + [f"{a[k + '.pos']:.1f}" for k in KEYS + ["gripper"]]
                          + [f"{m[k]:.1f}" for k in KEYS + ["gripper"]]
                          + [f"{(K.tip([m[k] for k in KEYS])[2] - K.CONTACT_Z) * 1000:.0f}"])

    def save_log(self, path):
        if getattr(self, "_rows", None):
            hdr = ["t", "phase"] + [f"cmd_{k}" for k in KEYS + ["gripper"]] + [f"meas_{k}" for k in KEYS + ["gripper"]] + ["meas_tip_mm"]
            with open(path, "w") as f:
                f.write(",".join(hdr) + "\n" + "\n".join(",".join(r) for r in self._rows) + "\n")
            self._rows = []

    def rise_then_ready(self):
        """After a release: first RISE by tilting the shoulder back with the elbow and wrist held (the fingertips go up
        at 63-80 deg from horizontal, never down, to about 20 cm), then a normal move to the ready pose from up there."""
        q = np.array([self._cmd[k] for k in KEYS] if getattr(self, "_cmd", None) else self.q())
        q1 = q.copy()
        for d in np.arange(1.0, RISE_MAX_DEG + 1, 1.0):
            q1 = q.copy()
            q1[1] -= d                                         # shoulder_lift back = up
            if K.tip(list(q1))[2] - K.CONTACT_Z >= RISE_Z_M:
                break
        self.phase = "rise"
        for attempt in range(2):
            self.move(list(q1), None, 1.5)
            z = K.tip(self.q())[2] - K.CONTACT_Z
            if z >= RISE_MIN_M:
                break
            print(f"  rise: fingertips only {z * 1000:.0f} mm up; trying again")
        if z < RISE_MIN_M:
            print(f"  rise: still only {z * 1000:.0f} mm up. The arm is holding still so it does not drag the board.")
            input("  Move the board clear if needed, then press Enter to go to the ready pose: ")
        self.phase = "to_ready"
        self.home()

    def home(self, grip=None):
        self.move(START[:5], grip, 2.0)

    def close(self):
        """Back to the start pose, then the rest pose; torque off only there."""
        try:
            self.home()
            self.move([self.rest[k] for k in KEYS], None, 2.5)
        finally:
            self.robot.disconnect()
            self._run = False
            self.cap.release()
            if getattr(self, "wcap", None) is not None:
                self.wcap.release()


def board_string(frame, cells, n=8, io=None):
    reads = []
    for _ in range(n):
        f = frame if io is None else io.top(0.1)
        if f is not None:
            reads.append("".join(sym for sym, _ in ttt_board.read_board(f, cells)))
    return Counter(reads).most_common(1)[0][0] if reads else None


def log_csv(name, row):
    try:
        with open(REPO / ".local-data" / name, "a") as f:
            f.write(",".join(str(v) for v in row) + "\n")
    except OSError as e:
        print("could not log:", e)


def reachable_plan(M, xs, q_now):
    """Plan for the preferred piece that the arm can actually reach (skips unreachable ones)."""
    excl = set()
    while True:
        p = M.plan(xs, M.PREFERRED_XY, q_now, exclude=excl)
        if p is None or p["tip_err_mm"] <= 3.0:
            return p
        excl.add(p["index"])


def pieces_in_reach(io, kind):
    """(pieces seen, pieces the arm can reach, layout signature on a 1 cm grid) from one top frame."""
    M = piece_module(kind)
    xs = M.detect(io.top(0.1))
    n_ok = 0
    for x in xs:
        p = M.plan([x], M.PREFERRED_XY, START[:5])
        n_ok += p is not None and p["tip_err_mm"] <= 3.0
    sig = sorted((round(x["c"][0] * 100), round(x["c"][1] * 100)) for x in xs)
    return len(xs), n_ok, sig


def reach_report(io, kind):
    """(pieces seen, pieces reachable, [reason per unreachable piece]) and a picture .local-data/cam/reach_view.jpg
    (reachable pieces green, unreachable red)."""
    M = piece_module(kind)
    frame = io.top(0.3)
    xs = M.detect(frame) if frame is not None else []
    im = frame.copy() if frame is not None else None
    ok, why = 0, []
    for x in xs:
        p = M.plan([x], M.PREFERRED_XY, START[:5])
        good = p is not None and p["tip_err_mm"] <= 3.0
        ok += good
        if not good:
            q = p["q_pre"] if p else None
            r = np.hypot(*x["c"]) * 1000
            if q is not None and abs(q[0]) >= K.LIMITS_DEG["shoulder_pan"] - 0.5:
                why.append(f"the {kind} at {r:.0f} mm from the base is too close to the robot's side (base turning stop)")
            elif q is not None and q[2] <= K.LIMITS_LO_DEG.get("elbow_flex", -95) + 0.5:
                why.append(f"the {kind} at {r:.0f} mm from the base is too far away (elbow stop)")
            else:
                why.append(f"the {kind} at {r:.0f} mm from the base cannot be reached")
        if im is not None:
            px = x.get("px")
            if px is None:
                px = cv2.perspectiveTransform(np.float32([[x["c"]]]), np.linalg.inv(M.H))[0, 0]
            cv2.circle(im, (int(px[0]), int(px[1])), 14, (0, 200, 0) if good else (0, 0, 255), 3)
    if im is not None:
        cv2.imwrite(str(REPO / ".local-data/cam/reach_view.jpg"), im)
    return len(xs), ok, why


def drop_z(cell, M):
    """Release height over the table estimate for top-camera cell 1..9. The row nearest the robot (cells 1-3) dropped
    about 2 cm higher than the far row (7-9) at the same commanded height, so the nearer rows are commanded lower."""
    row = (cell - 1) // 3                                       # 0 = nearest the robot, 2 = farthest
    return getattr(M, "PLACE_Z_M", PLACE_Z_M) + NEAR_ROW_DZ_M * (2 - row) / 2


def coarse_replan(io, p, M, tag, t):
    """Look at the planned X from COARSE_Z_M with the calibrated wrist camera; re-plan the grasp on what it sees."""
    if os.environ.get("TTT_WRIST", "1") == "0":            # TTT_WRIST=0: top-camera plan only (no wrist steps)
        return p
    import ttt_wrist_leg as WL
    H, _ = WL.load_cal()
    if H is None:
        return p
    zone = TG_ZONE_XY()
    x = WL.coarse_look(io, p["x"], p["q_above"][4], zone, snap=SNAP / f"{tag}_wrist_{t}")
    if x is None:
        return p
    p2 = M.plan([x], M.PREFERRED_XY, io.q())
    if p2 is None or p2["tip_err_mm"] > 3.0:
        print("  wrist coarse: re-planned grasp is out of reach; keeping the top-camera plan")
        return p
    stat("wrist_coarse_replans")
    p2["index"] = p["index"]
    print(f"  wrist coarse: grasp point moved {np.linalg.norm(p2['point'] - p['point']) * 1000:.0f} mm, "
          f"wrist {((p2['q_pre'][4] - p['q_pre'][4] + 90) % 180) - 90:+.0f} deg")
    return p2


def TG_ZONE_XY():
    import ttt_top_grasp as TGm
    return TGm.to_table(TGm.TRAY_PX.astype(np.float32))


def wrist_align(io, p, tag, t):
    """Hover with the fingertips at WL.HOVER_M, line up on the leg with the wrist camera, and return the plan with its
    grasp/lift poses moved to the aligned position. Unchanged plan if there is no reference or the leg is not seen."""
    if os.environ.get("TTT_WRIST", "1") == "0":            # TTT_WRIST=0: top-camera plan only (no wrist steps)
        return p
    import ttt_wrist_leg as WL
    ref = WL.load_ref()
    if ref is None:
        return p
    z_h = K.contact_z(p["point"]) + WL.HOVER_M
    q_h, e, _ = K.ik_down(p["q_pre"], np.r_[p["point"], z_h], tilt_weight=0.0)
    if e > 0.003:
        return p
    q_h = list(q_h[:4]) + [p["q_pre"][4]]
    io.move_z(q_h, z_h, None, 1.0)
    q_al = WL.align(io, q_h, {k: v for k, v in ref.items() if k != "hub"}, snap=SNAP / f"{tag}_wrist_{t}")   # fine stage only
    if q_al is None:
        return p
    xy, roll = K.tip(q_al)[:2], q_al[4]
    out = dict(p)
    zc = K.contact_z(xy)
    for key, z in (("q_pre", zc + getattr(piece_module("X"), "CONTACT_DZ_M", -0.002)), ("q_lift", zc + 0.030)):
        sol, e, _ = K.ik_down(q_al, np.r_[xy, z], tilt_weight=0.0)
        out[key] = list(sol[:4]) + [roll]
    shift = np.linalg.norm(xy - p["point"]) * 1000
    print(f"  wrist: aligned, moved {shift:.0f} mm and {roll - p['q_pre'][4]:+.0f} deg from the top-camera plan")
    out["point"] = xy
    return out


def grasp(io, kind, M, tag):
    """Up to TRIES tries. Returns True if a piece is held (arm left at the lift pose)."""
    lo, hi = getattr(M, "HOLD_RANGE", (4.0, 9.5))
    for t in range(1, TRIES + 1):
        io.home(M.OPEN_JAW if t > 1 else None)
        frame = io.top(0.6)
        xs = M.detect(frame)
        if not xs:
            print(f"  try {t}: no {kind} found in its zone")
            stat("no_piece_seen")
            return "none"
        p = reachable_plan(M, xs, io.q())
        SNAP.mkdir(parents=True, exist_ok=True)
        M.overlay(frame, xs, p, SNAP / f"{tag}_plan_{t}.jpg")
        cv2.imwrite(str(SNAP / f"{tag}_raw_{t}.jpg"), frame)
        if p is None:
            print(f"  try {t}: {len(xs)} {kind} seen, none within reach")
            stat("seen_out_of_reach")
            return "none"
        print(f"  try {t}: {kind}{p['index']} at {np.round(p['point'] * 1000)} mm, roll {p['q_pre'][4]:.0f}, tilt {p['tilt_deg']:.0f} deg")
        io.move(K.raise_to(p["q_above"], K.CONTACT_Z + CARRY_Z_M), M.OPEN_JAW, 2.0)   # over the zone high up
        if kind == "X":
            p = coarse_replan(io, p, M, tag, t)                # wrist look from 9.5 cm: the X's true position and legs
        io.move(p["q_above"], None, 1.2)
        if kind == "X":
            p = wrist_align(io, p, tag, t)                    # final alignment with the wrist camera, if referenced
        dz = io.move_z(p["q_pre"], K.contact_z(p["point"]) + M.CONTACT_DZ_M, None, 2.0)   # slow descent, sag-corrected
        print(f"  try {t}: fingertips {dz:+.1f} mm from the planned grasp height")
        if kind == "X" and os.environ.get("TTT_WRIST", "1") != "0":
            import ttt_wrist_leg as WL
            z_g = K.contact_z(p["point"]) + M.CONTACT_DZ_M
            q_fin = WL.final_check(io, p["q_pre"], z_g, snap=SNAP / f"{tag}_wrist_{t}")
            if q_fin is not p["q_pre"]:
                p = dict(p, q_pre=q_fin, point=K.tip(q_fin)[:2])
                sol, e, _ = K.ik_down(q_fin, np.r_[p["point"], z_g + M.LIFT_M], tilt_weight=0.0)
                p["q_lift"] = list(sol[:4]) + [q_fin[4]]
        time.sleep(0.3)
        io.move(p["q_pre"], 1.0, 0.8)                         # close (squeeze)
        time.sleep(0.5)
        g_closed = io.read()["gripper"]
        io.move(p["q_lift"], None, 1.2)
        time.sleep(0.4)
        g = io.read()["gripper"]
        held = lo <= g <= hi
        stat("grasp_tries")
        stat("grasp_held" if held else "grasp_failed")
        if held and t == 1:
            stat("first_try_held")
        print(f"  try {t}: jaw {g_closed:.1f} closed, {g:.1f} after lift -> {'HOLDING' if held else 'not holding'}")
        log_csv("grasp_results.csv", [time.strftime("%Y-%m-%d %H:%M:%S"), tag, f"try{t}", f"{kind}{p['index']}",
                                      f"{p['point'][0] * 1000:.0f}", f"{p['point'][1] * 1000:.0f}", f"{p['q_pre'][4]:.0f}",
                                      f"{g_closed:.1f}", f"{g:.1f}", "held" if held else "missed"])
        if held:
            GRASPED.update(plan=p)
            return "held"
        # nothing in the claw: no need to set anything down. The next try starts from the ready pose (claw opened there).
    return "missed"


GRASPED = {}


def place(io, cell, M):
    """Carry the held piece to top-camera cell 1..9 and drop it in. Returns False if it was dropped on the way."""
    poses = json.load(open(REPO / ".local-data/cell_poses.json"))
    taught = [poses["top_camera_cell"][str(cell)][k] for k in KEYS]
    xy = np.array(K.tip(taught)[:2])
    tf = REPO / ".local-data/cell_targets.json"                # calibrated cell centres (ttt_cell_targets.py), if made
    if tf.exists():
        t = json.load(open(tf))
        if t.get("board_cells") == json.load(open(REPO / ".local-data/board_cells.json")):
            xy = np.array(t["cell_xy_m"][str(cell)])
        else:
            print("  note: board clicks changed since the cell targets were made; using the taught pose")
    off = getattr(M, "release_offset", None)                  # O: the ring hangs beside the claw; shift so its centre is on the cell
    if off is not None:
        xy = xy + off(GRASPED["plan"], taught)
    zc = K.contact_z(xy)                                      # table height at this reach (powered arm)
    z_rel = drop_z(cell, M)                                   # release height over the table, per piece
    q_rel, e1, _ = K.ik_down(taught, np.r_[xy, zc + z_rel], tilt_weight=0.0)
    q_abv, e2, _ = K.ik_down(taught, np.r_[xy, zc + PLACE_ABOVE_M], tilt_weight=0.0)
    if max(e1, e2) > 0.003:
        print(f"  cannot reach cell {cell} (IK error {max(e1, e2) * 1000:.0f} mm)")
        return False
    q_rel, q_abv = list(q_rel[:4]) + [taught[4]], list(q_abv[:4]) + [taught[4]]
    way = K.raise_to([poses["waypoint"][k] for k in KEYS], K.CONTACT_Z + CARRY_Z_M)
    lo, hi = getattr(M, "HOLD_RANGE", (4.0, 9.5))
    io.phase = "carry"
    io.move(K.raise_to(io.q(), K.CONTACT_Z + CARRY_Z_M), 1.0, 1.5)
    io.move(way, None, 2.0)
    g = io.read()["gripper"]
    if not lo <= g <= hi:
        print(f"  dropped on the way (jaw {g:.1f})")
        return False
    io.move(q_abv, None, 2.0)
    io.move_z(q_rel, zc + z_rel, None, 1.5)                  # release height, sag-corrected
    time.sleep(0.3)
    io.phase = "release"
    io.move(q_rel, M.OPEN_JAW, 0.4)                           # open and let it drop into the cell
    time.sleep(0.5)
    io.rise_then_ready()                                       # rise high first (shoulder), then to the ready pose
    return True


def pick_and_place(io, kind, cell, tag=None):
    """One move with an open ArmIO. Returns the result string."""
    M = piece_module(kind)
    tag = tag or f"{kind}-cell{cell}"
    cells = ttt_board.load_cells()
    io.home(5.0)
    before = board_string(None, cells, io=io) if cells is not None else None
    if before is not None and before[cell - 1] != ".":
        return "CELL_NOT_EMPTY"
    g = grasp(io, kind, M, tag)
    if g != "held":
        io.home()
        return "NO_PIECE_IN_REACH" if g == "none" else "GRASP_MISSED"
    io.phase = "place"
    ok = place(io, cell, M)
    io.save_log(SNAP / f"{tag}_joints.csv")
    print(f"  joint log: {SNAP / (tag + '_joints.csv')}")
    io.home()
    if not ok:
        return "DROPPED"
    if cells is None:
        return "PLACED_UNVERIFIED"
    after = board_string(None, cells, io=io)
    exp = before[:cell - 1] + kind + before[cell:]
    res = "PLACED" if after == exp else ("WRONG_CELL" if after != before else "NOT_SEEN")
    print(f"  board {after}, expected {exp} -> {res}")
    if res != "PLACED":
        cv2.imwrite(str(SNAP / f"{tag}_after.jpg"), io.top(0.1))
    return res


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) == 1 and len(a[0]) == 3 and a[0][1] == "-":
        kind, cell = a[0][0].upper(), 10 - int(a[0][2])
    elif len(a) == 2:
        kind, cell = a[0].upper(), int(a[1])
    else:
        sys.exit(__doc__)
    if kind not in "XO" or not 1 <= cell <= 9:
        sys.exit(__doc__)
    piece_module(kind)                                       # fail early if the O module is not built yet
    print(f"Move: {kind} into top-camera cell {cell}")
    if input("Arm area clear, pieces in their zones, target cell empty, power cut in reach? Type GO: ").strip() != "GO":
        sys.exit("Cancelled; nothing moved.")
    io = ArmIO()
    t0 = time.time()
    try:
        res = pick_and_place(io, kind, cell)
        while res in ("GRASP_MISSED", "NO_PIECE_IN_REACH"):
            a = input(f"  Pickup failed ({res}). Move the {kind} pieces to a better spot (spaced apart, in reach), then press "
                      f"Enter to try again, or type q to stop: ").strip().lower()
            if a == "q":
                break
            res = pick_and_place(io, kind, cell)
    except KeyboardInterrupt:
        res = "STOPPED_BY_USER"
    finally:
        io.close()
    print(f"RESULT: {res} ({time.time() - t0:.0f} s)")
    log_csv("move_results.csv", [time.strftime("%Y-%m-%d %H:%M:%S"), f"{kind}-cell{cell}", res, f"{time.time() - t0:.0f}s"])
