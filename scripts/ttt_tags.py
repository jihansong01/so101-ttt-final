"""The two ArUco tags beside the piece zones, read from the top camera: covered or visible.
Left tag (beside the X tray) and right tag (beside the O box). The robot plays the pieces whose tag is VISIBLE: only the
left tag visible -> robot plays X; only the right -> robot plays O; both visible or both covered -> pause.
The tags do not move, so instead of decoding them (the right one touches the image edge and cannot be decoded), each
tag's patch of the image is compared with a reference picture of it uncovered (zero-mean correlation, 0..1).
    .venv/bin/python scripts/ttt_tags.py setup      both tags uncovered: saves the reference pictures (.local-data/tags.json)
    .venv/bin/python scripts/ttt_tags.py watch      live view at http://localhost:8093 and in the terminal (Ctrl+C to stop)
"""
import json, pathlib, sys, time
import cv2
import numpy as np

REPO = pathlib.Path(__file__).resolve().parent.parent
FILE = REPO / ".local-data/tags.json"
TAG_PX = {"L": [[33, 213], [166, 213], [128, 312], [2, 312]],      # tag corners in the top image (TL, TR, BR, BL)
          "R": [[502, 208], [610, 207], [638, 303], [540, 305]]}
SIDE = {"L": "X", "R": "O"}
VISIBLE_MIN = 0.75            # correlation with the uncovered reference above this = visible (30% covered: 0.85, half: 0.66)
N = 48


def patch(frame, quad):
    M = cv2.getPerspectiveTransform(np.float32(quad), np.float32([[0, 0], [N, 0], [N, N], [0, N]]))
    g = cv2.cvtColor(cv2.warpPerspective(frame, M, (N, N)), cv2.COLOR_BGR2GRAY).astype(np.float32)
    g -= g.mean()
    return g / (np.linalg.norm(g) + 1e-6)


def load():
    try:
        d = json.load(open(FILE))
        return {k: np.array(v, np.float32) for k, v in d["ref"].items()}, d.get("quads", TAG_PX)
    except (OSError, ValueError, KeyError):
        return None, TAG_PX


def scores(frame, ref, quads):
    return {k: float((patch(frame, quads[k]) * ref[k]).sum()) for k in ("L", "R")}


def robot_side(sc):
    """'X', 'O' or None (pause) from the two scores."""
    vis = {k: s >= VISIBLE_MIN for k, s in sc.items()}
    if vis["L"] and not vis["R"]:
        return "X"
    if vis["R"] and not vis["L"]:
        return "O"
    return None


def describe(sc):
    v = {k: ("visible" if s >= VISIBLE_MIN else "covered") for k, s in sc.items()}
    return f"left tag {v['L']} ({sc['L']:.2f}), right tag {v['R']} ({sc['R']:.2f})"


def _camera():
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import ttt_camera_wake
    cfg = json.load(open(REPO / ".local-data/ttt-hardware.linux.json"))
    ttt_camera_wake.wake_all([cfg["top_camera"]])
    cap = cv2.VideoCapture(str(pathlib.Path(cfg["top_camera"]).resolve()), cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 3)
    return cap


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode not in ("setup", "watch"):
        sys.exit(__doc__)
    cap = _camera()
    for _ in range(10):
        cap.read()
    if mode == "setup":
        input("Uncover BOTH tags and keep hands away, then press Enter: ")
        acc = {k: np.zeros((N, N), np.float32) for k in TAG_PX}
        frames = 0
        for _ in range(30):
            ok, f = cap.read()
            if ok:
                frames += 1
                for k in TAG_PX:
                    acc[k] += patch(f, TAG_PX[k])
        ref = {k: (v / np.linalg.norm(v)).tolist() for k, v in acc.items()}
        json.dump({"ref": ref, "quads": TAG_PX, "time": time.strftime("%Y-%m-%d %H:%M:%S")}, open(FILE, "w"))
        ok, f = cap.read()
        refa = {k: np.array(v, np.float32) for k, v in ref.items()}
        print(f"Saved {FILE} from {frames} frames. Now: {describe(scores(f, refa, TAG_PX))}")
        cv2.imwrite(str(REPO / ".local-data/cam/tags_setup.jpg"), f)
    else:
        ref, quads = load()
        if ref is None:
            sys.exit("Run  ttt_tags.py setup  first.")
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        latest = {"jpg": b""}
        page = (b"<!doctype html><meta charset=utf-8><title>Tags</title><body style='background:#222;color:#eee;"
                b"font-family:sans-serif'><p>Tag view: green = visible, red = covered.</p><img id=v style='width:960px'>"
                b"<script>const v=document.getElementById('v');(function f(){v.onload=()=>setTimeout(f,120);"
                b"v.onerror=()=>setTimeout(f,500);v.src='/frame.jpg?'+Date.now()})()</script></body>")

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                data, ctype = (latest["jpg"], "image/jpeg") if self.path.startswith("/frame.jpg") else (page, "text/html")
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)

        srv = ThreadingHTTPServer(("127.0.0.1", 8093), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        print("Live view: open http://localhost:8093  (Ctrl+C to stop)")
        try:
            while True:
                ok, f = cap.read()
                if not ok:
                    time.sleep(0.05)
                    continue
                sc = scores(f, ref, quads)
                side = robot_side(sc)
                im = f.copy()
                for k in ("L", "R"):
                    vis = sc[k] >= VISIBLE_MIN
                    q = np.int32(quads[k])
                    cv2.polylines(im, [q], True, (0, 220, 0) if vis else (0, 0, 255), 3)
                    x, y = q.min(0)
                    cv2.putText(im, f"{'visible' if vis else 'covered'} {sc[k]:.2f}", (int(max(x, 2)), int(y) - 8),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 220, 0) if vis else (0, 0, 255), 2)
                msg = f"robot plays {side}" if side else "PAUSE (both visible or both covered)"
                cv2.rectangle(im, (0, 440), (640, 480), (0, 0, 0), -1)
                cv2.putText(im, msg, (10, 468), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
                latest["jpg"] = cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()
                print(f"\r{describe(sc)} -> {msg}      ", end="", flush=True)
        except KeyboardInterrupt:
            print()
        finally:
            srv.shutdown()
    cap.release()
