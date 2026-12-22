"""The projects folder: every film is a folder with a sheet.json. List, start, duplicate and bin them.

A project is known by its folder name; the title people see is in the sheet, so renaming a film never moves files.
Nothing is erased: a binned project goes to <projects>/.trash/. <projects>/.last holds the one opened last.
"""
import functools, os, re, shutil, time, unicodedata
import sheet as sh

SIZE, FPS = [944, 720], 24


def ids(root):
    if not os.path.isdir(root): return []
    return sorted(n for n in os.listdir(root) if n[0] != "." and os.path.isfile(os.path.join(root, n, "sheet.json")))


def path(root, pid):
    """The folder of project pid. Only names that are really in the projects folder count."""
    if pid not in ids(root): raise LookupError("That project is not in the projects folder any more")
    return os.path.join(root, pid)


def clean_title(t):
    t = " ".join(str(t or "").split())[:120]
    if not t: raise ValueError("Give the film a name")
    return t


def blank(title, set_="", tint="night", library=None):
    """A sheet with one empty drawing. The set's papers are laid as the app lays them by hand."""
    layers = [{"id": "@mid"}, {"id": "@act"}]
    if set_:
        if library and set_ not in library["sets"]: raise ValueError("No such set")
        long = (library or {}).get("long", [])
        for at, name in ((0, "back"), (3, "front")):
            src = f"{set_}/{name}.png"
            if library and src not in library["papers"]: continue
            L = {"id": name, "src": src, "density": 1.0, "visible": True}
            if src in long: L["wrap"] = "repeat"
            if name == "back": L["parallax"] = 0.5
            layers.insert(at, L)
    if library and tint not in library["tints"]: raise ValueError("No such light")
    return {"title": clean_title(title), "fps": FPS, "size": list(SIZE), "set": set_, "tint": tint, "fade": [0, 0],
            "cast": {}, "drawings": [{"hold": 2, "note": "", "pose": {}}], "layers": layers}


def _folder(root, title):
    """Make a new folder named after the title, never one that exists."""
    t = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "_", t).strip("_")[:50].strip("_") or "film"
    os.makedirs(root, exist_ok=True); n, k = base, 2
    while True:
        try: os.mkdir(os.path.join(root, n)); return n
        except FileExistsError: n = f"{base}_{k}"; k += 1


def create(root, sheet):
    pid = _folder(root, sheet["title"]); sh.save(sheet, os.path.join(root, pid, "sheet.json"))
    return pid


def duplicate(root, pid):
    """A copy of the sheet and its sounds under its own name. The shot film.mp4 is not copied."""
    sheet = sh.load(os.path.join(path(root, pid), "sheet.json"))
    have = {p["title"] for p in listing(root)}; base = clean_title(sheet.get("title") or pid)[:100] + " copy"; t, k = base, 2
    while t in have: t = f"{base} {k}"; k += 1
    sheet["title"] = t; new = create(root, sheet)
    if os.path.isdir(s := os.path.join(root, pid, "sound")): shutil.copytree(s, os.path.join(root, new, "sound"))
    return new


def bin_(root, pid):
    src = path(root, pid); dst = os.path.join(root, ".trash"); os.makedirs(dst, exist_ok=True)
    shutil.move(src, os.path.join(dst, f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 10**6}-{pid}"))


@functools.lru_cache(256)
def _facts(f, mtime):
    s = sh.load(f)
    return {"title": s.get("title") or "", "drawings": len(s["drawings"]), "seconds": round(sum(d["hold"] for d in s["drawings"]) / s["fps"], 1)}


def listing(root):
    """Every project, the last worked on first. One that cannot be read is listed as broken, not hidden."""
    out = []
    for n in ids(root):
        f = os.path.join(root, n, "sheet.json"); m = os.stat(f).st_mtime_ns
        try: facts = _facts(f, m)
        except Exception: facts = {"title": "", "broken": True}
        out.append({**facts, "id": n, "title": facts["title"] or n, "modified": m / 1e9, "rev": m // 10**6})
    return sorted(out, key=lambda p: -p["modified"])


def last(root):
    """The project to open when none is asked for: the last opened, else the last worked on, else none."""
    try: n = open(os.path.join(root, ".last")).read().strip()
    except OSError: n = ""
    if n in ids(root): return n
    return next((p["id"] for p in listing(root) if not p.get("broken")), None)


def remember(root, pid):
    if last(root) != pid or not os.path.exists(os.path.join(root, ".last")):
        with open(os.path.join(root, ".last"), "w") as f: f.write(pid)
