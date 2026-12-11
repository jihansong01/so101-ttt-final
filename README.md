# SO-101 Tic-Tac-Toe: vision-guided pick and place

ROB-GY 6003 Foundations of Robotics, NYU Tandon, Fall 2026. Tic Tac Team 14: Jihan Song, Junho So, Noah Mays-Smith.

An SO-101 arm plays tic-tac-toe against a person or against itself. It needs no learned policy and no network. Two USB
cameras and the arm's servo bus connect to one Linux PC, and one Python process does everything:

```
top camera ─► board reader (9 cells) ─► 3-second stability rule ─► minimax ─► target cell
top camera ─► piece detector (X / O, pixel → table mm) ─► IK ─► arm ◄─ wrist camera (X: re-locate, align, bottom check)
gripper reading ─► held? ─► carry ─► release at the calibrated cell centre ─► re-read the board
```

Project website (3D board, deliverables): `docs/`, served with GitHub Pages.

## Results

| Experiment | Result |
|---|---|
| Self-play, 10 games / 90 moves | 10 draws · board-state accuracy 92.2% (83/90) · placement RMSE 18.3 mm · first-try pickups 68.9% |
| Human vs robot, 6 games | robot 1 win, 5 draws, 0 human wins |
| Rubber-tip grip test (X) | grasp success per attempt 32.9% → 66.7% (n = 3 attempts, small sample) |

Details: `results/` and `reports/`.

## Repository layout

| Path | Content |
|---|---|
| `scripts/` | The final system: game loops, pick and place, perception, kinematics, calibration and recording tools |
| `config/start_pose.json` | The ready pose the arm homes to before every move |
| `data/` | Calibration and recorded data the scripts need. Copy it to `.local-data/` (see `data/README.md`) |
| `results/` | Self-play, human-vs-robot and grip-test logs, plots and summaries |
| `reports/` | Result write-ups (.docx) |
| `hardware/tic-tac-toe/` | Printable board, pieces and pickup-zone frames (STL / OpenSCAD) |
| `docs/` | Project website |

## Scripts

| Script | Role |
|---|---|
| `ttt_play.py` | Human vs robot. The person types X or O before each game. |
| `ttt_play_auto.py` | Human vs robot. Two ArUco tags pick the robot's side: only the left tag visible → robot X, only the right → robot O, otherwise pause. |
| `ttt_selfplay.py [N]` | The robot plays itself for N games and logs every move, with one video per game. |
| `ttt_pick_place.py X 5` | One pick-and-place: X into top-camera cell 5 (1 = top-left). Defines `ArmIO`. |
| `ttt_board.py` | Board reader: 9 cells from 4 clicked corners; red > 5% → X, white 6–60% → O. |
| `ttt_top_grasp.py` / `ttt_top_grasp_o.py` | X detection (red mask, watershed, leg angle) / O detection (RANSAC circles on the ring's lower edge), and grasp plans. |
| `ttt_wrist_leg.py` | Wrist camera: coarse look from 9.5 cm, leg alignment at 3 cm, and the bottom check. |
| `ttt_kin.py` | SO-101 FK from the URDF with the measured fingertip, damped-least-squares IK, joint limits, table height by reach. |
| `ttt_tags.py` | ArUco tag covered/visible score (zero-mean correlation with a reference, visible if ρ ≥ 0.75). |
| `ttt_grasp_corr.py` | Grasp-correction lookup (corrections are off with the current maps; kept because the planners import it). |
| `ttt_camera_wake.py` | Wakes the USB cameras and reads their brightness. |
| `ttt_board_calibrate.py` | Click the 4 corners of the centre cell → `board_cells.json`. |
| `ttt_tray_calib.py [o|board]` | The arm touches a grid of points in a zone; saves joints, the FK fingertip and a top photo per point. |
| `ttt_click_tips.py tray|o|board` | Click the fingertips in those photos (web page, port 8092). |
| `ttt_cell_targets.py` | Board homography → the 9 cell centres in mm (`cell_targets.json`). |
| `ttt_wrist_cal.py` / `ttt_wrist_ref.py` | Wrist-camera map (15 poses, no clicks) / hand-aligned leg references. |
| `ttt_teach_cells.py` | Teach one release pose per cell (`cell_poses.json`). |
| `ttt_record_o.py` | Record hand-guided O grasps (`o_demos/`). |
| `ttt_grip_test.py` | N X trials as in a game, compared with the self-play X moves. |

## Setup

Python 3.12, a Linux PC with the SO-101 follower arm and two USB cameras (top and wrist).

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp -r data/. .local-data/          # calibration for this bench; redo it for a new setup
```

Edit `.local-data/ttt-hardware.linux.json` with your serial port and camera paths (`/dev/serial/by-id/...`,
`/dev/v4l/by-path/...`).

## Calibration order (a new bench, or if the board or camera moves)

1. `ttt_board_calibrate.py`: click the centre-cell corners.
2. `ttt_teach_cells.py`: teach the cell release poses.
3. `ttt_tray_calib.py board`, then `ttt_click_tips.py board`, then `ttt_cell_targets.py`.
4. `ttt_tray_calib.py` + `ttt_click_tips.py tray` (X tray), and `ttt_tray_calib.py o` + `ttt_click_tips.py o` (O box).
   The planners switch to a new map once it has 10 or more clicked points.
5. `ttt_wrist_cal.py` (one X in the tray), then `ttt_wrist_ref.py` (3 or more references).
6. `ttt_tags.py setup` with both tags uncovered.

The fingertip point (`tip_offset.json`), the table height by reach (`contact_by_reach.json`) and the O-map offset
(`o_calib2_shift.json`) were fitted from the calibration touches. See `data/README.md`.

## Run

```bash
.venv/bin/python scripts/ttt_play.py           # human vs robot
.venv/bin/python scripts/ttt_play_auto.py      # tags choose the robot's side
.venv/bin/python scripts/ttt_selfplay.py 10    # self-play test
TTT_WRIST=0 .venv/bin/python scripts/ttt_play.py   # without the wrist-camera steps
```

Every script asks you to type `GO` before the arm moves. Keep a power cut within reach.

## Not included

- Videos (self-play games, failures, calibration). They are too large for GitHub and are linked from the website.
- Per-move photos and joint logs (`.local-data/cam/pp/`), and the photos of the X-tray and O-box calibration touches.
  The clicked pixels and joints for those touches are included.
- Earlier attempts that the final system does not use: the SmolVLA policy runs, the policy server and robot client,
  and the policy-supervised grasping.

## Credits and licences

- The code started from [Hashtag Robotics' SO-101 tic-tac-toe repository](https://github.com/Hashtag-Robotics/so101-tic-tac-toe)
  (Apache-2.0, `LICENSE`). The final pipeline in `scripts/` was written for this project.
- Hardware print files: Hashtag Robotics, CERN-OHL-P-2.0 (`hardware/LICENSE`, `hardware/NOTICE`).
- The website's SO-101 model is the official URDF and meshes from [TheRobotStudio/SO-ARM100](https://github.com/TheRobotStudio/SO-ARM100)
  (Apache-2.0, `docs/assets/so101/LICENSE`).
- Arm driver: [Hugging Face LeRobot](https://github.com/huggingface/lerobot) `SOFollower`.
