"""The exposure sheet: a film as a list of drawings, each held for a number of exposures (frames).

A drawing is the whole table at one moment: for every cast member its position, facing, joint angles,
replacement parts and visibility. Nothing is interpolated at render time: what is on the sheet is what is
shot, exactly as on Reiniger's table. Inbetweens, walks and wingbeats are written onto the sheet as real
drawings by the helpers below (used by the studio app and by Claude from the command line alike).

sheet.json:
  {"title", "fps": 24, "size": [W, H], "set": "lake", "tint": "night", "fade": [in_s, out_s],
   "cast": {id: {"puppet": dir name, "depth": scale, "plane": "act"|"mid", "z": int, "gait": "profile"|"hop"|"flap"}},
   "drawings": [{"hold": 2, "note": "", "pose": {id: {"x", "y", "rot", "face", "a": {part: rad}, "swap": {part: name}, "hide"}}}]}
Size never changes on a cast member ("depth" is fixed): scale would only mean moving along the camera axis.
"""
import copy, json, math, os, numpy as np, cv2
import puppet as pp, lightbox as lb
from stage import GAITS, ease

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


def add_cast(sheet, cid, puppet, depth=0.3, plane="act", gait="profile", x=472, y=520):
    sheet["cast"][cid] = {"puppet": puppet, "depth": depth, "plane": plane, "z": len(sheet["cast"]), "gait": gait}
    for d in sheet["drawings"]: d["pose"][cid] = blank_pose(x, y)
    return cid


def remove_cast(sheet, cid):
    sheet["cast"].pop(cid, None)
    for d in sheet["drawings"]: d["pose"].pop(cid, None)


def exposures(sheet):
    """-> list of drawing indices, one per film frame."""
    out = []
    for i, d in enumerate(sheet["drawings"]): out += [i] * d["hold"]
    return out


OPS = {"shoot": shoot, "delete": delete, "hold": set_hold, "inbetween": inbetween, "travel": travel,
       "add_cast": add_cast, "remove_cast": remove_cast}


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
                        "variants": {k: sorted(v) for k, v in P.spec.get("variants", {}).items()}})
        sets = sorted(n for n in os.listdir(os.path.join(s.A, "sets")) if os.path.exists(os.path.join(s.A, "sets", n, "back.png")))
        return {"puppets": out, "sets": sets, "tints": list(lb.TINTS)}

    def set_layers(s, name, W, H):
        k = (name, W, H)
        if k not in s.sets:
            rd = lambda p: cv2.resize(cv2.imread(p, cv2.IMREAD_GRAYSCALE), (W, H), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
            d = os.path.join(s.A, "sets", name)
            s.sets[k] = (rd(os.path.join(d, "back.png")), rd(os.path.join(d, "front.png")))
        return s.sets[k]

    def light(s, tint, W, H):
        k = (tint, W, H)
        if k not in s.lights: s.lights[k] = lb.backlight(H, W, tint, cy=0.42, spread=1.0)
        return s.lights[k]

    @staticmethod
    def ppose(cast, p):
        po = {"root": (p["x"], p["y"], p.get("rot", 0.0), cast["depth"], p.get("face", 1))}
        po.update(p.get("a", {}))
        for k, v in p.get("swap", {}).items():
            if v: po["@" + k] = v
        return po

    def layers(s, sheet, d):
        W, H = sheet["size"]
        mid = np.zeros((H, W), np.float32); act = np.zeros((H, W), np.float32)
        for cid, c in sorted(sheet["cast"].items(), key=lambda kv: kv[1].get("z", 0)):
            p = d["pose"].get(cid)
            if not p or p.get("hide"): continue
            s.puppet(c["puppet"]).render(mid if c.get("plane") == "mid" else act, s.ppose(c, p))
        return mid, act

    def compose(s, sheet, d, fade=1.0, onion=()):
        W, H = sheet["size"]
        back, front = s.set_layers(sheet["set"], W, H)
        mid, act = s.layers(sheet, d)
        img = lb.compose(s.light(sheet.get("tint", "night"), W, H) * fade, [(back, 1.0), (mid, 1.0), (act, 1.0), (front, 1.0)])
        for k, od in enumerate(onion):          # ghosts of the previous drawings, warm, fading with distance
            om, oa = s.layers(sheet, od)
            g = np.clip(np.maximum(om, oa) - np.maximum(mid, act), 0, 1)[..., None] * (0.45 / (k + 1))
            img = img * (1 - g) + g * np.float32([1.0, 0.55, 0.25])
        return img

    def lab_pass(s, img):
        if s.lab is None:
            import torch, sys
            sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
            from train_pose import GenP
            G = GenP(32); G.load_state_dict(torch.load(s.pass_path, map_location="cpu")); G = G.half().to("mps").eval()
            H, W = img.shape[:2]
            seed = torch.zeros(1, 2, H // 16, W // 16, device="mps", dtype=torch.float16)
            @torch.no_grad()
            def run(x):
                t = torch.from_numpy(np.ascontiguousarray(x)).permute(2, 0, 1)[None].to("mps", torch.float16) * 2 - 1
                return G(t, seed)[0].permute(1, 2, 0).float().cpu().numpy()
            s.lab = run
        return np.clip(s.lab(img), 0, 1)

    def frame(s, sheet, d, view="table", film=None, fade=1.0, onion=()):
        """view: table (bare light box, onion allowed) | film (camera artefacts) | lab (render pass + film)."""
        img = s.compose(sheet, d, fade, onion if view == "table" else ())
        if view == "lab" and s.pass_path: img = s.lab_pass(img)
        if view in ("film", "lab") and film is not None: img = film(img)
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
    r = OPS[op](sh, *conv)
    save(sh, path)
    print(op, "->", r, "|", len(sh["drawings"]), "drawings,", len(exposures(sh)), "frames")
