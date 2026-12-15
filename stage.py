"""The cutout stage: actors (puppets on paths with gestures), props, set layers, light box, film.

Direction is data: per actor a path [(t, x)], facing comes from motion, gestures are keyed joint angles,
and walking is generated from distance travelled (stop-motion style: the animator's replacement for drawing).
The same Scene renders three ways: workbench (stick figures beside the render), live (fast), film (render pass).
"""
import math, time, numpy as np, cv2
import puppet as pp, lightbox as lb


def ease(u): u = min(max(u, 0.0), 1.0); return u * u * (3 - 2 * u)


def track(keys, t, default=0.0):
    """keys [(t, value)] -> eased value at t (values may be numbers or dicts of numbers)."""
    if not keys: return default
    if t <= keys[0][0]: return keys[0][1]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if t <= t1:
            u = ease((t - t0) / max(t1 - t0, 1e-6))
            if isinstance(v0, dict) or isinstance(v1, dict):
                v0 = v0 or {}; v1 = v1 or {}
                return {k: v0.get(k, 0.0) * (1 - u) + v1.get(k, 0.0) * u for k in set(v0) | set(v1)}
            return v0 * (1 - u) + v1 * u
    return keys[-1][1]


GAITS = {
    # profile walk: legs swing about the hips, the knee folds on the swing, the body bobs
    "profile": lambda ph, amp: {"thigh_f": -0.42 * amp * math.sin(ph), "shin_f": 0.55 * amp * max(0.0, math.cos(ph)),
                                "thigh_b": 0.42 * amp * math.sin(ph), "shin_b": 0.55 * amp * max(0.0, -math.cos(ph)),
                                "_bob": -5 * amp * abs(math.cos(ph))},
    # frontal hop (the sorcerer dances sideways): alternate knees kick out, sleeves flap
    "hop": lambda ph, amp: {"thigh_l": 0.35 * amp * max(0.0, math.sin(ph)), "shin_l": -0.45 * amp * max(0.0, math.sin(ph)),
                            "thigh_r": -0.35 * amp * max(0.0, -math.sin(ph)), "shin_r": 0.45 * amp * max(0.0, -math.sin(ph)),
                            "upper_l": 0.25 * amp * math.sin(ph), "upper_r": 0.25 * amp * math.sin(ph),
                            "_bob": -10 * amp * abs(math.sin(ph))},
}


class Actor:
    def __init__(s, pup, scale, ground, path, gait="profile", stride=70.0, poses=(), z=0, arms_walk=None, swaps=()):
        s.p, s.scale, s.ground, s.path, s.gait, s.stride, s.poses, s.z = pup, scale, ground, list(path), gait, stride, list(poses), z
        s.swaps = sorted(swaps, key=lambda k: k[0])   # [(t, {part: variant or None})]: replacement parts, cut not tweened
        s.arms_walk = arms_walk or {}
        s.phase, s.amp, s.last_x, s.face = 0.0, 0.0, None, 1.0
        rp = pup.J[pup.parts[pup.idx[pup.root]]["pivot"]]
        ys = [j[1] for j in pup.J.values()]
        s.hip_h = (max(ys) - rp[1]) * scale      # pelvis height above the soles

    def pose(s, t, dt):
        x = track(s.path, t)
        if s.last_x is None: s.last_x = x
        v = (x - s.last_x) / max(dt, 1e-6); s.last_x = x
        moving = abs(v) > 2.0
        s.amp += ((1.0 if moving else 0.0) - s.amp) * min(1.0, dt * 6)
        if moving:
            s.phase += abs(v) * dt / s.stride * math.pi
            if abs(v) > 6.0: s.face = 1.0 if v > 0 else -1.0     # turning round is a cut: the paper is flipped between exposures
        else:
            s.phase += (round(s.phase / math.pi) * math.pi - s.phase) * min(1.0, dt * 8)   # settle feet together
        if hasattr(s, "face_keys") and not moving:            # keyed facing holds, then cuts (no tween)
            for tk, f in s.face_keys:
                if tk <= t: s.face = float(f)
        g = GAITS[s.gait](s.phase, s.amp)
        bob = g.pop("_bob")
        for k, a in s.arms_walk.items(): g[k] = g.get(k, 0.0) + a * s.amp * math.sin(s.phase)
        ges = track(s.poses, t, {}) or {}
        pose = {k: g.get(k, 0.0) + ges.get(k, 0.0) for k in set(g) | set(ges) if not k.startswith("_")}
        lift = ges.get("_y", 0.0)
        sx = s.face
        pose["root"] = (x, s.ground - s.hip_h + bob + lift, ges.get("_lean", 0.0) * sx, s.scale, sx)
        for tk, sw in s.swaps:                        # a swap holds until the next one, like a stop-motion replacement
            if tk > t: break
            for k, v in sw.items(): pose["@" + k] = v
        return pose


class Prop:
    """A flying paper cutout, animated like stop motion: everything is held for `hold` frames (on twos),
    then cut to the next position. A jointed prop (a Puppet with wings) beats through a cycle of held wing
    positions; nothing is ever scaled or squashed. Size stays fixed, since scale would mean moving along
    the camera axis. Turning round is a cut (flip)."""
    FLAP = [0.45, 0.15, -0.2, -0.5, -0.2, 0.15]           # wing_b angle per held drawing; wing_f mirrors it
    def __init__(s, pup, keys, scale=0.3, z=0, hold=2, fps=24, wings=("wing_b", "wing_f"), lift=10.0):
        s.p, s.keys, s.scale, s.z, s.hold, s.fps, s.wings, s.lift = pup, keys, scale, z, hold, fps, wings, lift
    def pose(s, t):
        step = s.hold / s.fps
        t = math.floor(t / step + 1e-6) * step              # held for `hold` exposures, then moved
        if t < s.keys[0][0] or t > s.keys[-1][0]: return None
        xs = [(k[0], k[1]) for k in s.keys]
        x = track(xs, t); y = track([(k[0], k[2]) for k in s.keys], t)
        sx = -1 if track(xs, t + 0.1) < x else 1
        i = int(round(t / step)) % len(s.FLAP); a = s.FLAP[i]
        y += -s.lift * a                                     # the body rides up on the downstroke
        return {"root": (x, y, 0.0, s.scale, sx), s.wings[0]: a, s.wings[1]: -a}

    def render(s, canvas, t):
        po = s.pose(t)
        if po is not None: s.p.render(canvas, po)


class Scene:
    def __init__(s, W, H, back, front, tint, actors, props=(), fps=24, film=None, title=None, on=2):
        """on: exposures per drawing. 2 = 'on twos' as in stop motion: puppets are moved, then held for two
        frames while the camera (grain, flicker, weave) keeps running. 1 = smooth, for comparison."""
        s.W, s.H, s.back, s.front, s.tint, s.actors, s.props, s.fps, s.on = W, H, back, front, tint, actors, list(props), fps, on
        s.held = None
        s.light = lb.backlight(H, W, tint, cy=0.42, spread=1.0)
        s.film = film or lb.Film(seed=1)
        s.t_prev = None; s.last_poses = {}

    def frame(s, t, fade=1.0):
        step = s.on / s.fps
        tq = math.floor(t / step + 1e-6) * step                     # the time of the current drawing
        if s.held is None or s.held[0] != tq:                       # move the paper only on a new drawing
            dt = step if s.t_prev is None else tq - s.t_prev; s.t_prev = tq
            mid = np.zeros((s.H, s.W), np.float32)                  # birds fly between forest and palms
            for pr in s.props: pr.render(mid, tq)
            act = np.zeros((s.H, s.W), np.float32)
            s.last_poses = {}
            for a in sorted(s.actors, key=lambda a: a.z):
                po = a.pose(tq, dt); s.last_poses[a.p.name] = po
                a.p.render(act, po)
            s.held = (tq, mid, act)
        _, mid, act = s.held
        img = lb.compose(s.light * fade, [(s.back, 1.0), (mid, 1.0), (act, 1.0), (s.front, 1.0)])
        return img, act

    def sticks(s, t):
        """Workbench view: the direction as stick figures over a faint set."""
        c = np.full((s.H, s.W, 3), 0.10, np.float32)
        c += 0.10 * (1 - s.front)[..., None] * np.float32([0.4, 0.6, 1.0])
        c = (c * 255).astype(np.uint8)
        cols = [(255, 215, 90), (115, 215, 255), (255, 130, 115)]
        for i, a in enumerate(s.actors):
            po = s.last_poses.get(a.p.name)
            if po is None: continue
            J = a.p.joints_world(po)
            for p in a.p.parts:
                j0, j1 = p["bone"]
                cv2.line(c, tuple(np.int32(J[j0])), tuple(np.int32(J[j1])), cols[i % 3], 3, cv2.LINE_AA)
                cv2.circle(c, tuple(np.int32(J[j0])), 5, (255, 255, 255), -1, cv2.LINE_AA)
            cv2.putText(c, a.p.name, (int(po["root"][0]) - 30, s.H - 14), cv2.FONT_HERSHEY_SIMPLEX, 0.6, cols[i % 3], 1, cv2.LINE_AA)
        return c
