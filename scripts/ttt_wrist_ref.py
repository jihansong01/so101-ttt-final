"""Record wrist-camera references for the X alignment (about 8 are enough).
    .venv/bin/python scripts/ttt_wrist_ref.py
Per recording: put an X in the tray and press Enter. The robot plans its grasp and stops with the OPEN claw hovering
3 cm over the table above the planned leg. Hold the arm, type  go  (torque OFF), and move the claw AT THAT HEIGHT (do not
lower it) until the jaws straddle the leg exactly as they should close on it, the leg beside the fixed finger. Type  ok .
The wrist photo and the leg line found in it are saved; check .local-data/cam/wrist_ref_last.jpg (green line on the leg).
Saved to .local-data/wrist_ref_X.json. The X alignment in ttt_pick_place.py is used once there are 3 or more.
"""
import json, pathlib, sys, time
import cv2
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ttt_kin as K
import ttt_pick_place as PP
import ttt_wrist_leg as WL

M = PP.piece_module("X")
OUT_IMG = PP.REPO / ".local-data/wrist_ref"
if input("X pieces in the tray, arm area clear, power cut in reach? Type GO: ").strip() != "GO":
    sys.exit("Cancelled; nothing moved.")
io = PP.ArmIO()
recs = json.load(open(WL.REF)) if WL.REF.exists() else []
try:
    while True:
        io.home(M.OPEN_JAW)
        if input(f"\n{len(recs)} references so far. Enter = next one, q = quit: ").strip().lower() == "q":
            break
        xs = M.detect(io.top(0.6))
        p = PP.reachable_plan(M, xs, io.q()) if xs else None
        if p is None:
            print("  no reachable X seen")
            continue
        z_h = K.contact_z(p["point"]) + WL.HOVER_M
        q_h, e, _ = K.ik_down(p["q_pre"], np.r_[p["point"], z_h], tilt_weight=0.0)
        q_h = list(q_h[:4]) + [p["q_pre"][4]]
        io.move(K.raise_to(p["q_above"], K.CONTACT_Z + PP.CARRY_Z_M), M.OPEN_JAW, 2.0)
        io.move(p["q_above"], None, 1.2)
        io.move_z(q_h, z_h, None, 1.2)
        a = ""
        while a not in ("go", "s"):
            a = input("  Hold the arm and type  go  (torque OFF), s = skip: ").strip().lower()
        if a == "s":
            continue
        io.torque(False)
        while input("  Line up the open jaws on the leg AT THIS HEIGHT (leg beside the fixed finger), then type  ok : ").strip().lower() != "ok":
            pass
        f = io.wrist(0.3)
        st = io.read()
        io.torque(True)
        L = WL.leg_line(f) if f is not None else None
        OUT_IMG.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%H%M%S")
        cv2.imwrite(str(OUT_IMG / f"ref_{stamp}.jpg"), f)
        WL.draw(f, L, None, PP.REPO / ".local-data/cam/wrist_ref_last.jpg")
        q = [st[k] for k in PP.KEYS]
        hz = (K.tip(q)[2] - K.CONTACT_Z) * 1000
        if L is None:
            print("  could not find the leg in the wrist image (see .local-data/cam/wrist_ref_last.jpg); not saved")
            continue
        recs.append({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "line": L, "image": f"ref_{stamp}.jpg",
                     "joints": st, "tip_above_contact_mm": hz})
        json.dump(recs, open(WL.REF, "w"), indent=1)
        print(f"  saved #{len(recs)}: leg at x {L['x']:.0f} px, slope {L['slope']:+.2f}, width {L['width']:.0f} px, "
              f"{L['rows']} rows | claw {hz:.0f} mm over the table")
        io.move(K.raise_to(q, K.CONTACT_Z + 0.08), None, 1.0)
finally:
    io.close()
if len(recs) >= 2:
    X = np.array([[r["line"]["x"], r["line"]["slope"], r["line"]["width"]] for r in recs])
    print(f"{len(recs)} references: x {np.median(X[:, 0]):.0f} px (spread {X[:, 0].std():.0f}), "
          f"slope {np.median(X[:, 1]):+.2f} (spread {X[:, 1].std():.2f}), width {np.median(X[:, 2]):.0f} px")
