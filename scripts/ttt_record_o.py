"""Record hand-guided O grasps (no policy). About 5 are enough: they set how the ring is gripped, the jaw opening,
the jaw reading while holding, and the lift.
    .venv/bin/python scripts/ttt_record_o.py
Per sample: the arm waits at the start pose and photographs the O box (top camera). Hold the arm, type  go  (torque OFF),
guide the claw to the ring wall with the jaws OPEN, one fingertip inside the ring and one outside, fingertips on the table:
type  pre . Close the claw on the wall by hand: type  grab . Lift the O about 5 cm: type  lift . Let go: the arm holds,
sets the O down, opens and goes back to the start pose. Move the O to a new spot, then the next sample starts.
Saves .local-data/o_demos/sample_NNN/{start_top.jpg, pre_top.jpg, grab_top.jpg, sample.json}.
"""
import json, pathlib, sys, time
import cv2
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ttt_kin as K
import ttt_pick_place as PP

OUT = PP.REPO / ".local-data/o_demos"
OUT.mkdir(parents=True, exist_ok=True)


def torque(io, on):
    bus = io.robot.bus
    if on:                                   # current pose as the goal first, so nothing lurches
        st = io.read()
        io.robot.send_action({k + ".pos": st[k] for k in PP.KEYS + ["gripper"]})
        io._grip = st["gripper"]
    for name in bus.motors:
        for attempt in range(5):
            try:
                (bus.enable_torque if on else bus.disable_torque)(name)
                break
            except Exception:
                time.sleep(0.2)
                if attempt == 4:
                    raise


def snap(io):
    st = io.read()
    q = [st[k] for k in PP.KEYS]
    return {"joints": st, "tip_xyz_m": [float(v) for v in K.tip(q)],
            "tip_above_contact_mm": float((K.tip(q)[2] - K.CONTACT_Z) * 1000), "tilt_deg": K.tilt_deg(q)}


def ask(msg, allowed):
    while True:
        a = input(msg).strip().lower()
        if a in allowed:
            return a


if input("O pieces in the O box, arm area clear, power cut in reach? Type GO: ").strip() != "GO":
    sys.exit("Cancelled; nothing moved.")
io = PP.ArmIO()
n_done = 0
try:
    while True:
        io.home(5.0)
        start = io.top(0.8)
        idx = len(list(OUT.glob("sample_*"))) + 1
        print(f"\n=== O SAMPLE {idx} ===  (start photo taken)")
        a = ask("Hold the arm, then type  go  (torque OFF), or  q  to finish: ", ("go", "q"))
        if a == "q":
            break
        torque(io, False)
        ask("PRE-GRAB: jaws OPEN, one fingertip inside the ring, one outside, on the table. Type  pre : ", ("pre",))
        pre, pre_img = snap(io), io.top(0.1)
        print(f"  pre-grab: {pre['tip_above_contact_mm']:+.0f} mm from contact, tilt {pre['tilt_deg']:.0f} deg, jaw {pre['joints']['gripper']:.0f}")
        ask("GRAB: close the claw on the ring wall by hand. Type  grab : ", ("grab",))
        grab, grab_img = snap(io), io.top(0.1)
        print(f"  grab: jaw {grab['joints']['gripper']:.1f}")
        ask("LIFT: lift the O about 5 cm and hold still. Type  lift : ", ("lift",))
        lift = snap(io)
        print(f"  lift: {lift['tip_above_contact_mm']:+.0f} mm, jaw {lift['joints']['gripper']:.1f}")
        torque(io, True)
        print("  Torque ON. You can let go. Setting the O down...")
        d = OUT / f"sample_{idx:03d}"
        d.mkdir()
        for name, img in (("start_top", start), ("pre_top", pre_img), ("grab_top", grab_img)):
            if img is not None:
                cv2.imwrite(str(d / f"{name}.jpg"), img)
        json.dump({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "pre": pre, "grab": grab, "lift": lift},
                  open(d / "sample.json", "w"), indent=1)
        q_grab = [grab["joints"][k] for k in PP.KEYS]
        io.move(q_grab, None, 1.5)
        io.move(q_grab, 35.0, 0.6)
        io.move(K.raise_to(q_grab, K.CONTACT_Z + 0.06), None, 1.0)
        n_done += 1
        print(f"  saved {d.name}. Move the O to a new spot in the O box.")
        input("  Press Enter when the O is placed: ")
finally:
    io.close()
print(f"Recorded {n_done} O samples in {OUT}.")
