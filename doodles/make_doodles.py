"""The doodles used for the first replacement parts: directions drawn on each part's canvas.
Black = add paper, white = cut away, grey = keep. Written as code so they can be redrawn at any size;
in the studio these are strokes drawn by hand on the workbench."""
import sys, json, math, numpy as np, cv2
A = sys.argv[1]
def canvas(p):
    g = json.load(open(f"{A}/pup/{p}_cands/geom.json")); return np.full((g["S"], g["S"]), 128, np.uint8), g
def finger(c, a, b, w0, w1):
    a, b = np.float32(a), np.float32(b); d = b - a; n = np.float32([-d[1], d[0]]) / (np.linalg.norm(d) + 1e-6)
    poly = np.int32([a + n * w0 / 2, b + n * w1 / 2, b - n * w1 / 2, a - n * w0 / 2]); cv2.fillPoly(c, [poly], 0)
    cv2.circle(c, tuple(np.int32(b)), max(1, int(w1 / 2)), 0, -1)
def save(c, p): cv2.imwrite(f"{A}/pup/{p}_cands/doodle.png", c)

# Wild Man: the two-pronged stick hand opens into a fan of five claws
c, g = canvas("wildman/variants/hand/open"); c[:] = 255; pv = np.float32(g["pivot"])
cv2.circle(c, tuple(np.int32(pv)), 10, 128, -1)
palm = pv + (14, -12); cv2.ellipse(c, tuple(np.int32(palm)), (16, 11), -32, 0, 360, 0, -1)
for k, ang in enumerate(np.linspace(-100, 5, 5)):
    a = math.radians(ang); L = (46, 62, 70, 64, 50)[k]
    tip = palm + L * np.float32([math.cos(a), math.sin(a)]); mid = palm + 0.6 * L * np.float32([math.cos(a + 0.18), math.sin(a + 0.18)])
    finger(c, palm, mid, 9, 6); finger(c, mid, tip, 6, 2)
save(c, "wildman/variants/hand/open")

# Wild Man: roar. A wedge of jaw cut out of the face (it looks right), fangs left standing
c, g = canvas("wildman/variants/head/roar")
cv2.fillPoly(c, [np.int32([[600, 612], [730, 548], [730, 676]])], 255)
for x in (650, 680): cv2.fillPoly(c, [np.int32([[x, 575 + (x - 600) * 0.0], [x + 14, 572], [x + 7, 600]])], 0)
save(c, "wildman/variants/head/roar")

# Achmed: speaking. A small mouth notch in the profile
c, g = canvas("achmed/variants/head/speak")
cv2.fillPoly(c, [np.int32([[252, 244], [312, 222], [312, 262]])], 255)
save(c, "achmed/variants/head/speak")

# Achmed: the open hand closes to a fist
c, g = canvas("achmed/variants/hand_a/fist"); c[:] = 255; pv = np.float32(g["pivot"])
cv2.circle(c, tuple(np.int32(pv)), 9, 128, -1)
cv2.ellipse(c, (70, 74), (21, 16), -25, 0, 360, 0, -1); cv2.ellipse(c, (76, 63), (9, 6), -40, 0, 360, 0, -1)
finger(c, pv, (66, 76), 16, 22)
save(c, "achmed/variants/hand_a/fist")

# Sorcerer: the claw becomes a pointing finger
c, g = canvas("sorcerer/variants/hand_l/point"); c[:] = 255; pv = np.float32(g["pivot"])
cv2.circle(c, tuple(np.int32(pv)), 18, 128, -1)
fist = pv + (-30, -32); cv2.ellipse(c, tuple(np.int32(fist)), (34, 26), 45, 0, 360, 0, -1)
finger(c, pv, fist, 30, 40); finger(c, fist + (-14, -16), (88, 80), 15, 7)
save(c, "sorcerer/variants/hand_l/point")
