"""Tic-tac-toe where the two ArUco tags choose the robot's side (no keyboard during play).
    .venv/bin/python scripts/ttt_play_auto.py
Uncover the tag beside the pieces the ROBOT should play and cover the other one:
  only the left tag (X tray) visible  -> the robot plays X
  only the right tag (O box) visible  -> the robot plays O
  both visible or both covered        -> the robot waits (paused)
A change counts once it has held for 2 s. You may swap the tags at any time, even mid-game: the robot then plays the
other pieces from its next turn. Every game starts with X; whose turn it is follows from the pieces on the board.
Your move counts once the camera sees exactly one new piece of your symbol, steady for 3 s (as in ttt_play.py).
A game starts when the board is empty for 3 s. One-time setup of the tag pictures:  ttt_tags.py setup
"""
import pathlib, sys, time
from collections import Counter, deque
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ttt_board
import ttt_pick_place as PP
import ttt_play as G
import ttt_tags as TT

TAG_STABLE_S = 2.0
KEEP = object()        # "not settled yet": keep the previous reading


class Eyes:
    """Board and tags from the same top-camera frames, each with its own steadiness window."""

    def __init__(self, io, cells, ref, quads):
        self.io, self.cells, self.ref, self.quads = io, cells, ref, quads
        self.boards, self.sides = deque(), deque()

    def reset(self):
        self.boards.clear()
        self.sides.clear()

    def poll(self):
        f = self.io.top(0.1)
        if f is None:
            return
        now = time.time()
        self.boards.append((now, "".join(s for s, _ in ttt_board.read_board(f, self.cells))))
        self.sides.append((now, TT.robot_side(TT.scores(f, self.ref, self.quads))))
        for q, win in ((self.boards, G.STABLE_S), (self.sides, TAG_STABLE_S)):
            while q and now - q[0][0] > win:
                q.popleft()

    @staticmethod
    def _steady(q, win):
        if not q or q[-1][0] - q[0][0] < win * 0.95:
            return KEEP
        top, n = Counter(v for _, v in q).most_common(1)[0]
        tail = [v for t, v in q if q[-1][0] - t <= G.TAIL_S]
        if n / len(q) < G.STABLE_FRAC or any(v != top for v in tail):
            return KEEP
        return top

    def side(self):
        return self._steady(self.sides, TAG_STABLE_S)

    def board(self):
        return self._steady(self.boards, G.STABLE_S)


def next_piece(b):
    x, o = b.count("X"), b.count("O")
    return "X" if x == o else ("O" if x == o + 1 else None)


def robot_move(io, eyes, board, robot, game):
    cell = G.best_cell(board, robot)
    print(f"Robot plays {robot} in cell {cell}.")
    new = G.robot_turn(io, board, robot, cell, f"game{game}-{robot}{cell}", eyes.cells)   # only returns once placed
    eyes.reset()
    return new


def main():
    ref, quads = TT.load()
    if ref is None:
        sys.exit("No tag pictures yet: uncover both tags and run  .venv/bin/python scripts/ttt_tags.py setup")
    cells = ttt_board.load_cells()
    if cells is None:
        sys.exit("No board calibration (.local-data/board_cells.json).")
    print("Tag-controlled game. Left tag visible = robot X, right tag visible = robot O.")
    if input("Arm area clear, board empty, pieces in their zones, power cut in reach? Type GO: ").strip() != "GO":
        sys.exit("Cancelled; nothing moved.")
    io = PP.ArmIO()
    eyes = Eyes(io, cells, ref, quads)
    robot, board, game, said, msg_said, t0 = None, None, 0, None, None, time.time()
    try:
        io.home(5.0)
        print("\nWatching the tags. The robot waits until exactly one tag is visible (left = it plays X, right = O).")
        while True:
            eyes.poll()
            s = eyes.side()
            if s is not KEEP and s != robot:
                robot = s
                print("PAUSED: both tags visible or both covered." if robot is None else
                      f"Robot now plays {robot} (you play {'O' if robot == 'X' else 'X'}). "
                      f"Keep its pieces in the {'half of the X tray nearest the board' if robot == 'X' else 'O box'}.")
                said = None
            if robot is None:
                continue
            if board is None:                                              # between games
                b = eyes.board()
                if b is KEEP:
                    continue
                if b != "." * 9:
                    if said != "clear":
                        print("Waiting for an empty board (3 s)...")
                        said = "clear"
                    continue
                board, game, t0, said = b, game + 1, time.time(), None
                print(f"=== GAME {game}: X moves first. ===")
            w = G.winner(board)
            if w or "." not in board:
                result = "draw" if w is None else ("robot wins" if w == robot else "you win")
                print(f"=== GAME {game} OVER: {result.upper()} ({G.show(board)}) ===")
                G.log_game([time.strftime("%Y-%m-%d %H:%M:%S"), game, f"robot={robot}", "tags", G.show(board), result,
                            f"{time.time() - t0:.0f}s"])
                board, said = None, None
                print("Clear the board for the next game.")
                continue
            nxt = next_piece(board)
            if nxt is None:
                print(f"  board {G.show(board)} has an impossible number of pieces; fix it.")
                board = None
                continue
            if nxt == robot:
                board = robot_move(io, eyes, board, robot, game)
                print(f"  board: {G.show(board)}")
                said = None
                continue
            if said != ("turn", nxt, board):
                print(f"Your move ({nxt}). Place it and take your hand away.")
                said, msg_said = ("turn", nxt, board), None
            b = eyes.board()
            if b is KEEP or b == board:
                continue
            ok = G.human_move_check(board, nxt)(b)
            if ok is True:
                board = b
                print(f"  seen: {G.show(board)}")
            elif isinstance(ok, str) and msg_said != ok:
                print(f"  camera sees {G.show(b)}: {ok}")
                msg_said = ok
    except KeyboardInterrupt:
        print("\nQuitting.")
    finally:
        io.close()


if __name__ == "__main__":
    main()
