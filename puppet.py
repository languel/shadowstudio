"""Cutout puppets: cut a silhouette into jointed parts, pose them by forward kinematics, retarget stick figures.

A puppet is a folder with puppet.json + one alpha PNG per part. Every part keeps the coordinates of the
frame it was cut from, so the rest pose is the identity and a pose is just one rotation per part about its pivot.

puppet.json:
  {"name": "achmed", "size": [w, h],
   "joints": {"pelvis": [x, y], "neck": [x, y], ...},          # in source pixels
   "parts": [{"name": "torso", "parent": null, "pivot": "pelvis", "bone": ["pelvis", "neck"], "z": 0}, ...]}
"""
import json, os, math, numpy as np, cv2


def rot_about(px, py, a, s=1.0):
    c, n = math.cos(a) * s, math.sin(a) * s
    return np.array([[c, -n, px - c * px + n * py], [n, c, py - n * px - c * py], [0, 0, 1]], np.float64)


def seg_dist(h, w, a, b):
    """Distance of every pixel to segment a-b."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    a, b = np.float32(a), np.float32(b)
    d = b - a; L = float(d @ d) + 1e-6
    t = np.clip(((xx - a[0]) * d[0] + (yy - a[1]) * d[1]) / L, 0, 1)
    return np.hypot(xx - (a[0] + t * d[0]), yy - (a[1] + t * d[1]))


def geodesic(paper, seeds, max_iter=4000):
    """Distance travelled *along the paper* from seed pixels (8-neighbour wavefront).
    A strand of hair belongs to whatever it grows from, not to whatever bone happens to be nearest."""
    INF = np.float32(1e9)
    d = np.where(seeds & paper, np.float32(0), INF).astype(np.float32)
    k = np.ones((3, 3), np.uint8)
    for _ in range(max_iter):
        n = cv2.erode(d, k) + 1.0
        n[~paper] = INF
        nd = np.minimum(d, n)
        if np.array_equal(nd, d): break
        d = nd
    return d


def seam(solid, pv, bone_dir, reach, margin=6):
    """The shortest cut through the paper across a joint: try lines through the pivot, roughly across
    the child bone, and keep the one that crosses the least paper within `reach`. The returned segment
    stops where the paper stops (plus a margin), so it never slices through hair further out."""
    best = None
    base = math.atan2(bone_dir[1], bone_dir[0]) + math.pi / 2
    for da in np.linspace(-1.0, 1.0, 41):
        a = base + da; d = np.float32([math.cos(a), math.sin(a)])
        ends = []
        for side in (-1, 1):                      # walk out from the pivot until the paper ends (or reach)
            r = 1
            while r < reach:
                x, y = (pv + side * r * d).astype(int)
                if not (0 <= x < solid.shape[1] and 0 <= y < solid.shape[0]) or not solid[y, x]: break
                r += 1
            ends.append(r)
        cost = sum(ends) + 0.15 * abs(da) * reach    # prefer cutting straight across the limb
        if best is None or cost < best[0]: best = (cost, d, ends)
    _, d, (r0, r1) = best
    return pv - d * (r0 + margin), pv + d * (r1 + margin)


def cut(alpha, spec, out_dir, cap=1.0, weights=None, metric="geodesic", tab=1.6, ds=2):
    """alpha: HxW float 0..1 silhouette (1 = paper). spec: dict with joints and parts (see module doc).

    1. Label: each paper pixel goes to the bone it is closest to *along the paper* (metric="geodesic"),
       or in a straight line (metric="euclid", the first cutter). Optional zones restrict which parts a
       region may go to.
    2. Hinge: each child part gets a round paper cap at its pivot (radius = cap x local thickness).
    3. Tabs: on both sides of every joint the neighbour's paper within tab x thickness of the pivot is
       copied in (eroded a little so it hides inside the outline). Like Reiniger's overlapping card:
       when the joint bends, the overlap covers the cut instead of opening a wedge."""
    os.makedirs(out_dir, exist_ok=True)
    h, w = alpha.shape
    J = {k: np.float32(v) for k, v in spec["joints"].items()}
    parts = spec["parts"]; names = [p["name"] for p in parts]
    paper = alpha > 0.05
    seams = []
    if metric == "geodesic":
        hs, ws = h // ds, w // ds
        solid0 = alpha > 0.5
        wall = np.zeros((h, w), np.uint8)
        for p in parts:                           # a paper wall at the narrowest crossing of every joint
            if p["parent"] is None: continue
            pv = J[p["pivot"]]; bd = J[p["bone"][1]] - J[p["bone"][0]]
            t = float(cv2.distanceTransform(solid0.astype(np.uint8), cv2.DIST_L2, 5)[int(pv[1]), int(pv[0])])
            a, b = seam(solid0, pv, bd, reach=max(40.0, 6 * t))
            seams.append((p["name"], a, b)); cv2.line(wall, tuple(np.int32(a)), tuple(np.int32(b)), 1, 2 * ds + 1)
        pap_s = cv2.resize((paper & (wall == 0)).astype(np.uint8), (ws, hs), interpolation=cv2.INTER_NEAREST) > 0
        D = []
        for p in parts:
            sd = np.zeros((hs, ws), np.uint8)
            a, b = J[p["bone"][0]] / ds, J[p["bone"][1]] / ds
            a = a + (b - a) * 0.12; b = b - (b - a) * 0.12   # seed the bone's middle: its ends sit on the walls
            cv2.line(sd, tuple(np.int32(a)), tuple(np.int32(b)), 1, 3)
            seeds = (sd > 0) & pap_s
            if not seeds.any():   # bone lies off the paper (a hidden upper arm): seed at the nearest paper
                ys, xs = np.nonzero(pap_s); c = (a + b) / 2
                i = np.argmin((xs - c[0]) ** 2 + (ys - c[1]) ** 2); seeds = np.zeros_like(pap_s); seeds[ys[i], xs[i]] = True
            g = geodesic(pap_s, seeds)
            g = cv2.resize(g, (w, h), interpolation=cv2.INTER_NEAREST)
            e = seg_dist(h, w, J[p["bone"][0]], J[p["bone"][1]])
            D.append(np.where(g < 1e8, g * ds, 1e6 + e) * (weights or {}).get(p["name"], 1.0))
        D = np.stack(D).astype(np.float32)
    else:
        D = np.stack([seg_dist(h, w, J[p["bone"][0]], J[p["bone"][1]]) * (weights or {}).get(p["name"], 1.0) for p in parts])
    # zones: [{"poly": [[x,y],...], "parts": [names]}]; a pixel in a zone may only go to that zone's parts (first zone wins)
    taken = np.zeros((h, w), bool)
    for z in spec.get("zones", []):
        m = np.zeros((h, w), np.uint8); cv2.fillPoly(m, [np.int32(z["poly"])], 1); m = (m > 0) & ~taken
        for i, n in enumerate(names):
            if n not in z["parts"]: D[i][m] = np.inf
        taken |= m
    lab = D.argmin(0)
    solid = alpha > 0.5
    thick = cv2.distanceTransform(solid.astype(np.uint8), cv2.DIST_L2, 5)
    own = [(lab == i) & paper for i in range(len(parts))]
    masks = [o.astype(np.float32) * alpha for o in own]
    inner = cv2.erode(solid.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    for i, p in enumerate(parts):
        if p["parent"] is None: continue
        pi = names.index(p["parent"])
        pv = J[p["pivot"]]; t = max(3.0, float(thick[int(pv[1]), int(pv[0])]))
        disc = np.zeros((h, w), np.uint8); cv2.circle(disc, (int(round(pv[0])), int(round(pv[1]))), int(round(t * cap)), 1, -1)
        masks[i] = np.maximum(masks[i], disc.astype(np.float32) * solid)          # the hinge cap
        if tab > 0:
            near = np.zeros((h, w), np.uint8); cv2.circle(near, (int(round(pv[0])), int(round(pv[1]))), int(round(t * tab)), 1, -1)
            near = near > 0
            masks[i] = np.maximum(masks[i], (near & own[pi] & inner).astype(np.float32))    # child overlaps into parent
            masks[pi] = np.maximum(masks[pi], (near & own[i] & inner).astype(np.float32))   # parent keeps a socket under the child
    for i, p in enumerate(parts):
        m = masks[i]
        m[m < 0.12] = 0                                   # drop faint fringe pixels...
        n, cl, st, _ = cv2.connectedComponentsWithStats((m > 0).astype(np.uint8), 8)
        for c in range(1, n):                             # ...and stray crumbs cut off from the part
            if st[c, 4] < 80: m[cl == c] = 0
        ys, xs = np.nonzero(m > 0.02)
        if len(xs) == 0: x0 = y0 = 0; crop = np.zeros((1, 1), np.uint8)
        else:
            x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
            crop = (m[y0:y1, x0:x1] * 255).astype(np.uint8)
        cv2.imwrite(os.path.join(out_dir, p["name"] + ".png"), crop)
        p["offset"] = [int(x0), int(y0)]
    spec = dict(spec, size=[w, h], joints={k: [float(v[0]), float(v[1])] for k, v in J.items()})
    old = os.path.join(out_dir, "puppet.json")
    if os.path.exists(old) and "variants" in json.load(open(old)):   # keep spare parts registered across a recut
        spec["variants"] = json.load(open(old))["variants"]
    spec["seams"] = [[n, [float(a[0]), float(a[1])], [float(b[0]), float(b[1])]] for n, a, b in seams]
    json.dump(spec, open(os.path.join(out_dir, "puppet.json"), "w"), indent=1)
    return lab


class Puppet:
    def __init__(s, d):
        s.dir = d
        s.spec = json.load(open(os.path.join(d, "puppet.json")))
        s.name = s.spec["name"]
        s.J = {k: np.float64(v) for k, v in s.spec["joints"].items()}
        s.parts = s.spec["parts"]
        s.idx = {p["name"]: i for i, p in enumerate(s.parts)}
        s.img = [cv2.imread(os.path.join(d, p["name"] + ".png"), cv2.IMREAD_GRAYSCALE).astype(np.float32) / 255 for p in s.parts]
        s.order = sorted(range(len(s.parts)), key=lambda i: s.parts[i].get("z", 0))
        # replacement parts: puppet.json "variants": {part: {name: [ox, oy]}}, image variants/<part>/<name>.png.
        # A pose picks one with "@<part>": "<name>"; same pivot, same parent, swapped like a spare paper hand.
        s.var = {}
        for part, vs in s.spec.get("variants", {}).items():
            for vn, off in vs.items():
                im = cv2.imread(os.path.join(d, "variants", part, vn + ".png"), cv2.IMREAD_GRAYSCALE)
                if im is not None: s.var[(part, vn)] = (im.astype(np.float32) / 255, off)
        root = [p for p in s.parts if p["parent"] is None][0]
        s.root = root["name"]
        b = s.parts[s.idx[s.root]]["bone"]
        s.torso_len = float(np.linalg.norm(s.J[b[1]] - s.J[b[0]]))
        s.rest_ang = {p["name"]: s._ang(s.J[p["bone"][0]], s.J[p["bone"][1]]) for p in s.parts}
        s.facing = s.spec.get("facing", 1)   # +1 = drawn facing right

    @staticmethod
    def _ang(a, b): return math.atan2(b[1] - a[1], b[0] - a[0])

    def world(s, pose):
        """pose: {'root': (x, y, rot, scale, sx), part_name: local angle delta}. -> list of 3x3 matrices (source -> screen)."""
        x, y, r, sc, sx = pose.get("root", (0, 0, 0, 1, 1))
        rp = s.J[s.parts[s.idx[s.root]]["pivot"]]
        T = np.array([[1, 0, x], [0, 1, y], [0, 0, 1]], np.float64) @ rot_about(0, 0, r, sc) @ np.diag([sx, 1, 1]) \
            @ np.array([[1, 0, -rp[0]], [0, 1, -rp[1]], [0, 0, 1]], np.float64)
        Ms = [None] * len(s.parts)
        def get(i):
            if Ms[i] is not None: return Ms[i]
            p = s.parts[i]; pv = s.J[p["pivot"]]
            loc = rot_about(pv[0], pv[1], pose.get(p["name"], 0.0))
            Ms[i] = (T if p["parent"] is None else get(s.idx[p["parent"]])) @ loc
            return Ms[i]
        for i in range(len(s.parts)): get(i)
        return Ms

    def joints_world(s, pose):
        Ms = s.world(pose); out = {}
        for p, M in zip(s.parts, Ms):
            for j in p["bone"]:
                if j not in out or j == p["bone"][1]: out[j] = (M @ np.r_[s.J[j], 1])[:2]
        return out

    def retarget(s, target, scale=None, flip=None):
        """target: {joint: (x, y)} screen positions from a stick figure/doodle/pose detector (missing joints keep rest).
        Returns a pose whose bones point the way the stick figure's do (lengths stay the puppet's own)."""
        rb = s.parts[s.idx[s.root]]["bone"]
        if rb[0] not in target: return None
        a, b = np.float64(target[rb[0]]), np.float64(target.get(rb[1], target[rb[0]] + [0, -s.torso_len]))
        if scale is None: scale = max(1e-3, np.linalg.norm(b - a) / s.torso_len)
        if flip is None:
            flip = 1
            if "toe_dir" in target: flip = 1 if target["toe_dir"] * s.facing >= 0 else -1
        world = {}
        pose = {}
        for i in s._topo():
            p = s.parts[i]; j0, j1 = p["bone"]
            ra = s.rest_ang[p["name"]]
            if flip < 0: ra = math.pi - ra
            if j0 in target and j1 in target:
                ta = s._ang(target[j0], target[j1]); dw = ta - ra
            else:
                dw = world.get(p["parent"], 0.0)
            if flip < 0: dw = -dw
            world[p["name"]] = dw
            par = p["parent"]
            pose[p["name"]] = dw - (world[par] if par else 0.0) if par else 0.0
            if par is None: root_rot = dw
        pose["root"] = (a[0], a[1], (root_rot if flip > 0 else -root_rot), scale, flip)
        return pose

    def _topo(s):
        out, seen = [], set()
        def visit(i):
            if i in seen: return
            p = s.parts[i]
            if p["parent"]: visit(s.idx[p["parent"]])
            seen.add(i); out.append(i)
        for i in range(len(s.parts)): visit(i)
        return out

    def render(s, canvas_a, pose, opacity=1.0):
        """Composite this puppet's paper into canvas_a (HxW float alpha, max-blend). Returns the bbox drawn."""
        H, W = canvas_a.shape
        Ms = s.world(pose)
        for i in s.order:
            p = s.parts[i]; img = s.img[i]; ox, oy = p["offset"]
            v = pose.get("@" + p["name"])
            if v and (p["name"], v) in s.var: img, (ox, oy) = s.var[(p["name"], v)]
            h, w = img.shape
            M = Ms[i] @ np.array([[1, 0, ox], [0, 1, oy], [0, 0, 1]], np.float64)
            cs = (M @ np.array([[0, w, 0, w], [0, 0, h, h], [1, 1, 1, 1]], np.float64))[:2]
            x0, y0 = np.floor(cs.min(1)).astype(int) - 1; x1, y1 = np.ceil(cs.max(1)).astype(int) + 1
            x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, W), min(y1, H)
            if x1 <= x0 or y1 <= y0: continue
            Mo = (np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1]]) @ M)[:2].astype(np.float32)
            wa = cv2.warpAffine(img, Mo, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR, borderValue=0)
            sub = canvas_a[y0:y1, x0:x1]
            np.maximum(sub, wa * opacity, out=sub)
