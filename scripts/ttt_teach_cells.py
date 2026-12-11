"""Teach the point-to-point placement poses by hand. Saves .local-data/cell_poses.json.

You hold the arm (torque off) with an X in the claw and record, in order:
  - a safe WAYPOINT about 10 cm above the middle of the board,
  - for each of the 9 cells, the pose with the X held just above that cell's surface (about 5 mm), jaws closed on the X.
Cells are named as seen in the TOP camera (1 = top-left ... 9 = bottom-right). The policy's cell numbers are 10 - n.

  .venv/bin/python scripts/ttt_teach_cells.py            (all cells)
  .venv/bin/python scripts/ttt_teach_cells.py 2 5        (only these top-camera cells, keeps the others)
"""
import json, pathlib, sys, time
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ttt_kin as K
from lerobot.robots.so_follower import SOFollower, SOFollowerRobotConfig

REPO = pathlib.Path(__file__).resolve().parent.parent
cfg = json.load(open(REPO / ".local-data/ttt-hardware.linux.json"))
KEYS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"]
NAMES = {1: "TOP-LEFT", 2: "TOP-CENTER", 3: "TOP-RIGHT", 4: "MIDDLE-LEFT", 5: "CENTER", 6: "MIDDLE-RIGHT",
         7: "BOTTOM-LEFT", 8: "BOTTOM-CENTER", 9: "BOTTOM-RIGHT"}
path = REPO / ".local-data/cell_poses.json"
data = json.load(open(path)) if path.exists() else {"top_camera_cell": {}, "waypoint": None}
todo = [int(a) for a in sys.argv[1:]] or list(range(1, 10))

robot = SOFollower(SOFollowerRobotConfig(
    port=cfg["robot_port"], id=cfg["robot_id"], max_relative_target=5.0,
    calibration_dir=REPO / cfg["calibration_dir"], disable_torque_on_disconnect=True))
robot.connect(calibrate=False)


def torque(on):
    """Switch the torque motor by motor, retrying each one: a single missed packet must not leave the arm half powered."""
    for name in robot.bus.motors:
        for attempt in range(5):
            try:
                (robot.bus.enable_torque if on else robot.bus.disable_torque)(name)
                break
            except Exception as e:
                time.sleep(0.2)
                if attempt == 4:
                    raise


def read():
    o = robot.get_observation()
    return {k: float(o[k + ".pos"]) for k in KEYS + ["gripper"]}


def move(goal, speed=10.0, hz=30):
    cur = read()
    steps = max(int(max(abs(goal[k] - cur[k]) for k in KEYS) / speed * hz), 1)
    for i in range(1, steps + 1):
        r = i / steps
        r = r * r * (3 - 2 * r)
        a = {k + ".pos": cur[k] * (1 - r) + goal[k] * r for k in KEYS}
        a["gripper.pos"] = cur["gripper"]
        robot.send_action(a)
        time.sleep(1 / hz)


def record(label, hint):
    input(f"\n{label}\n  Hold the arm with one hand, then press Enter to turn the torque OFF: ")
    torque(False)
    print(f"  Torque OFF. {hint}")
    input("  Keep it still and press Enter to record: ")
    pose = read()
    robot.send_action({k + ".pos": pose[k] for k in KEYS} | {"gripper.pos": pose["gripper"]})
    torque(True)
    tip = K.tip(np.array([pose[k] for k in KEYS]))
    print(f"  Recorded. Claw tip at x={tip[0] * 100:.1f} y={tip[1] * 100:.1f} z={(tip[2] - K.CONTACT_Z) * 1000:+.0f} mm from table contact; "
          f"jaw {pose['gripper']:.0f}. Torque ON, you can let go.")
    time.sleep(0.5)
    return pose


try:
    rest = read()
    input("Put ONE X in the claw (close the jaw on it by hand when the torque is off). Press Enter to begin: ")
    if data["waypoint"] is None or not sys.argv[1:]:
        data["waypoint"] = record("WAYPOINT", "Hold the X about 10 cm above the middle of the board, clear of all pieces.")
        json.dump(data, open(path, "w"), indent=1)
    for n in todo:
        pose = record(f"CELL {n}/9: {NAMES[n]} (as seen in the top camera; policy move X-{10 - n})",
                      "Hold the X about 5 mm above the surface of that cell, centred on it, claw pointing down.")
        data["top_camera_cell"][str(n)] = pose
        data["policy_move_for_cell"] = {str(c): f"X-{10 - c}" for c in range(1, 10)}
        json.dump(data, open(path, "w"), indent=1)
        print("  (saved)")
    print("\nAll done. Returning to rest...")
    time.sleep(1.0)
    move(rest)
finally:
    robot.disconnect()
print("Done; torque disabled.")
