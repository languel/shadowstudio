"""The exposure sheet: a film as a list of drawings, each held for a number of exposures (frames).

A drawing is the whole table at one moment: for every cast member its position, facing, joint angles,
replacement parts and visibility. Nothing is interpolated at render time: what is on the sheet is what is
shot, exactly as on Reiniger's table. Inbetweens, walks and wingbeats are written onto the sheet as real
drawings by the helpers below (used by the studio app and by Claude from the command line alike).

sheet.json:
  {"title", "fps": 24, "size": [W, H], "set": "lake", "tint": "night", "fade": [in_s, out_s],
   "cast": {id: {"puppet": dir name, "depth": scale, "plane": "act"|"mid", "z": int, "gait": "profile"|"hop"|"flap"}},
   "drawings": [{"hold": 2, "note": "", "cam": {"x", "y", "z"}, "pose": {id: {"x", "y", "rot", "face", "a": {part: rad}, "swap": {part: name}, "hide"}}}],
   "sound": [{"id", "src", "at": film frame, "from", "dur", "gain", "fade", "stick"}]}   (see sound.py)
The camera ("cam", optional) looks at the table from above: x, y move it (px, at the cast's front plane) and z
zooms the lens about the frame centre; each plane slides by its own parallax, so a camera move is a multiplane move.
Size never changes on a cast member ("depth" is fixed): scale would only mean moving along the camera axis.
"""
import copy, json, math, os, numpy as np, cv2
import puppet as pp, lightbox as lb
from stage import GAITS, ease

CAM = {"x": 0.0, "y": 0.0, "z": 1.0}
FLAP = [0.45, 0.15, -0.2, -0.5, -0.2, 0.15]


def load(path):
    return json.load(open(path))


def save(sheet, path):
    tmp = path + ".tmp"
    json.dump(sheet, open(tmp, "w"), indent=1)
    os.replace(tmp, path)


def blank_pose(x=472, y=520):
    return {"x": float(x), "y": float(y), "rot": 0.0, "face": 1, "a": {}, "swap": {}, "hide": False}


# ---------------------------------------------------------------- operations (all return the sheet, edited in place)

def shoot(sheet, i):
    """Commit drawing i and put a copy after it, to be moved for the next exposure."""
    d = copy.deepcopy(sheet["drawings"][i]); d["note"] = ""
    sheet["drawings"].insert(i + 1, d)
    return i + 1


def delete(sheet, i):
    if len(sheet["drawings"]) > 1: sheet["drawings"].pop(i)
    return min(i, len(sheet["drawings"]) - 1)


def set_hold(sheet, i, hold):
    sheet["drawings"][i]["hold"] = int(max(1, min(48, hold)))
    return i


def _lerp_pose(p0, p1, u):
    if p0.get("hide") or p1.get("hide"): return copy.deepcopy(p0)
    out = copy.deepcopy(p0)                 # face, swaps, visibility hold until the next key: they are cuts
    for k in ("x", "y", "rot"): out[k] = p0[k] * (1 - u) + p1[k] * u
    keys = set(p0.get("a", {})) | set(p1.get("a", {}))
    out["a"] = {k: p0["a"].get(k, 0.0) * (1 - u) + p1["a"].get(k, 0.0) * u for k in keys}
    return out


def inbetween(sheet, i, n, eased=True):
    """Insert n drawings between drawing i and i+1. Positions and angles are stepped towards the next key;
    facing and replacement parts are held, then cut, so the motion stays stop-motion."""
    D = sheet["drawings"]
    if i + 1 >= len(D) or n < 1: return i
    a, b = D[i], D[i + 1]
    new = []
    for k in range(1, n + 1):
        u = k / (n + 1); u = ease(u) if eased else u
        d = {"hold": a["hold"], "note": "", "pose": {}}
        for cid, p0 in a["pose"].items():
            p1 = b["pose"].get(cid, p0)
            d["pose"][cid] = _lerp_pose(p0, p1, u)
        for lid in set(a.get("set", {})) | set(b.get("set", {})):     # set papers slide (pans, parallax)
            o0 = a.get("set", {}).get(lid, {}); o1 = b.get("set", {}).get(lid, {})
            d.setdefault("set", {})[lid] = {k: o0.get(k, 0.0) * (1 - u) + o1.get(k, 0.0) * u for k in ("dx", "dy")}
        if "cam" in a or "cam" in b:                                   # the camera moves too
            c0 = {**CAM, **a.get("cam", {})}; c1 = {**CAM, **b.get("cam", {})}
            d["cam"] = {k: c0[k] * (1 - u) + c1[k] * u for k in CAM}
        new.append(d)
    D[i + 1:i + 1] = new
    return i


def travel(sheet, i, cid, to_x, n, to_y=None, stride=None, amp=1.0):
    """Insert n drawings after i in which cast member cid travels to to_x (and to_y) with its own gait:
    legs stepping for walkers, the hop for the dancer, a held wingbeat for flyers. Facing is cut at once
    to the direction of travel. Everyone else holds."""
    D = sheet["drawings"]; cast = sheet["cast"][cid]
    gait = cast.get("gait", "profile")
    p0 = D[i]["pose"][cid]
    x0, y0 = p0["x"], p0["y"]; to_y = y0 if to_y is None else to_y
    face = p0["face"] if to_x == x0 else (1 if to_x > x0 else -1)
    stride = stride or {"profile": 34, "hop": 30, "flap": 1}.get(gait, 34)
    base = dict(p0.get("a", {}))
    dist = 0.0; new = []
    for k in range(1, n + 1):
        u = k / n
        d = copy.deepcopy(D[i]); d["note"] = ""; d.pop("key", None)
        p = d["pose"][cid]
        x = x0 + (to_x - x0) * u; y = y0 + (to_y - y0) * u
        dist = abs(to_x - x0) * u
        p["face"] = face
        if gait == "flap":
            a = FLAP[k % len(FLAP)]
            p["a"] = dict(base, wing_b=a, wing_f=-a); y += -10 * a
        else:
            ph = dist / stride * math.pi
            g = GAITS[gait](ph, amp if k < n else 0.0)
            bob = g.pop("_bob")
            p["a"] = {kk: base.get(kk, 0.0) + g.get(kk, 0.0) for kk in set(base) | set(g)}
            y += bob
        p["x"], p["y"] = x, y
        new.append(d)
    D[i + 1:i + 1] = new
    return i + n


def parallax(sheet, L):
    """How far paper L moves when the world scrolls by 1 px: its own "parallax" if set, else 1.0 for papers
    in front of the back cast plane (the ground walkers stand on) and 0.5 for papers behind it (the distance)."""
    if "parallax" in L: return float(L["parallax"])
    ids = [l["id"] for l in stack(sheet)]
    return 1.0 if ids.index(L["id"]) > ids.index("@mid") else 0.5


def walk_in_place(sheet, i, cid, dist, n, world=1):
    """Like travel, but the camera follows cid: n drawings in which it walks (or flies) dist px with its own gait
    while staying where it is on the table. The set papers scroll the other way, each by its parallax, and the rest
    of the cast moves with the world (world=0 keeps them put). Later drawings keep the scrolled world."""
    D = sheet["drawings"]; p0 = D[i]["pose"][cid]; x0 = p0["x"]
    travel(sheet, i, cid, x0 + dist, n)
    papers = [(L["id"], parallax(sheet, L)) for L in stack(sheet) if L["id"][0] != "@"]
    for k, d in enumerate(D[i + 1:], 1):
        u = min(k, n) / n
        d["pose"][cid]["x"] = x0 if k <= n else d["pose"][cid]["x"]
        for lid, f in papers:
            o = d.setdefault("set", {}).setdefault(lid, {"dx": 0.0, "dy": 0.0})
            o["dx"] = o.get("dx", 0.0) - dist * u * f
        if world:
            for oid, c in sheet["cast"].items():
                if oid != cid and oid in d["pose"]:
                    d["pose"][oid]["x"] -= dist * u * (1.0 if c.get("plane") != "mid" else 0.5)
    return i + n


def add_cast(sheet, cid, puppet, depth=0.3, plane="act", gait="profile", x=472, y=520):
    sheet["cast"][cid] = {"puppet": puppet, "depth": depth, "plane": plane, "z": len(sheet["cast"]), "gait": gait}
    for d in sheet["drawings"]: d["pose"][cid] = blank_pose(x, y)
    return cid


def remove_cast(sheet, cid):
    sheet["cast"].pop(cid, None)
    for d in sheet["drawings"]: d["pose"].pop(cid, None)


def stack(sheet):
    """The table's planes, back to front. Set papers are {"id", "src": "<set>/<file>.png", "density", "visible"};
    "@mid" and "@act" are the two glass planes the cast stands on. Older sheets only name a set."""
    if "layers" not in sheet:
        st = sheet.get("set", "lake")
        sheet["layers"] = [{"id": "back", "src": f"{st}/back.png", "density": 1.0, "visible": True},
                           {"id": "@mid"}, {"id": "@act"},
                           {"id": "front", "src": f"{st}/front.png", "density": 1.0, "visible": True}]
    return sheet["layers"]


def layer_all(sheet, i, lid):
    """Give every drawing layer lid's position from drawing i (an unmoving set)."""
    off = dict(sheet["drawings"][i].get("set", {}).get(lid, {"dx": 0.0, "dy": 0.0}))
    for d in sheet["drawings"]: d.setdefault("set", {})[lid] = dict(off)
    return i


def pan(sheet, i, lid, dx, n, dy=0.0, eased=False):
    """Slide paper lid by (dx, dy) over drawings i..i+n-1, on top of where it already is in each.
    Linear by default (a steady camera pan); runs over existing drawings so it combines with travel."""
    n = max(1, min(int(n), len(sheet["drawings"]) - i))
    for k in range(n):
        u = (k + 1) / n if n > 1 else 1.0
        if eased: u = ease(u)
        o = sheet["drawings"][i + k].setdefault("set", {}).setdefault(lid, {"dx": 0.0, "dy": 0.0})
        o["dx"] = o.get("dx", 0.0) + dx * u; o["dy"] = o.get("dy", 0.0) + dy * u
    for d in sheet["drawings"][i + n:]:   # the paper stays where the pan left it
        o = d.setdefault("set", {}).setdefault(lid, {"dx": 0.0, "dy": 0.0})
        o["dx"] = o.get("dx", 0.0) + dx; o["dy"] = o.get("dy", 0.0) + dy
    return i + n - 1


def camera(sheet, i, dx, dy, zoom, n, eased=1):
    """Move the camera over drawings i..i+n-1: by (dx, dy) and to zoom times its lens at drawing i. Eased by default
    (a hand on the crank starts and stops gently). It stays where it ends: later drawings move with it."""
    D = sheet["drawings"]; n = max(1, min(int(n), len(D) - i))
    c0 = {**CAM, **D[i].get("cam", {})}; zk = float(zoom) or 1.0
    for k in range(n):
        u = (k + 1) / n if n > 1 else 1.0
        if eased: u = ease(u)
        D[i + k]["cam"] = {"x": c0["x"] + dx * u, "y": c0["y"] + dy * u, "z": c0["z"] * zk ** u}
    for d in D[i + n:]:
        c = {**CAM, **d.get("cam", {})}
        d["cam"] = {"x": c["x"] + dx, "y": c["y"] + dy, "z": c["z"] * zk}
    return i + n - 1


def follow(sheet, i, cid, n=0, lag=0.5, vertical=0):
    """The camera follows cast member cid from drawing i over n drawings (n=0: until it stops moving). The puppet
    keeps the place in the frame it has at drawing i, so nothing jumps; the camera trails it a little (lag 0..0.9:
    the operator's hand on the crank), and catches up when it stops. Horizontal only unless vertical=1.
    A puppet on the back cast plane is followed at its own parallax. Later drawings keep where the camera ends."""
    D = sheet["drawings"]; f = 0.5 if sheet["cast"][cid].get("plane") == "mid" else 1.0
    if not n:                                          # until it has stood still for 4 drawings, or jumps (a cut)
        n, still = 1, 0
        for k in range(i + 1, len(D)):
            p0, p1 = D[k - 1]["pose"].get(cid, {}), D[k]["pose"].get(cid, {})
            step = abs(p1.get("x", 0) - p0.get("x", 0)) + abs(p1.get("y", 0) - p0.get("y", 0))
            if step > 80 or p1.get("hide"): break
            still = still + 1 if step < 0.5 else 0
            n = k - i + 1
            if still >= 4: break
    n = max(1, min(int(n), len(D) - i)); lag = min(max(float(lag), 0.0), 0.9)
    c0 = {**CAM, **D[i].get("cam", {})}; p0 = D[i]["pose"][cid]
    ox, oy = c0["x"] - p0["x"] / f, c0["y"] - p0["y"] / f       # the camera's offset from the puppet, kept
    cx, cy = c0["x"], c0["y"]
    for k in range(n):
        d = D[i + k]; p = d["pose"].get(cid, p0)
        tx, ty = p["x"] / f + ox, (p["y"] / f + oy) if vertical else c0["y"]
        cx += (tx - cx) * (1 - lag); cy += (ty - cy) * (1 - lag)
        d["cam"] = {**c0, **{kk: v for kk, v in d.get("cam", {}).items() if kk == "z"}, "x": cx, "y": cy}
    dx, dy = cx - c0["x"], cy - c0["y"]
    for d in D[i + n:]:
        c = {**CAM, **d.get("cam", {})}
        d["cam"] = {**c, "x": c["x"] + dx, "y": c["y"] + dy}
    return i + n - 1


def _span(sheet, i, j):
    n = len(sheet["drawings"]); i, j = sorted((int(i), int(j)))
    return max(0, min(n - 1, i)), max(0, min(n - 1, j))


def delete_range(sheet, i, j):
    """Take drawings i..j off the sheet (at least one drawing always stays)."""
    i, j = _span(sheet, i, j); D = sheet["drawings"]
    if j - i + 1 >= len(D): raise ValueError("A sheet needs at least one drawing")
    del D[i:j + 1]
    return min(i, len(D) - 1)


def hold_range(sheet, i, j, hold):
    i, j = _span(sheet, i, j)
    for k in range(i, j + 1): set_hold(sheet, k, hold)
    return i


def paste(sheet, i, drawings):
    """Lay copies of `drawings` after drawing i. Cast that is not on this sheet is left out; cast the copies
    don't know keeps its pose from drawing i."""
    if not drawings: raise ValueError("Nothing to paste")
    D = sheet["drawings"]; new = []
    for d in copy.deepcopy(drawings):
        d["pose"] = {c: d["pose"].get(c) or copy.deepcopy(D[i]["pose"].get(c) or blank_pose()) for c in sheet["cast"]}
        new.append(d)
    D[i + 1:i + 1] = new
    return i + 1


def move_range(sheet, i, j, to):
    """Move drawings i..j so they stand before the drawing now at `to` (len = the end). -> their new start."""
    i, j = _span(sheet, i, j); D = sheet["drawings"]; to = max(0, min(len(D), int(to)))
    if i <= to <= j + 1: return i
    block = D[i:j + 1]; del D[i:j + 1]
    if to > j: to -= len(block)
    D[to:to] = block
    return to


def edit_range(sheet, i, j, k, drawing, pin=None):
    """Keep `drawing` as drawing k, and carry the same change through drawings i..j: moves, tilts, bends, slides and
    camera moves are added to what each drawing already has (so a walk keeps walking); spares and visibility are set;
    turning round turns each one round. pin = "pose:<cast>", "set:<paper>" or "cam" gives every drawing exactly
    drawing k's joints, slide or camera instead."""
    i, j = _span(sheet, i, j); D = sheet["drawings"]; old = D[k]; new = copy.deepcopy(drawing); D[k] = new
    zero = {"dx": 0.0, "dy": 0.0}
    for n in range(i, j + 1):
        if n == k: continue
        d = D[n]
        for cid, q in new["pose"].items():
            p, t = old["pose"].get(cid), d["pose"].get(cid)
            if not p or not t or p == q: continue
            for f in ("x", "y", "rot"): t[f] = t.get(f, 0.0) + q.get(f, 0.0) - p.get(f, 0.0)
            a0, a1, ta = p.get("a", {}), q.get("a", {}), t.setdefault("a", {})
            for part in set(a0) | set(a1):
                delta = a1.get(part, 0.0) - a0.get(part, 0.0)
                if delta: ta[part] = ta.get(part, 0.0) + delta
            if q.get("face", 1) != p.get("face", 1): t["face"] = -t.get("face", 1)
            if bool(q.get("hide")) != bool(p.get("hide")): t["hide"] = bool(q.get("hide"))
            s0, s1, ts = p.get("swap", {}), q.get("swap", {}), t.setdefault("swap", {})
            for part in set(s0) | set(s1):
                if s0.get(part) == s1.get(part): continue
                if s1.get(part): ts[part] = s1[part]
                else: ts.pop(part, None)
        for lid, o1 in new.get("set", {}).items():
            o0 = old.get("set", {}).get(lid, zero)
            if all(o0.get(f, 0.0) == o1.get(f, 0.0) for f in zero): continue
            o = d.setdefault("set", {}).setdefault(lid, dict(zero))
            for f in zero: o[f] = o.get(f, 0.0) + o1.get(f, 0.0) - o0.get(f, 0.0)
        c0, c1 = {**CAM, **old.get("cam", {})}, {**CAM, **new.get("cam", {})}
        if c0 != c1:
            c = {**CAM, **d.get("cam", {})}
            d["cam"] = {"x": c["x"] + c1["x"] - c0["x"], "y": c["y"] + c1["y"] - c0["y"],
                        "z": max(1.0, min(4.0, c["z"] * c1["z"] / c0["z"]))}
        kind, _, what = (pin or "").partition(":")
        if kind == "pose" and what in d["pose"]:
            d["pose"][what].update(a=dict(new["pose"][what]["a"]), rot=new["pose"][what]["rot"])
        elif kind == "set": d.setdefault("set", {})[what] = dict(new.get("set", {}).get(what, zero))
        elif kind == "cam": d["cam"] = dict(c1)
    return k


def exposures(sheet):
    """-> list of drawing indices, one per film frame."""
    out = []
    for i, d in enumerate(sheet["drawings"]): out += [i] * d["hold"]
    return out


OPS = {"shoot": shoot, "delete": delete, "hold": set_hold, "inbetween": inbetween, "travel": travel,
       "add_cast": add_cast, "remove_cast": remove_cast, "layer_all": layer_all, "pan": pan,
       "walk_in_place": walk_in_place, "camera": camera,
       "follow": follow, "delete_range": delete_range, "hold_range": hold_range, "paste": paste,
       "move_range": move_range, "edit_range": edit_range}


def _starts(D):
    out, t = [], 0
    for d in D: out.append(t); t += d["hold"]
    return out + [t]


def apply(sheet, op, *args):
    """Run an op, and keep the sounds in step: one that sticks starts on the same drawing as before, wherever that
    drawing now is. If its drawing was taken away it goes to the next one left. The others keep their time."""
    clips = [c for c in sheet.get("sound", []) if c.get("stick")]
    if not clips: return OPS[op](sheet, *args)
    old = list(sheet["drawings"]); s0 = _starts(old)
    r = OPS[op](sheet, *args)
    D = sheet["drawings"]; s1 = _starts(D); where = {id(d): k for k, d in enumerate(D)}
    if len(D) == len(old): where = {**{id(d): k for k, d in enumerate(old) if id(D[k]) not in {id(o) for o in old}}, **where}   # redrawn in place
    for c in clips:
        if c["at"] >= s0[-1]: continue
        k = next(k for k in range(len(old)) if c["at"] < s0[k + 1])
        if id(old[k]) in where: c["at"] = s1[where[id(old[k])]] + c["at"] - s0[k]
        else: c["at"] = s1[next((where[id(d)] for d in old[k + 1:] if id(d) in where), len(D))]
    return r


# ---------------------------------------------------------------- the table: renders drawings

class Table:
    def __init__(s, assets, pass_path=None):
        s.A = assets; s.pups = {}; s.sets = {}; s.lights = {}; s.lab = None; s.pass_path = pass_path

    def puppet(s, name):
        if name not in s.pups: s.pups[name] = pp.Puppet(os.path.join(s.A, "pup", name))
        return s.pups[name]

    def library(s):
        out = []
        for n in sorted(os.listdir(os.path.join(s.A, "pup"))):
            if not os.path.exists(os.path.join(s.A, "pup", n, "puppet.json")): continue
            P = s.puppet(n)
            out.append({"id": n, "parts": [p["name"] for p in P.parts], "root": P.root,
                        "rev": os.stat(os.path.join(s.A, "pup", n, "puppet.json")).st_mtime_ns // 10**6,
                        "variants": {k: sorted(v) for k, v in P.spec.get("variants", {}).items()}})
        sd = os.path.join(s.A, "sets")
        sets = sorted(n for n in os.listdir(sd) if os.path.exists(os.path.join(sd, n, "back.png")))
        papers = sorted(f"{n}/{f}" for n in sets for f in os.listdir(os.path.join(sd, n))
                        if f.endswith(".png") and f != "light.png")
        long = [p for p in papers if (lambda a: a.shape[1] > 1.6 * a.shape[0])(s.paper(p))]   # wider than a frame: made to scroll
        return {"puppets": out, "sets": sets, "papers": papers, "long": long, "tints": list(lb.TINTS)}

    # ---- set papers: each layer of the set is a sheet of paper on its own glass plane
    def paper(s, src, W=None, H=None):
        """Alpha of a set paper: at source resolution, or scaled to the sheet's height (cached)."""
        k = (src, W, H)
        if k not in s.sets:
            a = cv2.imread(os.path.join(s.A, "sets", src), cv2.IMREAD_GRAYSCALE).astype(np.float32) / 255
            if W: a = cv2.resize(a, (round(a.shape[1] * H / a.shape[0]), H), interpolation=cv2.INTER_AREA)  # keeps its shape: long papers stay long
            s.sets[k] = a
        return s.sets[k]

    def strip(s, src, W, H, wrap):
        """Two periods of a wrapping paper side by side: "repeat" tiles it, "mirror" folds it so seams vanish."""
        k = (src, W, H, wrap)
        if k not in s.sets:
            a = s.paper(src, W, H)
            t = a if wrap == "repeat" else np.hstack([a, a[:, ::-1]])
            s.sets[k] = np.ascontiguousarray(np.hstack([t, t]))
        return s.sets[k]

    def light(s, tint, W, H):
        k = (tint, W, H)
        if k not in s.lights: s.lights[k] = lb.backlight(H, W, tint, cy=0.42, spread=1.0)
        return s.lights[k]

    @staticmethod
    def ppose(cast, p, z=1.0, x0=0.0, y0=0.0):
        po = {"root": ((p["x"] - x0) * z, (p["y"] - y0) * z, p.get("rot", 0.0), cast["depth"] * z, p.get("face", 1))}
        po.update(p.get("a", {}))
        for k, v in p.get("swap", {}).items():
            if v: po["@" + k] = v
        return po

    def cast_plane(s, sheet, d, plane, view):
        x0, y0, z, ow, oh = view
        a = np.zeros((oh, ow), np.float32)
        for cid, c in sorted(sheet["cast"].items(), key=lambda kv: kv[1].get("z", 0)):
            if (c.get("plane") == "mid") != (plane == "@mid"): continue
            p = d["pose"].get(cid)
            if not p or p.get("hide"): continue
            s.puppet(c["puppet"]).render(a, s.ppose(c, p, z, x0, y0))
        return a

    def set_paper(s, sheet, d, L, view):
        x0, y0, z, ow, oh = view
        W, H = sheet["size"]
        off = d.get("set", {}).get(L["id"], {})
        dx, dy = off.get("dx", 0.0), off.get("dy", 0.0)
        wrap = L.get("wrap") if L.get("wrap") in ("repeat", "mirror") else None
        pw = s.paper(L["src"], W, H).shape[1]          # the paper's width on the sheet (long papers are wider than it)
        if wrap and (dx or x0 < 0 or x0 + ow / z > pw):   # an endless paper, slid or looked past its end
            per = pw * (1 if wrap == "repeat" else 2)
            a = s.strip(L["src"], W, H, wrap) if z <= 1.5 else s.strip(L["src"], None, None, wrap)
            k = H / a.shape[0]
            dx = x0 - ((x0 - dx) % per)        # the strip starts at the period the view's left edge falls in
        elif z <= 1.5:    # sheet resolution is enough
            a = s.paper(L["src"], W, H); k = 1.0
        else:             # zoomed in: cut from the full-resolution paper
            a = s.paper(L["src"]); k = H / a.shape[0]
        if z == 1 and k == 1 and dx == 0 and dy == 0 and x0 == 0 and y0 == 0 and (ow, oh) == (W, H) == a.shape[::-1]: return a
        M = np.float32([[z * k, 0, z * (dx - x0)], [0, z * k, z * (dy - y0)]])
        return cv2.warpAffine(a, M, (ow, oh), flags=cv2.INTER_LINEAR, borderValue=0)

    def stack(s, sheet):
        return stack(sheet)

    @staticmethod
    def cam_view(sheet, cam, f, ow, oh):
        """The view of one plane through the camera: it slides by the plane's parallax f, the lens zoom is shared."""
        W, H = sheet["size"]; c = {**CAM, **(cam or {})}; z = max(c["z"], 0.05)
        return (W / 2 + f * c["x"] - W / (2 * z), H / 2 + f * c["y"] - H / (2 * z), z * ow / W, ow, oh)

    def planes(s, sheet, d, view, only_cast=False, cam=None):
        """-> [(alpha, density)] back to front, for the view (x0, y0, zoom, out_w, out_h), or through the camera."""
        out = []
        for L in s.stack(sheet):
            if L["id"] in ("@mid", "@act"):
                v = s.cam_view(sheet, cam, 0.5 if L["id"] == "@mid" else 1.0, *view[3:]) if cam else view
                out.append((s.cast_plane(sheet, d, L["id"], v), 1.0, True))
            elif not only_cast and L.get("visible", True):
                v = s.cam_view(sheet, cam, parallax(sheet, L), *view[3:]) if cam else view
                out.append((s.set_paper(sheet, d, L, v), float(L.get("density", 1.0)), False))
        return out

    def compose(s, sheet, d, fade=1.0, onion=(), region=None, out=None, cam=None):
        W, H = sheet["size"]
        x0, y0, rw, rh = region or (0, 0, W, H)
        ow, oh = out or (W, H)
        z = ow / rw; view = (x0, y0, z, ow, oh)
        light = s.light(sheet.get("tint", "night"), W, H)
        if (ow, oh) != (W, H) or x0 or y0:
            light = cv2.warpAffine(light, np.float32([[z, 0, -x0 * z], [0, z, -y0 * z]]), (ow, oh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        pl = s.planes(sheet, d, view, cam=cam)   # the light stays put: it is the camera's own light, under the glass
        img = lb.compose(light * fade, [(a, op) for a, op, _ in pl])
        cast_now = np.max([a for a, _, c in pl if c], axis=0) if any(c for _, _, c in pl) else 0
        for k, od in enumerate(onion):          # ghosts of the previous drawings, warm, fading with distance
            ghost = np.max([a for a, _, c in s.planes(sheet, od, view, True) if c], axis=0)
            g = np.clip(ghost - cast_now, 0, 1)[..., None] * (0.45 / (k + 1))
            img = img * (1 - g) + g * np.float32([1.0, 0.55, 0.25])
        return img

    def lab_pass(s, img):
        if s.lab is None:
            import torch, sys
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            from genp import GenP
            G = GenP(32); G.load_state_dict(torch.load(s.pass_path, map_location="cpu")); G = G.half().to("mps").eval()
            H, W = img.shape[:2]
            seed = torch.zeros(1, 2, H // 16, W // 16, device="mps", dtype=torch.float16)
            @torch.no_grad()
            def run(x):
                t = torch.from_numpy(np.ascontiguousarray(x)).permute(2, 0, 1)[None].to("mps", torch.float16) * 2 - 1
                return G(t, seed)[0].permute(1, 2, 0).float().cpu().numpy()
            s.lab = run
        return np.clip(s.lab(img), 0, 1)

    def frame(s, sheet, d, view="table", film=None, fade=1.0, onion=(), region=None, out=None):
        """view: table (bare light box, onion allowed) | film (camera artefacts) | lab (render pass + film).
        region/out: a part of the table rendered at a larger size (the work view zoomed in). The film and lab
        views are always shot whole, as the camera sees them, then cut to the region."""
        W, H = sheet["size"]
        if view == "table":
            img = s.compose(sheet, d, fade, onion, region, out)
        else:
            img = s.compose(sheet, d, fade, cam=d.get("cam"))     # shot through the camera
            if view == "lab" and s.pass_path: img = s.lab_pass(img)
            if film is not None: img = film(img)
            if region and tuple(region) != (0, 0, W, H):
                x0, y0, rw, rh = region; ow, oh = out; z = ow / rw
                img = cv2.warpAffine(np.float32(img), np.float32([[z, 0, -x0 * z], [0, z, -y0 * z]]), (ow, oh), flags=cv2.INTER_LINEAR)
        return (np.clip(img, 0, 1) * 255).astype(np.uint8)

    def rig(s, sheet, d):
        """Handles for the app: per cast member, the screen pivot and tip of every part."""
        out = {}
        for cid, c in sheet["cast"].items():
            p = d["pose"].get(cid)
            if not p: continue
            P = s.puppet(c["puppet"]); Ms = P.world(s.ppose(c, p))
            parts = []
            for part, M in zip(P.parts, Ms):
                j0, j1 = part["bone"]
                pv = (M @ np.r_[P.J[j0], 1])[:2]; tp = (M @ np.r_[P.J[j1], 1])[:2]
                parts.append({"name": part["name"], "parent": part["parent"], "pivot": [round(float(pv[0]), 1), round(float(pv[1]), 1)],
                              "tip": [round(float(tp[0]), 1), round(float(tp[1]), 1)]})
            out[cid] = {"parts": parts, "root": P.root, "hide": bool(p.get("hide"))}
        return out

    def thumb(s, name, size=160):
        """The puppet at rest as a black paper silhouette on light paper, for the shelf."""
        P = s.puppet(name); W, H = P.spec["size"]
        a = np.zeros((H, W), np.float32)
        rp = P.J[P.parts[P.idx[P.root]]["pivot"]]
        P.render(a, {"root": (rp[0], rp[1], 0, 1.0, 1)})
        ys, xs = np.nonzero(a > 0.1)
        if len(xs) == 0: return np.full((size, size), 255, np.uint8)
        a = a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        h, w = a.shape; k = (size * 0.86) / max(h, w)
        a = cv2.resize(a, (max(1, int(w * k)), max(1, int(h * k))), interpolation=cv2.INTER_AREA)
        out = np.zeros((size, size), np.float32); h, w = a.shape
        out[(size - h) // 2:(size - h) // 2 + h, (size - w) // 2:(size - w) // 2 + w] = a
        return np.dstack([np.zeros((size, size), np.uint8)] * 3 + [(out * 255).astype(np.uint8)])


if __name__ == "__main__":
    # Command-line access to the same operations, e.g.
    #   python sheet.py projects/wakwak/sheet.json inbetween 40 3
    #   python sheet.py projects/wakwak/sheet.json travel 10 achmed 600 12
    import sys
    path, op, args = sys.argv[1], sys.argv[2], sys.argv[3:]
    sh = load(path)
    conv = []
    for a in args:
        try: conv.append(int(a))
        except ValueError:
            try: conv.append(float(a))
            except ValueError: conv.append(a)
    r = apply(sh, op, *conv)
    save(sh, path)
    print(op, "->", r, "|", len(sh["drawings"]), "drawings,", len(exposures(sh)), "frames")
