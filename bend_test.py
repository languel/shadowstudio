"""bend_test.py <out.jpg> <pup_dir_a> [<pup_dir_b> ...] : every joint bent both ways, one row per puppet dir.
Cuts that open wedges or tear hair show up immediately."""
import sys, numpy as np, cv2
import puppet
BEND = 0.55
rows = []
for d in sys.argv[2:]:
    p = puppet.Puppet(d); tiles = []
    for sgn in (-1, 1):
        po = {q["name"]: sgn * BEND * (0.6 if q["parent"] and q["parent"] != p.root else 1.0) for q in p.parts if q["parent"]}
        c = np.zeros((1700, 1700), np.float32); po["root"] = (850, 950, 0, 1, 1); p.render(c, po)
        ys, xs = np.nonzero(c > 0.05); c = c[max(0, ys.min() - 20):ys.max() + 20, max(0, xs.min() - 20):xs.max() + 20]
        s = 420 / c.shape[0]; c = cv2.resize(c, (int(c.shape[1] * s), 420), interpolation=cv2.INTER_AREA)
        t = np.full((440, 640), 255, np.uint8); x0 = max(0, (640 - c.shape[1]) // 2); cw = min(640, c.shape[1])
        t[10:430, x0:x0 + cw] = 255 - (c[:, :cw] * 255).astype(np.uint8); tiles.append(t)
    row = np.hstack(tiles); cv2.putText(row, d.rstrip('/').split('/')[-2] + '/' + d.rstrip('/').split('/')[-1], (8, 22), 0, 0.6, 0, 1)
    rows.append(row)
cv2.imwrite(sys.argv[1], np.vstack(rows))
