"""wakwak.py <assets_dir> <out_prefix> <stranger: wildman|sorcerer> [--frames N]

"At the lake of Wak-Wak": Achmed (cut from the film) meets a stranger by night. The stranger is either the
Sorcerer, also cut from the film (the copy), or the Wild Man, a new character generated and cut on the
same table (the invention). Same timing, set and light for both, so they can be compared.
Writes <out_prefix>_film.mp4 (the light-box render) and <out_prefix>_bench.mp4 (direction | render).
"""
import sys, os, time, subprocess, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import puppet as pp, lightbox as lb
from stage import Actor, Prop, Scene

A, out, who = sys.argv[1], sys.argv[2], sys.argv[3]
NF = int(sys.argv[sys.argv.index("--frames") + 1]) if "--frames" in sys.argv else None
PASS = sys.argv[sys.argv.index("--pass") + 1] if "--pass" in sys.argv else None
if PASS:   # the fast generative render pass (film lab), fp16 on the GPU
    import torch
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
    from train_pose import GenP
    G = GenP(32); G.load_state_dict(torch.load(PASS, map_location="cpu")); G = G.half().to("mps").eval()
    seed = torch.zeros(1, 2, 720 // 16, 944 // 16, device="mps", dtype=torch.float16)
    @torch.no_grad()
    def lab(img):
        x = torch.from_numpy(img).permute(2, 0, 1)[None].to("mps", torch.float16) * 2 - 1
        y = G(x, seed)
        return y[0].permute(1, 2, 0).float().cpu().numpy()
W, H, FPS, DUR = 944, 720, 24, 24.0
rd = lambda p: cv2.resize(cv2.imread(p, cv2.IMREAD_GRAYSCALE), (W, H), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
back, front = rd(f"{A}/sets/lake/back.png"), rd(f"{A}/sets/lake/front.png")
GROUND = 690

achmed = Actor(pp.Puppet(f"{A}/pup/achmed"), 0.40, GROUND,
               path=[(1.5, -120), (7.5, 330), (14.6, 330), (16.0, 290), (18.6, 290), (20.6, 385)],
               stride=34, z=1, arms_walk={"forearm_a": 0.25, "forearm_b": -0.25},
               poses=[(0, {}), (7.8, {}), (8.6, {"forearm_a": -1.25, "hand_a": -0.5, "head": -0.12}),
                      (10.0, {"forearm_a": -1.25, "hand_a": -0.5, "head": -0.12}), (10.8, {}),
                      (14.4, {}), (15.0, {"_lean": -0.16, "forearm_a": -0.7, "forearm_b": -0.9, "head": -0.2}),
                      (17.8, {"_lean": -0.12, "forearm_a": -0.7, "forearm_b": -0.9, "head": -0.2}),
                      (19.0, {}), (20.6, {}), (21.4, {"forearm_a": -0.35, "hand_a": 0.2, "head": 0.08}),
                      (24, {"forearm_a": -0.35, "hand_a": 0.2, "head": 0.08})],
               # replacement parts, cut in (never tweened): greeting words, a startled fist, words again
               swaps=[(8.7, {"head": "speak"}), (9.05, {"head": None}), (9.3, {"head": "speak"}), (9.7, {"head": None}),
                      (15.0, {"hand_a": "fist"}), (18.6, {"hand_a": None}),
                      (21.5, {"head": "speak"}), (21.9, {"head": None}), (22.2, {"head": "speak"}), (22.6, {"head": None})])

if who == "wildman":
    stranger = Actor(pp.Puppet(f"{A}/pup/wildman"), 0.28, GROUND,
                     path=[(8.5, 1080), (13.5, 610), (24, 610)], stride=38, z=0, arms_walk={"arm": 0.2},
                     poses=[(0, {}), (13.6, {}), (14.4, {"arm": -1.2, "hand": -0.5, "head": -0.3, "_lean": -0.1}),
                            (15.6, {"arm": -1.2, "hand": -0.5, "head": -0.3, "_lean": -0.1}),
                            (16.6, {"arm": 0.1, "head": 0.35, "_lean": 0.3, "thigh_f": -0.25, "shin_f": 0.3}),
                            (18.4, {"arm": 0.1, "head": 0.35, "_lean": 0.3, "thigh_f": -0.25, "shin_f": 0.3}),
                            (19.4, {"arm": -0.25, "hand": 0.2, "_lean": 0.06}), (24, {"arm": -0.25, "hand": 0.2, "_lean": 0.06})],
                     swaps=[(14.4, {"head": "roar", "hand": "open"}), (15.7, {"head": None}), (16.4, {"hand": None}),
                            (19.6, {"hand": "open"})])
else:
    stranger = Actor(pp.Puppet(f"{A}/pup/sorcerer"), 0.25, GROUND,
                     path=[(8.5, 1100), (13.5, 620), (24, 620)], gait="hop", stride=30, z=0,
                     poses=[(0, {}), (13.6, {}), (14.4, {"upper_l": 0.95, "fore_l": -0.5, "upper_r": -0.95, "fore_r": 0.5, "head": 0.1, "_y": -14}),
                            (15.6, {"upper_l": 0.95, "fore_l": -0.5, "upper_r": -0.95, "fore_r": 0.5, "head": 0.1, "_y": -14}),
                            (16.6, {"upper_l": -0.4, "fore_l": 0.6, "upper_r": 0.4, "fore_r": -0.6, "head": -0.15, "_lean": 0.18, "_y": 8}),
                            (18.4, {"upper_l": -0.4, "fore_l": 0.6, "upper_r": 0.4, "fore_r": -0.6, "head": -0.15, "_lean": 0.18, "_y": 8}),
                            (19.4, {"upper_l": 0.35, "upper_r": 0.1, "fore_l": -0.3}), (24, {"upper_l": 0.35, "upper_r": 0.1, "fore_l": -0.3})],
                     swaps=[(14.4, {"hand_l": "point"}), (16.4, {"hand_l": None}), (19.6, {"hand_l": "point"})])

bird = pp.Puppet(f"{A}/pup/phoenix")   # cut from the film's phoenix: body and two wings
props = [Prop(bird, [(0.3, -200, 170), (4.0, 420, 120), (7.5, 1150, 190)], scale=0.22),
         Prop(bird, [(19.0, 1150, 150), (24.5, -250, 110)], scale=0.16)]
scene = Scene(W, H, back, front, "night", [stranger, achmed], props, fps=FPS)
if PASS: scene.film = lb.Film(seed=1, grain=0.015, soft=0.0)   # the pass brings its own grain and edge

def ff(path, w, h):
    return subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(FPS),
                             "-i", "-", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", path], stdin=subprocess.PIPE)
pf, pb = ff(out + "_film.mp4", W, H), ff(out + "_bench.mp4", 2 * W, H)
n = NF or int(DUR * FPS); ts = []
os.makedirs(out + "_frames", exist_ok=True)
for i in range(n):
    t = i / FPS
    fade = min(1.0, t / 1.0, (DUR - t) / 1.0)
    t0 = time.perf_counter()
    img, act = scene.frame(t, fade)
    img = scene.film(lab(img)) if PASS else scene.film(img)
    ts.append(time.perf_counter() - t0)
    f8 = (img * 255).astype(np.uint8)
    pf.stdin.write(f8.tobytes())
    st = scene.sticks(t)
    pb.stdin.write(np.hstack([st, f8]).tobytes())
    if i % 48 == 0: cv2.imwrite(f"{out}_frames/{i:04d}.png", f8[..., ::-1])
for p in (pf, pb): p.stdin.close(); p.wait()
print(f"{who}: {n} frames, render {1000 * np.median(ts):.1f} ms median, {1000 * np.percentile(ts, 95):.1f} ms p95")
