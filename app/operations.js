// Browser equivalents of the exposure sheet operations in sheet.py.
const cameraOf = (d) => ({ x: 0, y: 0, z: 1, ...d.cam });
const parallax = (layers, l) =>
  l.parallax ??
  (layers.indexOf(l) > layers.findIndex((v) => v.id === "@mid") ? 1 : 0.5);
const offsetOf = (d, id) => ((d.set ??= {})[id] ??= { dx: 0, dy: 0 });
const ease = (u) => u * u * (3 - 2 * u);
const startsOf = (D) => D.reduce((s, d) => [...s, s.at(-1) + d.hold], [0]);
// Run an op and keep the sounds in step: apply() in sheet.py explains the rule.
function edit(sheet, op, args) {
  const clips = (sheet.sound || []).filter((c) => c.stick);
  if (!clips.length) return change(sheet, op, args);
  const old = [...sheet.drawings],
    s0 = startsOf(old);
  const result = change(sheet, op, args);
  const D = sheet.drawings,
    s1 = startsOf(D),
    where = new Map(D.map((d, k) => [d, k]));
  if (D.length === old.length)
    old.forEach((d, k) => {
      if (!where.has(d) && !old.includes(D[k])) where.set(d, k);
    });
  for (const c of clips) {
    if (c.at >= s0.at(-1)) continue;
    const k = old.findIndex((_, k) => c.at < s0[k + 1]);
    if (where.has(old[k])) c.at += s1[where.get(old[k])] - s0[k];
    else {
      const next = old.slice(k + 1).find((d) => where.has(d));
      c.at = s1[next ? where.get(next) : D.length];
    }
  }
  return result;
}
function interpolate(a = {}, b = {}, u, keys = Object.keys({ ...a, ...b })) {
  return Object.fromEntries(
    keys.map((k) => [k, (a[k] ?? 0) * (1 - u) + (b[k] ?? 0) * u]),
  );
}
function between(a, b, u) {
  const d = structuredClone(a);
  delete d.key;
  d.note = "";
  for (const [id, p] of Object.entries(d.pose)) {
    const q = b.pose[id];
    if (!q || p.hide || q.hide) continue;
    Object.assign(p, interpolate(p, q, u, ["x", "y", "rot"]));
    p.a = interpolate(p.a, q.a, u);
  }
  for (const id of Object.keys({ ...a.set, ...b.set }))
    Object.assign(
      offsetOf(d, id),
      interpolate(a.set?.[id], b.set?.[id], u, ["dx", "dy"]),
    );
  if (a.cam || b.cam) d.cam = interpolate(cameraOf(a), cameraOf(b), u);
  return d;
}
function stepPose(p, gait, dx, dy, k, n) {
  const u = k / n;
  p.x += dx * u;
  p.y += dy * u;
  p.face = Math.sign(dx) || p.face;
  if (gait === "flap") {
    const a = [0.45, 0.15, -0.2, -0.5, -0.2, 0.15][k % 6];
    p.a.wing_b = a;
    p.a.wing_f = -a;
    p.y -= 10 * a;
    return;
  }
  const hop = gait === "hop",
    phase = (Math.abs(dx) * u * Math.PI) / (hop ? 30 : 34);
  const s = k === n ? 0 : Math.sin(phase),
    c = k === n ? 0 : Math.cos(phase),
    pos = (x) => Math.max(0, x);
  const angles = hop
    ? {
        thigh_l: 0.35 * pos(s),
        shin_l: -0.45 * pos(s),
        thigh_r: -0.35 * pos(-s),
        shin_r: 0.45 * pos(-s),
        upper_l: 0.25 * s,
        upper_r: 0.25 * s,
      }
    : {
        thigh_f: -0.42 * s,
        shin_f: 0.55 * pos(c),
        thigh_b: 0.42 * s,
        shin_b: 0.55 * pos(-c),
      };
  for (const [key, value] of Object.entries(angles))
    p.a[key] = (p.a[key] || 0) + value;
  p.y -= hop ? 10 * Math.abs(s) : 5 * Math.abs(c);
}
// Keep `next` as drawing k and carry the same change through drawings i..j (see edit_range in sheet.py).
function editRange(sheet, i, j, k, drawing, pin) {
  const D = sheet.drawings,
    old = D[k],
    next = structuredClone(drawing);
  D[k] = next;
  const zero = { dx: 0, dy: 0 },
    [kind, what] = (pin || "").split(":");
  for (let n = i; n <= j; n++) {
    if (n === k) continue;
    const d = D[n];
    for (const [id, q] of Object.entries(next.pose)) {
      const p = old.pose[id],
        t = d.pose[id];
      if (!p || !t) continue;
      for (const f of ["x", "y", "rot"]) t[f] += q[f] - p[f];
      for (const part of Object.keys({ ...p.a, ...q.a })) {
        const delta = (q.a[part] || 0) - (p.a[part] || 0);
        if (delta) t.a[part] = (t.a[part] || 0) + delta;
      }
      if (q.face !== p.face) t.face = -t.face;
      if (!!q.hide !== !!p.hide) t.hide = !!q.hide;
      for (const part of Object.keys({ ...p.swap, ...q.swap })) {
        const v = q.swap?.[part];
        if (v === p.swap?.[part]) continue;
        t.swap ??= {};
        if (v) t.swap[part] = v;
        else delete t.swap[part];
      }
    }
    for (const [id, o1] of Object.entries(next.set || {})) {
      const o0 = old.set?.[id] || zero;
      if (o0.dx === o1.dx && o0.dy === o1.dy) continue;
      const o = offsetOf(d, id);
      o.dx += o1.dx - o0.dx;
      o.dy += o1.dy - o0.dy;
    }
    const c0 = cameraOf(old),
      c1 = cameraOf(next);
    if (c0.x !== c1.x || c0.y !== c1.y || c0.z !== c1.z) {
      const c = cameraOf(d);
      d.cam = {
        x: c.x + c1.x - c0.x,
        y: c.y + c1.y - c0.y,
        z: Math.max(1, Math.min(4, (c.z * c1.z) / c0.z)),
      };
    }
    if (kind === "pose" && d.pose[what])
      Object.assign(d.pose[what], {
        a: { ...next.pose[what].a },
        rot: next.pose[what].rot,
      });
    else if (kind === "set")
      Object.assign(offsetOf(d, what), next.set?.[what] || zero);
    else if (kind === "cam") d.cam = { ...c1 };
  }
  return k;
}
function change(sheet, op, [i, a, b, c, e, f, g, h]) {
  const { drawings: D, cast, layers } = sheet,
    d = D[i];
  switch (op) {
    case "shoot":
      D.splice(i + 1, 0, { ...structuredClone(d), note: "" });
      return i + 1;
    case "delete":
      if (D.length > 1) D.splice(i, 1);
      return Math.min(i, D.length - 1);
    case "hold":
      d.hold = Math.max(1, Math.min(48, a));
      return i;
    case "delete_range":
      if (a - i + 1 >= D.length)
        throw Error("A sheet needs at least one drawing");
      D.splice(i, a - i + 1);
      return Math.min(i, D.length - 1);
    case "hold_range":
      for (const row of D.slice(i, a + 1))
        row.hold = Math.max(1, Math.min(48, b));
      return i;
    case "paste":
      if (!a?.length) throw Error("Nothing to paste");
      D.splice(
        i + 1,
        0,
        ...structuredClone(a).map((row) => {
          row.pose = Object.fromEntries(
            Object.keys(cast).map((id) => [
              id,
              row.pose[id] || structuredClone(d.pose[id]),
            ]),
          );
          return row;
        }),
      );
      return i + 1;
    case "move_range": {
      if (i <= b && b <= a + 1) return i;
      const block = D.splice(i, a - i + 1),
        to = b > a ? b - block.length : b;
      D.splice(to, 0, ...block);
      return to;
    }
    case "edit_range":
      return editRange(sheet, i, a, b, c, e);
    case "add_cast":
      cast[i] = {
        puppet: a,
        depth: b,
        plane: c,
        gait: e,
        z: Object.keys(cast).length,
      };
      for (const row of D)
        row.pose[i] = {
          x: f,
          y: g,
          rot: 0,
          face: 1,
          a: {},
          swap: {},
          hide: false,
        };
      return i;
    case "remove_cast":
      delete cast[i];
      for (const row of D) delete row.pose[i];
      return;
    case "inbetween":
      if (D[i + 1])
        D.splice(
          i + 1,
          0,
          ...Array.from({ length: a }, (_, k) =>
            between(d, D[i + 1], ease((k + 1) / (a + 1))),
          ),
        );
      return i;
    case "travel":
    case "walk_in_place": {
      const walk = op === "walk_in_place",
        p = d.pose[a],
        dx = walk ? b : b - p.x;
      const rows = Array.from({ length: c }, (_, k) => {
        const row = structuredClone(d);
        delete row.key;
        row.note = "";
        stepPose(
          row.pose[a],
          cast[a].gait,
          dx,
          walk ? 0 : (e ?? p.y) - p.y,
          k + 1,
          c,
        );
        if (walk) row.pose[a].x = p.x;
        return row;
      });
      D.splice(i + 1, 0, ...rows);
      if (walk)
        D.slice(i + 1).forEach((row, k) => {
          const shift = dx * Math.min(1, (k + 1) / c);
          for (const l of layers)
            if (l.src) offsetOf(row, l.id).dx -= shift * parallax(layers, l);
          if (e !== 0)
            for (const [id, q] of Object.entries(row.pose))
              if (id !== a) q.x -= shift * (cast[id].plane === "mid" ? 0.5 : 1);
        });
      return i + c;
    }
    case "layer_all":
      for (const row of D) Object.assign(offsetOf(row, a), offsetOf(d, a));
      return i;
    case "pan":
    case "camera": {
      const cam = op === "camera",
        n = Math.max(1, Math.min(cam ? e : c, D.length - i)),
        start = cameraOf(d);
      D.slice(i).forEach((row, k) => {
        let u = Math.min(1, (k + 1) / n);
        if (cam ? (f ?? true) : f) u = ease(u);
        if (cam) {
          const t = k < n ? start : cameraOf(row);
          row.cam = { x: t.x + a * u, y: t.y + b * u, z: t.z * (c || 1) ** u };
        } else {
          const o = offsetOf(row, a);
          o.dx += b * u;
          o.dy += (e || 0) * u;
        }
      });
      return i + n - 1;
    }
    case "follow": {
      const start = cameraOf(d),
        p = d.pose[a],
        factor = cast[a].plane === "mid" ? 2 : 1;
      let n = b || 1,
        x = 0,
        y = 0,
        still = 0;
      if (!b)
        while (i + n < D.length) {
          const q = D[i + n].pose[a],
            prev = D[i + n - 1].pose[a],
            step = Math.abs(q.x - prev.x) + Math.abs(q.y - prev.y);
          if (q.hide || step > 80) break;
          n++;
          still = step < 0.5 ? still + 1 : 0;
          if (still >= 4) break;
        }
      D.slice(i).forEach((row, k) => {
        const q = row.pose[a],
          t = cameraOf(row);
        if (k < n) {
          x += ((q.x - p.x) * factor - x) * (1 - (c ?? 0.5));
          if (e) y += ((q.y - p.y) * factor - y) * (1 - (c ?? 0.5));
        }
        const base = k < n ? start : t;
        row.cam = { x: base.x + x, y: base.y + y, z: row.cam?.z ?? base.z };
      });
      return i + n - 1;
    }
    default:
      throw Error("Unknown operation " + op);
  }
}
