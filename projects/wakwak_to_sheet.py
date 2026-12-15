"""wakwak_to_sheet.py <assets_dir> <out sheet.json>

Shoots the scripted Wak-Wak scene (the Wild Man version) onto an exposure sheet: one drawing per two
frames, as it was filmed, so it can be opened and changed in the studio."""
import sys, os, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
A, out = sys.argv[1], sys.argv[2]
# reuse the scene's direction without rendering: import wakwak's definitions by running its top half
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "wakwak.py")).read()
src = src[:src.index("def ff(")]
sys.argv = ["wakwak.py", A, "/dev/null", "wildman"]
g = {"__file__": os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "wakwak.py"), "__name__": "wakwak"}
exec(compile(src, "wakwak.py", "exec"), g)
import sheet as sh
FPS, DUR, ON = g["FPS"], g["DUR"], 2
actors = {"wildman": g["stranger"], "achmed": g["achmed"]}
props = {"phoenix": g["props"][0], "phoenix_far": g["props"][1]}
cast = {"wildman": {"puppet": "wildman", "depth": 0.28, "plane": "act", "z": 0, "gait": "profile"},
        "achmed": {"puppet": "achmed", "depth": 0.40, "plane": "act", "z": 1, "gait": "profile"},
        "phoenix": {"puppet": "phoenix", "depth": 0.22, "plane": "mid", "z": 0, "gait": "flap"},
        "phoenix_far": {"puppet": "phoenix", "depth": 0.16, "plane": "mid", "z": 1, "gait": "flap"}}
def conv(po, hide=False):
    x, y, r, _, sx = po["root"]
    return {"x": round(float(x), 2), "y": round(float(y), 2), "rot": round(float(r), 4), "face": int(sx),
            "a": {k: round(float(v), 4) for k, v in po.items() if k != "root" and not k.startswith("@") and abs(v) > 1e-4},
            "swap": {k[1:]: v for k, v in po.items() if k.startswith("@") and v}, "hide": hide}
drawings = []; step = ON / FPS; last = {}
for k in range(int(DUR * FPS / ON)):
    t = k * step
    d = {"hold": ON, "note": "", "pose": {}}
    for cid, a in actors.items(): d["pose"][cid] = conv(a.pose(t, step))
    for cid, p in props.items():
        po = p.pose(t)
        if po is None: d["pose"][cid] = dict(last.get(cid, sh.blank_pose(-400, 150)), hide=True)
        else: d["pose"][cid] = last[cid] = conv(po)
    drawings.append(d)
notes = {int(8.5 / step): "The stranger comes out of the forest", int(14.4 / step): "Wild Man roars; Achmed startled",
         int(16.6 / step): "Wild Man bows", int(21.5 / step): "Achmed speaks again"}
for i, n in notes.items(): drawings[i]["note"] = n
S = {"title": "At the lake of Wak-Wak", "fps": FPS, "size": [g["W"], g["H"]], "set": "lake", "tint": "night",
     "fade": [1.0, 1.0], "cast": cast, "drawings": drawings}
os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
sh.save(S, out)
print(len(drawings), "drawings,", len(sh.exposures(S)), "frames")
