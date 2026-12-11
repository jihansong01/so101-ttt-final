import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { STLLoader } from "three/addons/loaders/STLLoader.js";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";

const CFG = window.SITE_CONFIG, STATS = window.CELL_STATS, DELIV = window.DELIVERABLES, PREVIEW = window.PREVIEW;
const POSES = window.POSES, TAG = window.TAG_CURVE, INFO = window.INFO;
const D2R = Math.PI / 180;
document.getElementById("team").textContent = `${CFG.team} · ${CFG.course}`;

// ===================================================================================================================
// Renderer, scene, lights
// ===================================================================================================================
const canvas = document.getElementById("scene");
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.setClearColor(0x000000, 0);
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 0.95;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
const scene = new THREE.Scene();
scene.environment = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(renderer), 0.04).texture;

const key = new THREE.DirectionalLight(0xffffff, 2.3);
key.position.set(0.7, 1.6, 0.8);
key.castShadow = true;
key.shadow.mapSize.set(2048, 2048);
key.shadow.radius = 5;
key.shadow.bias = -0.0004;
Object.assign(key.shadow.camera, { left: -0.6, right: 0.6, top: 0.6, bottom: -0.6, near: 0.1, far: 4 });
scene.add(key);
const rim = new THREE.DirectionalLight(0xbfd8ff, 1.2);          // from behind the robot: separates white parts from the table
rim.position.set(-1.3, 0.9, 0.25); scene.add(rim);
scene.add(new THREE.HemisphereLight(0xeef5ff, 0xa9bbd6, 0.6));

const floor = new THREE.Mesh(new THREE.PlaneGeometry(6, 6), new THREE.ShadowMaterial({ opacity: 0.16 }));
floor.rotation.x = -Math.PI / 2; floor.position.y = -0.021; floor.receiveShadow = true; scene.add(floor);

// Board frame "B" (z up, metres): origin at the board centre, x toward the viewer (rows 1-3 -> 7-9), y to the viewer's
// right. Robot base, board centre and top camera sit on one line (B y = 0), at the real base-to-board distance.
const rig = new THREE.Group();
rig.rotation.x = -Math.PI / 2;
scene.add(rig);
rig.updateMatrixWorld();
// modelled layout (tidy and symmetric; not the bench measurements): a slightly larger board, real base distance
const PITCH = 0.094;
const BASE_X = -0.30;
const B2W = (x, y, z = 0) => rig.localToWorld(new THREE.Vector3(x, y, z));
const rigQinv = rig.getWorldQuaternion(new THREE.Quaternion()).invert();

const physical = (color, o = {}) => new THREE.MeshPhysicalMaterial({ color, roughness: 0.45, metalness: 0, clearcoat: 0.15, ...o });
function addMesh(geo, material, parent = rig, shadow = true) {
  const m = new THREE.Mesh(geo, material);
  m.castShadow = shadow; m.receiveShadow = true;
  parent.add(m);
  return m;
}

// table slab: mid grey so the white robot and the white O pieces stand out
const SLAB = { x: -0.09, w: 0.98, d: 0.92 };
const slab = addMesh(new RoundedBoxGeometry(SLAB.w, SLAB.d, 0.02, 4, 0.008), physical(0xc4d0e1, { roughness: 0.85, clearcoat: 0.1 }), rig, false);
slab.position.set(SLAB.x, 0, -0.0101);
const grid = new THREE.GridHelper(0.88, 22, 0x8fb0de, 0x9fbbe2);
grid.material.transparent = true; grid.material.opacity = 0.22; grid.position.set(SLAB.x, 0.0003, 0); scene.add(grid);

// ===================================================================================================================
// Board: four rounded bars, square, real pitch
// ===================================================================================================================
const barMat = new THREE.MeshStandardMaterial({ color: 0x1c2333, roughness: 0.92, metalness: 0 });   // matte, like the printed board
const BAR_R = 0.0078, BAR_LEN = 3 * PITCH - 2 * BAR_R;
for (const s of [-0.5, 0.5]) {
  const a = addMesh(new THREE.CapsuleGeometry(BAR_R, BAR_LEN, 6, 18), barMat);
  a.position.set(s * PITCH, 0, BAR_R * 0.38); a.scale.z = 0.38;
  const b = addMesh(new THREE.CapsuleGeometry(BAR_R, BAR_LEN, 6, 18), barMat);
  b.rotation.z = Math.PI / 2; b.position.set(0, s * PITCH, BAR_R * 0.38); b.scale.z = 0.38;
}
const cellB = (n) => { const r = Math.floor((n - 1) / 3), c = (n - 1) % 3; return new THREE.Vector3((r - 1) * PITCH, (c - 1) * PITCH, 0); };
const pads = [], outlines = [];
for (let n = 1; n <= 9; n++) {
  const pad = new THREE.Mesh(new THREE.PlaneGeometry(PITCH * 0.86, PITCH * 0.86),
    new THREE.MeshBasicMaterial({ color: 0x3b82f6, transparent: true, opacity: 0, depthWrite: false }));
  pad.position.copy(cellB(n)).setZ(0.0008); pad.userData.cell = n; rig.add(pad); pads.push(pad);
  const s = PITCH * 0.4, pts = [[-s, -s], [s, -s], [s, s], [-s, s]].map(([x, y]) => new THREE.Vector3(x, y, 0));
  const ol = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: 0x3b82f6, transparent: true, opacity: 0 }));
  ol.position.copy(cellB(n)).setZ(0.001); rig.add(ol); outlines.push(ol);
}

// camera-overlay layer, seen only in the top-camera picture: green cells and "n:." labels like board_overlay.jpg
const OVERLAY = 1, WORLD_ONLY = 2;
const overlayLabels = {};
function labelTexture(text) {
  const c = document.createElement("canvas"); c.width = 128; c.height = 64;
  const g = c.getContext("2d");
  g.font = "bold 40px Menlo, monospace"; g.fillStyle = "#ff00ff"; g.textAlign = "center"; g.textBaseline = "middle";
  g.fillText(text, 64, 34);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}
for (let n = 1; n <= 9; n++) {
  const s = PITCH / 2 * 0.98, pts = [[-s, -s], [s, -s], [s, s], [-s, s]].map(([x, y]) => new THREE.Vector3(x, y, 0));
  const g = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: 0x22e05a }));
  g.position.copy(cellB(n)).setZ(0.0015); g.layers.set(OVERLAY); rig.add(g);
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: labelTexture(`${n}:.`), depthTest: false }));
  sp.scale.set(0.05, 0.025, 1); sp.position.copy(cellB(n)).setZ(0.03); sp.layers.set(OVERLAY); rig.add(sp);
  overlayLabels[n] = sp;
}
const setOverlayLabel = (n, sym) => { overlayLabels[n].material.map.dispose(); overlayLabels[n].material.map = labelTexture(`${n}:${sym}`); };

// ===================================================================================================================
// URDF loader (SO-101 with wrist camera, TheRobotStudio/SO-ARM100). Links, joints, STL visuals with scale.
// ===================================================================================================================
const loadingText = document.getElementById("loadingText");
// moving jaw colour: amber while closing, blue while holding a piece, white when open
const jaw = { mat: null, state: "open", c: new THREE.Color(0xf7f6f2) };
const JAW_COL = { open: new THREE.Color(0xf7f6f2), closing: new THREE.Color(0xffb020), holding: new THREE.Color(0x1d6bff) };
async function loadURDF(url) {
  const xml = new DOMParser().parseFromString(await (await fetch(url)).text(), "text/xml");
  const base = url.slice(0, url.lastIndexOf("/") + 1);
  const mats = { "3d_printed": physical(0xf7f6f2, { roughness: 0.38, clearcoat: 0.35 }), sts3215: physical(0x1b1c20, { roughness: 0.45 }) };
  const stl = new STLLoader(), cache = {};
  let done = 0, total = 0;
  const geo = (f) => cache[f] || (total++, cache[f] = new Promise((res, rej) => stl.load(base + f, (g) => {
    g.computeVertexNormals(); done++; loadingText.textContent = `Loading the SO-101 meshes… ${done}/${total}`; res(g);
  }, undefined, rej)));
  const vec = (s, d = "0 0 0") => (s || d).trim().split(/\s+/).map(Number);
  const place = (obj, origin) => {
    if (!origin) return;
    obj.position.fromArray(vec(origin.getAttribute("xyz")));
    const [r, p, y] = vec(origin.getAttribute("rpy"));
    obj.rotation.set(r, p, y, "ZYX");
  };
  const links = {}, joints = {}, jobs = [];
  mats.jaw = physical(0xf7f6f2, { roughness: 0.38, clearcoat: 0.35, emissive: 0x000000 }); jaw.mat = mats.jaw;
  for (const L of xml.querySelectorAll("robot > link")) {
    const g = new THREE.Group(); g.name = L.getAttribute("name"); links[g.name] = g;
    for (const V of L.querySelectorAll("visual")) {
      const mesh = V.querySelector("geometry > mesh");
      if (!mesh) continue;
      const holder = new THREE.Group(); place(holder, V.querySelector("origin")); g.add(holder);
      const sc = mesh.getAttribute("scale"); if (sc) holder.scale.fromArray(vec(sc));
      const mname = V.querySelector("material")?.getAttribute("name");
      const claw = g.name.startsWith("moving_jaw") || (g.name === "gripper_link" && mname !== "sts3215");
      const m = claw ? mats.jaw : mats[mname] || mats["3d_printed"];
      jobs.push(geo(mesh.getAttribute("filename")).then((gg) => {
        const me = new THREE.Mesh(gg, m); me.castShadow = me.receiveShadow = true; holder.add(me);
      }));
    }
  }
  const children = new Set();
  for (const J of xml.querySelectorAll("robot > joint")) {
    const parent = J.querySelector("parent").getAttribute("link"), child = J.querySelector("child").getAttribute("link");
    children.add(child);
    const frame = new THREE.Group(); place(frame, J.querySelector("origin"));
    const motion = new THREE.Group(); frame.add(motion); motion.add(links[child]); links[parent].add(frame);
    const axis = new THREE.Vector3(...vec(J.querySelector("axis")?.getAttribute("xyz"), "0 0 1"));
    if (axis.lengthSq() > 0) axis.normalize();
    joints[J.getAttribute("name")] = { frame, set: (a) => motion.quaternion.setFromAxisAngle(axis, a) };
  }
  await Promise.all(jobs);
  const root = Object.values(links).find((l) => !children.has(l.name));
  return { root, links, joints };
}

// ===================================================================================================================
// Robot pose control: recorded joint angles (deg), eased joint-space moves like ArmIO.move(), IK for cell targets
// ===================================================================================================================
const JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"];
let robot = null, tipObj = null;
const q = POSES.start.slice();
function applyPose(pose = q) {
  if (!robot) return;
  JOINTS.forEach((j, i) => robot.joints[j].set(pose[i] * D2R));
  robot.joints.gripper.set(Math.max(pose[5], 0) * D2R);
}
const tweens = [];
const smoother = (t) => t * t * t * (t * (t * 6 - 15) + 10);
function tween(ms, fn) { return new Promise((res) => tweens.push({ t0: performance.now(), ms, fn, res })); }
function moveJ(goal, speedDps = 95, minMs = 380) {
  const from = q.slice(), to = goal.slice();
  const span = Math.max(...to.slice(0, 5).map((v, i) => Math.abs(v - from[i])));
  return tween(Math.max(minMs, span / speedDps * 1000), (k) => {
    const e = smoother(k);
    for (let i = 0; i < 6; i++) q[i] = from[i] + (to[i] - from[i]) * e;
  });
}
const withLift = (p, d, grip) => [p[0], p[1] + d, p[2], p[3], p[4], grip ?? p[5]];

const _v = new THREE.Vector3(), _q = new THREE.Quaternion(), DOWN = new THREE.Vector3(0, 0, -1);
function fk(pose) {                         // fingertip position and approach axis in B for a joint pose (q restored)
  applyPose(pose); robot.root.updateMatrixWorld(true);
  const p = rig.worldToLocal(tipObj.getWorldPosition(new THREE.Vector3()));
  const a = new THREE.Vector3(0, 0, 1).applyQuaternion(tipObj.getWorldQuaternion(_q)).applyQuaternion(rigQinv);
  applyPose(q);
  return { p, a };
}
const tipNow = () => { robot.root.updateMatrixWorld(true); return rig.worldToLocal(tipObj.getWorldPosition(new THREE.Vector3())); };
function solve4(A, b) {                    // 4x4 Gaussian elimination
  const M = A.map((r, i) => [...r, b[i]]);
  for (let c = 0; c < 4; c++) {
    let p = c; for (let r = c + 1; r < 4; r++) if (Math.abs(M[r][c]) > Math.abs(M[p][c])) p = r;
    [M[c], M[p]] = [M[p], M[c]];
    for (let r = 0; r < 4; r++) if (r !== c) { const f = M[r][c] / M[c][c]; for (let k = c; k < 5; k++) M[r][k] -= f * M[c][k]; }
  }
  return M.map((r, i) => r[4] / r[i]);
}
// damped least squares over pan, lift, elbow, wrist_flex (roll kept), like ttt_kin.ik_down()
function ik(target, seed, tiltW = 0.03) {
  const x = seed.slice();
  const res = (pose) => { const { p, a } = fk(pose); const c = new THREE.Vector3().crossVectors(a, DOWN).multiplyScalar(tiltW);
    return [p.x - target.x, p.y - target.y, p.z - target.z, c.x, c.y, c.z]; };
  let err = 1;
  for (let it = 0; it < 70; it++) {
    const r = res(x); err = Math.hypot(r[0], r[1], r[2]);
    if (err < 3e-4) break;
    const J = [];
    for (let j = 0; j < 4; j++) { const xx = x.slice(); xx[j] += 0.2; const rj = res(xx); J.push(rj.map((v, i) => (v - r[i]) / (0.2 * D2R))); }
    const A = [0, 1, 2, 3].map((i) => [0, 1, 2, 3].map((k) => J[i].reduce((s, v, m) => s + v * J[k][m], 0) + (i === k ? 1e-4 : 0)));
    const b = [0, 1, 2, 3].map((i) => -J[i].reduce((s, v, m) => s + v * r[m], 0));
    solve4(A, b).forEach((d, j) => (x[j] += Math.max(-8, Math.min(8, d / D2R))));
  }
  x.err = err;
  return x;
}

// ===================================================================================================================
// Pieces, zones, tags (built once the robot is loaded: piece slots are where our hand-guided demos grasped)
// ===================================================================================================================
const RED = 0xff2a1f, WHITE = 0xfbfbfa, THICK = 0.0095;
const xMat = physical(RED, { roughness: 0.38, clearcoat: 0.35 }), oMat = physical(WHITE, { roughness: 0.3, clearcoat: 0.5 });
const xGeo = new RoundedBoxGeometry(0.062, 0.0145, THICK, 3, 0.0032), oGeo = new THREE.TorusGeometry(0.0215, 0.0072, 20, 64);
function makePiece(kind) {
  const g = new THREE.Group();
  if (kind === "X") for (const a of [Math.PI / 4, -Math.PI / 4]) addMesh(xGeo, xMat, g).rotation.z = a;
  else { const t = addMesh(oGeo, oMat, g); t.scale.z = 0.62; }
  g.traverse((o) => { if (o.isMesh) o.userData.mask = kind === "X" ? 0xff2a2a : 0xffffff; });
  g.userData.kind = kind;
  return g;
}
const pieces = { X: [], O: [] };
const tags = {};
function zonePad(kind, cx, cy) {
  const w = 0.15, d = 0.215;
  const pad = addMesh(new RoundedBoxGeometry(w, d, 0.002, 2, 0.001), physical(0xb7c5d9, { roughness: 0.8, clearcoat: 0.1 }), rig, false);
  pad.position.set(cx, cy, 0.001);
  const r = 0.006, pts = [];
  for (const [ax, ay, a0] of [[w / 2 - r, d / 2 - r, 0], [-w / 2 + r, d / 2 - r, 90], [-w / 2 + r, -d / 2 + r, 180], [w / 2 - r, -d / 2 + r, 270]])
    for (let a = a0; a <= a0 + 90; a += 15) pts.push(new THREE.Vector3(cx + ax + r * Math.cos(a * D2R), cy + ay + r * Math.sin(a * D2R), 0.0025));
  const edge = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: kind === "X" ? 0xff4a3d : 0xffffff, transparent: true, opacity: 0.85 }));
  rig.add(edge);
}
function arucoTexture(bits) {
  const c = document.createElement("canvas"); c.width = c.height = 256;
  const g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, 256, 256);
  g.fillStyle = "#111"; g.fillRect(32, 32, 192, 192);
  g.fillStyle = "#fff";
  bits.forEach((row, r) => [...row].forEach((b, k) => { if (b === "1") g.fillRect(64 + k * 32, 64 + r * 32, 32, 32); }));
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; return t;
}
function buildTag(side, x, y) {
  const g = new THREE.Group(); g.position.set(x, y, 0); rig.add(g);
  const paper = addMesh(new RoundedBoxGeometry(0.1, 0.1, 0.0012, 2, 0.0005), physical(0xffffff, { roughness: 0.9, clearcoat: 0 }), g);
  paper.position.z = 0.0006;
  const face = new THREE.Mesh(new THREE.PlaneGeometry(0.09, 0.09), new THREE.MeshStandardMaterial({
    map: arucoTexture(side === "L" ? ["1001", "0110", "1100", "0011"] : ["0110", "1011", "0001", "1100"]), roughness: 0.9 }));
  face.position.z = 0.0013; face.rotation.z = Math.PI / 2; face.receiveShadow = true; g.add(face);
  const cover = addMesh(new RoundedBoxGeometry(0.112, 0.112, 0.0016, 2, 0.0007), physical(0x9cc4ff, { roughness: 0.6, clearcoat: 0.4, transparent: true, opacity: 0.96 }), g);
  cover.visible = false;
  g.userData = { side, cover, covered: false, k: 0, busy: false, out: side === "L" ? -1 : 1 };
  tags[side] = g;
}

// ===================================================================================================================
// Top camera on the robot-board line, and its floating stand-in
// ===================================================================================================================
const TOP_POS_B = [0.56, 0.0, 0.58], TOP_AIM_B = [-0.085, 0.0, 0.03];
const topPos = B2W(...TOP_POS_B), topAim = B2W(...TOP_AIM_B);
const topCam = new THREE.PerspectiveCamera(46, 4 / 3, 0.01, 10);
topCam.position.copy(topPos); topCam.up.set(0, 1, 0); topCam.lookAt(topAim); topCam.layers.enable(OVERLAY); topCam.updateMatrixWorld();

const camera = new THREE.PerspectiveCamera(46, 1, 0.01, 20);
camera.position.copy(topPos); camera.layers.enable(WORLD_ONLY);
const controls = new OrbitControls(camera, canvas);
controls.target.copy(topAim);
controls.enableDamping = true; controls.dampingFactor = 0.08; controls.enablePan = false;
controls.minDistance = 0.35; controls.maxDistance = 2.0; controls.maxPolarAngle = 1.45; controls.rotateSpeed = 0.6;
let pulled = false;
const pullTarget = topAim.clone().lerp(topPos, 0.32);
function pullBack() {                      // leaving the top camera's view: pull back so the cameras come into sight
  if (pulled) return;
  pulled = true;
  const r0 = camera.position.distanceTo(controls.target), t0 = controls.target.clone();
  tween(1100, (k) => {
    const e = smoother(k), dir = camera.position.clone().sub(controls.target).normalize();
    controls.target.lerpVectors(t0, pullTarget, e);
    camera.position.copy(controls.target).addScaledVector(dir, r0 + (1.55 - r0) * e);
  });
}

const camModel = new THREE.Group();
(() => {
  addMesh(new RoundedBoxGeometry(0.09, 0.032, 0.03, 4, 0.01), physical(0x2a2c31, { roughness: 0.35, metalness: 0.2 }), camModel).castShadow = false;
  const lens = addMesh(new THREE.CylinderGeometry(0.0115, 0.0115, 0.012, 40), physical(0x0b0b0d, { roughness: 0.05, metalness: 0.4, clearcoat: 1 }), camModel);
  lens.rotation.x = Math.PI / 2; lens.position.z = 0.019;
  const ring = addMesh(new THREE.TorusGeometry(0.0122, 0.0017, 12, 48), new THREE.MeshStandardMaterial({ color: 0x3b82f6, emissive: 0x3b82f6, emissiveIntensity: 1.4 }), camModel);
  ring.position.z = 0.025;
  const led = addMesh(new THREE.SphereGeometry(0.0025, 16, 16), new THREE.MeshStandardMaterial({ color: 0xff3b30, emissive: 0xff3b30, emissiveIntensity: 2 }), camModel);
  led.position.set(0.033, 0.008, 0.0155); camModel.userData.led = led;
})();
camModel.position.copy(topPos); camModel.lookAt(topAim);
camModel.traverse((o) => o.layers.set(WORLD_ONLY));
scene.add(camModel);

const frustum = new THREE.Group();
(() => {
  const corners = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([x, y]) => {
    const r = new THREE.Raycaster(); r.setFromCamera(new THREE.Vector2(x, y), topCam);
    return r.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0, 1, 0), -0.0015), new THREE.Vector3());
  });
  const near = corners.map((c) => topPos.clone().lerp(c, 0.16));
  const lm = new THREE.LineBasicMaterial({ color: 0x3b82f6, transparent: true });
  const dm = new THREE.LineDashedMaterial({ color: 0x3b82f6, transparent: true, dashSize: 0.012, gapSize: 0.008 });
  const cone = []; near.forEach((c, i) => cone.push(topPos, c, c, near[(i + 1) % 4]));
  frustum.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(cone), lm));
  const foot = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(corners), dm); foot.computeLineDistances(); frustum.add(foot);
  const fm = new THREE.MeshBasicMaterial({ color: 0x3b82f6, transparent: true, side: THREE.DoubleSide, depthWrite: false });
  const v = []; near.forEach((c, i) => v.push(topPos, c, near[(i + 1) % 4]));
  frustum.add(new THREE.Mesh(new THREE.BufferGeometry().setFromPoints(v), fm));
  const fl = new THREE.Mesh(new THREE.BufferGeometry().setFromPoints([corners[0], corners[1], corners[2], corners[0], corners[2], corners[3]]),
    new THREE.MeshBasicMaterial({ color: 0x3b82f6, transparent: true, side: THREE.DoubleSide, depthWrite: false }));
  frustum.add(fl);
  frustum.userData.mats = [lm, dm, fm, fl.material];
  frustum.userData.base = [0.8, 0.75, 0.1, 0.05];
})();
frustum.traverse((o) => o.layers.set(WORLD_ONLY));
scene.add(frustum);

// ===================================================================================================================
// HUD log, toast, cards, labels, panels
// ===================================================================================================================
const logEl = document.getElementById("log");
function log(text, cls = "") {
  const s = document.createElement("span"); if (cls) s.className = cls; s.textContent = text + "\n";
  logEl.appendChild(s); logEl.scrollTop = logEl.scrollHeight; return s;
}
const stamp = () => new Date().toTimeString().slice(0, 8);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const toastEl = document.getElementById("toast"); let toastT;
function toast(t, ms = 3600) { toastEl.textContent = t; toastEl.hidden = false; clearTimeout(toastT); toastT = setTimeout(() => (toastEl.hidden = true), ms); }

const card = document.getElementById("card");
function placeCard(x, y) { card.style.left = Math.min(x, innerWidth - 260) + "px"; card.style.top = Math.min(y, innerHeight - 230) + "px"; card.hidden = false; }
function showCard(n, x, y) {
  const p = PREVIEW[n], was = seen.has(n);
  card.innerHTML = `<img src="${p.thumb}" alt=""><div><small>cell ${n} · ${was ? "seen ✓" : "preview"}</small><b>${DELIV[n].title}</b><p>${was ? "Seen. Reopen it from All deliverables." : p.blurb}</p></div>`;
  placeCard(x, y);
}
function showSensorCard(which, x, y) {
  const c = which === "top" ? { img: "assets/img/calib/pt_10.jpg", t: "Top camera", p: "Calibration by touch, board detection. Click to open." }
    : { img: "assets/img/wrist/step_4.jpg", t: "Wrist camera", p: "How the claw lines up on an X leg. Click to step through." };
  card.innerHTML = `<img src="${c.img}" alt=""><div><small>sensor</small><b>${c.t}</b><p>${c.p}</p></div>`;
  placeCard(x, y);
}
const labelsEl = document.getElementById("labels"), cellLabels = {};
for (let n = 1; n <= 9; n++) {
  const d = document.createElement("div"); d.className = "cell-label"; d.innerHTML = `<i>${n}</i>${PREVIEW[n].short}`;
  labelsEl.appendChild(d); cellLabels[n] = d;
}
const sensorLabels = {};
for (const [k, t] of [["top", "top camera · click"], ["wrist", "wrist camera · click"]]) {
  const d = document.createElement("div"); d.className = "sensor-label hide"; d.textContent = t; labelsEl.appendChild(d); sensorLabels[k] = d;
}
const tagGauge = document.createElement("div"); tagGauge.className = "cell-label hide"; tagGauge.style.fontFamily = "ui-monospace, Menlo, monospace";
labelsEl.appendChild(tagGauge);

const modal = document.getElementById("modal"); let modalDone = null;
function openPanel(p) {
  document.getElementById("modalTag").textContent = p.tag;
  document.getElementById("modalTitle").textContent = p.title;
  const body = document.getElementById("modalBody"); body.innerHTML = p.html();
  if (p.init) p.init(body);
  modal.hidden = false; card.hidden = true;
  document.getElementById("modalClose").focus();
  return new Promise((r) => (modalDone = r));
}
function openModal(n) {
  seen.add(n); markSeen(n);
  return openPanel({ tag: `Cell ${n} · ${DELIV[n].tag}`, title: DELIV[n].title, html: DELIV[n].html });
}
function closeModal() {
  modal.hidden = true; document.getElementById("modalBody").innerHTML = "";
  if (modalDone) { modalDone(); modalDone = null; }
}
document.getElementById("modalClose").onclick = closeModal;
modal.addEventListener("click", (e) => { if (e.target === modal) closeModal(); });
addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !modal.hidden) closeModal();
  if ((e.key === "m" || e.key === "M") && modal.hidden) toggleMask();
});
const list = document.getElementById("indexList"), tog = document.getElementById("indexToggle");
const indexBtn = {};
const addIndex = (label, fn, n) => { const li = document.createElement("li"), b = document.createElement("button"); b.innerHTML = label; b.onclick = fn; li.appendChild(b); list.appendChild(li); if (n) indexBtn[n] = b; };
function markSeen(n) { indexBtn[n]?.classList.add("seen"); cellLabels[n]?.classList.add("seen"); }
for (let n = 1; n <= 9; n++) addIndex(`<span>cell ${n}</span>${DELIV[n].title}`, () => openModal(n), n);
addIndex(`<span>sensor</span>Top camera`, () => openPanel(INFO.top));
addIndex(`<span>sensor</span>Wrist camera`, () => openPanel(INFO.wrist));
tog.onclick = () => { list.hidden = !list.hidden; tog.setAttribute("aria-expanded", String(!list.hidden)); };

// ===================================================================================================================
// Game: sides from the tags (ttt_play_auto.py), turns from the piece count, strategy selectable
// ===================================================================================================================
let board = ".........", busy = false, over = false, robotSide = "O", selected = null, game = 1, mode = "minimax";
const LINES = [[0, 1, 2], [3, 4, 5], [6, 7, 8], [0, 3, 6], [1, 4, 7], [2, 5, 8], [0, 4, 8], [2, 4, 6]];
const PREFER = [4, 0, 2, 6, 8, 1, 3, 5, 7];
const winner = (b) => { for (const [a, c, d] of LINES) if (b[a] !== "." && b[a] === b[c] && b[c] === b[d]) return b[a]; return null; };
const winLine = (b) => LINES.find(([a, c, d]) => b[a] !== "." && b[a] === b[c] && b[c] === b[d]);
function minimax(b, me, turn, depth) {
  const w = winner(b); if (w) return w === me ? 10 - depth : depth - 10;
  if (!b.includes(".")) return 0;
  const nxt = turn === "X" ? "O" : "X", sc = [];
  for (let i = 0; i < 9; i++) if (b[i] === ".") sc.push(minimax(b.slice(0, i) + turn + b.slice(i + 1), me, nxt, depth + 1));
  return turn === me ? Math.max(...sc) : Math.min(...sc);
}
function chooseCell(b, me) {
  const other = me === "X" ? "O" : "X", empty = [...b].map((c, i) => (c === "." ? i : -1)).filter((i) => i >= 0);
  if (mode === "random") return empty[Math.floor(Math.random() * empty.length)] + 1;
  const sc = Object.fromEntries(empty.map((i) => [i, minimax(b.slice(0, i) + me + b.slice(i + 1), me, other, 1)]));
  const top = Math.max(...Object.values(sc));
  if (mode === "selfplay") { const best = empty.filter((i) => sc[i] === top); return best[Math.floor(Math.random() * best.length)] + 1; }
  return PREFER.find((i) => b[i] === "." && sc[i] === top) + 1;
}
const MODE_TEXT = { minimax: "minimax, centre → corners → edges (ttt_play.py)", random: "random empty cell" };
document.querySelectorAll("#modeSeg button").forEach((b) => (b.onclick = () => {
  mode = b.dataset.mode;
  document.querySelectorAll("#modeSeg button").forEach((x) => x.classList.toggle("on", x === b));
  log(`[strategy] robot now plays: ${MODE_TEXT[mode]}`, "warn");
  if (mode === "random") toast("Robot plays random moves now. You can beat it.");
}));
const nextPiece = (b) => { const x = [...b].filter((c) => c === "X").length, o = [...b].filter((c) => c === "O").length; return x === o ? "X" : "O"; };
const show = (b) => `${b.slice(0, 3)}/${b.slice(3, 6)}/${b.slice(6)}`;
const human = () => (robotSide ? (robotSide === "X" ? "O" : "X") : null);
function setCell(n, s) { board = board.slice(0, n - 1) + s + board.slice(n); setOverlayLabel(n, s); document.getElementById("pipBoard").textContent = `board ${board}`; }
const sideBadge = document.getElementById("sideBadge");
const updateBadge = () => (sideBadge.textContent = robotSide ? `robot ${robotSide} · you ${human()}` : "PAUSED");

async function checkOver() {
  const w = winner(board);
  if (!w && board.includes(".")) return false;
  over = true; busy = true;
  const r = !w ? "DRAW" : w === robotSide ? "ROBOT WINS" : "YOU WIN";
  log(`=== GAME ${game} OVER: ${r} (${show(board)}) ===`, w && w !== robotSide ? "warn" : "ok");
  const line = winLine(board);
  if (line) line.forEach((i) => pieces.X.concat(pieces.O).filter((p) => p.userData.cell === i + 1).forEach((p) => pulse(p)));
  if (!w) {
    toast("Draw. Like all 10 self-play games.", 5000);
    await moveJ(withLift(POSES.start, 0).map((v, i) => (i === 3 ? v + 14 : v)), 120); await moveJ(POSES.start, 120);   // a nod
  } else if (w === robotSide) {
    toast(mode === "random" ? "The robot won with random moves. Ouch." : "Robot wins. Minimax doesn't lose.", 5000);
    for (const d of [32, -32, 32, 0]) await moveJ(POSES.start.map((v, i) => (i === 4 ? v + d : v)), 220, 220);    // wrist wiggle
  } else {
    confetti();
    toast(mode === "random" ? "You win! (It was playing random moves. Try Minimax.)" :
      "You beat minimax?! The camera must have misread something.", 6000);
    log("In our 6 real human-vs-robot games, nobody won. Screenshot this.", "dim");
    await moveJ(POSES.start.map((v, i) => (i === 1 ? v + 22 : i === 3 ? v + 25 : v)), 60); await sleep(700); await moveJ(POSES.start, 80);   // slump
  }
  busy = false;
  return true;
}
function pulse(p) { const s0 = p.scale.clone(); tween(1400, (k) => p.scale.copy(s0).multiplyScalar(1 + 0.25 * Math.sin(k * Math.PI * 4) * (1 - k))); }
function confetti() {
  const box = document.createElement("div"); box.className = "confetti"; document.body.appendChild(box);
  const cols = ["#ff2a1f", "#5b3ef5", "#22c55e", "#facc15", "#ffffff"];
  for (let i = 0; i < 120; i++) {
    const c = document.createElement("i");
    c.style.left = Math.random() * 100 + "vw"; c.style.background = cols[i % cols.length];
    c.style.animationDuration = 2 + Math.random() * 2.5 + "s"; c.style.animationDelay = Math.random() * 0.6 + "s";
    box.appendChild(c);
  }
  setTimeout(() => box.remove(), 5500);
}
function maybeRobot() {
  if (busy || over || !robotSide || !robot) return;
  if (nextPiece(board) === robotSide) robotTurn(robotSide);
}

// what the top camera reports when a piece lands
async function cameraReadout(n, kind) {
  const frac = (0.23 + Math.random() * 0.08).toFixed(2);
  log(`[top camera] cell ${n}: ${kind === "X" ? "red" : "white"} pixels ${frac} of the cell -> ${kind}   (rule: ${kind === "X" ? "red > 0.05" : "0.06 < white < 0.60"})`, kind === "X" ? "x" : "o");
  const line = log("");
  for (let t = 0; t <= 30; t += 1) {
    line.textContent = `[stability] ${"█".repeat(Math.round(t / 3)).padEnd(10, "░")} ${(t / 10).toFixed(1)} s / 3.0 s, 85% of frames agree\n`;
    logEl.scrollTop = logEl.scrollHeight; await sleep(28);
  }
  line.className = "ok"; line.textContent = "[stability] ██████████ 3.0 s held -> move accepted (shown x3 speed)\n";
  log(`[board] ${board}   (${show(board)})`);
  const s = STATS[n];
  log(`[cell ${n} in self-play] ${s.n} placements · mean error ${s.mean} mm · max ${s.max} mm · first-try ${s.first}/${s.n}`, "dim");
}

// one pick-and-place with recorded grasp poses and IK for the cell, in the order ttt_pick_place.py runs it
async function pickAndPlace(piece, n) {
  const kind = piece.userData.kind, open = kind === "X" ? 35 : 20, closed = kind === "X" ? 5.5 : 3.8;
  const hb = piece.userData.home;
  if (piece.position.distanceTo(hb) > 1e-4) { const f = piece.position.clone(); tween(300, (k) => piece.position.lerpVectors(f, hb, smoother(k))); }
  // grasp point: X at its centre, O on the ring wall facing the robot base (ttt_top_grasp_o.plan)
  const g = hb.clone().setZ(0);
  if (kind === "O") g.addScaledVector(g.clone().sub(new THREE.Vector3(BASE_X, 0, 0)).setZ(0).normalize(), -0.025);
  const base = (kind === "X" ? POSES.xDemos[0] : POSES.oDemos[0]).pre;
  const seed = [-Math.atan2(g.y, g.x - BASE_X) / D2R, base[1], base[2], base[3], base[4], open];
  const hover = ik(g.clone().setZ(0.09), seed, 0.08), pre = ik(g.clone().setZ(0.007), hover, 0.08), lift = ik(g.clone().setZ(0.085), pre, 0.08);
  hover[5] = pre[5] = open; lift[5] = closed;
  log(`[${stamp()}] try 1: ${kind} at [${(hb.x * 1000).toFixed(0)} ${(hb.y * 1000).toFixed(0)}] mm, roll ${pre[4].toFixed(0)}, tilt planned down`, "dim");
  await moveJ(hover);
  await moveJ(pre, 55);
  jaw.state = "closing";
  await moveJ(withLift(pre, 0, closed), 40, 700);
  tipObj.attach(piece); jaw.state = "holding";
  log(`[${stamp()}] try 1: jaw ${closed.toFixed(1)} closed, ${closed.toFixed(1)} after lift -> HOLDING`, "ok");
  const d = { grab: [0, 0, 0, 0, 0, closed], lift };
  await moveJ(d.lift);
  // aim so the PIECE (not the fingertips) is right above the cell centre at the release pose. The ring hangs beside
  // the claw and turns with the wrist, so its offset is re-measured at each candidate pose (release_offset, iterated).
  const pieceAt = (pose) => {                      // held piece and fingertip positions (B) for a joint pose
    applyPose(pose); robot.root.updateMatrixWorld(true);
    const pc = rig.worldToLocal(piece.getWorldPosition(new THREE.Vector3())), tp = rig.worldToLocal(tipObj.getWorldPosition(new THREE.Vector3()));
    applyPose(q); robot.root.updateMatrixWorld(true);
    return pc.sub(tp);
  };
  const dropZ = kind === "X" ? 0.03 : 0.04;
  const aimAt = (z, seedPose) => {
    let pose = seedPose;
    for (let it = 0; it < 4; it++) { const off = pieceAt(pose); pose = ik(cellB(n).sub(off).setZ(z - off.z), pose); }
    pose[5] = d.grab[5]; return pose;
  };
  const rel = aimAt(dropZ, withLift(POSES.cells[n], 0, d.grab[5])), above = aimAt(0.11, rel);
  if (rel.err > 0.005) log(`  IK error ${(rel.err * 1000).toFixed(0)} mm at cell ${n}`, "warn");
  await moveJ(above);
  await moveJ(rel, 45);
  // release: it drops into the cell, off-centre by about this cell's measured mean error
  const s = STATS[n], err = s.mean * (0.6 + 0.8 * Math.random()) / 1000, ang = Math.random() * Math.PI * 2;
  const land = cellB(n).add(new THREE.Vector3(Math.cos(ang) * err, Math.sin(ang) * err, THICK / 2));
  rig.attach(piece); jaw.state = "open";
  { const pr = piece.position.clone(), c = cellB(n); log(`  release: piece ${(Math.hypot(pr.x - c.x, pr.y - c.y) * 1000).toFixed(0)} mm from the cell centre, ${((pr.z) * 1000).toFixed(0)} mm up`, "dim"); }
  const p0 = piece.position.clone(), q0 = piece.quaternion.clone(), q1 = new THREE.Quaternion().setFromEuler(new THREE.Euler(0, 0, Math.random() * 0.5));
  await Promise.all([moveJ(withLift(rel, 0, open), 120, 280),
    tween(360, (k) => { const e = k * k; piece.position.set(p0.x + (land.x - p0.x) * Math.min(1, k * 1.6), p0.y + (land.y - p0.y) * Math.min(1, k * 1.6), p0.z + (land.z - p0.z) * e); piece.quaternion.slerpQuaternions(q0, q1, Math.min(1, k * 1.4)); })]);
  piece.userData.cell = n; setCell(n, kind);
  await moveJ(withLift(rel, -32, open), 75);            // rise with the shoulder first (rise_then_ready)
  await moveJ(POSES.start);
  log(`  board ${board}, expected ${board} -> PLACED   (placement error ${(err * 1000).toFixed(1)} mm, cell ${n} mean ${s.mean} mm)`, "ok");
}
async function robotTurn(kind) {
  busy = true;
  const n = chooseCell(board, kind);
  log(`Robot plays ${kind} in cell ${n}.   [${mode}]`);
  const free = pieces[kind].filter((p) => p.userData.cell === null);
  const mid = free.reduce((a, p) => a.add(p.userData.home), new THREE.Vector3()).divideScalar(free.length);
  await pickAndPlace(free.sort((a, b) => a.userData.home.distanceTo(mid) - b.userData.home.distanceTo(mid))[0], n);
  busy = false;
  if (!(await checkOver())) log(`Your move (${human()}). Click one of your pieces, then a cell.`);
}
const seen = new Set();
async function humanMove(p, n) {
  busy = true; selected = null; setGhost(null);
  document.getElementById("hint").classList.add("fade");
  log(`You chose cell ${n} for your ${p.userData.kind}. The robot places it for you.`);
  await pickAndPlace(p, n);
  await cameraReadout(n, p.userData.kind);
  if (!seen.has(n)) await openModal(n);
  else log(`[cell ${n}] already opened: reopen it from All deliverables`, "dim");
  busy = false;
  if (!(await checkOver())) maybeRobot();
}

// selection: the chosen piece lifts and glows
function select(p) {
  if (selected === p) return;
  if (selected) unselect();
  selected = p;
  const base = p.userData.home.clone();
  tween(260, (k) => p.position.lerpVectors(base, base.clone().setZ(base.z + 0.018), smoother(k)));
  log(`selected ${p.userData.kind}. Now click an empty cell.`, "dim");
}
function unselect() {
  const p = selected; selected = null; if (!p || p.userData.cell !== null) return;
  const from = p.position.clone(); tween(220, (k) => p.position.lerpVectors(from, p.userData.home, smoother(k)));
}

// tags: cover / uncover, live visibility score, side decision after it holds
const rho = (side, cover) => { const v = TAG[side], i = Math.min(9, Math.floor(cover * 10)), f = cover * 10 - i; return v[i] + (v[i + 1] - v[i]) * f; };
async function toggleTag(side) {
  const t = tags[side], u = t.userData;
  if (u.busy || busy) return;
  u.busy = true;
  const cover = u.cover, label = side === "L" ? "left tag" : "right tag", out = u.out;
  tagGauge.classList.remove("hide"); tagGauge._at = B2W(t.position.x + 0.068, t.position.y + out * 0.03, 0.01);
  const draw = (k) => {
    const r = rho(side, k), vis = r >= 0.75;
    tagGauge.innerHTML = `${label} ρ ${r.toFixed(2)} ${"▮".repeat(Math.round(r * 10)).padEnd(10, "▯")} <b style="color:${vis ? "#16a34a" : "#dc2626"}">${vis ? "visible" : "covered"}</b>`;
  };
  const sky = new THREE.Vector3(0.15, out * 0.35, 0.35);
  if (!u.covered) {
    cover.visible = true;
    const start = new THREE.Vector3(0, out * 0.11, 0.0035);
    await tween(520, (k) => { const e = smoother(k); cover.position.lerpVectors(sky, start, e); cover.rotation.z = (1 - e) * 1.4; });
    await tween(1100, (k) => { const e = smoother(k); u.k = e; cover.position.set(0, out * 0.11 * (1 - e), 0.0035); draw(e); });
    u.covered = true;
  } else {
    await tween(900, (k) => { const e = smoother(k); u.k = 1 - e; cover.position.set(0, out * 0.11 * e, 0.0035); draw(1 - e); });
    const start = cover.position.clone();
    await tween(480, (k) => { const e = smoother(k); cover.position.lerpVectors(start, sky, e); cover.rotation.z = e * 1.4; });
    cover.visible = false; u.covered = false;
  }
  const L = !tags.L.userData.covered, R = !tags.R.userData.covered;
  log(`[tags] left ${L ? "visible" : "covered"} (${rho("L", tags.L.userData.k).toFixed(2)}), right ${R ? "visible" : "covered"} (${rho("R", tags.R.userData.k).toFixed(2)}); threshold 0.75`, "dim");
  const line = log("");
  for (let t2 = 0; t2 <= 20; t2++) { line.textContent = `[tags] holding ${(t2 / 10).toFixed(1)} s / 2.0 s\n`; await sleep(30); }
  const side2 = L && !R ? "X" : R && !L ? "O" : null;
  if (side2 !== robotSide) {
    robotSide = side2; line.className = "warn";
    line.textContent = robotSide ? `Robot now plays ${robotSide} (you play ${human()}).\n` : "PAUSED: both tags visible or both covered.\n";
    toast(robotSide ? `Robot switched: it now plays ${robotSide}.` : "Paused: exactly one tag must be visible.");
    if (selected) unselect();
  } else { line.className = "dim"; line.textContent = "[tags] side unchanged\n"; }
  updateBadge();
  setTimeout(() => tagGauge.classList.add("hide"), 2200);
  u.busy = false;
  maybeRobot();
}

// ===================================================================================================================
// Picking
// ===================================================================================================================
const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
ray.layers.enableAll();
let downAt = null, pressed = false, hoverCell = null, ghost = null, away = 0;
function setRay(e) { const r = canvas.getBoundingClientRect(); ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1); ray.setFromCamera(ndc, camera); }
const ownerOf = (o, key) => { while (o && o.userData[key] === undefined) o = o.parent; return o; };
function pieceHit() {
  const free = [...pieces.X, ...pieces.O].filter((p) => p.userData.cell === null && p.parent === rig);
  const h = ray.intersectObjects(free, true)[0]; return h ? ownerOf(h.object, "kind") : null;
}
const padHit = () => { const h = ray.intersectObjects(pads)[0]; return h ? h.object.userData.cell : null; };
function placedHit() {
  const placed = [...pieces.X, ...pieces.O].filter((p) => p.userData.cell !== null && p.parent === rig);
  const h = ray.intersectObjects(placed, true)[0]; return h ? ownerOf(h.object, "kind")?.userData.cell ?? null : null;
}
const tagHit = () => { const h = ray.intersectObjects(Object.values(tags), true)[0]; return h ? ownerOf(h.object, "side")?.userData.side ?? null : null; };
let wristParts = [];
function sensorHit() {
  if (camModel.visible && away > 0.3 && ray.intersectObject(camModel, true).length) return "top";
  if (wristParts.length && ray.intersectObjects(wristParts, true).length) return "wrist";
  return null;
}
function setGhost(n) {
  if (ghost) { rig.remove(ghost); ghost = null; }
  if (!n || !selected || board[n - 1] !== ".") return;
  ghost = makePiece(selected.userData.kind);
  ghost.traverse((o) => { if (o.isMesh) { o.material = o.material.clone(); o.material.transparent = true; o.material.opacity = 0.4; o.castShadow = false; } });
  ghost.position.copy(cellB(n)).setZ(THICK / 2); rig.add(ghost);
}
function highlight(n) {
  pads.forEach((p) => (p.material.opacity = p.userData.cell === n ? 0.08 : 0));
  outlines.forEach((o, i) => (o.material.opacity = i + 1 === n ? 0.9 : 0));
  for (let k = 1; k <= 9; k++) cellLabels[k].classList.toggle("hot", k === n);
}
canvas.addEventListener("pointerdown", (e) => { downAt = [e.clientX, e.clientY]; pressed = true; });
addEventListener("pointerup", () => (pressed = false));
canvas.addEventListener("pointermove", (e) => {
  if (pressed && downAt && Math.hypot(e.clientX - downAt[0], e.clientY - downAt[1]) > 8 && camera.position.distanceTo(topPos) < 0.05) pullBack();
  setRay(e);
  const sensor = pressed ? null : sensorHit();
  const n = sensor ? null : padHit() || placedHit();
  if (n !== hoverCell) { hoverCell = n; highlight(n); setGhost(n); }
  if (!modal.hidden || pressed) card.hidden = true;
  else if (sensor) showSensorCard(sensor, e.clientX, e.clientY);
  else if (n) showCard(n, e.clientX, e.clientY);
  else card.hidden = true;
  canvas.style.cursor = sensor || n || pieceHit() || tagHit() ? "pointer" : "grab";
});
canvas.addEventListener("pointerleave", () => { card.hidden = true; highlight(null); setGhost(null); hoverCell = null; });
canvas.addEventListener("pointerup", (e) => {
  if (!downAt || Math.hypot(e.clientX - downAt[0], e.clientY - downAt[1]) > 6 || !modal.hidden || !robot) return;
  setRay(e);
  const sensor = sensorHit();
  if (sensor) return openPanel(INFO[sensor]);
  const p = pieceHit(), side = tagHit(), n = padHit() || placedHit();
  if (p) {
    if (busy) return toast("The robot is moving. One moment.");
    if (over) return toast("Game over. Reset the board for a new game.");
    if (!robotSide) return toast("Paused: exactly one tag must be visible.");
    const me = human(), nxt = nextPiece(board);
    if (p.userData.kind === robotSide) return toast(`Those are the robot's ${robotSide} pieces. You play ${me}.`);
    if (nxt !== me) return toast("It's the robot's turn.");
    return select(p);
  }
  if (side) return toggleTag(side);
  if (n) {
    if (board[n - 1] !== ".") return toast(seen.has(n) ? "Already opened. Reopen it from All deliverables (top right)." : "That cell is taken.");
    if (selected && !busy) return humanMove(selected, n);
    if (busy || over) return;
    toast(robotSide ? `Click one of your ${human()} pieces first, then this cell.` : "Paused: exactly one tag must be visible.");
    return;
  }
  if (selected) unselect();
});

document.getElementById("resetBtn").onclick = async () => {
  if (busy || !robot) return;
  board = "........."; over = false; selected = null; game += 1;
  for (let n = 1; n <= 9; n++) setOverlayLabel(n, ".");
  document.getElementById("pipBoard").textContent = `board ${board}`;
  const back = [...pieces.X, ...pieces.O].filter((p) => p.userData.cell !== null || p.position.distanceTo(p.userData.home) > 1e-4);
  back.forEach((p) => (p.userData.cell = null));
  await Promise.all(back.map((p, i) => { const f = p.position.clone(); return sleep(i * 60).then(() => tween(650, (k) => { const e = smoother(k); p.position.lerpVectors(f, p.userData.home, e); p.position.z += Math.sin(Math.PI * e) * 0.05; })); }));
  log("Clear the board for the next game.", "dim");
  log(`=== GAME ${game}: X moves first. ===`);
  maybeRobot();
};

// ===================================================================================================================
// Camera mask (what the colour thresholds keep) in the picture-in-picture
// ===================================================================================================================
let masked = false;
const maskMats = {};
const maskMat = (c) => (maskMats[c] ||= new THREE.MeshBasicMaterial({ color: c }));
function swapMask(on) {
  scene.traverse((o) => {
    if (!o.isMesh || o.layers.mask === (1 << WORLD_ONLY)) return;
    if (on) { o.userData.orig = o.material; o.material = maskMat(o.userData.mask ?? 0x000000); }
    else if (o.userData.orig) o.material = o.userData.orig;
  });
}
const pip = document.getElementById("pip");
function toggleMask() {
  masked = !masked;
  document.getElementById("pipMode").textContent = masked ? "colour mask · click: camera" : "click: colour mask";
  log(masked ? "[camera mask] HSV thresholds only: red -> X pixels, white -> O pixels, everything else black" : "[camera mask] off", "dim");
  if (pip.hidden) toast("The mask shows in the top-camera picture. Drag to look around first.");
}
pip.onclick = toggleMask;
document.getElementById("backCam").onclick = () => {
  const from = camera.position.clone(), t0 = controls.target.clone(); pulled = false;
  tween(1100, (k) => { const e = smoother(k); camera.position.lerpVectors(from, topPos, e); controls.target.lerpVectors(t0, topAim, e); });
};

// ===================================================================================================================
// Main loop
// ===================================================================================================================
function resize() { renderer.setSize(innerWidth, innerHeight, false); camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix(); }
addEventListener("resize", resize); resize();
const badge = document.getElementById("viewBadge"), backBtn = document.getElementById("backCam");
const v3 = new THREE.Vector3();
function project(w) { v3.copy(w).project(camera); return [(v3.x + 1) / 2 * innerWidth, (1 - v3.y) / 2 * innerHeight, v3.z]; }
const PIP_BG = new THREE.Color(0xc4d0e1);

renderer.setAnimationLoop((now) => {
  for (let i = tweens.length - 1; i >= 0; i--) {
    const t = tweens[i], k = Math.min(1, (now - t.t0) / t.ms); t.fn(k);
    if (k >= 1) { tweens.splice(i, 1); t.res(); }
  }
  applyPose();
  controls.update();
  if (jaw.mat) {
    const dt = Math.min(0.1, (now - (jaw.t || now)) / 1000); jaw.t = now;
    jaw.c.lerp(JAW_COL[jaw.state], 1 - Math.exp(-dt * 14)); jaw.mat.color.copy(jaw.c);
    jaw.mat.emissive.copy(jaw.c).multiplyScalar(jaw.state === "open" ? 0 : 0.45 + 0.15 * Math.sin(now / 160));
  }

  const d = camera.position.distanceTo(topPos);
  away = THREE.MathUtils.smoothstep(d, 0.03, 0.16);
  camModel.visible = frustum.visible = away > 0.01;
  camModel.position.copy(topPos).add(new THREE.Vector3(0, Math.sin(now / 900) * 0.004, 0));
  camModel.userData.led.visible = Math.floor(now / 800) % 2 === 0;
  camModel.scale.setScalar(0.6 + 0.4 * away);
  frustum.userData.mats.forEach((m, i) => (m.opacity = frustum.userData.base[i] * away));
  badge.classList.toggle("off", d > 0.03);
  backBtn.hidden = d < 0.06;
  pip.hidden = d < 0.06;

  for (let n = 1; n <= 9; n++) {
    const [x, y, z] = project(B2W(...cellB(n).toArray().slice(0, 2), 0.01));
    const el = cellLabels[n]; el.style.left = x + "px"; el.style.top = y + "px";
    el.classList.toggle("hide", board[n - 1] !== "." || z > 1 || !modal.hidden || (away > 0.5 && hoverCell !== n));
  }
  if (robot) {
    const tops = [["top", camModel.position.clone().add(new THREE.Vector3(0, 0.03, 0))],
      ["wrist", robot.links.wrist_camera_link.getWorldPosition(new THREE.Vector3())]];
    for (const [k, w] of tops) {
      const [x, y, z] = project(w), el = sensorLabels[k];
      el.style.left = x + "px"; el.style.top = y + "px";
      el.classList.toggle("hide", away < 0.6 || z > 1 || !modal.hidden || busy);
    }
  }
  if (tagGauge._at) { const [x, y] = project(tagGauge._at); tagGauge.style.left = x + "px"; tagGauge.style.top = y + "px"; }

  renderer.setViewport(0, 0, innerWidth, innerHeight); renderer.setScissorTest(false);
  renderer.render(scene, camera);

  if (!pip.hidden) {
    const r = pip.getBoundingClientRect(), y = innerHeight - r.bottom;
    renderer.setScissorTest(true); renderer.setViewport(r.left, y, r.width, r.height); renderer.setScissor(r.left, y, r.width, r.height);
    renderer.setClearColor(masked ? 0x000000 : PIP_BG, 1);
    if (masked) { swapMask(true); grid.visible = false; }
    renderer.render(scene, topCam);
    if (masked) { swapMask(false); grid.visible = true; }
    renderer.setClearColor(0x000000, 0); renderer.setScissorTest(false);
  }
});

// ===================================================================================================================
// Boot: load the robot on the board line, then lay out the pieces where the demos grasped
// ===================================================================================================================
(async () => {
  try {
    robot = await loadURDF("assets/so101/so101_new_calib_camera.urdf");
  } catch (err) {
    loadingText.textContent = "Could not load the robot model. Serve the folder over http (python3 -m http.server).";
    console.error(err); return;
  }
  rig.add(robot.root);
  robot.root.position.set(BASE_X, 0, 0);
  robot.joints.gripper_frame_joint.frame.position.fromArray(POSES.tipOffset);   // measured fingertip (tip_offset.json)
  tipObj = robot.links.gripper_frame_link;
  wristParts = [robot.links.wrist_camera_link, robot.links.wrist_camera_mount_link];
  applyPose(); rig.updateMatrixWorld(true);

  // symmetric pickup zones: X on the viewer's left, O on the right, 5 pieces each in a 3 + 2 layout with a little jitter
  const ZONE = { x: -0.175, y: 0.225 }, SLOT = [[-0.036, -0.066], [-0.036, 0], [-0.036, 0.066], [0.036, -0.033], [0.036, 0.033]];
  const rnd = (a) => (Math.random() * 2 - 1) * a;
  for (const kind of ["X", "O"]) {
    const sy = kind === "X" ? -1 : 1;
    zonePad(kind, ZONE.x, sy * ZONE.y);
    SLOT.forEach(([dx, dy], i) => {
      const pc = makePiece(kind);
      pc.userData.home = new THREE.Vector3(ZONE.x + dx + rnd(0.004), sy * (ZONE.y + dy) + rnd(0.004), THICK / 2);
      pc.userData.cell = null;
      pc.position.copy(pc.userData.home); pc.rotation.z = kind === "X" ? rnd(0.3) : 0;
      rig.add(pc); pieces[kind].push(pc);
    });
    buildTag(kind === "X" ? "L" : "R", 0.0, sy * ZONE.y);
  }
  tags.L.userData.cover.visible = true; tags.L.userData.covered = true; tags.L.userData.k = 1;
  tags.L.userData.cover.position.set(0, 0, 0.0035);

  document.getElementById("loading").classList.add("done");
  log("$ python scripts/ttt_play_auto.py", "dim");
  log("Tag-controlled game. Left tag visible = robot X, right tag visible = robot O.", "dim");
  log(`[tags] left covered (${rho("L", 1).toFixed(2)}), right visible (${rho("R", 0).toFixed(2)}) -> Robot now plays O (you play X).`, "warn");
  log(`=== GAME 1: X moves first. === Click a red X, then a cell.`);
  updateBadge();
})();

// screen positions for the automated browser test
window.__ttt = {
  screen(kind, i) {
    let w;
    if (kind === "cell") w = B2W(...cellB(i).toArray().slice(0, 2), 0.004);
    else if (kind === "tag") w = rig.localToWorld(tags[i].position.clone());
    else if (kind === "topcam") w = camModel.position.clone();
    else if (kind === "wristcam") w = robot.links.wrist_camera_link.getWorldPosition(new THREE.Vector3());
    else w = rig.localToWorld(pieces[kind][i].position.clone());
    const [x, y] = project(w); return [x, y];
  },
  board: () => board, side: () => robotSide, jaw: () => [jaw.state, jaw.mat ? jaw.mat.color.getHexString() : null, robot ? robot.links.moving_jaw_so101_v1_link.children.length : 0], setMode: (m) => document.querySelector(`#modeSeg [data-mode=${m}]`).click(),
};
