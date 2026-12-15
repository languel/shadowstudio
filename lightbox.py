"""The light box: a tinted backlight under layers of paper, filmed by a slightly unsteady camera.

Every layer is an alpha map (1 = paper). Transmitted light = tint * prod(1 - opacity_i * alpha_i), so thin
background layers read as grey and the puppets in front as black, as on Reiniger's multiplane table.
"""
import numpy as np, cv2

TINTS = {  # (centre, edge) RGB 0..1, picked from the tinted print
    "amber": ((0.93, 0.76, 0.25), (0.55, 0.30, 0.06)),
    "rose": ((0.86, 0.42, 0.33), (0.40, 0.10, 0.07)),
    "night": ((0.22, 0.62, 0.98), (0.02, 0.13, 0.33)),
    "green": ((0.62, 0.72, 0.40), (0.16, 0.24, 0.10)),
}


def backlight(H, W, tint="amber", cx=0.5, cy=0.45, spread=0.9):
    c0, c1 = (np.float32(t) for t in TINTS[tint]) if isinstance(tint, str) else (np.float32(t) for t in tint)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.hypot((xx / W - cx) * W / H, yy / H - cy) / spread
    k = np.clip(r, 0, 1)[..., None] ** 1.6
    return c0 * (1 - k) + c1 * k


class Film:
    """Projection artefacts: grain, flicker, gate weave, soft edges, rare dust."""
    def __init__(s, seed=0, grain=0.035, flicker=0.035, weave=0.7, soft=0.8, dust=0.15):
        s.r = np.random.default_rng(seed); s.g, s.f, s.w, s.soft, s.dust = grain, flicker, weave, soft, dust
        s.gain = 1.0

    def __call__(s, img):
        H, W = img.shape[:2]
        if s.soft: img = cv2.GaussianBlur(img, (0, 0), s.soft)
        if s.w:
            dx, dy = s.r.normal(0, s.w * 0.5), s.r.normal(0, s.w)
            img = cv2.warpAffine(img, np.float32([[1, 0, dx], [0, 1, dy]]), (W, H), borderMode=cv2.BORDER_REFLECT)
        s.gain = 0.7 * s.gain + 0.3 * (1 + s.r.normal(0, s.f))
        img = img * s.gain
        if s.g:
            n = cv2.resize(s.r.normal(0, 1, (H // 2, W // 2)).astype(np.float32), (W, H))
            img = img * (1 + s.g * n[..., None])
        if s.dust and s.r.random() < s.dust:
            for _ in range(s.r.integers(1, 4)):
                x, y = int(s.r.integers(0, W)), int(s.r.integers(0, H))
                cv2.ellipse(img, (x, y), (int(s.r.integers(1, 4)), int(s.r.integers(1, 9))), float(s.r.integers(0, 180)),
                            0, 360, (0.02, 0.02, 0.02) if s.r.random() < 0.6 else (1, 1, 0.9), -1)
        return np.clip(img, 0, 1)


def compose(light, layers):
    """layers: list of (alpha HxW float, opacity) back to front. -> RGB float."""
    t = np.ones(light.shape[:2], np.float32)
    for a, op in layers:
        t *= 1 - np.clip(a * op, 0, 1)
    return light * t[..., None]


def shift(a, dx, dy=0.0, scale=1.0, cx=None, cy=None):
    """Move a full-frame layer (parallax pans)."""
    H, W = a.shape[:2]
    cx = W / 2 if cx is None else cx; cy = H / 2 if cy is None else cy
    M = np.float32([[scale, 0, dx + cx - scale * cx], [0, scale, dy + cy - scale * cy]])
    return cv2.warpAffine(a, M, (W, H), flags=cv2.INTER_LINEAR, borderValue=0)
