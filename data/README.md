# Calibration and recorded data

The scripts read these files from `.local-data/` (git-ignored). For the same arm, cameras and table layout:

```bash
cp -r data/. .local-data/
```

For a new setup, redo the calibration (see the main README). Coordinates are in the robot base frame (metres,
x forward, y left, z up). Joint angles are LeRobot calibrated degrees.

| File | What it is | Made by |
|---|---|---|
| `ttt-hardware.linux.json` | Serial port, robot id, camera paths | by hand |
| `lerobot-data/calibration/robots/so_follower/ttt_clamped_follower.json` | Servo calibration of this arm | LeRobot calibration |
| `board_cells.json` | Centre-cell corners in the top image (pixels) | `ttt_board_calibrate.py` |
| `cell_poses.json` | Taught release pose per cell + carry waypoint | `ttt_teach_cells.py` |
| `board_calib/` | 18 board touches: `pt_NN/point.json` (joints, FK fingertip) + `top.jpg`; `clicks.json` (11 clicked) | `ttt_tray_calib.py board` + `ttt_click_tips.py board` |
| `cell_targets.json` | 9 cell centres (m), board homography leave-one-out median 2.6 mm | `ttt_cell_targets.py` |
| `tray_calib2/` | X-tray touches (2 photos per point, wrist turned 180° between them), 39 clicked | `ttt_tray_calib.py` + `ttt_click_tips.py tray` |
| `o_calib2/` | O-box touches, 31 clicked (in use) | `ttt_tray_calib.py o` + `ttt_click_tips.py o` |
| `o_calib/` | First O-box pass: aims the second pass and anchors its offset | `ttt_tray_calib.py o` |
| `o_calib2_shift.json` | Offset applied to the `o_calib2` map: that pass pressed into the table (half of the median offset to `o_calib`) | fitted |
| `tip_offset.json` | Measured fingertip point in the claw frame (URDF point was ~8 / 4 mm off; map error 10 → 4 mm) | fitted from the 0°/180° photo pairs |
| `contact_by_reach.json` | Table height at fingertip contact as a + b·reach (the powered arm sags at long reach) | fitted from the touch heights |
| `wrist_cal_X.json` | Wrist pixel → claw-frame offset homography at 9.5 cm (2.6 mm median residual) | `ttt_wrist_cal.py` |
| `wrist_ref_X.json` | 4 hand-aligned leg references for the wrist alignment | `ttt_wrist_ref.py` |
| `tags.json` | Uncovered reference patches of the two ArUco tags | `ttt_tags.py setup` |
| `grasp_demos/` | 23 hand-guided X grasps (`sample.json`: hover, pre, grab, lift joints) + `tip_clicks.json`: IK seeds and `PREFERRED_XY` | recorded by hand |
| `o_demos/` | 20 hand-guided O grasps: IK seeds, grip radius and jaw readings | `ttt_record_o.py` |

Photos are included for the board touches only. For the tray and O-box touches, the clicked pixels and joints are
included, but the photos are not.
