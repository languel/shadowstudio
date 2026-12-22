"""The cutting table's side of the library: what is in the drawers, and keeping what is made at the table.

Papers are stored as everywhere in the studio: greyscale PNGs, white = card, grey = tissue, black = nothing.
The app sees them as black paper with alpha. Hand-made puppets are ordinary puppets (pup/<name>/puppet.json) marked
"maker": "cutting table"; only those can be saved over. Nothing is erased: what is replaced or binned goes to .trash/.
"""
import base64, functools, json, os, re, shutil, tempfile, time
import numpy as np, cv2

MAKER = "cutting table"
NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")


def check_name(n):
    if not isinstance(n, str) or not NAME.fullmatch(n):
        raise ValueError("Names use small letters, numbers and _, and start with a letter")
    return n


def _inside(root, rel):
    f = os.path.realpath(os.path.join(root, rel)); base = os.path.realpath(root)
    if os.path.commonpath([f, base]) != base or not f.endswith(".png") or not os.path.isfile(f): raise ValueError("No such paper")
    return f


def paper_png(root, rel, h=0):
    """A library paper as black with alpha. With h: a small trimmed picture for the drawers."""
    f = _inside(root, rel)
    return _small(f, os.stat(f).st_mtime_ns, h) if h else _black(cv2.imread(f, cv2.IMREAD_GRAYSCALE))


def _black(a): return cv2.imencode(".png", cv2.merge([np.zeros_like(a)] * 3 + [a]))[1].tobytes()


@functools.lru_cache(512)
def _small(f, mtime, h):
    a = cv2.imread(f, cv2.IMREAD_GRAYSCALE)
    ys, xs = np.nonzero(a > 20)
    if len(xs): a = a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    k = min(1.0, h / a.shape[0], 4 * h / a.shape[1])
    a = cv2.resize(a, (max(1, round(a.shape[1] * k)), max(1, round(a.shape[0] * k))), interpolation=cv2.INTER_AREA)
    return _black(a)


def _alpha(url):
    """The paper in a PNG data URL sent by the app."""
    if not isinstance(url, str) or not url.startswith("data:image/png;base64,"): raise ValueError("Not a paper")
    im = cv2.imdecode(np.frombuffer(base64.b64decode(url.split(",", 1)[1]), np.uint8), cv2.IMREAD_UNCHANGED)
    if im is None or im.ndim != 3 or im.shape[2] != 4: raise ValueError("Not a paper")
    if max(im.shape[:2]) > 6000: raise ValueError("That paper is too large")
    return im[..., 3]


def _trash(root, path):
    bin_ = os.path.join(root, ".trash"); os.makedirs(bin_, exist_ok=True)
    shutil.move(path, os.path.join(bin_, f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 10**6}-{os.path.basename(path)}"))


def assets(root):
    """Everything in the drawers: puppets, their parts and spares, set papers, scraps."""
    out = []; pd = os.path.join(root, "pup")
    def add(kind, name, group, *path):
        rel = "/".join(path); st = os.stat(os.path.join(root, rel))
        out.append({"kind": kind, "name": name, "group": group, "path": rel, "rev": st.st_mtime_ns // 10**6})
    for n in sorted(os.listdir(pd)):
        f = os.path.join(pd, n, "puppet.json")
        if not os.path.exists(f): continue
        spec = json.load(open(f))
        out.append({"kind": "puppet", "name": n, "group": "", "rev": os.stat(f).st_mtime_ns // 10**6, "mine": spec.get("maker") == MAKER,
                    "spec": {k: spec[k] for k in ("parts", "joints", "size")}})
        for p in spec["parts"]: add("part", p["name"], n, "pup", n, p["name"] + ".png")
        for part, vs in spec.get("variants", {}).items():
            for v in vs:
                if os.path.exists(os.path.join(pd, n, "variants", part, v + ".png")):
                    add("part", f"{part} {v}", n, "pup", n, "variants", part, v + ".png")
    sd = os.path.join(root, "sets")
    for n in sorted(os.listdir(sd)):
        if not os.path.isdir(os.path.join(sd, n)): continue
        for f in sorted(os.listdir(os.path.join(sd, n))):
            if f.endswith(".png") and f != "light.png": add("paper", f[:-4], n, "sets", n, f)
    cd = os.path.join(root, "scraps")
    if os.path.isdir(cd):
        for f in sorted(os.listdir(cd)):
            if f.endswith(".png"): add("scrap", f[:-4], "", "scraps", f)
    return out


def save_puppet(root, name, spec, images, over=False):
    """Keep a puppet made at the table. Raises FileExistsError if the name is taken and `over` was not said."""
    check_name(name); parts = spec["parts"]; names = [check_name(p["name"]) for p in parts]
    if not parts or len(set(names)) != len(names): raise ValueError("Every piece needs its own name")
    if sum(p["parent"] is None for p in parts) != 1: raise ValueError("A puppet needs one body")
    up = {p["name"]: p["parent"] for p in parts}
    for n in names:                                    # every piece hangs from the body, without going round in circles
        seen = set()
        while n is not None:
            if n in seen or n not in up: raise ValueError("The pieces are not all pinned to the body")
            seen.add(n); n = up[n]
    J = {str(k): [float(v[0]), float(v[1])] for k, v in spec["joints"].items()}
    clean = []
    for i, p in enumerate(parts):
        b = [p["bone"][0], p["bone"][1]]
        if p["pivot"] not in J or any(j not in J for j in b): raise ValueError("A hinge is missing")
        clean.append({"name": p["name"], "parent": p["parent"], "pivot": p["pivot"], "bone": b, "z": i,
                      "offset": [int(p["offset"][0]), int(p["offset"][1])]})
    if not np.isfinite([c for v in J.values() for c in v]).all(): raise ValueError("A hinge is missing")
    alphas = {n: _alpha(images[n]) for n in names}
    pd = os.path.join(root, "pup"); dest = os.path.join(pd, name)
    if os.path.exists(dest):
        f = os.path.join(dest, "puppet.json")
        if not os.path.exists(f) or json.load(open(f)).get("maker") != MAKER:
            raise ValueError(f"{name} was not made at this table: give yours another name")
        if not over: raise FileExistsError(name)
    tmp = tempfile.mkdtemp(prefix=".new-", dir=pd)
    try:
        for n, a in alphas.items(): cv2.imwrite(os.path.join(tmp, n + ".png"), a)
        json.dump({"name": name, "maker": MAKER, "facing": 1, "size": [int(spec["size"][0]), int(spec["size"][1])],
                   "joints": J, "parts": clean}, open(os.path.join(tmp, "puppet.json"), "w"), indent=1)
        os.chmod(tmp, 0o755)
        if os.path.exists(dest): _trash(root, dest)
        os.rename(tmp, dest)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True); raise
    return name


def _free(folder, name):
    n, k = name, 2
    while os.path.exists(os.path.join(folder, n + ".png")): n = f"{name}_{k}"; k += 1
    return n


def save_scrap(root, name, img):
    a = _alpha(img); cd = os.path.join(root, "scraps"); os.makedirs(cd, exist_ok=True)
    n = _free(cd, check_name(name)); cv2.imwrite(os.path.join(cd, n + ".png"), a)
    return n


def rename_scrap(root, name, to):
    cd = os.path.join(root, "scraps"); f = _inside(root, f"scraps/{check_name(name)}.png")
    if name == to: return name
    n = _free(cd, check_name(to)); os.rename(f, os.path.join(cd, n + ".png"))
    return n


def bin_scrap(root, name):
    _trash(root, _inside(root, f"scraps/{check_name(name)}.png"))
