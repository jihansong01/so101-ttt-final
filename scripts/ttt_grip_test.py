"""X grip test: N pick-and-place trials of the X into the board, exactly as in a game (default 15).
    .venv/bin/python scripts/ttt_grip_test.py                    (15 trials, label "rubber")
    .venv/bin/python scripts/ttt_grip_test.py 15 rubber_tips      (N trials, label for the output folder)
    .venv/bin/python scripts/ttt_grip_test.py 16 rubber 4         (... and a batch size: clear the board every 4 trials,
                                                                   e.g. when only 4 X pieces are available)
Cells are filled in a fixed order (5 1 3 7 9 2 4 6 8); after 9 placements, take the X's off the board and put them back
in the X tray (half nearest the board): the test continues once the camera sees an empty board.
First it closes the EMPTY claw in the air and reads the jaw: with thicker (rubber) tips an empty claw reads higher, and
if that reaches the holding threshold the threshold is raised for this run, so a miss cannot count as a hold.
Per trial: grasp attempts, failed grabs, first try, no piece seen, out of reach, player adjustments, wrist corrections,
jaw reading when holding, placement error (top camera, mm), time. Compared at the end with the X moves of the last
10-game self-play run (no rubber tips). Output: .local-data/grip_test/<date_time>_<label>/ trials.csv, summary.txt,
session.mp4, plots/
"""
import csv, glob, pathlib, sys, time
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ttt_board
import ttt_pick_place as PP
import ttt_play as G
import ttt_selfplay as S
import ttt_top_grasp as TG

ORDER = [5, 1, 3, 7, 9, 2, 4, 6, 8]


def empty_claw_reading(io):
    io.home(TG.OPEN_JAW)
    q = [io.read()[k] for k in PP.KEYS]
    io.move(q, 1.0, 0.8)                                   # close the empty claw (same squeeze as a grasp)
    time.sleep(0.8)
    g = io.read()["gripper"]
    io.move(q, 5.0, 0.5)
    return g


def baseline():
    runs = sorted(glob.glob(str(PP.REPO / ".local-data/selfplay/*/moves.csv")))
    if not runs:
        return None
    M = [r for r in csv.DictReader(open(runs[-1])) if r["piece"] == "X"]
    e = np.array([float(r["placement_error_mm"]) for r in M if r["placement_error_mm"]])
    tries = sum(int(r["grasp_tries"]) for r in M)
    return {"run": pathlib.Path(runs[-1]).parent.name, "n": len(M), "tries": tries, "success": len(M) / tries,
            "first": np.mean([int(r["first_try"]) for r in M]), "per_move": tries / len(M),
            "adjust": sum(int(r["player_adjust"]) for r in M), "oor": sum(int(r["seen_out_of_reach"]) for r in M),
            "err_med": float(np.median(e)), "err_rmse": float(np.sqrt(np.mean(e ** 2))),
            "time_med": float(np.median([float(r["seconds"]) for r in M]))}


def held_jaws(since, tag_prefix):
    out = []
    for r in csv.reader(open(PP.REPO / ".local-data/grasp_results.csv")):
        if len(r) >= 10 and r[0] >= since and r[1].startswith(tag_prefix) and r[9] == "held":
            out.append(float(r[8]))
    return out


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 15
    label = sys.argv[2] if len(sys.argv) > 2 else "rubber"
    batch = int(sys.argv[3]) if len(sys.argv) > 3 else 9
    cells = ttt_board.load_cells()
    targets = S.json.load(open(PP.REPO / ".local-data/cell_targets.json"))["cell_xy_m"]
    Hb = S.board_map()
    out = PP.REPO / ".local-data/grip_test" / f"{time.strftime('%Y%m%d_%H%M%S')}_{label}"
    out.mkdir(parents=True, exist_ok=True)
    print(f"X grip test: {n} trials in batches of {batch} ({label}). Output: {out}")
    if input("Board empty, X's in the half of the X tray nearest the board, power cut in reach? Type GO: ").strip() != "GO":
        sys.exit("Cancelled; nothing moved.")
    io = PP.ArmIO()
    rec = S.Recorder(io)
    w = G.Watcher(io, cells)
    rows = []
    try:
        g_empty = empty_claw_reading(io)
        lo, hi = TG.HOLD_RANGE
        note = f"empty closed claw reads {g_empty:.1f} (holding threshold {lo:.1f})"
        if g_empty >= lo - 0.8:
            TG.HOLD_RANGE = (g_empty + 1.0, hi)
            note += f" -> threshold raised to {TG.HOLD_RANGE[0]:.1f} for this run"
        print("  " + note)
        rec.start(out / "session.mp4")
        board, since = "." * 9, time.strftime("%Y-%m-%d %H:%M:%S")
        for i in range(1, n + 1):
            cell = ORDER[(i - 1) % 9]
            if board[cell - 1] != "." or (i > 1 and (i - 1) % batch == 0):
                rec.label = "waiting for an empty board"
                print(f"\nBatch done: take the X's off the board and put them back in the X tray (half nearest the board).")
                w.stable(lambda r: True if r == "." * 9 else "clear the board to continue")
                board = "." * 9
            rec.label = f"trial {i}/{n}: X -> cell {cell}"
            print(f"\nTrial {i}/{n}: X into cell {cell}")
            s0, t0 = S.snapshot(), time.time()
            tag = f"grip{i:02d}-X{cell}"
            board = G.robot_turn(io, board, "X", cell, tag, cells)
            d = S.snapshot() - s0
            err = S.piece_offset_mm(io.top(0.3), cell, "X", cells, Hb, targets)
            jaws = held_jaws(since, tag)
            row = {"trial": i, "cell": cell, "seconds": round(time.time() - t0), "grasp_tries": d["grasp_tries"],
                   "grasp_failed": d["grasp_failed"], "first_try": int(d["grasp_tries"] == 1),
                   "no_piece_seen": d["no_piece_seen"], "seen_out_of_reach": d["seen_out_of_reach"],
                   "player_adjust": d["player_adjust"], "player_fix_by_hand": d["player_fix_by_hand"],
                   "wrist_coarse_replans": d["wrist_coarse_replans"], "bottom_shifts": d["bottom_shifts"],
                   "jaw_when_held": jaws[-1] if jaws else "",
                   "placement_error_mm": "" if err is None else round(err[0], 1),
                   "error_x_mm": "" if err is None else round(err[1][0], 1), "error_y_mm": "" if err is None else round(err[1][1], 1)}
            rows.append(row)
            with open(out / "trials.csv", "w", newline="") as f:
                wr = csv.DictWriter(f, fieldnames=list(row.keys()))
                wr.writeheader()
                wr.writerows(rows)
            print(f"  done in {row['seconds']} s: {row['grasp_tries']} grasp tries, first try {'yes' if row['first_try'] else 'no'}"
                  + ("" if err is None else f", {err[0]:.0f} mm from the cell centre"))
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        rec.stop()
        rec.run = False
        io.close()
    if not rows:
        return
    k = len(rows)
    tries = sum(r["grasp_tries"] for r in rows)
    e = np.array([r["placement_error_mm"] for r in rows if r["placement_error_mm"] != ""])
    jaws = [r["jaw_when_held"] for r in rows if r["jaw_when_held"] != ""]
    res = {"n": k, "tries": tries, "success": k / tries if tries else 0, "first": np.mean([r["first_try"] for r in rows]),
           "per_move": tries / k, "adjust": sum(r["player_adjust"] for r in rows),
           "oor": sum(r["seen_out_of_reach"] for r in rows), "err_med": float(np.median(e)) if len(e) else float("nan"),
           "err_rmse": float(np.sqrt(np.mean(e ** 2))) if len(e) else float("nan"),
           "time_med": float(np.median([r["seconds"] for r in rows]))}
    base = baseline()
    L = [f"X grip test ({label}): {k} trials", f"  {note}",
         f"  grasp success per attempt: {res['success'] * 100:.1f}% ({k}/{tries})",
         f"  first-try pickups: {res['first'] * 100:.1f}% | attempts per trial: {res['per_move']:.2f} (max {max(r['grasp_tries'] for r in rows)})",
         f"  failed grabs: {sum(r['grasp_failed'] for r in rows)} | no piece seen: {sum(r['no_piece_seen'] for r in rows)} | "
         f"out of reach: {res['oor']} | player adjustments: {res['adjust']} | fixes by hand: {sum(r['player_fix_by_hand'] for r in rows)}",
         f"  wrist corrections: {sum(r['wrist_coarse_replans'] for r in rows)} coarse re-plans, {sum(r['bottom_shifts'] for r in rows)} bottom-check shifts",
         f"  jaw reading when holding: {np.median(jaws):.1f} (range {min(jaws):.1f}-{max(jaws):.1f})" if jaws else "  jaw reading when holding: -",
         f"  placement error: median {res['err_med']:.1f} mm, RMSE {res['err_rmse']:.1f} mm (n={len(e)})",
         f"  time per trial: median {res['time_med']:.0f} s"]
    if base:
        L += [f"Compared with the X moves of self-play run {base['run']} (no rubber tips, n={base['n']}):",
              f"  grasp success per attempt {base['success'] * 100:.1f}% -> {res['success'] * 100:.1f}%",
              f"  first-try pickups {base['first'] * 100:.1f}% -> {res['first'] * 100:.1f}%",
              f"  attempts per move {base['per_move']:.2f} -> {res['per_move']:.2f}",
              f"  player adjustments per move {base['adjust'] / base['n']:.2f} -> {res['adjust'] / k:.2f}",
              f"  placement error median {base['err_med']:.1f} -> {res['err_med']:.1f} mm, RMSE {base['err_rmse']:.1f} -> {res['err_rmse']:.1f} mm",
              f"  time per move median {base['time_med']:.0f} -> {res['time_med']:.0f} s"]
    (out / "summary.txt").write_text("\n".join(L) + "\n")
    print("\n" + "\n".join(L) + f"\nFiles in {out}")
    plots(out, rows, base)


def plots(out, rows, base):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    (out / "plots").mkdir(exist_ok=True)
    plt.rcParams.update({"font.size": 11, "axes.grid": True, "grid.alpha": 0.3})
    t = [r["trial"] for r in rows]
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    ax.bar(t, [r["grasp_tries"] for r in rows], color=["#2ca02c" if r["first_try"] else "#ff7f0e" for r in rows])
    ax.set_xlabel("Trial number"); ax.set_ylabel("Grasp attempts needed"); ax.set_xticks(t)
    ax.set_title("Grasp attempts per trial (green = first try)"); fig.tight_layout(); fig.savefig(out / "plots/grip_attempts_per_trial.png", dpi=150)
    if base:
        k = len(rows); tries = sum(r["grasp_tries"] for r in rows)
        vals = [(base["success"] * 100, k / tries * 100), (base["first"] * 100, np.mean([r["first_try"] for r in rows]) * 100)]
        fig, ax = plt.subplots(figsize=(6.5, 4.2)); x = np.arange(2)
        ax.bar(x - 0.2, [v[0] for v in vals], 0.4, label="Without rubber tips (self-play X)", color="#999")
        ax.bar(x + 0.2, [v[1] for v in vals], 0.4, label="With rubber tips (this test)", color="#2ca02c")
        for i, v in enumerate(vals):
            ax.text(i - 0.2, v[0] + 1.5, f"{v[0]:.0f}%", ha="center"); ax.text(i + 0.2, v[1] + 1.5, f"{v[1]:.0f}%", ha="center")
        ax.set_xticks(x); ax.set_xticklabels(["Grasp success per attempt", "First-try pickup rate"]); ax.set_ylabel("Rate (%)")
        ax.set_ylim(0, 110); ax.set_xlabel("Metric"); ax.set_title("X grip: rubber tips vs. no tips"); ax.legend(fontsize=9)
        fig.tight_layout(); fig.savefig(out / "plots/grip_rubber_vs_baseline.png", dpi=150)


if __name__ == "__main__":
    main()
