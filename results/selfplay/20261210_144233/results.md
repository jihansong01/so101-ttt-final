# Self-play experiment: results (run 20261210_144233)

## Experiment
- **What was tested:** the full vision-guided pick-and-place system. The estimator part is the top camera locating
  pieces and reading the board, plus wrist-camera refinement for the X. The robot played against itself (both X and
  O), with perfect play (minimax) and a random choice among equally good moves (seed = game number).
- **Scale:** 10 consecutive games of 9 moves each (90 pick-and-place moves: 50 X, 40 O). Every game ended in a draw,
  as expected for perfect play on both sides.
- **Measurements:** every move was logged (grasp attempts, failures, out-of-reach cases, player interventions, wrist
  corrections, time). After each placement, the top camera measured where the piece landed. Each game was also
  video-recorded (game_01.mp4 ... game_10.mp4).

## Performance measures
- **Placement error** of move i, with p̂_i the measured piece centre and c_k the calibrated centre of target cell k:
  e_i = || p̂_i − c_k ||₂
- **Root-mean-square error:** RMSE = sqrt( (1/N) Σ e_i² )
- **Systematic bias:** b = (1/N) Σ (p̂_i − c_k)
- **Repeatability:** σ_r = sqrt( (1/N) Σ || (p̂_i − c_k) − b ||² ). These satisfy RMSE² = ||b||² + σ_r².
- **Grasp success rate:** S = N_held / N_attempts
- **First-try success rate:** F = N_first-try / N_moves (moves picked up with exactly one grasp attempt)
- **Board-state accuracy:** A = N_verified / N_moves (placements the board reader confirmed in the right cell)
- **Intervention rate:** I = N_interventions / N_moves

## Results

| Metric | All | X | O |
|---|---|---|---|
| Moves (pick-and-place) | 90 | 50 | 40 |
| Grasp attempts | 199 | 152 | 47 |
| Grasp success rate S | 45.2% | 32.9% | 85.1% |
| First-try success rate F (one attempt) | 57.8% (52/90) | 32.0% (16/50) | 90.0% (36/40) |
| Attempts per move, mean (max) | 2.21 (8) | 3.04 (8) | 1.18 (4) |
| No piece seen in zone | 1 | 1 | 0 |
| Piece seen but out of reach | 9 | 9 | 0 |
| Player "move the pieces" prompts | 32 | 31 | 1 |
| Placements fixed by hand | 7 | 5 | 2 |
| Wrist coarse re-plans / bottom-check shifts | 77 / 37 | 77 / 37 | n/a |
| Placement error, median | 14.6 mm | 18.4 mm | 12.8 mm |
| Placement error, mean | 16.4 mm | 18.9 mm | 13.4 mm |
| Placement RMSE | 18.3 mm | 20.4 mm | 15.3 mm |
| 90th percentile / max | 28.0 / 40.5 mm | 29.0 / 35.6 mm | 20.8 / 40.5 mm |
| Bias b (x, y) | (+0.9, −1.8) mm | (+6.4, −4.2) mm | (−6.1, +1.2) mm |
| Repeatability σ_r | 18.2 mm | 18.9 mm | 14.0 mm |
| Within 10 mm / 20 mm | 21% / 70% | 14% / 56% | 30% / 88% |
| Time per move, median (max) | 66 s (326 s) | 122 s (326 s) | 52 s (126 s) |

- **Games:** 10 played, 10 completed, 10 draws. Mean 936 s (15.6 min) per game, range 793–1282 s.
- **Board-state accuracy A:** 83/90 = 92.2% of placements were confirmed in the right cell. The other 7 were 4 read
  as the wrong cell and 3 not seen; all were set right by hand.
- **Placement error by cell (mean, mm):** 1: 15.8, 2: 12.8, 3: 11.2, 4: 15.0, 5: 14.5, 6: 19.0, 7: 16.9, 8: 16.2,
  9: 26.6. Cell 9 is the farthest from the robot.
- **First-try rate over time:** 58% in games 1–5 and 58% in games 6–10, so no drift over the session.

## Plots (plots/)
1. **fig1_placement_error_scatter.png:** x/y placement error per move, coloured by piece type; + marks the bias.
2. **fig2_placement_error_cdf.png:** cumulative distribution of the placement error e.
3. **fig3_per_game.png:** grasp attempts, successes, interventions and first-try rate per game.
4. **fig4_error_by_cell.png:** placement error by target cell.
5. **fig5_grasp_attempts.png:** grasp attempts needed per move, X vs O.
6. **fig6_time_per_move.png:** move duration, X vs O.
7. **fig7_grasp_outcomes.png:** held vs missed for every grasp attempt.

## Notes for interpretation
- **No independent ground truth:** placement error is measured by the same top camera, in the board plane, so it
  includes the camera's own measurement error. Piece tops stand about 1.5 cm above the board, which also shifts
  them in the angled view.
- **Hand-fixed moves:** for the 7 placements fixed by hand, the error was measured after the fix.
- **X vs O:** X pickups are the weak point (33% per attempt, 32% picked with one attempt), even with the wrist-camera
  corrections. O pickups succeed 85% per attempt (90% with one attempt). All 9 out-of-reach cases were X's at the robot-base side of the tray.
