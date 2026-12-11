"""Play tic-tac-toe against the robot. You choose X or O; the robot plays the other. X always moves first.
    .venv/bin/python scripts/ttt_play.py            (asks which piece you play)
    .venv/bin/python scripts/ttt_play.py O          (you play O in the first game; asked again before each game)
The robot reads the board with the top camera and chooses its cell with minimax (perfect play).
Your move counts only when the camera sees exactly ONE new piece of YOUR symbol in a previously empty cell, nothing else
changed, and that reading holds for 3 s (single-frame misreads are ignored). No key presses during a game.
After a win or a draw, clear the board; the next game starts when the camera sees it empty for 3 s. Ctrl+C quits.
Games are logged to .local-data/games.csv.
"""
import pathlib, sys, time
from collections import Counter, deque
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ttt_board
import ttt_pick_place as PP

STABLE_S = 3.0           # a reading must hold this long
STABLE_FRAC = 0.85       # share of frames in the window that must agree (single-frame blips are ignored)
TAIL_S = 0.5             # ... and the most recent TAIL_S must all agree
LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6))
PREFER = (4, 0, 2, 6, 8, 1, 3, 5, 7)    # tie-break among equally good moves: centre, corners, edges


def winner(b):
    for a, c, d in LINES:
        if b[a] != "." and b[a] == b[c] == b[d]:
            return b[a]
    return None


def minimax(b, me, turn, depth=0):
    """Score of board b for `me` with `turn` to move: +10-depth win, -10+depth loss, 0 draw."""
    w = winner(b)
    if w:
        return (10 - depth) if w == me else (depth - 10)
    if "." not in b:
        return 0
    nxt = "O" if turn == "X" else "X"
    scores = [minimax(b[:i] + turn + b[i + 1:], me, nxt, depth + 1) for i in range(9) if b[i] == "."]
    return max(scores) if turn == me else min(scores)


def best_cell(b, me):
    """Top-camera cell 1..9 for `me` to play on board b (9 chars, top-camera order)."""
    other = "O" if me == "X" else "X"
    best = None
    for i in PREFER:
        if b[i] == ".":
            s = minimax(b[:i] + me + b[i + 1:], me, other, 1)
            if best is None or s > best[0]:
                best = (s, i)
    return best[1] + 1


def show(b):
    return "/".join(b[r * 3:r * 3 + 3] for r in range(3))


class Watcher:
    """Board readings from the top camera, with the 3-second stability rule."""

    def __init__(self, io, cells):
        self.io, self.cells, self.win = io, cells, deque()

    def read(self):
        f = self.io.top(0.1)
        return None if f is None else "".join(s for s, _ in ttt_board.read_board(f, self.cells))

    def stable(self, accept):
        """Block until a reading r with accept(r) True holds for STABLE_S. accept returns True, False, or a message
        string (a stable but unacceptable board: printed once, then it keeps waiting)."""
        self.win.clear()
        said = None
        while True:
            r = self.read()
            now = time.time()
            if r is None:
                continue
            self.win.append((now, r))
            while self.win and now - self.win[0][0] > STABLE_S:
                self.win.popleft()
            if now - self.win[0][0] < STABLE_S * 0.95:
                continue
            top, n = Counter(x for _, x in self.win).most_common(1)[0]
            tail = [x for t, x in self.win if now - t <= TAIL_S]
            if n / len(self.win) < STABLE_FRAC or any(x != top for x in tail):
                continue
            ok = accept(top)
            if ok is True:
                return top
            if isinstance(ok, str) and ok != said:
                print(f"  camera sees {show(top)}: {ok}")
                said = ok


def human_move_check(confirmed, human):
    def accept(r):
        if r == confirmed:
            return False                                        # nothing new yet
        diff = [i for i in range(9) if r[i] != confirmed[i]]
        if len(diff) == 1 and confirmed[diff[0]] == "." and r[diff[0]] == human:
            return True
        if len(diff) == 1 and confirmed[diff[0]] == "." and r[diff[0]] != human:
            return f"that is a {r[diff[0]]} in cell {diff[0] + 1}; you play {human}. Waiting."
        if len(diff) > 1:
            return f"{len(diff)} cells changed (cells {[i + 1 for i in diff]}); expected one new {human}. Waiting."
        return f"cell {diff[0] + 1} changed from {confirmed[diff[0]]}; pieces already played must stay. Waiting."
    return accept


PICKUP_ROUNDS = 3        # a turn's pickup: first round + up to 2 more after you move the pieces
ZONE_TEXT = {"X": "X tray", "O": "O box"}


def ask_for_pieces(io, kind, why):
    """After a failed pickup: ask the player to move the robot's pieces and press Enter. Repeats (with the reason for
    each piece) until at least one piece is within reach. Picture: .local-data/cam/reach_view.jpg (green = reachable)."""
    where = ("toward the board side of the " + ZONE_TEXT[kind] if kind == "O" else
             "into the half of the X tray nearest the board (away from the robot's base)")
    msg = (f"I could not pick up a {kind} after 3 tries." if why == "GRASP_MISSED" else f"I cannot reach any {kind}.")
    while True:
        PP.stat("player_adjust")
        input(f"  {msg} Please move a few {kind} {where}, spaced apart and flat, then press Enter: ")
        seen, ok, reasons = PP.reach_report(io, kind)
        if ok:
            print(f"  {ok} {kind} within reach now. Trying again.")
            return
        print(f"  I see {seen} {kind}, none within reach (picture: .local-data/cam/reach_view.jpg):")
        for r in reasons or [f"no {kind} found in its zone"]:
            print(f"    - {r}")
        msg = "Still none within reach."


def robot_turn(io, board, robot, cell, tag, cells):
    """The robot's move. Returns the new board only once the robot's piece is in the cell (verified by the camera).
    Failed pickups are retried after the player moves the pieces; the player is never asked to make the robot's move."""
    expected = board[:cell - 1] + robot + board[cell:]
    n = 1
    while True:
        res = PP.pick_and_place(io, robot, cell, tag=f"{tag}-r{n}" if n > 1 else tag)
        n += 1
        PP.stat("place_" + res.lower())
        if res == "PLACED":
            return expected
        if res in ("GRASP_MISSED", "NO_PIECE_IN_REACH"):
            ask_for_pieces(io, robot, res)
            continue
        if res == "DROPPED":
            PP.stat("player_adjust")
            input(f"  The {robot} fell out of the claw on the way. Put it back in its zone (in reach), then press Enter: ")
            continue
        if res == "CELL_NOT_EMPTY":
            print(f"  Cell {cell} is not empty on the camera. Waiting for the board to read {show(board)}.")
            Watcher(io, cells).stable(lambda r: True if r == board else f"waiting for the board to read {show(board)}")
            continue
        # the piece was released but the camera does not see it in the cell (WRONG_CELL / NOT_SEEN / unverified)
        PP.stat("player_fix_by_hand")
        print(f"  The {robot} did not land cleanly in cell {cell} ({res}). Please set it in cell {cell} by hand.")
        Watcher(io, cells).stable(lambda r: True if r == expected else f"waiting for the board to read {show(expected)}")
        return expected


def ask_for_pieces_camera(io, kind, why):
    """After a failed pickup: ask the player to move the robot's pieces, then wait (camera only) until the zone has
    changed and at least one piece is within reach, steady for STABLE_S."""
    seen, ok, sig0 = PP.pieces_in_reach(io, kind)
    where = ("toward the board side of the " + ZONE_TEXT[kind] if kind == "O" else
             "into the half of the X tray nearest the board (away from the robot's base)")
    if why == "NO_PIECE_IN_REACH":
        print(f"  I can see {seen} {kind} but cannot reach any. Please move a few {kind} {where}.")
    else:
        print(f"  I could not pick up a {kind}. Please move a few {kind} {where}, spaced apart.")
    t_ok = None
    while True:
        n, ok, sig = PP.pieces_in_reach(io, kind)
        good = ok > 0 and sig != sig0
        now = time.time()
        if good and sig == getattr(ask_for_pieces, "_last", None):
            t_ok = t_ok or now
            if now - t_ok >= STABLE_S:
                print(f"  thanks: {ok} {kind} within reach now. Trying again.")
                return
        else:
            t_ok = None
        ask_for_pieces._last = sig
        time.sleep(0.3)


def log_game(row):
    try:
        with open(PP.REPO / ".local-data/games.csv", "a") as f:
            f.write(",".join(str(v) for v in row) + "\n")
    except OSError as e:
        print("could not log:", e)


def choose_piece(given, previous):
    """X or O for the player; None to quit. Between games, Enter keeps the previous choice."""
    while True:
        if given:
            a, given = given, None
        else:
            hint = f" (Enter = {previous} again, q = quit)" if previous else " (q = quit)"
            a = input(f"\nWhich piece do you play this game, X or O?{hint} ")
        a = a.strip().upper()
        if a == "" and previous:
            return previous
        if a == "Q":
            return None
        if a in ("X", "O"):
            return a
        print("  Please type X or O.")


def main():
    human = choose_piece(sys.argv[1] if len(sys.argv) > 1 else None, None)
    if human is None:
        sys.exit("Cancelled; nothing moved.")
    cells = ttt_board.load_cells()
    if cells is None:
        sys.exit("No board calibration (.local-data/board_cells.json). Run scripts/ttt_board_calibrate.py first.")
    if input("Arm area clear, board empty, power cut in reach? Type GO: ").strip() != "GO":
        sys.exit("Cancelled; nothing moved.")
    io = PP.ArmIO()
    w = Watcher(io, cells)
    game = 0
    try:
        io.home(5.0)
        while True:
            if game > 0:
                human = choose_piece(None, human)
                if human is None:
                    break
            robot = "O" if human == "X" else "X"
            print(f"You play {human}, the robot plays {robot}. X moves first{' (you)' if human == 'X' else ' (the robot)'}.")
            print(f"Keep the robot's {robot} pieces in the {'half of the X tray nearest the board' if robot == 'X' else 'O box'}.")
            print("\nWaiting for an empty board (3 s)...")
            w.stable(lambda r: True if r == "." * 9 else "clear the board to start a game")
            game += 1
            board, turn, t0 = "." * 9, "X", time.time()
            print(f"=== GAME {game}: you are {human}. ===")
            while winner(board) is None and "." in board:
                if turn == robot:
                    cell = best_cell(board, robot)
                    print(f"Robot plays {robot} in cell {cell}.")
                    board = robot_turn(io, board, robot, cell, f"game{game}-{robot}{cell}", cells)
                else:
                    print(f"Your move ({human}). Place it and take your hand away.")
                    board = w.stable(human_move_check(board, human))
                    print(f"  seen: {show(board)}")
                print(f"  board: {show(board)}")
                turn = "O" if turn == "X" else "X"
            wnr = winner(board)
            result = "draw" if wnr is None else ("robot wins" if wnr == robot else "you win")
            print(f"=== GAME {game} OVER: {result.upper()} ({show(board)}) ===")
            log_game([time.strftime("%Y-%m-%d %H:%M:%S"), game, f"human={human}", f"robot={robot}", show(board), result,
                      f"{time.time() - t0:.0f}s"])
            print("Clear the board (put the pieces back in their zones).")
    except KeyboardInterrupt:
        print("\nQuitting.")
    finally:
        io.close()


if __name__ == "__main__":
    main()
