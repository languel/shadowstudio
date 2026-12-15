"""gen_parts.py <pup_dir> <part> <variant> "<what it becomes>" [n] [strength] [--doodle d.png] [--pick k]

Replacement parts for the cutting table. Reiniger cut spare hands, heads and mouths and swapped them
between frames; here sd-turbo redraws one part from its own silhouette (img2img, 2 steps), so the spare
keeps the size, placement and scissor style of the original.
--doodle: a direction drawn over the part on its square canvas (see --canvas): black = add paper,
white = cut paper away, mid grey (128) = leave as it is. The model turns the doodle into a clean cut.
--canvas writes that canvas (<variant>_cands/canvas.png, pivot in geom.json) to draw on.

The spare is pinned to the original near the pivot (it must still hang from the same joint), and only
paper connected to the pivot is kept. Candidates go to <pup_dir>/variants/<part>/<variant>_cands/;
--pick k installs candidate k as <pup_dir>/variants/<part>/<variant>.png and registers it in puppet.json."""
import sys, os, json, shutil, numpy as np, cv2

argv = sys.argv[1:]
opt = {}
for k in ("--pick", "--doodle"):
    if k in argv: i = argv.index(k); opt[k] = argv[i + 1]; del argv[i:i + 2]
a = [x for x in argv if not x.startswith("--")]
d, part, var = a[0], a[1], a[2]
spec = json.load(open(f"{d}/puppet.json")); P = {p["name"]: p for p in spec["parts"]}[part]
vd = f"{d}/variants/{part}"; cd = f"{vd}/{var}_cands"; os.makedirs(cd, exist_ok=True)
if "--pick" in opt:
    k = int(opt["--pick"])
    shutil.copy(f"{cd}/c{k:02d}.png", f"{vd}/{var}.png")
    off = json.load(open(f"{cd}/offset.json"))
    spec.setdefault("variants", {}).setdefault(part, {})[var] = off
    json.dump(spec, open(f"{d}/puppet.json", "w"), indent=1); print("installed", part, var, off); sys.exit()

what = a[3] if len(a) > 3 else ""; n = int(a[4]) if len(a) > 4 else 8; strength = float(a[5]) if len(a) > 5 else 0.6
orig = cv2.imread(f"{d}/{part}.png", cv2.IMREAD_GRAYSCALE).astype(np.float32) / 255
ox, oy = P["offset"]; h, w = orig.shape
S = int(max(h, w) * 1.5); px, py = (S - w) // 2, (S - h) // 2     # square canvas with room to grow
sq = np.zeros((S, S), np.float32); sq[py:py + h, px:px + w] = orig; orig_sq = sq.copy()
pv = np.float32(spec["joints"][P["pivot"]]) - [ox - px, oy - py]  # pivot in canvas coords
bone = np.float32(spec["joints"][P["bone"][1]]) - [ox - px, oy - py]
if "--canvas" in sys.argv:
    cv2.imwrite(f"{cd}/canvas.png", 255 - (sq * 255).astype(np.uint8))
    json.dump({"S": S, "pivot": pv.tolist(), "bone_end": bone.tolist()}, open(f"{cd}/geom.json", "w")); print(S, pv, bone); sys.exit()
if "--doodle" in opt:
    dd = cv2.imread(opt["--doodle"], cv2.IMREAD_GRAYSCALE).astype(np.float32)
    sq = np.where(dd < 64, 1.0, np.where(dd > 192, 0.0, sq)).astype(np.float32)
    # only the doodled area may change: a spare head must keep the same plume, or every cut flickers
    S_ = dd.shape[0]; r = max(3, int(0.04 * S_))
    change = cv2.dilate((np.abs(dd - 128) > 32).astype(np.uint8), np.ones((2 * r + 1, 2 * r + 1), np.uint8)).astype(np.float32)
    change = cv2.GaussianBlur(change, (0, 0), r / 2)
    sq = cv2.GaussianBlur(sq, (0, 0), 0.8)
import torch
from diffusers import AutoPipelineForImage2Image
init = cv2.resize(255 - sq * 235, (512, 512), interpolation=cv2.INTER_AREA).astype(np.uint8)
init = cv2.cvtColor(init, cv2.COLOR_GRAY2RGB)
prompt = f"black paper cut-out silhouette, {what}, Lotte Reiniger scissor cut, crisp edges, flat black on plain white paper"
pipe = AutoPipelineForImage2Image.from_pretrained("stabilityai/sd-turbo", torch_dtype=torch.float16, variant="fp16").to("mps")
from PIL import Image
r_pin = 0.10 * S
pin = np.zeros((S, S), np.uint8); cv2.circle(pin, tuple(np.int32(pv)), int(r_pin), 1, -1)
tiles = []
for k in range(n):
    g = torch.Generator("cpu").manual_seed(k)
    im = pipe(what and prompt, image=Image.fromarray(init), strength=strength, num_inference_steps=2, guidance_scale=0.0, generator=g).images[0]
    lum = cv2.cvtColor(np.array(im), cv2.COLOR_RGB2GRAY).astype(np.float32)
    al = np.clip((200 - lum) / 110, 0, 1)
    al = cv2.resize(al, (S, S), interpolation=cv2.INTER_AREA)
    if "--doodle" in opt: al = al * change + sq * (1 - change)   # outside the doodle: the doodled original, untouched
    al = np.maximum(al, orig_sq * pin)                                   # still hangs from the same joint
    nc, lab = cv2.connectedComponents((al > 0.5).astype(np.uint8), connectivity=8)
    inpin = lab[pin > 0]; inpin = inpin[inpin > 0]          # the piece that holds the pivot (pivots can sit on the edge)
    keep = lab == np.bincount(inpin).argmax() if len(inpin) else np.zeros_like(al, bool)
    keep = cv2.dilate(keep.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    al = al * keep
    cv2.imwrite(f"{cd}/c{k:02d}.png", (al * 255).astype(np.uint8))
    t = np.full((S, 2 * S), 255, np.uint8); t[:, :S] = 255 - (sq * 255).astype(np.uint8); t[:, S:] = 255 - (al * 255).astype(np.uint8)
    t = cv2.resize(t, (360, 180)); cv2.putText(t, str(k), (186, 20), 0, 0.6, 0, 2); tiles.append(t)
json.dump([int(ox - px), int(oy - py)], open(f"{cd}/offset.json", "w"))
while len(tiles) % 4: tiles.append(np.full_like(tiles[0], 255))
cv2.imwrite(f"{cd}/sheet.jpg", np.vstack([np.hstack(tiles[i:i + 4]) for i in range(0, len(tiles), 4)]))
print("sheet", f"{cd}/sheet.jpg")
