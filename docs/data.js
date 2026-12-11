// Measured numbers (self-play run 2026-12-10, 10 games, 90 moves; human-vs-robot, 6 games).
// Per-cell values come from selfplay moves.csv (10 placements per cell).
window.CELL_STATS = {
  1: { n: 10, X: 5, O: 5, mean: 15.8, median: 16.6, max: 28.5, first: 6, sec: 56 },
  2: { n: 10, X: 6, O: 4, mean: 12.8, median: 10.4, max: 23.6, first: 7, sec: 67 },
  3: { n: 10, X: 6, O: 4, mean: 11.2, median: 10.0, max: 21.4, first: 8, sec: 52 },
  4: { n: 10, X: 7, O: 3, mean: 15.0, median: 14.5, max: 28.1, first: 7, sec: 73 },
  5: { n: 10, X: 4, O: 6, mean: 14.5, median: 13.4, max: 30.0, first: 8, sec: 56 },
  6: { n: 10, X: 4, O: 6, mean: 19.0, median: 17.9, max: 35.6, first: 5, sec: 82 },
  7: { n: 10, X: 6, O: 4, mean: 16.9, median: 15.8, max: 28.9, first: 7, sec: 113 },
  8: { n: 10, X: 4, O: 6, mean: 16.2, median: 13.3, max: 25.6, first: 7, sec: 54 },
  9: { n: 10, X: 8, O: 2, mean: 26.6, median: 27.3, max: 40.5, first: 7, sec: 104 },
};

// Calibrated cell centres in the robot base frame (metres), from cell_targets.json. Cell 1 = top-left in the top camera
// (row nearest the robot). Used to lay out the 3D board exactly as on the bench.
window.CELL_XY = {
  1: [0.2029, -0.0706], 2: [0.2110, 0.0009], 3: [0.2205, 0.0850],
  4: [0.2809, -0.0858], 5: [0.2954, -0.0153], 6: [0.3124, 0.0676],
  7: [0.3595, -0.1011], 8: [0.3805, -0.0316], 9: [0.4052, 0.0502],
};

// Tag visibility score vs. covered fraction, measured on a live camera frame (human_vs_robot_results.docx, 3.3).
window.TAG_CURVE = {
  cover: [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
  L: [1.00, 0.98, 0.93, 0.85, 0.76, 0.66, 0.55, 0.40, 0.21, 0.09, 0.00],
  R: [1.00, 0.98, 0.95, 0.88, 0.80, 0.71, 0.63, 0.51, 0.40, 0.18, 0.00],
};

// Short label, one-line preview and thumbnail per cell (shown while a cell is still empty).
window.PREVIEW = {
  1: { short: "Slides", blurb: "The final presentation", thumb: "assets/img/board_read_final.jpg" },
  2: { short: "Self-play", blurb: "10 games, 90 moves, all draws", thumb: "assets/img/board_overlay.jpg" },
  3: { short: "Codebook", blurb: "Every script, file and data link", thumb: "assets/img/x_plan_retry.jpg" },
  4: { short: "Results", blurb: "92.2% board-state accuracy, 18.3 mm RMSE", thumb: "assets/plots/fig2_placement_error_cdf.png" },
  5: { short: "How it works", blurb: "Camera → board → minimax → IK → verify", thumb: "assets/img/wrist_align_done.jpg" },
  6: { short: "Bloopers", blurb: "What broke, and what we changed", thumb: "assets/img/mask_dbg.jpg" },
  7: { short: "Human vs robot", blurb: "6 games, 0 human wins", thumb: "assets/plots/hr_fig4_outcomes.png" },
  8: { short: "Calibration", blurb: "The robot is its own ruler", thumb: "assets/img/calib_touch.jpg" },
  9: { short: "Cell 9", blurb: "The hardest cell: 26.6 mm", thumb: "assets/plots/fig4_error_by_cell.png" },
};

const C = window.SITE_CONFIG;
const img = (src, cap) => `<figure><img src="assets/img/${src}" alt="${cap}" loading="lazy"><figcaption>${cap}</figcaption></figure>`;
const plot = (src, cap) => `<figure><img src="assets/plots/${src}" alt="${cap}" loading="lazy"><figcaption>${cap}</figcaption></figure>`;
const yt = (v) => v.id
  ? `<div class="video${v.vertical ? " vertical" : ""}"><iframe src="https://www.youtube-nocookie.com/embed/${v.id}" title="${v.title}" allowfullscreen loading="lazy"></iframe><p>${v.title}</p></div>`
  : "";
const soon = (what) => `<p class="soon">${what} will be linked here soon.</p>`;

window.DELIVERABLES = {
  1: {
    title: "Presentation slides",
    tag: "Deliverable",
    html: () => C.slidesUrl
      ? `<div class="embed"><iframe src="${C.slidesUrl}" title="Slides" allowfullscreen></iframe></div>
         <p><a href="${C.slidesUrl}" target="_blank" rel="noopener">Open the slides in a new tab</a></p>`
      : soon("The final presentation (Dec 11, 2026)"),
  },
  2: {
    title: "Self-play: the robot against itself",
    tag: "Deliverable",
    html: () => `<p>10 consecutive games, 90 pick-and-place moves (50 X, 40 O). Both sides used minimax with a random
      choice among equally good moves (seed = game number), so every cell got 10 placements. All 10 games were draws.</p>
      ${C.selfplayVideos.filter(v => v.id).map(yt).join("")}
      <div class="kpis">
        <div><b>10 / 10</b><span>games completed, all draws</span></div>
        <div><b>68.9%</b><span>first-try pickups (62/90)</span></div>
        <div><b>14.6 mm</b><span>median placement error</span></div>
        <div><b>15.6 min</b><span>mean game length</span></div>
      </div>
      <table class="tbl"><tr><th>Game</th><th>Final board</th><th>Time</th><th>First try</th><th>Error median / max (mm)</th></tr>
      ${[[1,"OXX/XOO/XOX",793,89,14.0,31.3],[2,"XXO/OOX/XOX",1282,67,12.6,35.6],[3,"OXX/XOO/XOX",861,56,12.1,32.6],[4,"XOX/XOO/OXX",1123,67,13.2,25.6],
         [5,"OOX/XXO/OXX",816,67,16.1,30.0],[6,"XXO/OOX/XOX",1029,78,12.6,30.2],[7,"OXO/OXX/XOX",870,78,16.3,28.0],[8,"OXO/XXO/XOX",928,56,19.8,28.9],
         [9,"XOX/XXO/OXO",795,56,18.4,40.5],[10,"XOX/XOX/OXO",861,78,12.4,28.1]]
        .map(([g,b,t,f,m,x]) => `<tr><td>${g}</td><td><code>${b}</code></td><td>${(t/60).toFixed(1)} min</td><td>${f}%</td><td>${m} / ${x}</td></tr>`).join("")}</table>
      ${plot("fig3_per_game.png", "Grasp attempts, successes and player interventions per game, with the first-try rate")}
      `,
  },
  3: {
    title: "Codebook",
    tag: "Deliverable",
    html: () => `<p>What every script does, what data it reads and writes, and how the pieces talk to each other.</p>
      <p><a class="btn" href="pages/codebook.html">Open the codebook</a>
      ${C.codeRepoUrl ? `<a class="btn ghost" href="${C.codeRepoUrl}" target="_blank" rel="noopener">GitHub repository</a>` : ""}</p>
      <pre class="term">top camera ─► board reader ─► 3-second stability rule ─► minimax ─► cell
top camera ─► piece detector ─► IK ─► arm ◄─ wrist camera check
arm gripper reading ─► held? ─► place at calibrated cell centre ─► verify board</pre>`,
  },
  4: {
    title: "Experiment design & results",
    tag: "Deliverable",
    html: () => `<div class="kpis">
        <div><b>92.2%</b><span>board-state accuracy (83/90)</span></div>
        <div><b>18.3 mm</b><span>placement RMSE</span></div>
        <div><b>68.9%</b><span>first-try pickups (62/90)</span></div>
        <div><b>10 / 10</b><span>self-play draws</span></div>
      </div>
      ${plot("fig2_placement_error_cdf.png", "Cumulative distribution of the placement error, X vs O")}
      <p><a class="btn" href="pages/results.html">Full experiment design, metrics and plots</a></p>`,
  },
  5: {
    title: "How it works",
    tag: "Method",
    html: () => `<p>Everything runs in one Python process on one Linux PC. Two USB cameras and the SO-101 servo bus are the
      only devices. No network and no learned policy.</p>
      <ol class="steps">
        <li><b>Read the board.</b> The top camera is mapped to 9 cells with a homography. Red pixels mean X, white pixels mean O.</li>
        <li><b>Wait for a steady reading.</b> A human move counts after the reading holds for 3 s (85% of frames agree).</li>
        <li><b>Choose the cell.</b> Minimax, perfect play.</li>
        <li><b>Find a piece.</b> X: red blobs, watershed split, leg angle. O: RANSAC circle on the ring's bottom edge.</li>
        <li><b>Plan and move.</b> Pixel to table (mm) with calibrated homographies, then IK to joint angles.</li>
        <li><b>Check with the wrist camera.</b> Re-locate from 9.5 cm, then check the leg sits beside the fixed finger.</li>
        <li><b>Place and verify.</b> Drop at the calibrated cell centre and re-read the board.</li>
      </ol>
      <p class="muted">We started from the public SmolVLA tic-tac-toe policy (Hashtag Robotics) and replaced it piece by piece.</p>`,
  },
  6: {
    title: "Failures & bloopers",
    tag: "Deliverable",
    html: () => `<p>Where the final system still fails (self-play, 90 moves), and what broke on the way there.</p>
      ${C.failureVideos.filter(v => v.id).map(yt).join("")}
      <div class="kpis">
        <div><b>109 / 199</b><span>grasp attempts that missed (mostly X)</span></div>
        <div><b>9</b><span>X pieces out of reach (past the base's turning stop)</span></div>
        <div><b>7</b><span>placements misread or unseen, fixed by hand</span></div>
        <div><b>32</b><span>"please move the pieces" prompts</span></div>
      </div>
      ${plot("fig7_grasp_outcomes.png", "Outcome of every grasp attempt, X vs O: the X is the hard piece")}
      <div class="gallery">
        ${img("x_plan_missed.jpg", "Five X in the tray, four detected: touching pieces merged into one blob, and the first grasp missed.")}
        ${img("reach_view.jpg", "Out of reach: the robot marks what it can reach (green) and asks the player to move a piece.")}
        ${img("mask_dbg.jpg", "Automatic grid detection on a dark wooden table: the dark-pixel mask catches everything. Replaced by 4 clicks.")}
      </div>
      `,
  },
  7: {
    title: "Human vs robot",
    tag: "Experiment",
    html: () => `<p>6 games against people. X always moved first; a human move counted after the camera saw exactly one new
      piece of the human's symbol, steady for 3 s. Nobody beat the robot.</p>
      <div class="kpis">
        <div><b>0</b><span>human wins</span></div>
        <div><b>1 W · 5 D</b><span>robot wins / draws</span></div>
        <div><b>100%</b><span>robot non-loss rate</span></div>
        <div><b>5.3 min</b><span>mean game length</span></div>
      </div>
      <table class="tbl"><tr><th>Game</th><th>Side chosen by</th><th>Robot</th><th>Result</th><th>Time</th><th>Grasps held / tried</th></tr>
      ${[[1,"keyboard","O","draw",281,"3 / 3"],[2,"keyboard","O","draw",286,"4 / 5"],[3,"keyboard","X","robot wins",286,"1 / 4"],
         [4,"keyboard","X","draw",552,"5 / 10"],[5,"keyboard","O","draw",275,"4 / 6"],[6,"ArUco tags","O","draw",239,"4 / 4"]]
        .map(([g,m,r,res,t,gr]) => `<tr><td>${g}</td><td>${m}</td><td>${r}</td><td>${res}</td><td>${(t/60).toFixed(1)} min</td><td>${gr}</td></tr>`).join("")}</table>
      ${plot("hr_fig4_outcomes.png", "Game outcomes")}
      <p class="muted">In the tag game the player picks the robot's side by covering one of two ArUco tags; covering a tag
        mid-game switches the robot's side. Try it on the board: click a tag.</p>`,
  },
  8: {
    title: "Calibration: the robot is its own ruler",
    tag: "Method",
    html: () => `<p>Every map from camera pixels to table millimetres was fitted from the arm's own touches: the arm puts its
      fingertips on a point, the top camera photographs it, we click the fingertip, and forward kinematics gives the true
      position. Click the top camera on the board to step through the real touches.</p>
      ${(C.calibrationVideos || []).filter(v => v.id).map(yt).join("") || soon("The calibration video")}
      <table class="tbl"><tr><th>Step</th><th>Tool</th><th>Result</th></tr>
        <tr><td>Board cells in the image</td><td><code>ttt_board_calibrate.py</code></td><td>4 clicked corners → 9 cells</td></tr>
        <tr><td>Board pixel → table</td><td><code>ttt_tray_calib.py board</code> + clicks</td><td>11 touches, leave-one-out median 2.6 mm</td></tr>
        <tr><td>X tray / O box maps</td><td><code>ttt_tray_calib.py</code> (+ <code>o</code>)</td><td>39 / 31 touches</td></tr>
        <tr><td>Fingertip point</td><td>0° / 180° wrist photo pairs</td><td>map error 10 → 4 mm (URDF tip off by ~8 mm)</td></tr>
        <tr><td>Table height by reach</td><td>touch heights</td><td>z = a + b·reach (the arm sags at long reach)</td></tr>
        <tr><td>O map offset</td><td>vs first O pass</td><td>pressed-in pass shifted back, 4.3 mm scatter</td></tr>
        <tr><td>Wrist camera map</td><td><code>ttt_wrist_cal.py</code></td><td>15 poses, no clicks, 2.6 mm median residual</td></tr>
        <tr><td>Wrist alignment reference</td><td><code>ttt_wrist_ref.py</code></td><td>4 hand-aligned recordings</td></tr>
        <tr><td>Cell centres</td><td><code>ttt_cell_targets.py</code></td><td>9 release points in mm</td></tr>
      </table>
      <div class="gallery">
        ${img("calib_touch.jpg", "A calibration touch on the board")}
        ${img("board_read_final.jpg", "The 9 cells from 4 clicked corners")}
      </div>`,
  },
  9: {
    title: "Cell 9, the hardest cell",
    tag: "Easter egg",
    html: () => `<p>Cell 9 is the farthest from the robot's base, about 41 cm away. The arm is fully stretched there and sags,
      so it had the largest placement error: a mean of <b>26.6 mm</b>, against 11.2 mm at cell 3.</p>
      ${plot("fig4_error_by_cell.png", "Placement error by target cell, 10 placements each")}`,
  },
};

// Board calibration touches: clicked fingertip pixel (640x480 top image) and the fingertip position from FK (mm, robot
// base frame). From board_calib/clicks.json and pt_NN/point.json.
window.CALIB_POINTS = [
  { name: "pt_00", px: [221.5, 185.5], tip: [175, -80] }, { name: "pt_01", px: [249.5, 201], tip: [204, -63] },
  { name: "pt_04", px: [406.5, 177.5], tip: [202, 66] }, { name: "pt_05", px: [433.5, 192], tip: [229, 84] },
  { name: "pt_06", px: [235.5, 253.5], tip: [264, -83] }, { name: "pt_10", px: [433.5, 246], tip: [294, 60] },
  { name: "pt_11", px: [470, 270], tip: [326, 75] }, { name: "pt_12", px: [231, 368], tip: [360, -88] },
  { name: "pt_15", px: [415, 394], tip: [403, 3] }, { name: "pt_16", px: [492, 352.5], tip: [391, 59] },
  { name: "pt_17", px: [538.5, 384.5], tip: [417, 77] },
];

// Wrist-camera alignment of one real X pickup (self-play game 1, move 1, try 2), in order.
window.WRIST_STEPS = [
  { img: "step_coarse", title: "Coarse look from 9.5 cm", text: "The claw hovers 9.5 cm over the X planned by the top camera. A calibrated wrist map (15 poses, no clicks) turns the red blob into the X's true table position, and the grasp is re-planned." },
  { img: "step_0", title: "Hover at 3 cm: measure", text: "Green is the leg seen now. Cyan is the reference: where the leg sits when a person lined the jaws up by hand (median of 4 recordings). They are apart." },
  { img: "step_probe_side", title: "Probe: move 4 mm sideways", text: "A deliberate small move. How far the green line shifts gives pixels per millimetre, measured on the spot." },
  { img: "step_probe_roll", title: "Probe: turn the wrist 5°", text: "How much the green line tilts gives degrees in the image per degree of wrist roll." },
  { img: "step_1", title: "Correction 1", text: "Side shift and wrist turn computed from the two probes, then a new look." },
  { img: "step_2", title: "Correction 2", text: "Closer. The loop repeats up to 4 times." },
  { img: "step_3", title: "Correction 3", text: "Within a few millimetres." },
  { img: "step_4", title: "Aligned", text: "Green covers cyan: within 2 mm and 4°. The claw goes down." },
  { img: "step_bottom", title: "Bottom check, jaws open", text: "At the table: the leg must sit beside the fixed (left) finger and reach past the fingertips. Otherwise the claw lifts 12 mm, shifts and checks again. 37 such shifts in self-play." },
];

window.INFO = {
  top: {
    tag: "Sensor · top camera",
    title: "Top camera: reads the board, finds the pieces",
    html: () => `<p>A fixed 640×480 USB camera at the far edge of the table. It reads the 9 cells, finds the X and O pieces
      in their zones, and checks every placement. To turn its pixels into millimetres, the arm calibrated it by touch.</p>
      <h3>1 · The arm is the ruler</h3>
      <p class="muted">Pick a touch. The pink dot is the clicked fingertip; FK gives its true table position.</p>
      <div class="calib">
        <div class="calib-view"><img id="calibImg" alt="Calibration touch"><span class="dot" id="calibDot"></span></div>
        <div class="calib-side">
          <div class="calib-strip" id="calibStrip"></div>
          <pre class="term" id="calibPair"></pre>
          <p class="muted">11 pixel ↔ table pairs → least-squares homography <b>H</b> (3×3) for the board plane.
            Leave-one-out error: median <b>2.6 mm</b>. The X tray (39 points) and O box (31) have their own maps.</p>
        </div>
      </div>
      <h3>2 · Board detection</h3>
      <div class="gallery">
        <figure><img src="assets/img/board_read_final.jpg" alt=""><figcaption>4 clicked corners of the centre cell → 9 cells. Inner 60% of each: red &gt; 5% → X, white 6–60% → O.</figcaption></figure>
        <figure><img src="assets/img/mask_dbg.jpg" alt=""><figcaption>What we tried first: finding the bars automatically. On a dark wooden table the dark-pixel mask catches everything.</figcaption></figure>
      </div>
      <pre class="term">$ top camera reads: O.XXOOXOX   (O.X/XOO/XOX)
    O . X      0.29 0.00 0.30
    X O O      0.27 0.24 0.23
    X O X      0.15 0.23 0.07      ← red / white fraction per cell</pre>
      <p class="muted">A human move counts only when the reading holds for 3 s (85% of frames agree). Board-state accuracy in self-play: 83/90 = 92.2%. Tip: click the camera picture (bottom right) for the colour-mask view.</p>`,
    init(root) {
      const img = root.querySelector("#calibImg"), dot = root.querySelector("#calibDot"), pair = root.querySelector("#calibPair"), strip = root.querySelector("#calibStrip");
      const pick = (i) => {
        const p = window.CALIB_POINTS[i];
        img.src = `assets/img/calib/${p.name}.jpg`;
        dot.style.left = (p.px[0] / 640 * 100) + "%"; dot.style.top = (p.px[1] / 480 * 100) + "%";
        pair.textContent = `${p.name}\npixel (u, v) = (${p.px[0]}, ${p.px[1]})\nFK fingertip (x, y) = (${p.tip[0]}, ${p.tip[1]}) mm`;
        strip.querySelectorAll("button").forEach((b, k) => b.classList.toggle("on", k === i));
      };
      window.CALIB_POINTS.forEach((p, i) => {
        const b = document.createElement("button"); b.textContent = p.name.replace("pt_", "");
        b.onclick = () => pick(i); strip.appendChild(b);
      });
      pick(0);
    },
  },
  wrist: {
    tag: "Sensor · wrist camera",
    title: "Wrist camera: finishes what the top camera starts",
    html: () => `<p>A small camera on the gripper, looking down between the jaws. The top camera gets the claw within a
      couple of centimetres; the wrist camera closes the gap for the X, the harder piece. Step through one real pickup.</p>
      <div class="stepper">
        <div class="step-view"><img id="stepImg" alt="Wrist camera frame"><span class="step-n" id="stepN"></span></div>
        <div class="step-text"><h3 id="stepTitle"></h3><p id="stepText"></p>
          <div class="step-ctl"><button id="stepPrev">←</button><button id="stepPlay">▶ play</button><button id="stepNext">→</button></div>
          <div class="step-dots" id="stepDots"></div>
        </div>
      </div>
      <p class="muted">Green = leg detected now · cyan = reference. In self-play the wrist camera re-planned 77 grasps and shifted 37 at the bottom check.</p>`,
    init(root) {
      const S = window.WRIST_STEPS; let i = 0, timer = null;
      const img = root.querySelector("#stepImg"), dots = root.querySelector("#stepDots");
      S.forEach((_, k) => { const d = document.createElement("button"); d.onclick = () => { stop(); show(k); }; dots.appendChild(d); });
      const show = (k) => {
        i = (k + S.length) % S.length;
        img.src = `assets/img/wrist/${S[i].img}.jpg`;
        root.querySelector("#stepN").textContent = `${i + 1} / ${S.length}`;
        root.querySelector("#stepTitle").textContent = S[i].title;
        root.querySelector("#stepText").textContent = S[i].text;
        dots.querySelectorAll("button").forEach((d, k2) => d.classList.toggle("on", k2 === i));
      };
      const stop = () => { clearInterval(timer); timer = null; root.querySelector("#stepPlay").textContent = "▶ play"; };
      root.querySelector("#stepPrev").onclick = () => { stop(); show(i - 1); };
      root.querySelector("#stepNext").onclick = () => { stop(); show(i + 1); };
      root.querySelector("#stepPlay").onclick = () => {
        if (timer) return stop();
        root.querySelector("#stepPlay").textContent = "❚❚ pause";
        timer = setInterval(() => { if (!root.isConnected) return stop(); show(i + 1); }, 1800);
      };
      show(0);
    },
  },
};
