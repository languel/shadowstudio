"""The studio: serves the app and renders the table.

  python studio/server.py --assets <assets_dir> --project studio/projects/wakwak [--port 8765] [--pass pass.pt]

The sheet lives in <project>/sheet.json. The app and Claude (editing that file, or using sheet.py's CLI)
work on the same sheet: the server notices outside edits and the app reloads them.
"""
import argparse, base64, copy, io, json, os, subprocess, sys, threading, time, urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sheet as sh, lightbox as lb

ap = argparse.ArgumentParser()
HERE = os.path.dirname(os.path.abspath(__file__))
ap.add_argument("--assets", default=os.path.join(HERE, "library"), help="puppets (pup/), set papers (sets/)")
ap.add_argument("--project", default=os.path.join(HERE, "projects", "wakwak"), help="a folder with sheet.json")
ap.add_argument("--port", type=int, default=8765)
ap.add_argument("--pass", dest="pass_path", default=os.path.join(HERE, "library", "pass.pt"), help="render pass weights (Lab view)")
args = ap.parse_args()
if args.pass_path and not os.path.exists(args.pass_path): args.pass_path = None   # no weights: no Lab view
APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app")
SHEET = os.path.join(args.project, "sheet.json")


class Studio:
    def __init__(s):
        s.lock = threading.RLock()
        s.table = sh.Table(args.assets, args.pass_path)
        s.sheet = sh.load(SHEET); s.mtime = os.path.getmtime(SHEET); s.version = 1
        s.undo, s.redo = [], []
        s.film = lb.Film(seed=1, grain=0.03)
        s.play_token = 0; s.export = {"state": "idle"}

    def check_disk(s):
        """Reload when the sheet was changed outside the app (by Claude, or by hand)."""
        with s.lock:
            m = os.path.getmtime(SHEET)
            if m != s.mtime:
                try:
                    s.undo.append(copy.deepcopy(s.sheet)); s.sheet = sh.load(SHEET)
                    s.mtime = m; s.version += 1; s.outside = time.time()
                except Exception: pass

    def commit(s, before):
        s.undo.append(before); s.undo = s.undo[-200:]; s.redo.clear()
        sh.save(s.sheet, SHEET); s.mtime = os.path.getmtime(SHEET); s.version += 1

    def jpeg(s, img, q=88):
        return cv2.imencode(".jpg", img[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, q])[1].tobytes()

    def fade(s, frame_no, n):
        fi, fo = s.sheet.get("fade", [0, 0]); fps = s.sheet["fps"]; t = frame_no / fps; T = n / fps
        return float(min(1.0, t / fi if fi else 1.0, (T - t) / fo if fo else 1.0))


ST = Studio()


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(s, *a): pass

    def send(s, code, body, ctype="application/json", extra=None):
        if isinstance(body, (dict, list)): body = json.dumps(body).encode()
        s.send_response(code); s.send_header("Content-Type", ctype); s.send_header("Content-Length", str(len(body)))
        s.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items(): s.send_header(k, v)
        s.end_headers(); s.wfile.write(body)

    def body(s):
        n = int(s.headers.get("Content-Length", 0)); return json.loads(s.rfile.read(n) or b"{}")

    def do_GET(s):
        u = urllib.parse.urlparse(s.path); q = dict(urllib.parse.parse_qsl(u.query))
        if u.path == "/" or u.path.startswith("/app/"):
            f = os.path.join(APP, "index.html" if u.path == "/" else u.path[5:])
            if not os.path.abspath(f).startswith(APP) or not os.path.exists(f): return s.send(404, {"error": "nope"})
            ct = {"html": "text/html", "js": "text/javascript", "css": "text/css", "svg": "image/svg+xml"}.get(f.rsplit(".", 1)[-1], "application/octet-stream")
            return s.send(200, open(f, "rb").read(), ct + "; charset=utf-8")
        if u.path == "/api/state":
            ST.check_disk()
            with ST.lock:
                sh.stack(ST.sheet)
                return s.send(200, {"version": ST.version, "sheet": ST.sheet, "library": ST.table.library(),
                                    "project": os.path.basename(os.path.abspath(args.project)), "lab": bool(args.pass_path),
                                    "can_undo": len(ST.undo) > 0, "can_redo": len(ST.redo) > 0})
        if u.path == "/api/version":
            ST.check_disk()
            return s.send(200, {"version": ST.version, "outside": getattr(ST, "outside", 0), "export": ST.export,
                                "playing": getattr(ST, "playing", None), "projecting": bool(getattr(ST, "projecting", 0))})
        if u.path == "/api/thumb":
            with ST.lock: png = cv2.imencode(".png", cv2.cvtColor(ST.table.thumb(q["puppet"]), cv2.COLOR_RGBA2BGRA))[1].tobytes()
            return s.send(200, png, "image/png", {"Cache-Control": "max-age=3600"})
        if u.path == "/api/play":
            return s.play(int(q.get("from", 0)), q.get("view", "film"), int(q.get("token", 0)), q.get("loop") == "1")
        if u.path == "/api/film.mp4":
            f = os.path.join(args.project, "film.mp4")
            if os.path.exists(f): return s.send(200, open(f, "rb").read(), "video/mp4")
        return s.send(404, {"error": "not found"})

    def play(s, start, view, token, loop):
        """MJPEG: the sheet projected at film speed, every exposure (holds included), from drawing `start`."""
        ST.play_token = token
        s.send_response(200); s.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        s.send_header("Cache-Control", "no-store"); s.send_header("Connection", "close"); s.end_headers()
        with ST.lock: ex = sh.exposures(ST.sheet); fps = ST.sheet["fps"]
        f0 = ex.index(min(start, ex[-1])) if ex else 0
        t0 = time.perf_counter(); k = 0; fno = f0
        ST.projecting = token
        try:
            while ST.play_token == token:
                if fno >= len(ex):
                    if not loop: break
                    fno = 0; t0 = time.perf_counter(); k = 0
                i = ex[fno]
                with ST.lock:
                    d = ST.sheet["drawings"][i] if i < len(ST.sheet["drawings"]) else None
                    if d is None: break
                    img = ST.table.frame(ST.sheet, d, view, ST.film, ST.fade(fno, len(ex)))
                jp = ST.jpeg(img, 82)
                s.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nX-Drawing: " + str(i).encode() +
                              b"\r\nContent-Length: " + str(len(jp)).encode() + b"\r\n\r\n" + jp + b"\r\n")
                ST.playing = i
                fno += 1; k += 1
                wait = t0 + k / fps - time.perf_counter()
                if wait > 0: time.sleep(wait)
        except (BrokenPipeError, ConnectionResetError): pass
        finally:
            if ST.projecting == token: ST.projecting = 0
        s.close_connection = True

    def do_POST(s):
        u = urllib.parse.urlparse(s.path); b = s.body()
        if u.path == "/api/render":
            # render drawing `index`, or a drawing sent along (while the hand is still moving the paper)
            with ST.lock:
                D = ST.sheet["drawings"]; i = min(int(b.get("index", 0)), len(D) - 1)
                d = b.get("drawing") or D[i]
                S = ST.sheet
                if b.get("layers"): S = dict(ST.sheet, layers=b["layers"])   # papers being adjusted, not yet kept
                on = [D[j] for j in range(i - 1, max(-1, i - 1 - int(b.get("onion", 0))), -1)] if b.get("onion") else []
                t = time.perf_counter()
                reg = b.get("region"); out = b.get("out")
                if reg and out:
                    out = [int(max(64, min(2400, out[0]))), 0]; out[1] = int(round(out[0] * reg[3] / reg[2]))
                img = ST.table.frame(S, d, b.get("view", "table"), ST.film, 1.0, on, reg if out else None, out)
                rig = ST.table.rig(S, d)
                ms = 1000 * (time.perf_counter() - t)
            return s.send(200, {"img": "data:image/jpeg;base64," + base64.b64encode(ST.jpeg(img)).decode(), "rig": rig, "ms": round(ms, 1)})
        if u.path == "/api/drawing":
            with ST.lock:
                before = copy.deepcopy(ST.sheet)
                ST.sheet["drawings"][int(b["index"])] = b["drawing"]; ST.commit(before)
            return s.send(200, {"version": ST.version})
        if u.path == "/api/meta":
            with ST.lock:
                before = copy.deepcopy(ST.sheet)
                for k in ("title", "set", "tint", "fade", "layers"):
                    if k in b: ST.sheet[k] = b[k]
                for cid, c in b.get("cast", {}).items():
                    if cid in ST.sheet["cast"]:
                        ST.sheet["cast"][cid].update({k: v for k, v in c.items() if k in ("depth", "plane", "z", "gait")})
                ST.commit(before)
            return s.send(200, {"version": ST.version})
        if u.path == "/api/op":
            with ST.lock:
                before = copy.deepcopy(ST.sheet)
                try: r = sh.OPS[b["op"]](ST.sheet, *b.get("args", []))
                except Exception as e: return s.send(400, {"error": str(e)})
                ST.commit(before)
            return s.send(200, {"version": ST.version, "result": r})
        if u.path in ("/api/undo", "/api/redo"):
            with ST.lock:
                src, dst = (ST.undo, ST.redo) if u.path == "/api/undo" else (ST.redo, ST.undo)
                if src:
                    dst.append(copy.deepcopy(ST.sheet)); ST.sheet = src.pop()
                    sh.save(ST.sheet, SHEET); ST.mtime = os.path.getmtime(SHEET); ST.version += 1
            return s.send(200, {"version": ST.version})
        if u.path == "/api/stop":
            ST.play_token = -1; return s.send(200, {"ok": True})
        if u.path == "/api/export":
            if ST.export.get("state") == "running": return s.send(409, {"error": "already exporting"})
            threading.Thread(target=export, args=(b.get("view", "film"),), daemon=True).start()
            return s.send(200, {"ok": True})
        return s.send(404, {"error": "not found"})


def export(view):
    """Shoot the whole sheet to <project>/film.mp4."""
    with ST.lock: S = copy.deepcopy(ST.sheet)
    ex = sh.exposures(S); W, H = S["size"]; out = os.path.join(args.project, "film.mp4")
    ST.export = {"state": "running", "done": 0, "total": len(ex), "view": view}
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(S["fps"]),
                          "-i", "-", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    film = lb.Film(seed=1, grain=0.015 if view == "lab" else 0.035, soft=0.0 if view == "lab" else 0.8)
    t0 = time.time()
    for fno, i in enumerate(ex):
        with ST.lock:
            fade = min(1.0, fno / S["fps"] / max(S.get("fade", [0, 0])[0], 1e-6), (len(ex) - fno) / S["fps"] / max(S.get("fade", [0, 0])[1], 1e-6))
            img = ST.table.frame(S, S["drawings"][i], view, film, fade)
        p.stdin.write(img.tobytes()); ST.export["done"] = fno + 1
    p.stdin.close(); p.wait()
    ST.export = {"state": "done", "path": out, "seconds": round(time.time() - t0, 1), "frames": len(ex), "view": view}


if __name__ == "__main__":
    print(f"studio: http://localhost:{args.port}  sheet {SHEET}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), H).serve_forever()
