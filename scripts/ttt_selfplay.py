"""Test mode: the robot plays itself (X and O) for N games and records how consistent it is.
    .venv/bin/python scripts/ttt_selfplay.py            (10 games)
    .venv/bin/python scripts/ttt_selfplay.py 3          (3 games)
Both sides play perfectly (minimax). Among equally good moves one is picked at random (seed = game number), so the games
use different cells. Between games, put all pieces back in their zones; the next game starts once the camera sees an
empty board for 3 s. The ArUco tag game (ttt_play_auto.py) is not affected.
Per game it records: no piece seen, piece seen but out of reach, failed grabs, player adjustments (moving pieces / fixing
by hand), first-try pickup rate, placement error (piece centre to cell centre, top camera, mm), time per move, wrist
corrections and drop / wrong-cell results. Also one overhead-camera video per game.
Output: .local-data/selfplay/<date_time>/ game_NN.mp4, moves.csv, games.csv, summary.txt
"""
import csv, json, pathlib, random, sys, threading, time
from collections import Counter
import cv2
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ttt_board
import ttt_kin as K
import ttt_pick_place as PP
import ttt_play as G
import ttt_wrist_leg as WL

REPO = PP.REPO
GAME_KEYS = ["no_piece_seen", "seen_out_of_reach", "grasp_tries", "grasp_failed", "grasp_held", "first_try_held",
             "player_adjust", "player_fix_by_hand", "wrist_coarse_replans", "bottom_shifts",
             "place_placed", "place_dropped", "place_wrong_cell", "place_not_seen", "place_cell_not_empty"]


# ---- move choice: perfect play, random among equally good moves --------------------------------------------------------
def best_cells(b, me):
    other = "O" if me == "X" else "X"
    sc = {i: G.minimax(b[:i] + me + b[i + 1:], me, other, 1) for i in range(9) if b[i] == "."}
    top = max(sc.values())
    return [i + 1 for i, v in sc.items() if v == top]


def next_piece(b):
    x, o = b.count("X"), b.count("O")
    return "X" if x == o else "O"


# ---- placement error: where the placed piece is in its cell (top camera, board-plane map) ------------------------------
def board_map():
    cal = REPO / ".local-data/board_calib"
    clicks = json.load(open(cal / "clicks.json"))
    px, xy = [], []
    for n, p in clicks.items():
        if p:
            j = json.load(open(cal / n / "point.json"))["joints"]
            px.append(p)
            xy.append(K.tip([j[k] for k in PP.KEYS])[:2])
    return cv2.findHomography(np.float32(px), np.float32(xy), 0)[0]


def piece_offset_mm(frame, cell, kind, cells, Hb, targets):
    """Distance (mm) and vector from the cell target to the placed piece's centre, or None."""
    q = cells[cell - 1].astype(np.float32)
    c = q.mean(0)
    big = (c + (q - c) * 1.15).astype(np.int32)                 # a little past the cell: pieces may overhang the bars
    roi = np.zeros(frame.shape[:2], np.uint8)
    cv2.fillPoly(roi, [big], 1)
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    if kind == "X":
        m = (((hsv[..., 0] < 10) | (hsv[..., 0] > 170)) & (hsv[..., 1] > 110) & (hsv[..., 2] > 80))
    else:
        m = (hsv[..., 1] < 60) & (hsv[..., 2] > 170)
    m = (m.astype(np.uint8) & roi)
    n, lab, st, cen = cv2.connectedComponentsWithStats(m)
    if n < 2:
        return None
    i = 1 + int(np.argmax(st[1:, 4]))
    if st[i][4] < 150:
        return None
    p = cv2.perspectiveTransform(np.float32([[cen[i]]]), Hb)[0, 0]
    d = p - np.array(targets[str(cell)])
    return float(np.linalg.norm(d) * 1000), (float(d[0] * 1000), float(d[1] * 1000))


# ---- overhead video, one file per game -----------------------------------------------------------------------------------
class Recorder:
    def __init__(self, io, fps=10):
        self.io, self.fps, self.w, self.label, self.run = io, fps, None, "", True
        threading.Thread(target=self._loop, daemon=True).start()

    def start(self, path):
        self.stop()
        self.w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), self.fps, (640, 480))
        self.t0 = time.time()

    def stop(self):
        w, self.w = self.w, None
        if w is not None:
            time.sleep(0.15)
            w.release()

    def _loop(self):
        while self.run:
            t = time.time()
            f, w = getattr(self.io, "_frame", None), self.w
            if f is not None and w is not None:
                im = f.copy()
                cv2.rectangle(im, (0, 0), (640, 26), (0, 0, 0), -1)
                cv2.putText(im, f"{time.strftime('%H:%M:%S')}  {time.time() - self.t0:6.1f}s  {self.label}", (6, 19),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1)
                w.write(im)
            time.sleep(max(0.0, 1 / self.fps - (time.time() - t)))


def snapshot():
    c = Counter(PP.STATS)
    c["bottom_shifts"] = WL.STATS["bottom_shifts"]
    return c


def main():
    n_games = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    cells = ttt_board.load_cells()
    targets = json.load(open(REPO / ".local-data/cell_targets.json"))["cell_xy_m"]
    Hb = board_map()
    out = REPO / ".local-data/selfplay" / time.strftime("%Y%m%d_%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    print(f"Self-play test: {n_games} games, robot plays X and O. Output: {out}")
    if input("Board empty, X's in the half of the X tray nearest the board, O's in the O box, power cut in reach? "
             "Type GO: ").strip() != "GO":
        sys.exit("Cancelled; nothing moved.")
    io = PP.ArmIO()
    rec = Recorder(io)
    w = G.Watcher(io, cells)
    moves_f = open(out / "moves.csv", "w", newline="")
    mv = csv.writer(moves_f)
    mv.writerow(["game", "move", "piece", "cell", "seconds", "grasp_tries", "grasp_failed", "first_try", "no_piece_seen",
                 "seen_out_of_reach", "player_adjust", "player_fix_by_hand", "wrist_coarse_replans", "bottom_shifts",
                 "placement_error_mm", "error_x_mm", "error_y_mm"])
    games = []
    try:
        io.home(5.0)
        for g in range(1, n_games + 1):
            print(f"\nGame {g}/{n_games}: waiting for an empty board (3 s). Put all pieces back in their zones.")
            w.stable(lambda r: True if r == "." * 9 else "clear the board to start the next game")
            rng = random.Random(g)
            rec.start(out / f"game_{g:02d}.mp4")
            board, t_game, before_game, errs, move, one_try = "." * 9, time.time(), snapshot(), [], 0, 0
            while G.winner(board) is None and "." in board:
                move += 1
                me = next_piece(board)
                cell = rng.choice(best_cells(board, me))
                rec.label = f"game {g}  move {move}: {me} -> cell {cell}"
                print(f"Game {g} move {move}: {me} in cell {cell}")
                s0, t0 = snapshot(), time.time()
                board = G.robot_turn(io, board, me, cell, f"self{g:02d}-m{move}-{me}{cell}", cells)
                d = snapshot() - s0
                one_try += d["grasp_tries"] == 1                       # picked up with exactly one grasp attempt
                err = piece_offset_mm(io.top(0.3), cell, me, cells, Hb, targets)
                if err:
                    errs.append(err[0])
                mv.writerow([g, move, me, cell, f"{time.time() - t0:.0f}", d["grasp_tries"], d["grasp_failed"],
                             int(d["grasp_tries"] == 1), d["no_piece_seen"], d["seen_out_of_reach"], d["player_adjust"],
                             d["player_fix_by_hand"], d["wrist_coarse_replans"], d["bottom_shifts"],
                             "" if err is None else f"{err[0]:.1f}", "" if err is None else f"{err[1][0]:+.1f}",
                             "" if err is None else f"{err[1][1]:+.1f}"])
                moves_f.flush()
                print(f"  placed in {time.time() - t0:.0f} s, {d['grasp_tries']} grasp tries"
                      + ("" if err is None else f", {err[0]:.0f} mm from the cell centre"))
            rec.label = f"game {g}  over: {G.show(board)}"
            time.sleep(1.5)
            rec.stop()
            d = snapshot() - before_game
            wnr = G.winner(board)
            row = {"game": g, "moves": move, "result": "draw" if wnr is None else f"{wnr} wins", "board": G.show(board),
                   "seconds": round(time.time() - t_game),
                   "first_try_rate": round(one_try / move, 2) if move else 0,
                   "placement_error_mm_median": round(float(np.median(errs)), 1) if errs else "",
                   "placement_error_mm_max": round(float(max(errs)), 1) if errs else ""}
            row.update({k: d[k] for k in GAME_KEYS})
            row["first_try_held"] = one_try
            games.append(row)
            with open(out / "games.csv", "w", newline="") as f:
                wr = csv.DictWriter(f, fieldnames=list(row.keys()))
                wr.writeheader()
                wr.writerows(games)
            print(f"Game {g} done: {row['result']} in {row['seconds']} s | no piece seen {d['no_piece_seen']}, out of reach "
                  f"{d['seen_out_of_reach']}, failed grabs {d['grasp_failed']}, player adjustments "
                  f"{d['player_adjust'] + d['player_fix_by_hand']}, first-try pickups {d['first_try_held']}/{move}")
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        rec.stop()
        rec.run = False
        moves_f.close()
        io.close()
        if games:
            tot = Counter()
            for r in games:
                tot.update({k: r[k] for k in GAME_KEYS})
            moves = sum(r["moves"] for r in games)
            allerr = [float(x[14]) for x in csv.reader(open(out / "moves.csv")) if x[0] != "game" and x[14]]
            lines = [f"Self-play summary: {len(games)} games, {moves} moves",
                     f"  no piece seen in the zone: {tot['no_piece_seen']}",
                     f"  piece seen but out of reach: {tot['seen_out_of_reach']}",
                     f"  failed grabs: {tot['grasp_failed']} of {tot['grasp_tries']} grasp tries "
                     f"({tot['grasp_held']} held)",
                     f"  first-try pickups: {tot['first_try_held']}/{moves} moves",
                     f"  player adjustments (move pieces): {tot['player_adjust']}, fixes by hand: {tot['player_fix_by_hand']}",
                     f"  drops on the way: {tot['place_dropped']}, wrong cell / not seen: "
                     f"{tot['place_wrong_cell'] + tot['place_not_seen']}",
                     f"  wrist corrections: {tot['wrist_coarse_replans']} coarse re-plans, {tot['bottom_shifts']} bottom-check shifts"]
            if allerr:
                vec = np.array([[float(x[15]), float(x[16])] for x in csv.reader(open(out / "moves.csv"))
                                if x[0] != "game" and x[15]])
                bias = vec.mean(0)
                spread = np.linalg.norm(vec - bias, axis=1)
                lines.append(f"  placement error (top camera, piece centre to cell centre): median {np.median(allerr):.1f} mm, "
                             f"90th percentile {np.percentile(allerr, 90):.1f} mm, max {max(allerr):.1f} mm")
                lines.append(f"    of which a common offset of ({bias[0]:+.1f}, {bias[1]:+.1f}) mm (partly the camera angle: piece "
                             f"tops stand above the board); spread around it (repeatability) median {np.median(spread):.1f} mm, "
                             f"max {spread.max():.1f} mm")
            lines.append(f"  time per game: median {np.median([r['seconds'] for r in games]):.0f} s")
            (out / "summary.txt").write_text("\n".join(lines) + "\n")
            print("\n" + "\n".join(lines) + f"\nFiles in {out}")


if __name__ == "__main__":
    main()
