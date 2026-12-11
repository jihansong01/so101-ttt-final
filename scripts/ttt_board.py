"""Read the tic-tac-toe board from the top (overview) camera.

1. find_grid(frame): locate the two vertical and two horizontal bars, intersect them to get the
   four inner crossings, and fit a homography so all nine cells (equal pitch) project into the image.
2. read_board(frame, cells): classify each cell as ".", "X" (red) or "O" (white).

Cell numbering here is TOP-CAMERA numbering: 1 2 3 / 4 5 6 / 7 8 9, left-to-right, top-to-bottom as seen
in the top camera. The policy's cell numbering is rotated 180 degrees: policy cell N = top-camera cell 10-N.

CLI:  python scripts/ttt_board.py [image.jpg]   (no argument: grab a frame from the top camera)
Writes .local-data/cam/board_overlay.jpg and prints the board.
"""
import json, pathlib, sys
import cv2
import numpy as np

REPO = pathlib.Path(__file__).resolve().parent.parent


def _lines(frame):
    """Long straight segments of the black bars, split into near-vertical and near-horizontal."""
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    dark = cv2.inRange(hsv, (0, 0, 0), (180, 120, 85))
    dark = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    edges = cv2.Canny(dark, 50, 150)
    segs = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=60, minLineLength=70, maxLineGap=12)
    vert, horz = [], []
    for x1, y1, x2, y2 in (segs[:, 0] if segs is not None else []):
        ang = np.degrees(np.arctan2(y2 - y1, x2 - x1)) % 180
        length = np.hypot(x2 - x1, y2 - y1)
        if abs(ang - 90) < 22:
            vert.append((x1, y1, x2, y2, length))
        elif ang < 14 or ang > 166:
            horz.append((x1, y1, x2, y2, length))
    return vert, horz


def _cluster(segs, key, gap):
    """Group parallel segments into bars (a bar has two edges; merge those within `gap` px)."""
    segs = sorted(segs, key=key)
    groups, cur = [], []
    for s in segs:
        if cur and abs(key(s) - key(cur[-1])) > gap:
            groups.append(cur)
            cur = []
        cur.append(s)
    if cur:
        groups.append(cur)
    return groups


def _fit(group):
    pts = np.array([[s[0], s[1]] for s in group] + [[s[2], s[3]] for s in group], np.float32)
    vx, vy, x0, y0 = cv2.fitLine(pts, cv2.DIST_L2, 0, 0.01, 0.01).ravel()
    return float(vx), float(vy), float(x0), float(y0)


def _intersect(l1, l2):
    (vx1, vy1, x1, y1), (vx2, vy2, x2, y2) = l1, l2
    a = np.array([[vx1, -vx2], [vy1, -vy2]])
    if abs(np.linalg.det(a)) < 1e-6:
        return None
    t = np.linalg.solve(a, [x2 - x1, y2 - y1])[0]
    return np.array([x1 + t * vx1, y1 + t * vy1])


def cells_from_center(pts):
    """pts = center-cell corners (tl, tr, bl, br) in image pixels -> nine cell polygons (top-camera order)."""
    src = np.float32([[1, 1], [2, 1], [1, 2], [2, 2]])
    H = cv2.getPerspectiveTransform(src, np.float32(pts))
    cells = []
    for r in range(3):
        for c in range(3):
            quad = np.float32([[[c, r], [c + 1, r], [c + 1, r + 1], [c, r + 1]]])
            cells.append(cv2.perspectiveTransform(quad, H)[0])
    return cells


def load_cells():
    """Cells from the click calibration (.local-data/board_cells.json), or None."""
    f = REPO / ".local-data/board_cells.json"
    if not f.exists():
        return None
    return cells_from_center(json.load(open(f))["center_cell_corners_tl_tr_bl_br"])


def find_grid(frame):
    """Automatic bar detection. Unreliable on dark tables; prefer load_cells()."""
    vert, horz = _lines(frame)
    vg = _cluster(vert, key=lambda s: (s[0] + s[2]) / 2, gap=18)
    hg = _cluster(horz, key=lambda s: (s[1] + s[3]) / 2, gap=14)
    # keep the two heaviest groups of each orientation (by total segment length)
    vg = sorted(vg, key=lambda g: -sum(s[4] for s in g))[:2]
    hg = sorted(hg, key=lambda g: -sum(s[4] for s in g))[:2]
    if len(vg) < 2 or len(hg) < 2:
        return None
    vl = sorted((_fit(g) for g in vg), key=lambda l: l[2])
    hl = sorted((_fit(g) for g in hg), key=lambda l: l[3])
    pts = [[_intersect(h, v) for v in vl] for h in hl]  # [row][col] of the 4 inner crossings
    if any(p is None for row in pts for p in row):
        return None
    src = np.float32([[1, 1], [2, 1], [1, 2], [2, 2]])
    dst = np.float32([pts[0][0], pts[0][1], pts[1][0], pts[1][1]])
    H = cv2.getPerspectiveTransform(src, dst)
    cells = []
    for r in range(3):
        for c in range(3):
            quad = np.float32([[[c, r], [c + 1, r], [c + 1, r + 1], [c, r + 1]]])
            cells.append(cv2.perspectiveTransform(quad, H)[0])
    return cells


def classify_cell(frame_hsv, quad):
    """'X' if red pixels, 'O' if white pixels, else '.'. Samples the middle of the cell only."""
    center = quad.mean(axis=0)
    inner = (center + (quad - center) * 0.6).astype(np.int32)
    mask = np.zeros(frame_hsv.shape[:2], np.uint8)
    cv2.fillConvexPoly(mask, inner, 255)
    area = max(int(mask.sum() // 255), 1)
    h, s, v = cv2.split(frame_hsv)
    red = ((h < 10) | (h > 170)) & (s > 120) & (v > 90)
    white = (s < 45) & (v > 245)  # pieces saturate to 255; table glare tops out ~236
    r = float((red & (mask > 0)).sum()) / area
    w = float((white & (mask > 0)).sum()) / area
    if r > 0.05 and r >= w:
        return "X", r
    if 0.06 < w < 0.6:  # a ring covers part of a cell; a whole cell of 'white' is table glare
        return "O", w
    return ".", max(r, w)


def read_board(frame, cells):
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    return [classify_cell(hsv, q) for q in cells]


def overlay(frame, cells, result):
    out = frame.copy()
    for i, (q, (sym, score)) in enumerate(zip(cells, result), 1):
        cv2.polylines(out, [q.astype(np.int32)], True, (0, 255, 0), 2)
        cx, cy = q.mean(axis=0).astype(int)
        cv2.putText(out, f"{i}:{sym}", (cx - 22, cy + 6), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 0, 255), 2)
    return out


def grab_top():
    cfg = json.load(open(REPO / ".local-data/ttt-hardware.linux.json"))
    cap = cv2.VideoCapture(str(pathlib.Path(cfg["top_camera"]).resolve()), cv2.CAP_V4L2)
    for _ in range(12):
        ok, f = cap.read()
    cap.release()
    return f if ok else None


if __name__ == "__main__":
    frame = cv2.imread(sys.argv[1]) if len(sys.argv) > 1 else grab_top()
    if frame is None:
        sys.exit("No image")
    cells = load_cells() or find_grid(frame)
    if cells is None:
        cv2.imwrite(str(REPO / ".local-data/cam/board_overlay.jpg"), frame)
        sys.exit("Could not find the grid bars")
    res = read_board(frame, cells)
    cv2.imwrite(str(REPO / ".local-data/cam/board_overlay.jpg"), overlay(frame, cells, res))
    for r in range(3):
        print(" ".join(res[r * 3 + c][0] for c in range(3)), "    ",
              " ".join(f"{res[r * 3 + c][1]:.2f}" for c in range(3)))
