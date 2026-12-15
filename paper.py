"""Lift paper out of a light-box frame: alpha = how much backlight the paper blocks.

The backlight is estimated as a smooth bright envelope (large max filter, then blur), so tint gradients and
vignettes divide out. Black puppets -> 1, thin translucent set paper -> 0.2..0.7, open light -> 0.
"""
import numpy as np, cv2


def backlight_of(img, k=151, ref=None):
    lum = img.astype(np.float32).max(2) / 255
    if ref is not None: return ref
    env = cv2.dilate(lum, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    env = cv2.GaussianBlur(env, (0, 0), k / 3)
    return np.maximum(env, 0.08)


def alpha_of(img, k=151, black=0.06, light=None):
    lum = img.astype(np.float32).max(2) / 255
    L = backlight_of(img, k) if light is None else light
    a = 1 - (lum - black) / np.maximum(L - black, 1e-3)
    return np.clip(a, 0, 1)


def keep_component(a, seed_xy=None, thr=0.5, bbox=None, min_area=50):
    """Keep only the paper connected to seed (or inside bbox); used to lift one puppet out of a frame."""
    m = (a > thr).astype(np.uint8)
    if bbox is not None:
        x0, y0, x1, y1 = bbox; mm = np.zeros_like(m); mm[y0:y1, x0:x1] = m[y0:y1, x0:x1]; m = mm
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, 8)
    if seed_xy is not None:
        keep = lab == lab[int(seed_xy[1]), int(seed_xy[0])]
    else:
        keep = np.isin(lab, [i for i in range(1, n) if st[i, 4] >= min_area])
    keep = cv2.dilate(keep.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0   # keep soft edge pixels
    return a * keep
