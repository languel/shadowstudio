"""train_pass.py <frames_dir> <out.pt> <iters> : the fast render pass ("the film lab").

Learns  stage composite  ->  real Reiniger frame.  Training pairs are made from the film itself: lift each
frame's paper (alpha) and light, then rebuild it the way our stage does (smooth procedural tint x
(1 - alpha)), with the alpha degraded the way our puppets can be (soft generated edges, slightly
swollen or eroded cuts). The model must restore crisp scissor edges, the uneven tint, translucent
paper layering, grain. At inference it runs on the stage composite before any film effects.
"""
import os, sys, glob, random, time, numpy as np, cv2, torch, torch.nn as nn, torch.nn.functional as F
from torchvision.models import vgg16, VGG16_Weights
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from train_pose import GenP
import paper

dev = "mps"; CW, CH = 384, 288


def is_title(img):
    """Intertitles: dark ground, little light. Skip them."""
    return img.max(2).mean() < 60


def stage_like(img, rng):
    """real frame (uint8 BGR) -> what our stage would render for it (float RGB 0..1)."""
    f = img[..., ::-1].astype(np.float32) / 255
    L = paper.backlight_of(img, k=101)
    a = paper.alpha_of(img, k=101)
    # the light: a smooth radial tint with the frame's own colour
    open_ = a < 0.15
    col = np.median(f[open_], 0) if open_.sum() > 500 else f.reshape(-1, 3).max(0)
    col = col / max(col.max(), 1e-3) * rng.uniform(0.85, 1.0)
    H, W = a.shape
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.clip(np.hypot((xx / W - 0.5) * W / H, yy / H - rng.uniform(0.35, 0.5)) / rng.uniform(0.8, 1.1), 0, 1) ** 1.6
    light = col * (1 - r[..., None]) + col * rng.uniform(0.1, 0.35) * r[..., None]
    # the paper: degrade the cut
    ad = a.copy()
    if rng.random() < 0.6: ad = cv2.GaussianBlur(ad, (0, 0), rng.uniform(0.6, 2.5))
    if rng.random() < 0.4:
        k = np.ones((3, 3), np.uint8)
        ad = cv2.dilate(ad, k) if rng.random() < 0.5 else cv2.erode(ad, k)
    if rng.random() < 0.5:   # crush translucency the way a single-layer cutout would
        g = rng.uniform(1.5, 4); ad = np.clip((ad - 0.5) * g + 0.5, 0, 1) * 0.5 + ad * 0.5
    x = light * (1 - ad[..., None])
    return x.astype(np.float32), f


class Pairs(torch.utils.data.IterableDataset):
    """Pairs built in parallel worker processes (the lift + rebuild is CPU work)."""
    def __init__(s, files): s.files = files
    def __iter__(s):
        wi = torch.utils.data.get_worker_info(); seed = (wi.id if wi else 0) * 7919 + int(time.time())
        rng = np.random.default_rng(seed); random.seed(seed)
        while True:
            x, y = batch(s.files, 1, rng, to_dev=False)
            yield x[0], y[0]


def batch(files, B, rng, to_dev=True):
    xs, ys = [], []
    while len(xs) < B:
        im = cv2.imread(random.choice(files))
        if im is None or is_title(im): continue
        if rng.random() < 0.5:
            s = rng.uniform(0.5, 1.0); im = cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        if im.shape[0] < CH or im.shape[1] < CW: im = cv2.resize(im, (max(CW, im.shape[1]), max(CH, im.shape[0])))
        y0 = rng.integers(0, im.shape[0] - CH + 1); x0 = rng.integers(0, im.shape[1] - CW + 1)
        x, y = stage_like(im, rng)
        x, y = x[y0:y0 + CH, x0:x0 + CW], y[y0:y0 + CH, x0:x0 + CW]
        if rng.random() < 0.5: x, y = x[:, ::-1], y[:, ::-1]
        xs.append(x.copy()); ys.append(y.copy())
    t = lambda a: torch.from_numpy(np.stack(a)).permute(0, 3, 1, 2)
    return (t(xs).to(dev), t(ys).to(dev)) if to_dev else (t(xs), t(ys))


if __name__ == "__main__":
    files = sorted(glob.glob(os.path.join(sys.argv[1], "*.jpg"))); out = sys.argv[2]; iters = int(sys.argv[3])
    rng = np.random.default_rng(0); random.seed(0)
    G = GenP(32).to(dev)
    vgg = vgg16(weights=VGG16_Weights.DEFAULT).features[:16].to(dev).eval()
    for p in vgg.parameters(): p.requires_grad = False
    mean = torch.tensor([0.485, 0.456, 0.406], device=dev).view(1, 3, 1, 1); std = torch.tensor([0.229, 0.224, 0.225], device=dev).view(1, 3, 1, 1)
    def feats(x):
        x = (x - mean) / std; out = []
        for i, l in enumerate(vgg):
            x = l(x)
            if i in (3, 8, 15): out.append(x)
        return out
    gram = lambda f: (lambda b, c, h, w: torch.bmm(f.view(b, c, -1), f.view(b, c, -1).transpose(1, 2)) / (c * h * w))(*f.shape)
    opt = torch.optim.Adam(G.parameters(), 2e-4, betas=(0.5, 0.99))
    t0 = time.time()
    dl = iter(torch.utils.data.DataLoader(Pairs(files), batch_size=4, num_workers=10, persistent_workers=True))
    for it in range(1, iters + 1):
        x, y = next(dl); x, y = x.to(dev), y.to(dev)
        g = G(x * 2 - 1)
        fg, fy = feats(g), feats(y)
        loss = F.l1_loss(g, y) + 0.2 * sum(F.l1_loss(a, b) for a, b in zip(fg, fy)) + 200 * sum(F.l1_loss(gram(a), gram(b)) for a, b in zip(fg, fy))
        opt.zero_grad(); loss.backward(); opt.step()
        if it % 100 == 0: print(f"{it} {loss.item():.4f} {(time.time() - t0) / it:.3f}s/it", flush=True)
        if it % 1000 == 0 or it == iters: torch.save(G.state_dict(), out)
