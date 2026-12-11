# SO-101 tic-tac-toe: project website

A static site with no build step. `index.html` is a 3D scene (three.js from a CDN): drag a red X onto a board cell to
open that cell's deliverable, and the robot answers with an O.

## Preview locally
```
cd website
python3 -m http.server 8765      # then open http://localhost:8765
```
Opening `index.html` straight from disk does not work: browsers block ES modules on `file://`.

## Fill in the links (`config.js`)
| Field | What to put there |
|---|---|
| `slidesUrl` | Export the slides as PDF to `website/assets/slides.pdf` and set `"assets/slides.pdf"`, or paste a Google Slides "Publish to web" embed URL |
| `codeRepoUrl` | The GitHub repository URL |
| `selfplayVideos` | `{ title, id }` per YouTube video. `id` is the part after `v=` |
| `failureVideos` | Same, for the failure and calibration clips |

Upload the videos to YouTube as **Unlisted**. They are too big for GitHub: each self-play video is 80 to 123 MB, and
GitHub rejects files over 100 MB. Some browsers also cannot play the iPhone `.MOV` files.

## Publish on GitHub Pages
```
cd website
git init && git add . && git commit -m "Project website"
gh repo create so101-ttt-site --public --source=. --push
gh api -X POST repos/{owner}/so101-ttt-site/pages -f "source[branch]=main" -f "source[path]=/"
```
The site then lives at `https://<user>.github.io/so101-ttt-site/`.

## Board cells
| Cell | Content |
|---|---|
| 1 | Presentation slides |
| 2 | Self-play videos |
| 3 | Codebook (`pages/codebook.html`) |
| 4 | Experiment design & results (`pages/results.html`) |
| 5 | How it works |
| 6 | Failures & bloopers |
| 7 | Human vs robot |
| 8 | Calibration |
| 9 | Cell 9, the hardest cell |

Cell 1 is the top-left cell in the top camera, in the row nearest the robot. The board is laid out from the real
calibrated cell centres (`cell_targets.json`), and the per-cell numbers come from the self-play `moves.csv`.

## What is real in the scene
- **Robot:** the official SO-101 URDF and meshes (`assets/so101/`, TheRobotStudio/SO-ARM100, Apache-2.0), with our
  measured fingertip point (`tip_offset.json`).
- **Layout (modelled, not measured):** a tidy, symmetric bench. The board pitch is 9.4 cm, a little larger than the
  real 8 cm. The X zone (left) and O zone (right) are mirror images, with 5 pieces each in a 3 + 2 layout and a few
  mm of random jitter. The robot base, board centre and top camera are on one line.
- **Motion:** eased joint-space moves like `ArmIO.move()`. Grasp and cell poses are solved with IK (damped least
  squares, like `ttt_kin.ik_down`), seeded with our recorded demo and taught cell poses. The home pose is the
  training start pose, and the rise after a release moves the shoulder first (`rise_then_ready`). Each robot
  placement lands off-centre by about that cell's measured mean error.
- **Gripper colour:** amber while closing, blue while holding a piece.

## How it plays
- The first view is the top camera's. Robot base, board centre and top camera sit on one line (real base-to-board
  distance). Cell placements are solved with IK (damped least squares, like `ttt_kin.ik_down`) seeded with the taught
  cell poses, so the piece lands on the cell centre.
- Drag to look around: the view pulls back, and the floating top camera, its view cone and a picture-in-picture of
  what it sees appear. Click the picture for the colour mask view (also **M**).
- Click a camera: the top camera opens the calibration-by-touch viewer (11 real touches with their clicked pixel and
  FK position) and the board detection; the wrist camera opens a step-through of one real X alignment (9 frames).
- Click one of your pieces, then a cell: the robot picks your piece and places it, then plays its own move. Empty
  cells always show their label. Hovering shows a preview card and a ghost piece.
- Robot strategy (bottom right): Minimax (fixed tie-break, `ttt_play.py`), Self-play (random among equally good
  moves, `ttt_selfplay.py`) or Random (beatable). Game end: a nod (draw), a wrist wiggle (robot wins), confetti and a
  slump (you win).
- The two paper tags choose the robot's side, as in `ttt_play_auto.py`. Click a tag: a sheet flies in and slides
  over it, and the live score ρ follows the measured coverage curve (threshold 0.75). After the 2 s rule the robot
  switches sides, even mid-game. Both visible or both covered pauses the robot.

## Easter eggs
- Every placement prints what the top camera would report: the cell's colour fraction against the real thresholds in
  `ttt_board.py`, the 3-second stability rule, the 9-cell board string, and that cell's measured self-play error.
- Every robot placement lands off-centre by about that cell's measured mean error.
- At game end: "Draw. Like all 10 self-play games."
