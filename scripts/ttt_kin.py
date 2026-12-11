"""SO-101 forward kinematics from the official URDF joint origins (so101_new_calib.urdf, TheRobotStudio/SO-ARM100).
Joint angles are the calibrated degrees LeRobot reports (pan, lift, elbow, wrist_flex, wrist_roll). Pure numpy.

fk(q_deg) -> 4x4 pose of the gripper frame (the point between the fingers) in the robot base frame (metres).
Frame notes: base_link z is up; the gripper frame's z axis points out of the fingertips ("approach" axis).
"""
import numpy as np


def _rot(rpy):
    r, p, y = rpy
    cr, sr, cp, sp, cy, sy = np.cos(r), np.sin(r), np.cos(p), np.sin(p), np.cos(y), np.sin(y)
    rx = np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]])
    ry = np.array([[cp, 0, sp], [0, 1, 0], [-sp, 0, cp]])
    rz = np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]])
    return rz @ ry @ rx


def _T(xyz, rpy):
    t = np.eye(4)
    t[:3, :3] = _rot(rpy)
    t[:3, 3] = xyz
    return t


def _rotz(q):
    c, s = np.cos(q), np.sin(q)
    t = np.eye(4)
    t[:2, :2] = [[c, -s], [s, c]]
    return t


# (joint name, origin xyz, origin rpy) in chain order, from the URDF
CHAIN = [
    ("shoulder_pan", (0.0388353, -8.97657e-09, 0.0624), (3.14159, 4.18253e-17, -3.14159)),
    ("shoulder_lift", (-0.0303992, -0.0182778, -0.0542), (-1.5708, -1.5708, 0)),
    ("elbow_flex", (-0.11257, -0.028, 1.73763e-16), (-3.63608e-16, 8.74301e-16, 1.5708)),
    ("wrist_flex", (-0.1349, 0.0052, 3.62355e-17), (4.02456e-15, 8.67362e-16, -1.5708)),
    ("wrist_roll", (5.55112e-17, -0.0611, 0.0181), (1.5708, 0.0486795, 3.14159)),
]
GRIPPER_FRAME = _T((-0.0079, -0.000218121, -0.0981274), (0, 3.14159, 0))
# measured fingertip point (between the fingertips) on this claw: fitted from calibration photo pairs taken with the
# wrist turned 180 deg (.local-data/tip_offset.json). The URDF point was about 8 mm / 4 mm off in the claw frame.
try:
    import json as _json, pathlib as _pl
    GRIPPER_FRAME[:3, 3] = _json.load(open(_pl.Path(__file__).resolve().parent.parent / ".local-data/tip_offset.json"))["gripper_frame_xyz_m"]
except (OSError, KeyError, ValueError):
    pass
JOINTS = [c[0] for c in CHAIN]


def fk(q_deg, signs=(1, 1, 1, 1, 1)):
    t = np.eye(4)
    for (name, xyz, rpy), q, s in zip(CHAIN, q_deg, signs):
        t = t @ _T(xyz, rpy) @ _rotz(np.radians(q) * s)
    return t @ GRIPPER_FRAME


def tip(q_deg, signs=(1, 1, 1, 1, 1)):
    return fk(q_deg, signs)[:3, 3]


# ---- inverse kinematics -------------------------------------------------------------------------
LIMITS_DEG = {"shoulder_pan": 105.0, "shoulder_lift": 95.0, "elbow_flex": 95.0, "wrist_flex": 95.0}
# measured on this arm: the elbow stops at about -72 deg (O-zone calibration, 2026-12-09); keep a margin
LIMITS_LO_DEG = {"elbow_flex": -70.0}
# joint travel from the arm's calibration file: the servos only go to +-(range_max - range_min)/2 ticks around the middle
# (measured stops match: shoulder_pan -75.5..+75.7, wrist_flex up to 100.8 deg). 1.5 deg margin.
def _cal_limits():
    import json, pathlib
    try:
        root = pathlib.Path(__file__).resolve().parent.parent
        hw = json.load(open(root / ".local-data/ttt-hardware.linux.json"))
        cal = json.load(open(root / hw["calibration_dir"] / f"{hw['robot_id']}.json"))
        return {k: (cal[k]["range_max"] - cal[k]["range_min"]) / 2 * 360 / 4095 - 1.5
                for k in ("shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex")}
    except (OSError, KeyError, ValueError):
        return {}


for _k, _v in _cal_limits().items():
    LIMITS_DEG[_k] = min(LIMITS_DEG[_k], _v)
# wrist roll travel on this arm (servo limits from its calibration): measured -75.0 .. +84.5 deg in the joint logs
# (2026-12-10); commands beyond were not followed. Plans stay inside with a 1-deg margin.
ROLL_LIM = (-74.0, 84.0)
TABLE_Z = -0.012        # claw-tip height of the table plane in the base frame (from training grasps)
DOWN = np.array([0.0, 0.0, -1.0])


def tilt_deg(q_deg):
    """Angle between the claw's approach axis and straight down."""
    a = fk(q_deg)[:3, 2]
    return float(np.degrees(np.arccos(np.clip(a @ DOWN, -1, 1))))


def raise_to(q_deg, z_min, iters=6, axis_weight=0.05):
    """Virtual floor. If the claw tip of pose q_deg (5 arm joints) is below z_min, move lift/elbow/wrist_flex so the tip is at
    z_min with the same x, y and the same claw axis. Pan and roll are unchanged. Returns a new list (or q_deg if already above)."""
    q = np.array(q_deg[:5], dtype=float)
    t0 = fk(q)
    if t0[2, 3] >= z_min:
        return list(q_deg)
    goal = np.r_[t0[0, 3], t0[1, 3], z_min, axis_weight * t0[:3, 2]]
    idx = (1, 2, 3)

    def res(qq):
        t = fk(qq)
        return np.r_[t[:3, 3], axis_weight * t[:3, 2]] - goal

    for _ in range(iters):
        r = res(q)
        J = np.zeros((6, 3))
        for c, i in enumerate(idx):
            dq = q.copy()
            dq[i] += 0.2
            J[:, c] = (res(dq) - r) / 0.2
        step = np.linalg.lstsq(J.T @ J + 1e-6 * np.eye(3), -J.T @ r, rcond=None)[0]
        q[list(idx)] += np.clip(step, -10, 10)
        for j, name in zip(idx, ("shoulder_lift", "elbow_flex", "wrist_flex")):
            q[j] = np.clip(q[j], LIMITS_LO_DEG.get(name, -LIMITS_DEG[name]), LIMITS_DEG[name])
    return list(q) + list(q_deg[5:])


def ik_down(q_init, target_xyz, tilt_weight=0.12, iters=80):
    """Damped least squares over pan, lift, elbow, wrist_flex (roll is kept from q_init).
    Residual = [tip - target (m), tilt_weight * cross(approach, down) (m/rad)], so the claw is biased to point
    straight down while the tip goes to target. Returns (q_deg 5-vector, tip_error_m, tilt_deg)."""
    q = np.array(q_init, float).copy()
    tgt = np.asarray(target_xyz, float)
    lam = 1e-4  # damping, in (m/rad)^2

    def resid(qq):
        t = fk(qq)
        return np.r_[t[:3, 3] - tgt, tilt_weight * np.cross(t[:3, 2], DOWN)]

    h = np.radians(0.2)
    for _ in range(iters):
        r = resid(q)
        if np.linalg.norm(r[:3]) < 3e-4 and np.linalg.norm(r[3:]) < tilt_weight * 0.02:
            break
        J = np.zeros((6, 4))                      # per radian
        for j in range(4):
            dq = q.copy()
            dq[j] += 0.2
            J[:, j] = (resid(dq) - r) / h
        step = np.degrees(np.linalg.solve(J.T @ J + lam * np.eye(4), -J.T @ r))
        q[:4] += np.clip(step, -8, 8)
        for j, name in enumerate(("shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex")):
            q[j] = np.clip(q[j], LIMITS_LO_DEG.get(name, -LIMITS_DEG[name]), LIMITS_DEG[name])
    return q, float(np.linalg.norm(fk(q)[:3, 3] - tgt)), tilt_deg(q)


# ---- fingertip contact with the table, measured on this arm (scripts/ttt_calibrate_contact.py) ------------------
def _load_contact():
    import json, pathlib
    f = pathlib.Path(__file__).resolve().parent.parent / ".local-data/contact_calibration.json"
    try:
        c = json.load(open(f))
        return c
    except Exception:
        return {}


CONTACT = _load_contact()
# claw-tip height (base frame) at which this gripper's fingertips touch the table. Default: the contacts seen in the
# runs were 5-14 mm above the old training-arm estimate (median about 9 mm).
CONTACT_Z = (CONTACT.get("X") or CONTACT.get("O") or {}).get("z_contact_m", TABLE_Z + 0.009)


# ---- table height by reach, as the POWERED arm reads it at fingertip contact -------------------------------------
# (.local-data/contact_by_reach.json, fitted from the board and O-box calibration touches). Use this, not CONTACT_Z,
# for anything near the table: grasps, drops, hovers.
def _load_reach_fit():
    import json, pathlib
    try:
        return json.load(open(pathlib.Path(__file__).resolve().parent.parent / ".local-data/contact_by_reach.json"))
    except (OSError, ValueError):
        return None


REACH_FIT = _load_reach_fit()


def contact_z(xy):
    """Fingertip height (base frame) at which the powered arm touches the table at table point xy."""
    if not REACH_FIT:
        return CONTACT_Z
    r = float(np.clip(np.hypot(xy[0], xy[1]), REACH_FIT["r_min_m"] - 0.03, REACH_FIT["r_max_m"]))
    return CONTACT_Z + REACH_FIT["a_m"] + REACH_FIT["b"] * r
