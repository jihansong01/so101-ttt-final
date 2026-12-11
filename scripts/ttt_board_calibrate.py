"""One-time board calibration: click the 4 corners of the CENTER cell in the top-camera picture.
Open http://localhost:8091 , click in this order: top-left, top-right, bottom-left, bottom-right
(where the bars cross), then press Save. Writes .local-data/board_cells.json.
Re-run whenever the top camera or the board is moved. The camera must be free (stop other viewers).
"""
import json, pathlib, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import cv2

REPO = pathlib.Path(__file__).resolve().parent.parent
cfg = json.load(open(REPO / ".local-data/ttt-hardware.linux.json"))
OUT = REPO / ".local-data/board_cells.json"
latest = {"jpg": b""}

PAGE = b"""<!doctype html><meta charset=utf-8><title>Board calibration</title>
<body style="font-family:sans-serif;background:#222;color:#eee">
<p>Click the 4 corners of the <b>center cell</b> (where the bars cross): top-left, top-right, bottom-left, bottom-right.</p>
<canvas id=c style="cursor:crosshair"></canvas><br>
<button onclick="pts=[];draw()">Reset</button> <button onclick="save()">Save</button> <span id=msg></span>
<script>
const c=document.getElementById('c'),x=c.getContext('2d');let pts=[],img=new Image();
function load(){img.onload=()=>{c.width=img.width;c.height=img.height;draw()};img.src='/frame.jpg?'+Date.now()}
function draw(){x.drawImage(img,0,0);pts.forEach((p,i)=>{x.fillStyle='#0f0';x.beginPath();x.arc(p[0],p[1],5,0,7);x.fill();x.fillText(i+1,p[0]+8,p[1]-8)});
 if(pts.length==4){x.strokeStyle='#0f0';x.beginPath();[0,1,3,2,0].forEach((k,i)=>i?x.lineTo(...pts[k]):x.moveTo(...pts[k]));x.stroke()}}
c.onclick=e=>{if(pts.length<4){const r=c.getBoundingClientRect();pts.push([(e.clientX-r.left)*c.width/r.width,(e.clientY-r.top)*c.height/r.height]);draw()}}
function save(){if(pts.length<4){msg.textContent='need 4 points';return}
 fetch('/save',{method:'POST',body:JSON.stringify(pts)}).then(r=>r.text()).then(t=>msg.textContent=t)}
load();
</script></body>"""


def grab():
    cap = cv2.VideoCapture(str(pathlib.Path(cfg["top_camera"]).resolve()), cv2.CAP_V4L2)
    while True:
        ok, f = cap.read()
        if ok:
            latest["jpg"] = cv2.imencode(".jpg", f)[1].tobytes()
        time.sleep(0.2)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/frame.jpg"):
            self.send_response(200); self.send_header("Content-Type", "image/jpeg"); self.end_headers()
            self.wfile.write(latest["jpg"])
        else:
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers()
            self.wfile.write(PAGE)

    def do_POST(self):
        pts = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        json.dump({"center_cell_corners_tl_tr_bl_br": pts}, open(OUT, "w"))
        self.send_response(200); self.end_headers()
        self.wfile.write(f"saved to {OUT.name}".encode())
        print("saved", pts, flush=True)


threading.Thread(target=grab, daemon=True).start()
print("Open http://localhost:8091  (Ctrl+C to stop)", flush=True)
ThreadingHTTPServer(("127.0.0.1", 8091), H).serve_forever()
