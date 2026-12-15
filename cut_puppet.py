"""cut_puppet.py <rig.json> <frame.png> <out_dir> : lift the figure's paper from a film frame and cut it into parts."""
import sys, json, numpy as np, cv2
import paper, puppet
spec = json.load(open(sys.argv[1])); im = cv2.imread(sys.argv[2]); out = sys.argv[3]
u = spec.pop("upscale", 1)
if u != 1:   # small generated sketches: enlarge first so parts are cut at stage resolution
    im = cv2.resize(im, None, fx=u, fy=u, interpolation=cv2.INTER_CUBIC)
    sc = lambda v: [x * u for x in v]
    spec["joints"] = {k: sc(v) for k, v in spec["joints"].items()}
    for z in spec.get("zones", []): z["poly"] = [sc(p) for p in z["poly"]]
    for k in ("crop", "seed"):
        if k in spec: spec[k] = [int(x * u) for x in spec[k]]
if spec.pop("alpha_input", False):   # the image is already a lifted alpha (white = paper), e.g. a set cutout
    a = im[:, :, 0].astype(np.float32) / 255
else:
    a = paper.alpha_of(im, k=int(151 * max(1, u / 2)))
    x0, y0, x1, y1 = spec.get("crop", [0, 0, im.shape[1], im.shape[0]])
    a = paper.keep_component(a, spec.get("seed"), bbox=(x0, y0, x1, y1))
    a = np.clip((a - 0.12) / 0.55, 0, 1)
lab = puppet.cut(a, spec, out, cap=spec.get("cap", 1.0), metric=spec.get("metric", "geodesic"), tab=spec.get("tab", 1.6))
rng = np.random.default_rng(3); cols = rng.integers(60, 255, (len(spec["parts"]), 3))
vis = np.full(a.shape + (3,), 235, np.uint8); m = a > 0.3
vis[m] = cols[lab[m]]
for p in spec["parts"]:
    j = spec["joints"][p["pivot"]]; cv2.circle(vis, (int(j[0]), int(j[1])), 7, (0, 0, 0), 2)
    cv2.putText(vis, p["name"], (int(j[0]) + 8, int(j[1])), 0, 0.6, (0, 0, 0), 2)
for n, a, b in json.load(open(out + "/puppet.json")).get("seams", []):
    cv2.line(vis, (int(a[0]), int(a[1])), (int(b[0]), int(b[1])), (0, 0, 0), 2)
cv2.imwrite(out + "/_parts.png", vis)
