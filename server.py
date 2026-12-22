"""The studio: serves the app and renders the table.

  python studio/server.py --assets <assets_dir> [--project studio/projects/wakwak] [--port 8765] [--pass pass.pt]

Every project is a folder with a sheet.json (see films.py); the app says with each request which one it means
(?project=<folder>), so two tabs can work on two films. The app and Claude (editing that file, or using sheet.py's CLI)
work on the same sheet: the server notices outside edits and the app reloads them.
"""
import argparse, base64, copy, functools, io, json, os, subprocess, sys, tempfile, threading, time, urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sheet as sh, lightbox as lb, cutting, films, sound

ap = argparse.ArgumentParser()
HERE = os.path.dirname(os.path.abspath(__file__))
ap.add_argument("--assets", default=os.path.join(HERE, "library"), help="puppets (pup/), set papers (sets/)")
ap.add_argument("--project", help="the project folder to open first (default: the last one opened in projects/)")
ap.add_argument("--port", type=int, default=8765)
ap.add_argument("--pass", dest="pass_path", default=os.path.join(HERE, "library", "pass.pt"), help="render pass weights (Lab view)")
args = ap.parse_args()
if args.pass_path and not os.path.exists(args.pass_path): args.pass_path = None   # no weights: no Lab view
APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app")
ROOT = os.path.dirname(os.path.abspath(args.project)) if args.project else os.path.join(HERE, "projects")
LOCK = threading.RLock()                             # one table, one hand on it at a time
TABLE = sh.Table(args.assets, args.pass_path)
BENCH = os.path.join(args.assets, "bench.json")      # what is lying on the cutting table


class Studio:
    """One open project: its sheet, undo, projection and export. All projects share the table and its lock."""
    def __init__(s, folder):
        s.dir = folder; s.path = os.path.join(folder, "sheet.json"); s.lock = LOCK; s.table = TABLE
        s.sheet = sh.load(s.path); s.mtime = os.path.getmtime(s.path); s.version = 1
        s.undo, s.redo = [], []
        s.film = lb.Film(seed=1, grain=0.03)
        s.play_token = 0; s.film_t0 = None; s.export = {"state": "idle"}

    def check_disk(s):
        """Reload when the sheet was changed outside the app (by Claude, or by hand)."""
        with s.lock:
            m = os.path.getmtime(s.path)
            if m != s.mtime:
                try:
                    s.undo.append(copy.deepcopy(s.sheet)); s.sheet = sh.load(s.path)
                    s.mtime = m; s.version += 1; s.outside = time.time()
                except Exception: pass

    def commit(s, before):
        s.undo.append(before); s.undo = s.undo[-200:]; s.redo.clear()
        sh.save(s.sheet, s.path); s.mtime = os.path.getmtime(s.path); s.version += 1

    def jpeg(s, img, q=88):
        return cv2.imencode(".jpg", img[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, q])[1].tobytes()

    @staticmethod
    def fade(sheet, frame_no, n):
        fi, fo = sheet.get("fade", [0, 0]); fps = sheet["fps"]; t = frame_no / fps; T = n / fps
        return float(min(1.0, t / fi if fi else 1.0, (T - t) / fo if fo else 1.0))


STUDIOS = {}


def studio(pid):
    """The open project pid. Raises LookupError if it is not (or no longer) in the projects folder."""
    with LOCK:
        folder = films.path(ROOT, pid)
        if pid not in STUDIOS:
            try: STUDIOS[pid] = Studio(folder)
            except (ValueError, KeyError): raise LookupError(f"The sheet of {pid} cannot be read")
        return STUDIOS[pid]


def first():
    """What to open when no project is named. An empty projects folder gets a blank film."""
    with LOCK: return films.last(ROOT) or films.create(ROOT, films.blank("Untitled"))


if args.project:
    os.makedirs(args.project, exist_ok=True)
    if not os.path.exists(os.path.join(args.project, "sheet.json")):
        sh.save(films.blank(os.path.basename(os.path.abspath(args.project))), os.path.join(args.project, "sheet.json"))
    films.remember(ROOT, os.path.basename(os.path.abspath(args.project)))
try: ST = studio(first())      # the project the studio opens with (CI shoots this one)
except LookupError: ST = None  # unreadable: the app says so and offers the others


@functools.lru_cache(256)
def picture(path, mtime):
    """A small picture of a project: its middle drawing, through the camera."""
    S = sh.load(path); return small(S, S["drawings"][len(S["drawings"]) // 2])


def small(S, d, w=360):
    with LOCK: img = TABLE.frame(S, d, "film")
    return cv2.imencode(".jpg", cv2.resize(img, (w, round(w * img.shape[0] / img.shape[1])), interpolation=cv2.INTER_AREA)[..., ::-1],
                        [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()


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
        if u.path in ("/", "/cut") or u.path.startswith("/app/"):
            f = os.path.join(APP, {"/": "index.html", "/cut": "cut.html"}.get(u.path) or u.path[5:])
            if not os.path.abspath(f).startswith(APP) or not os.path.exists(f): return s.send(404, {"error": "nope"})
            ct = {"html": "text/html", "js": "text/javascript", "css": "text/css", "svg": "image/svg+xml"}.get(f.rsplit(".", 1)[-1], "application/octet-stream")
            return s.send(200, open(f, "rb").read(), ct + "; charset=utf-8")
        if u.path == "/api/projects":
            with LOCK: lib = TABLE.library()
            return s.send(200, {"projects": films.listing(ROOT), "sets": lib["sets"], "tints": lib["tints"]})
        if u.path == "/api/project_pic":       # of a project, or of a blank film on a set
            try:
                if "project" in q:
                    f = os.path.join(films.path(ROOT, q["project"]), "sheet.json"); jpg = picture(f, os.stat(f).st_mtime_ns)
                else:
                    with LOCK: S = films.blank("-", q.get("set", ""), q.get("tint", "night"), TABLE.library())
                    jpg = small(S, S["drawings"][0])
            except Exception: return s.send(404, {"error": "No picture"})
            return s.send(200, jpg, "image/jpeg", {"Cache-Control": "max-age=3600"})
        if u.path == "/api/thumb":
            with LOCK: png = cv2.imencode(".png", cv2.cvtColor(TABLE.thumb(q["puppet"]), cv2.COLOR_RGBA2BGRA))[1].tobytes()
            return s.send(200, png, "image/png", {"Cache-Control": "max-age=3600"})
        if u.path == "/api/assets":
            return s.send(200, {"assets": cutting.assets(args.assets)})
        if u.path == "/api/asset":
            try: png = cutting.paper_png(args.assets, q.get("path", ""), max(0, min(600, int(q.get("h", 0)))))
            except ValueError as e: return s.send(404, {"error": str(e)})
            return s.send(200, png, "image/png", {"Cache-Control": "max-age=3600"})
        if u.path == "/api/bench":
            return s.send(200, open(BENCH, "rb").read() if os.path.exists(BENCH) else {})
        try: ST = studio(q.get("project") or first())
        except LookupError as e: return s.send(404, {"error": str(e), "gone": True})
        if u.path == "/api/state":
            ST.check_disk(); films.remember(ROOT, os.path.basename(ST.dir))
            with ST.lock:
                sh.stack(ST.sheet)
                return s.send(200, {"version": ST.version, "sheet": ST.sheet, "library": ST.table.library(),
                                    "sounds": sound.files(ST.dir), "project": os.path.basename(ST.dir), "lab": bool(args.pass_path),
                                    "can_undo": len(ST.undo) > 0, "can_redo": len(ST.redo) > 0})
        if u.path == "/api/version":
            ST.check_disk()
            return s.send(200, {"version": ST.version, "outside": getattr(ST, "outside", 0), "export": ST.export,
                                "playing": getattr(ST, "playing", None), "projecting": bool(getattr(ST, "projecting", 0)),
                                "clock": time.perf_counter() - ST.film_t0 if getattr(ST, "projecting", 0) and ST.film_t0 else None})
        if u.path == "/api/sound":
            try: f = sound.path(ST.dir, q.get("name"))
            except ValueError as e: return s.send(404, {"error": str(e)})
            return s.send(200, open(f, "rb").read(), sound.KEEP[os.path.splitext(f)[1]])
        if u.path == "/api/play":
            return s.play(ST, int(q.get("from", 0)), q.get("view", "film"), int(q.get("token", 0)), q.get("loop") == "1")
        if u.path == "/api/film.mp4":
            f = os.path.join(ST.dir, "film.mp4")
            if os.path.exists(f): return s.send(200, open(f, "rb").read(), "video/mp4")
        return s.send(404, {"error": "not found"})

    def play(s, ST, start, view, token, loop):
        """MJPEG: the sheet projected at film speed, every exposure (holds included), from drawing `start`.
        The clock runs on through loops. With sound, a projector that falls behind skips exposures to stay with it."""
        ST.play_token = token
        s.send_response(200); s.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        s.send_header("Cache-Control", "no-store"); s.send_header("Connection", "close"); s.end_headers()
        with ST.lock: ex = sh.exposures(ST.sheet); fps = ST.sheet["fps"]; heard = bool(ST.sheet.get("sound"))
        f0 = ex.index(min(start, ex[-1])) if ex else 0
        t0 = None; k = 0; ST.film_t0 = None; ST.projecting = token
        try:
            while ST.play_token == token:
                if f0 + k >= len(ex) and not loop: break
                fno = (f0 + k) % len(ex); i = ex[fno]
                with ST.lock:
                    d = ST.sheet["drawings"][i] if i < len(ST.sheet["drawings"]) else None
                    if d is None: break
                    img = ST.table.frame(ST.sheet, d, view, ST.film, ST.fade(ST.sheet, fno, len(ex)))
                jp = ST.jpeg(img, 82)
                s.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nX-Drawing: " + str(i).encode() +
                              b"\r\nContent-Length: " + str(len(jp)).encode() + b"\r\n\r\n" + jp + b"\r\n")
                ST.playing = i
                if t0 is None: t0 = time.perf_counter(); ST.film_t0 = t0 - f0 / fps     # the film starts with its first picture
                k += 1
                wait = t0 + k / fps - time.perf_counter()
                if heard and wait < -1 / fps: k += int(-wait * fps)
                if wait > 0: time.sleep(wait)
        except (BrokenPipeError, ConnectionResetError): pass
        finally:
            if ST.projecting == token: ST.projecting = 0
        s.close_connection = True

    def cutting(s, path, b):
        A = args.assets
        try:
            with LOCK:
                if path == "/api/bench":
                    json.dump(b, open(BENCH + ".tmp", "w")); os.replace(BENCH + ".tmp", BENCH); return s.send(200, {"ok": True})
                if path == "/api/scrap": return s.send(200, {"name": cutting.save_scrap(A, b.get("name"), b.get("img"))})
                if path == "/api/scrap_name": return s.send(200, {"name": cutting.rename_scrap(A, b.get("name"), b.get("to"))})
                if path == "/api/scrap_bin": cutting.bin_scrap(A, b.get("name")); return s.send(200, {"ok": True})
                n = cutting.save_puppet(A, b.get("name"), b["spec"], b["images"], b.get("over") is True)
                TABLE.pups.pop(n, None)
                for o in STUDIOS.values(): o.version += 1          # an open studio picks the new puppet up
                return s.send(200, {"name": n})
        except FileExistsError: return s.send(409, {"error": "taken", "taken": True})
        except (ValueError, KeyError, TypeError, IndexError) as e: return s.send(400, {"error": str(e) if isinstance(e, ValueError) else "Something is missing"})

    def projects(s, path, b):
        try:
            with LOCK:
                pid = b.get("project")
                if path == "/api/project_new":
                    n = films.create(ROOT, films.blank(b.get("title"), b.get("set") or "", b.get("tint") or "night", TABLE.library()))
                elif path == "/api/project_copy": n = films.duplicate(ROOT, pid)
                else:
                    o = STUDIOS.get(pid)
                    if o and o.export.get("state") == "running": raise ValueError("It is being shot: wait for the film to finish")
                    films.bin_(ROOT, pid); n = pid
                    if STUDIOS.pop(pid, None): o.play_token = -1
                return s.send(200, {"project": n})
        except LookupError as e: return s.send(404, {"error": str(e)})
        except (ValueError, TypeError) as e: return s.send(400, {"error": str(e)})

    def bring_sound(s, q):
        n = int(s.headers.get("Content-Length", 0))
        if n > sound.MAX_BYTES: s.close_connection = True; return s.send(413, {"error": "That sound is over 200 MB"})
        data = s.rfile.read(n)
        try: return s.send(200, {"src": sound.store(studio(q.get("project")).dir, q.get("name", "sound"), data)})
        except LookupError as e: return s.send(404, {"error": str(e), "gone": True})
        except ValueError as e: return s.send(400, {"error": str(e)})

    def do_POST(s):
        o = s.headers.get("Origin")          # another website open in the browser must not reach into the studio
        if o and urllib.parse.urlparse(o).netloc != s.headers.get("Host"): return s.send(403, {"error": "not from here"})
        u = urllib.parse.urlparse(s.path)
        if u.path == "/api/sound": return s.bring_sound(dict(urllib.parse.parse_qsl(u.query)))
        b = s.body()
        if u.path in ("/api/puppet", "/api/scrap", "/api/scrap_name", "/api/scrap_bin", "/api/bench"): return s.cutting(u.path, b)
        if u.path in ("/api/project_new", "/api/project_copy", "/api/project_bin"): return s.projects(u.path, b)
        pid = dict(urllib.parse.parse_qsl(u.query)).get("project")       # never guess which film a change is for
        if not pid: return s.send(400, {"error": "Reload the studio: this page is from before projects"})
        try: ST = studio(pid)
        except LookupError as e: return s.send(404, {"error": str(e), "gone": True})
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
        if u.path == "/api/cell":      # a small picture of a drawing, for the exposure strip
            with ST.lock:
                img = ST.table.frame(ST.sheet, b["drawing"])
            w = int(max(24, min(320, b.get("w", 120))))
            img = cv2.resize(img, (w, round(w * img.shape[0] / img.shape[1])), interpolation=cv2.INTER_AREA)
            return s.send(200, {"img": "data:image/jpeg;base64," + base64.b64encode(ST.jpeg(img, 80)).decode()})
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
                if "sound" in b:
                    try: ST.sheet["sound"] = sound.clean(ST.dir, b["sound"])
                    except (ValueError, TypeError) as e: return s.send(400, {"error": str(e)})
                for cid, c in b.get("cast", {}).items():
                    if cid in ST.sheet["cast"]:
                        ST.sheet["cast"][cid].update({k: v for k, v in c.items() if k in ("depth", "plane", "z", "gait")})
                ST.commit(before)
            return s.send(200, {"version": ST.version})
        if u.path == "/api/op":
            with ST.lock:
                before = copy.deepcopy(ST.sheet)
                try: r = sh.apply(ST.sheet, b["op"], *b.get("args", []))
                except Exception as e: return s.send(400, {"error": str(e)})
                ST.commit(before)
            return s.send(200, {"version": ST.version, "result": r})
        if u.path in ("/api/undo", "/api/redo"):
            with ST.lock:
                src, dst = (ST.undo, ST.redo) if u.path == "/api/undo" else (ST.redo, ST.undo)
                if src:
                    dst.append(copy.deepcopy(ST.sheet)); ST.sheet = src.pop()
                    sh.save(ST.sheet, ST.path); ST.mtime = os.path.getmtime(ST.path); ST.version += 1
            return s.send(200, {"version": ST.version})
        if u.path == "/api/stop":
            ST.play_token = -1; return s.send(200, {"ok": True})
        if u.path == "/api/export":
            if ST.export.get("state") == "running": return s.send(409, {"error": "already exporting"})
            threading.Thread(target=export, args=(b.get("view", "film"), ST), daemon=True).start()
            return s.send(200, {"ok": True})
        return s.send(404, {"error": "not found"})


def export(view, ST=ST):
    """Shoot the whole sheet, with its sound, to <project>/film.mp4. A film that fails leaves the last one as it was."""
    with ST.lock: S = copy.deepcopy(ST.sheet)
    ex = sh.exposures(S); W, H = S["size"]; out = os.path.join(ST.dir, "film.mp4"); tmp = os.path.join(ST.dir, "film.mp4.tmp")
    ST.export = {"state": "running", "done": 0, "total": len(ex), "view": view}
    p = None
    try:
        ins, snd = sound.mix(ST.dir, S, len(ex) / S["fps"])
        log = tempfile.TemporaryFile()
        p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(S["fps"]),
                              "-i", "-", *ins, *snd, "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                              "-f", "mp4", tmp], stdin=subprocess.PIPE, stderr=log)
        film = lb.Film(seed=1, grain=0.015 if view == "lab" else 0.035, soft=0.0 if view == "lab" else 0.8)
        t0 = time.time()
        for fno, i in enumerate(ex):
            with ST.lock:
                fade = ST.fade(S, fno, len(ex))
                img = ST.table.frame(S, S["drawings"][i], view, film, fade)
            p.stdin.write(img.tobytes()); ST.export["done"] = fno + 1
        p.stdin.close()
        if p.wait(): log.seek(0); raise RuntimeError(log.read().decode(errors="replace")[-300:].strip() or "ffmpeg stopped")
        os.replace(tmp, out)
    except Exception as e:
        if p and p.poll() is None: p.kill()
        if os.path.exists(tmp): os.remove(tmp)
        print("export:", e, file=sys.stderr, flush=True)
        ST.export = {"state": "error", "error": str(e) if isinstance(e, ValueError) else "Shooting the film failed", "view": view}
        if threading.current_thread() is threading.main_thread(): raise       # CI must notice
        return
    ST.export = {"state": "done", "path": out, "seconds": round(time.time() - t0, 1), "frames": len(ex), "view": view}


if __name__ == "__main__":
    print(f"studio: http://localhost:{args.port}  projects in {ROOT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), H).serve_forever()
