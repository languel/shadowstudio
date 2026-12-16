"""The render pass network ("the film lab"): a small 5-level UNet, guide image + noise seed -> frame.
Trained by train_pass.py; run by sheet.Table.lab_pass and wakwak.py. (Born as GenP in the realtime-style-bench
pose experiments, scripts/train_pose.py.)"""
import torch, torch.nn as nn, torch.nn.functional as F


def cbr(i, o, s=1): return nn.Sequential(nn.Conv2d(i, o, 3, s, 1), nn.GroupNorm(8, o), nn.SiLU())
class Res(nn.Module):
    def __init__(s, c): super().__init__(); s.a, s.b = cbr(c, c), nn.Sequential(nn.Conv2d(c, c, 3, 1, 1), nn.GroupNorm(8, c))
    def forward(s, x): return F.silu(x + s.b(s.a(x)))
class GenP(nn.Module):
    """5-level UNet; bottleneck at 1/16 with dilated residual blocks so one figure + its load fits the receptive field."""
    def __init__(s, w=32):
        super().__init__()
        s.e1, s.e2, s.e3, s.e4, s.e5 = cbr(3 + 2, w), cbr(w, 2 * w, 2), cbr(2 * w, 4 * w, 2), cbr(4 * w, 8 * w, 2), cbr(8 * w, 8 * w, 2)
        s.mid = nn.Sequential(*[Res(8 * w) for _ in range(6)])
        s.d4, s.d3, s.d2, s.d1 = cbr(16 * w, 8 * w), cbr(12 * w, 4 * w), cbr(6 * w, 2 * w), cbr(3 * w, w)
        s.out = nn.Conv2d(w, 3, 3, 1, 1)
    def forward(s, g, seed=None):
        B, _, Hh, Ww = g.shape
        if seed is None: seed = torch.randn(B, 2, Hh // 16, Ww // 16, device=g.device, dtype=g.dtype)
        x = torch.cat([g, F.interpolate(seed, size=(Hh, Ww), mode="bilinear")], 1)
        a = s.e1(x); b = s.e2(a); c = s.e3(b); d = s.e4(c); e = s.mid(s.e5(d))
        up = lambda t, r: F.interpolate(t, size=r.shape[-2:], mode="nearest")
        d = s.d4(torch.cat([up(e, d), d], 1)); c = s.d3(torch.cat([up(d, c), c], 1))
        b = s.d2(torch.cat([up(c, b), b], 1)); a = s.d1(torch.cat([up(b, a), a], 1))
        return torch.sigmoid(s.out(a))
