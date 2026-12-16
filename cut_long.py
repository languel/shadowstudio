"""cut_long.py <set_dir> <out_dir> [frames=4] [seed=1] : cut a long paper whose two ends meet, for pans and walks in place.

Like re-using cut pieces on the trick table: the palm groves of a set's front paper are cut free of the iris,
some turned over, and laid along a strip `frames` frames wide on a fresh ground row. The distant forest band of
the back paper is laid end to end with soft joins. Every piece is laid modulo the strip's width, so whatever hangs
off the right end comes back in at the left: set the papers to "repeat" and they scroll forever without a seam.

  front.png  solid paper: groves + ground row        back.png  the translucent distant forest band
Coordinates below are for the lake plate (1416x1080).
"""
import sys, os, math, numpy as np, cv2

src, out = sys.argv[1], sys.argv[2]
frames = int(sys.argv[3]) if len(sys.argv) > 3 else 4
rng = np.random.default_rng(int(sys.argv[4]) if len(sys.argv) > 4 else 1)
F = cv2.imread(f"{src}/front.png", cv2.IMREAD_GRAYSCALE).astype(np.float32) / 255
B = cv2.imread(f"{src}/back.png", cv2.IMREAD_GRAYSCALE).astype(np.float32) / 255
H, W = F.shape; LW = W * frames
TOP, GROUND, RIGHT = 28, 985, 1300   # RIGHT: beyond it the iris has eaten the plate          # the iris eats the top rows; the ground row starts about here


def clean(a):
    """Binarise the solid paper, drop the iris's grain and the iris itself (the big solid shapes along the top)."""
    a = cv2.medianBlur(((a > 0.5) * 255).astype(np.uint8), 5)
    big = cv2.morphologyEx(a, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (41, 41)))
    big[120:] = 0                                   # below the top band, big solid shapes are trunks and ground
    a[cv2.dilate(big, np.ones((5, 5), np.uint8)) > 0] = 0
    a = a.astype(np.float32) / 255
    a[:TOP] = a[TOP]           # fronds that reach the frame top keep going up instead of stopping at the iris
    return cv2.GaussianBlur(a, (3, 3), 0)


def lay(dst, piece, x, y=0, op=np.maximum):
    """Lay a piece with wrap-around: what hangs off one end comes in at the other."""
    h, w = piece.shape
    xs = (np.arange(w) + int(x)) % dst.shape[1]
    dst[y:y + h, xs] = op(dst[y:y + h, xs], piece)


Fc = clean(F)
# groves: (x0, x1) on the plate, cut down to just above the ground row
def grove(x0, x1, foot=GROUND - 60):
    """Cut a grove along the paper, as with scissors: every whole piece above the foot line whose middle lies in
    [x0, x1), plus its foot (trunk bases, mound) down into the ground row. No straight cuts through fronds."""
    n, lab, st, cen = cv2.connectedComponentsWithStats((Fc[:foot] > 0.5).astype(np.uint8))
    keep = np.zeros(n, bool); keep[1:] = (cen[1:, 0] >= x0) & (cen[1:, 0] < x1) & (st[1:, 4] > 30)
    m = np.zeros((GROUND + 45, W), np.float32)
    m[:foot] = cv2.dilate(keep[lab].astype(np.uint8), np.ones((3, 3), np.uint8)) * Fc[:foot]
    # where the frame's own border cut the foliage straight, tear it: a ragged line a few fronds deep
    yy = np.arange(m.shape[0])
    for edge, side in ((0, 1), (RIGHT, -1)):
        r = 45 + 28 * np.sin(yy / 37 + edge) + 14 * np.sin(yy / 9.3 + 2 * edge) + rng.normal(0, 6, len(yy))
        r = np.clip(cv2.GaussianBlur(r[:, None], (1, 9), 0)[:, 0], 8, 110)
        xx = np.arange(W)[None, :]
        m *= ((xx - edge) * side > r[:, None]) if side > 0 else ((xx < edge - r[:, None]))
    xs = np.nonzero(m[:foot].max(0) > 0.5)[0]
    # the foot: the mound under the grove's own trunks, sloping out as it goes down into the ground row
    trunk = (m[foot - 15:foot].max(0) > 0.5).astype(np.uint8)
    dist = cv2.distanceTransform((1 - trunk)[None, :], cv2.DIST_L1, 3)[0] if trunk.any() else np.full(W, 1e9, np.float32)
    for y in range(foot, GROUND + 45):
        m[y] = Fc[y] * (dist < 12 + 1.1 * (y - foot))
    return m[:, xs.min():xs.max() + 1]


groves = {"left": grove(25, 700), "right": grove(700, 1300)}
order = list(groves)

front = np.zeros((H, LW), np.float32)
# the ground row: a low bank whose rise and fall has a whole number of waves over the strip, so its ends meet
x = np.arange(LW)
top = GROUND + 18 * np.sin(2 * math.pi * x * 3 / LW) + 9 * np.sin(2 * math.pi * x * 7 / LW + 1.3) - 6 * np.sin(2 * math.pi * x * 13 / LW)
yy = np.arange(H)[:, None]
front = np.clip(yy - top[None, :] + 0.5, 0, 1).astype(np.float32)
# tufts of grass on the bank: small fans of blades
for gx in rng.uniform(0, LW, frames * 5):
    t = np.zeros((90, 120), np.float32); n = rng.integers(5, 9)
    for j in range(n):
        ang = -math.pi / 2 + (j - n / 2) * 0.22 + rng.normal(0, 0.05); ln = rng.uniform(40, 85)
        p0 = (60, 89); p1 = (int(60 + ln * math.cos(ang)), int(89 + ln * math.sin(ang)))
        cv2.line(t, p0, p1, 1.0, 3, cv2.LINE_AA)
    lay(front, t, gx - 60, int(top[int(gx) % LW]) - 85)
# groves along the bank: alternate sides, turn some over, never the same piece twice running
xpos = 0.0; last = None; slots = []
while xpos < LW - 300:
    name = rng.choice([o for o in order if o != last] or order); last = name
    g = groves[name][:, ::-1] if rng.random() < 0.5 else groves[name]
    slots.append((name, xpos, g.shape[1]))
    lay(front, g, xpos)
    xpos += g.shape[1] + rng.uniform(250, 650)      # clearings between the groves show the lake behind
front = np.clip(front, 0, 1)

# the back: the distant forest band, laid end to end with soft joins
band = B[140:660, 330:1180].copy()
holes = cv2.dilate(((F[140:660, 330:1180] > 0.25) * 255).astype(np.uint8), np.ones((7, 7), np.uint8))
band = cv2.inpaint((band * 255).astype(np.uint8), holes, 9, cv2.INPAINT_TELEA).astype(np.float32) / 255  # where the near palms stood
bh, bw = band.shape; join = 160
back = np.zeros((H, LW), np.float32); wsum = np.zeros((H, LW), np.float32)
ramp = np.ones(bw, np.float32); ramp[:join] = np.linspace(0, 1, join); ramp[-join:] = np.linspace(1, 0, join)
xb = 0.0
while xb < LW:
    piece = band                  # never turned over: a folded forest shows its mirror seam as a face
    lay(back, piece * ramp[None, :], xb, 140, np.add); lay(wsum, np.broadcast_to(ramp[None, :], piece.shape).copy(), xb, 140, np.add)
    xb += bw - join
back = np.where(wsum > 1e-3, back / np.maximum(wsum, 1e-3), 0)
back *= np.clip(1 - front, 0, 1)   # nothing to see behind solid paper

os.makedirs(out, exist_ok=True)
cv2.imwrite(f"{out}/front.png", (front * 255).astype(np.uint8))
cv2.imwrite(f"{out}/back.png", (back * 255).astype(np.uint8))
print(f"{out}: {LW}x{H} ({frames} frames), groves", [(n, int(x)) for n, x, _ in slots])
