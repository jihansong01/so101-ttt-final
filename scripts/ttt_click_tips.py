"""Click the fingertips in each saved pre-grab top-camera picture (calibrates top-camera pixels -> table position in the tray).
Open http://localhost:8092 . For each picture, click the point midway BETWEEN the two fingertips (where they touch the table).
Skip if the fingertips cannot be seen. Clicks are saved after each picture to .local-data/grasp_demos/tip_clicks.json.
No arm or camera is used.
"""
import json, pathlib, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = pathlib.Path(__file__).resolve().parent.parent
MODE = sys.argv[1] if len(sys.argv) > 1 else ""
TRAY = MODE in ("tray", "o", "board")                           # photos from ttt_tray_calib.py (closed fingertips over an empty zone)
DEMOS = REPO / {"tray": ".local-data/tray_calib2", "o": ".local-data/o_calib2", "board": ".local-data/board_calib"}.get(MODE, ".local-data/grasp_demos")
IMG = "top.jpg" if TRAY else "pre_top.jpg"
OUT = DEMOS / ("clicks.json" if TRAY else "tip_clicks.json")
SAMPLES = sorted(p.name for p in DEMOS.glob("pt_*" if TRAY else "sample_*") if (p / IMG).exists())
clicks = json.load(open(OUT)) if OUT.exists() else {}

PAGE = """<!doctype html><meta charset=utf-8><title>Fingertip clicks</title>
<body style="font-family:sans-serif;background:#222;color:#eee">
<p id=t></p><p><b>Skip unless BOTH fingertips are clearly visible.</b> Click the point midway <b>between the two fingertips</b> (where they are closest to the table).
Zoomed 2x. <button onclick="go(null)">Skip (can't see tips)</button> <button onclick="i=Math.max(0,i-1);show()">Back</button></p>
<canvas id=c style="cursor:crosshair"></canvas>
<script>
const S=%s;let i=%d;const c=document.getElementById('c'),x=c.getContext('2d'),img=new Image();
function show(){if(i>=S.length){t.textContent='Done. All clicks saved. You can close this page.';c.width=0;return}
 t.textContent=`Picture ${i+1} of ${S.length}: ${S[i]}`;img.onload=()=>{c.width=img.width*2;c.height=img.height*2;x.drawImage(img,0,0,c.width,c.height)};
 img.src='/img/'+S[i]+'?'+Date.now()}
function go(p){fetch('/save',{method:'POST',body:JSON.stringify({s:S[i],p:p})}).then(()=>{i++;show()})}
c.onclick=e=>{const r=c.getBoundingClientRect();go([(e.clientX-r.left)*c.width/r.width/2,(e.clientY-r.top)*c.height/r.height/2])}
show();
</script></body>""" % (json.dumps(SAMPLES), next((k for k, n in enumerate(SAMPLES) if n not in clicks), len(SAMPLES)))


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/img/"):
            name = self.path[5:].split("?")[0]
            if name not in SAMPLES:
                self.send_error(404)
                return
            data = (DEMOS / name / IMG).read_bytes()
            ctype = "image/jpeg"
        else:
            data, ctype = PAGE.encode(), "text/html"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if body.get("s") in SAMPLES:
            clicks[body["s"]] = body.get("p")
            json.dump(clicks, open(OUT, "w"), indent=1)
            print(f"{body['s']}: {body.get('p')}", flush=True)
        self.send_response(200)
        self.end_headers()


print(f"{len(SAMPLES)} pictures. Open http://localhost:8092  (Ctrl+C when the page says Done)", flush=True)
ThreadingHTTPServer(("127.0.0.1", 8092), H).serve_forever()
