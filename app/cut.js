/* The cutting table: pieces of black paper that can be cut, painted, glued, pinned and pushed around.

   A piece  {id, name, cv, m, tone, tip}: cv is a canvas of paper (alpha), m = [a,b,c,d,e,f] lays it on the table.
   A pin    {id, a, b, pa, pb}: goes through pieces a and b, at pa / pb in each piece's own paper.
   Canvases are never drawn on once they lie on the table (tools make new ones), so undo only keeps references. */
const $ = s => document.querySelector(s);
const T = {pieces: [], pins: [], body: null, heart: null, guide: null, sel: new Set(), tool: "hand", light: false,
           size: 26, tab: true, view: {x: 0, y: 0, z: 0.5}, assets: [], drawer: "all", find: "", busy: true, ready: false};
const cvs = $("#table"), ctx = cvs.getContext("2d");
let uid = 1, undoS = [], redoS = [], live = null, trying = null, saveT = 0;
const nid = () => "n" + uid++;
const canvas = (w, h) => Object.assign(document.createElement("canvas"), {width: Math.max(1, Math.round(w)), height: Math.max(1, Math.round(h))});
const get = id => T.pieces.find(p => p.id === id);
{ const p = new URLSearchParams(location.search).get("project"); if (p) $("#back").href = "/?project=" + encodeURIComponent(p); }   // back to the film you came from
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"})[c]);
function toast(t, html) { const e = $("#toast"); e[html ? "innerHTML" : "textContent"] = t; e.classList.add("show"); clearTimeout(toast.h); toast.h = setTimeout(() => e.classList.remove("show"), html ? 7000 : 3200); }
async function post(path, body) {
  const r = await fetch(path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  const j = await r.json(); if (j.error && !j.taken) throw Error(j.error); return j;
}

/* ------------------------------------------------------------------ matrices: [a b c d e f], as canvas has them */
const mul = (m, n) => [m[0]*n[0]+m[2]*n[1], m[1]*n[0]+m[3]*n[1], m[0]*n[2]+m[2]*n[3], m[1]*n[2]+m[3]*n[3], m[0]*n[4]+m[2]*n[5]+m[4], m[1]*n[4]+m[3]*n[5]+m[5]];
const at = (m, [x, y]) => [m[0]*x+m[2]*y+m[4], m[1]*x+m[3]*y+m[5]];
const inv = m => { const d = m[0]*m[3]-m[1]*m[2]; return [m[3]/d, -m[1]/d, -m[2]/d, m[0]/d, (m[2]*m[5]-m[3]*m[4])/d, (m[1]*m[4]-m[0]*m[5])/d]; };
const move = (x, y) => [1, 0, 0, 1, x, y];
const about = ([x, y], m) => mul(move(x, y), mul(m, move(-x, -y)));
const turn = a => [Math.cos(a), Math.sin(a), -Math.sin(a), Math.cos(a), 0, 0];
const scaleOf = m => Math.sqrt(Math.abs(m[0]*m[3]-m[1]*m[2]));

/* ------------------------------------------------------------------ paper */
const alphas = new WeakMap(), looks = new WeakMap(), pngs = new WeakMap();
function alphaOf(cv) {
  if (!alphas.has(cv)) {
    const d = cv.getContext("2d", {willReadFrequently: true}).getImageData(0, 0, cv.width, cv.height).data, a = new Uint8Array(cv.width * cv.height);
    for (let i = 0; i < a.length; i++) a[i] = d[i * 4 + 3];
    alphas.set(cv, a);
  }
  return alphas.get(cv);
}
function look(cv, color) {               // the same paper in one flat colour
  let l = looks.get(cv); if (!l) looks.set(cv, l = {});
  if (!l[color]) { const c = canvas(cv.width, cv.height), g = c.getContext("2d"); g.drawImage(cv, 0, 0); g.globalCompositeOperation = "source-in"; g.fillStyle = color; g.fillRect(0, 0, c.width, c.height); l[color] = c; }
  return l[color];
}
function boundsOf(cv) {
  const a = alphaOf(cv), w = cv.width, h = cv.height; let x0 = w, y0 = h, x1 = -1, y1 = -1, n = 0;
  for (let y = 0, i = 0; y < h; y++) for (let x = 0; x < w; x++, i++) if (a[i] > 12) { n++; if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
  return n ? {x0, y0, x1: x1 + 1, y1: y1 + 1, n} : null;
}
const areaOf = p => (p.area?.cv === p.cv ? p.area : (p.area = {cv: p.cv, n: (boundsOf(p.cv)?.n || 0)})).n * scaleOf(p.m) ** 2;
const covers = (p, w, thr = 40) => { const [x, y] = at(inv(p.m), w).map(Math.floor); return x >= 0 && y >= 0 && x < p.cv.width && y < p.cv.height && alphaOf(p.cv)[y * p.cv.width + x] > thr; };
const under = w => T.pieces.filter(p => covers(p, w)).reverse();       // topmost first
const centre = p => { const b = boundsOf(p.cv); return b ? at(p.m, [(b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2]) : at(p.m, [0, 0]); };
function boxOf(ps) {
  let r = [Infinity, Infinity, -Infinity, -Infinity];
  for (const p of ps) for (const c of [[0, 0], [p.cv.width, 0], [0, p.cv.height], [p.cv.width, p.cv.height]]) { const [x, y] = at(p.m, c); r = [Math.min(r[0], x), Math.min(r[1], y), Math.max(r[2], x), Math.max(r[3], y)]; }
  return r;
}
/* put new paper (whose origin sits at ox, oy of the old) in a piece's place, trimmed to what is left of it */
function repaper(p, cv, ox, oy) {
  const b = boundsOf(cv); if (!b) return null;
  if (b.x0 || b.y0 || b.x1 < cv.width || b.y1 < cv.height) {
    const c = canvas(b.x1 - b.x0, b.y1 - b.y0); c.getContext("2d").drawImage(cv, -b.x0, -b.y0); cv = c; ox += b.x0; oy += b.y0;
  }
  const s = pt => pt && [pt[0] - ox, pt[1] - oy];
  T.pins = T.pins.map(n => n.a === p.id ? {...n, pa: s(n.pa)} : n.b === p.id ? {...n, pb: s(n.pb)} : n);
  if (T.heart?.id === p.id) T.heart = {id: p.id, p: s(T.heart.p)};
  return {...p, cv, m: mul(p.m, move(ox, oy)), tip: s(p.tip)};
}
const put = p => { T.pieces = T.pieces.map(q => q.id === p.id ? p : q); };
function freeName(n, but) { const used = new Set(T.pieces.filter(p => p.id !== but).map(p => p.name)); let k = 2, m = n; while (used.has(m)) m = `${n}_${k++}`; return m; }
function piece(cv, m, name = "piece", more = {}) { return {id: nid(), name: freeName(name), cv, m, tone: 1, tip: null, ...more}; }

/* ------------------------------------------------------------------ pins: which piece hangs from which */
const pinAt = n => at(get(n.a).m, n.pa);
const linked = id => T.pins.filter(n => n.a === id || n.b === id);
function reach(id, block) {              // every piece connected to this one, not going through pin `block`
  const out = new Set([id]), todo = [id];
  while (todo.length) for (const n of linked(todo.pop())) { if (n === block) continue; for (const o of [n.a, n.b]) if (!out.has(o)) { out.add(o); todo.push(o); } }
  return out;
}
function bodyOf(id) {                    // the piece the others hang from: chosen, or the largest
  const c = reach(id); if (T.body && c.has(T.body)) return T.body;
  return [...c].map(get).sort((a, b) => areaOf(b) - areaOf(a))[0].id;
}
function hang(id) {                      // the pin a piece swings on, or null for a body / loose piece
  const body = bodyOf(id); if (body === id) return null;
  return linked(id).find(n => reach(id, n).has(body) === false) || null;
}
const swings = id => { const n = hang(id); return n ? reach(id, n) : reach(id); };
const heartOf = body => T.heart?.id === body ? at(get(body).m, T.heart.p) : centre(get(body));
const applyTo = (ids, m, from) => { T.pieces = T.pieces.map(p => ids.has(p.id) ? {...p, m: mul(m, (from?.get(p.id) || p).m)} : p); };

/* ------------------------------------------------------------------ undo and the draft kept on the server */
const snap = () => ({pieces: T.pieces, pins: T.pins, body: T.body, heart: T.heart, guide: T.guide, sel: new Set(T.sel)});
function keep() { undoS.push(snap()); if (undoS.length > 80) undoS.shift(); redoS = []; }
function back(from, to) { if (!from.length || trying) return; to.push(snap()); Object.assign(T, from.pop()); changed(); }
function changed() { T.sel = new Set([...T.sel].filter(get)); draw(); drawHand(); clearTimeout(saveT); saveT = setTimeout(saveBench, 1200); }
const png = cv => { if (!pngs.has(cv)) pngs.set(cv, cv.toDataURL("image/png")); return pngs.get(cv); };
async function saveBench() {
  if (trying || !T.ready) return;        // never over a draft that has not been read yet
  try {
    await post("/api/bench", {name: $("#name").value, body: T.body, heart: T.heart, pins: T.pins, guide: T.guide && {m: T.guide.m, png: png(T.guide.cv)},
      pieces: T.pieces.map(p => ({id: p.id, name: p.name, m: p.m, tone: p.tone, tip: p.tip, png: png(p.cv)}))});
  } catch (e) { toast("The table could not be saved: " + e.message); }
}
async function picture(src) { const im = new Image(); im.src = src; await im.decode(); const c = canvas(im.naturalWidth, im.naturalHeight); c.getContext("2d").drawImage(im, 0, 0); return c; }
async function openBench() {
  const b = await fetch("/api/bench").then(r => r.json()); if (!b.pieces) return;
  T.pieces = await Promise.all(b.pieces.map(async ({png, ...p}) => ({...p, cv: await picture(png)})));
  T.pins = b.pins; T.body = b.body; T.heart = b.heart; $("#name").value = b.name || "";
  if (b.guide) T.guide = {m: b.guide.m, cv: await picture(b.guide.png)};
  uid = 1 + Math.max(0, ...[...b.pieces, ...b.pins].map(o => +o.id.slice(1) || 0));
}

/* ------------------------------------------------------------------ drawing the table */
const toWorld = e => { const r = cvs.getBoundingClientRect(); return [(e.clientX - r.left - r.width / 2) / T.view.z + T.view.x, (e.clientY - r.top - r.height / 2) / T.view.z + T.view.y]; };
let queued = false;
function draw() { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; paint(); }); } }
function paint() {
  const dpr = Math.min(2, devicePixelRatio || 1), W = cvs.clientWidth, H = cvs.clientHeight, {x, y, z} = T.view;
  if (cvs.width !== Math.round(W * dpr) || cvs.height !== Math.round(H * dpr)) { cvs.width = Math.round(W * dpr); cvs.height = Math.round(H * dpr); }
  const base = [dpr * z, 0, 0, dpr * z, dpr * (W / 2 - x * z), dpr * (H / 2 - y * z)], px = 1 / z;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  const g = ctx.createRadialGradient(cvs.width / 2, cvs.height * .45, 0, cvs.width / 2, cvs.height * .45, Math.max(cvs.width, cvs.height) * .75);
  g.addColorStop(0, T.light ? "#ffdf94" : "#d9ccb4"); g.addColorStop(1, T.light ? "#b06f22" : "#bfb096"); ctx.fillStyle = g; ctx.fillRect(0, 0, cvs.width, cvs.height);
  if (T.guide && !T.light) { ctx.setTransform(...mul(base, T.guide.m)); ctx.globalAlpha = .45; ctx.drawImage(T.guide.cv, 0, 0); ctx.globalAlpha = 1; }
  for (const p of T.pieces) {
    const m = mul(base, p.m), d = 1.1 * dpr, shift = (dx, dy) => ctx.setTransform(m[0], m[1], m[2], m[3], m[4] + dx, m[5] + dy);
    if (T.light) { ctx.globalAlpha = p.tone; ctx.setTransform(...m); ctx.drawImage(p.cv, 0, 0); ctx.globalAlpha = 1; continue; }
    if (T.sel.has(p.id)) { const c = look(p.cv, "#e8860c"); for (let k = 0; k < 8; k++) { shift(2.4 * dpr * Math.cos(k * Math.PI / 4), 2.4 * dpr * Math.sin(k * Math.PI / 4)); ctx.drawImage(c, 0, 0); } }
    else { ctx.shadowColor = "rgba(40,25,5,.5)"; ctx.shadowBlur = 5 * dpr; ctx.shadowOffsetY = 2 * dpr; ctx.setTransform(...m); ctx.drawImage(p.cv, 0, 0); ctx.shadowColor = "transparent"; ctx.shadowBlur = ctx.shadowOffsetY = 0;
      shift(-d * .7, -d * .7); ctx.drawImage(look(p.cv, "#8d8174"), 0, 0); }                    // the lit edge of the paper
    ctx.setTransform(...m); ctx.drawImage(look(p.cv, p.tone < 1 ? "#4a433b" : "#211d1a"), 0, 0);
  }
  ctx.setTransform(...base);
  if (!T.light && !trying) {
    for (const n of T.pins) {
      const [u, v] = pinAt(n); ctx.beginPath(); ctx.arc(u, v, 6 * px, 0, 7); ctx.fillStyle = "#f7d79a"; ctx.fill(); ctx.lineWidth = 1.5 * px; ctx.strokeStyle = "#6b4408"; ctx.stroke();
      ctx.beginPath(); ctx.arc(u, v, 1.6 * px, 0, 7); ctx.fillStyle = "#6b4408"; ctx.fill();
    }
    const bodies = new Set(T.pins.map(n => bodyOf(n.a)));
    for (const b of bodies) {            // where the whole puppet is held
      const [u, v] = heartOf(b); ctx.save(); ctx.translate(u, v); ctx.rotate(Math.PI / 4); ctx.fillStyle = "#e8562e"; ctx.strokeStyle = "#fff3df"; ctx.lineWidth = 1.5 * px; ctx.beginPath(); ctx.rect(-5 * px, -5 * px, 10 * px, 10 * px); ctx.fill(); ctx.stroke(); ctx.restore();
    }
    const h = knob(); if (h) { ctx.strokeStyle = "#a85c00"; ctx.lineWidth = 1.5 * px; ctx.beginPath(); ctx.moveTo(...h.c); ctx.lineTo(...h.k); ctx.stroke(); ctx.beginPath(); ctx.arc(...h.k, 7 * px, 0, 7); ctx.fillStyle = "#fff3df"; ctx.fill(); ctx.stroke(); }
  }
  if (live?.pts) {
    const w = live.kind === "cut" ? 1.6 * px : T.size;
    ctx.lineCap = ctx.lineJoin = "round"; ctx.lineWidth = w; ctx.strokeStyle = live.kind === "cut" ? "#d42a12" : live.kind === "ink" ? "#211d1a" : "rgba(222,209,184,.92)";
    if (live.kind === "cut") { ctx.setLineDash([7 * px, 5 * px]); }
    trace(ctx, live.pts, false); ctx.stroke(); ctx.setLineDash([]);
    if (live.kind === "cut" && live.pts.length > 6) { ctx.beginPath(); ctx.arc(...live.pts[0], 5 * px, 0, 7); ctx.fillStyle = closes(live.pts) ? "#d42a12" : "rgba(212,42,18,.3)"; ctx.fill(); }
  } else if (live?.box) { ctx.strokeStyle = "#a85c00"; ctx.lineWidth = px; ctx.setLineDash([5 * px, 4 * px]); const [a, b] = live.box; ctx.strokeRect(Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.abs(a[0] - b[0]), Math.abs(a[1] - b[1])); ctx.setLineDash([]); }
  if (live?.hover && (T.tool === "ink" || T.tool === "scrape")) { ctx.beginPath(); ctx.arc(...live.hover, T.size / 2, 0, 7); ctx.lineWidth = px; ctx.strokeStyle = "#8a4a00"; ctx.stroke(); }
}
function trace(g, pts, close) {          // a hand's line, rounded through its points
  g.beginPath(); g.moveTo(...pts[0]);
  if (pts.length === 1) g.lineTo(pts[0][0] + .01, pts[0][1]);
  for (let i = 1; i < pts.length - 1; i++) g.quadraticCurveTo(...pts[i], (pts[i][0] + pts[i + 1][0]) / 2, (pts[i][1] + pts[i + 1][1]) / 2);
  if (pts.length > 1) g.lineTo(...pts[pts.length - 1]); if (close) g.closePath();
}
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const lengthOf = pts => pts.reduce((s, p, i) => i ? s + dist(p, pts[i - 1]) : 0, 0);
const closes = pts => dist(pts[0], pts[pts.length - 1]) < 16 / T.view.z && lengthOf(pts) > 50 / T.view.z;
function knob() {                        // the handle that turns what is in hand
  if (T.tool !== "hand" || T.sel.size !== 1 || live?.drag) return null;
  const p = get([...T.sel][0]); if (!p) return null;
  const n = hang(p.id), c = n ? pinAt(n) : linked(p.id).length ? heartOf(p.id) : centre(p), b = boxOf([p]);
  return {c, k: [c[0], b[1] - 30 / T.view.z], p};
}

/* ------------------------------------------------------------------ scissors */
const TAB = [12, 90];                    // smallest and largest round of paper left at a hinge, in table pixels
function flood(a, w, h, thr) {           // connected paper: label per pixel (0 = none), and size + one pixel of each
  const lab = new Int32Array(w * h), info = [null], st = new Int32Array(w * h);
  for (let s = 0; s < a.length; s++) {
    if (a[s] <= thr || lab[s]) continue;
    const id = info.length; let n = 0, q = 0; st[q++] = s; lab[s] = id;
    while (q) { const i = st[--q], x = i % w; n++;
      if (x > 0 && a[i - 1] > thr && !lab[i - 1]) { lab[i - 1] = id; st[q++] = i - 1; }
      if (x < w - 1 && a[i + 1] > thr && !lab[i + 1]) { lab[i + 1] = id; st[q++] = i + 1; }
      if (i >= w && a[i - w] > thr && !lab[i - w]) { lab[i - w] = id; st[q++] = i - w; }
      if (i < a.length - w && a[i + w] > thr && !lab[i + w]) { lab[i + w] = id; st[q++] = i + w; } }
    info.push({n, at: s});
  }
  return {lab, info};
}
function cut(pts) {
  const closed = closes(pts), votes = new Map();
  for (const w of pts) { const p = under(w)[0]; if (p) votes.set(p.id, (votes.get(p.id) || 0) + 1); }
  const inHand = T.sel.size === 1 && votes.size && pts.some(w => covers(get([...T.sel][0]), w)) ? get([...T.sel][0]) : null;
  const p = inHand || get([...votes].sort((a, b) => b[1] - a[1])[0]?.[0]);
  if (!p) {                              // bare table: the shape comes out of a fresh sheet of card
    if (lengthOf(pts) < 40 / T.view.z || pts.length < 4) return;
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity; for (const [x, y] of pts) { x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y); }
    x0 = Math.floor(x0) - 2; y0 = Math.floor(y0) - 2;
    const cv = canvas(x1 - x0 + 3, y1 - y0 + 3), g = cv.getContext("2d"); g.translate(-x0, -y0); trace(g, pts, true); g.fill();
    keep(); const n = piece(cv, move(x0, y0)); T.pieces = [...T.pieces, n]; T.sel = new Set([n.id]); return changed();
  }
  const {cv} = p, w = cv.width, h = cv.height, L = pts.map(q => at(inv(p.m), q)), s = scaleOf(p.m);
  const c2 = canvas(w, h), g = c2.getContext("2d"); g.drawImage(cv, 0, 0);
  g.globalCompositeOperation = "destination-out"; g.lineWidth = 2.8; g.lineCap = "round"; g.lineJoin = "round"; trace(g, L, closed); g.stroke();
  const A = alphaOf(cv), B = flood(A, w, h, 40), C = flood(alphaOf(c2), w, h, 40), sides = [];   // sides: sets of labels in C, one per new piece
  if (closed) {
    trace(g, L, true); const inside = new Set(), outside = new Set();
    C.info.forEach((c, k) => { if (k) (g.isPointInPath(c.at % w + .5, Math.floor(c.at / w) + .5) ? inside : outside).add(k); });
    if (inside.size && outside.size) sides.push(outside, inside);
  } else {
    const from = new Map(), loose = [];
    C.info.forEach((c, k) => { if (k) { const b = B.lab[c.at]; from.set(b, [...(from.get(b) || []), k]); } });
    for (const ks of from.values()) {
      const big = ks.filter(k => C.info[k].n > 40);
      if (big.length > 1) { const main = big.sort((a, b) => C.info[b].n - C.info[a].n)[0]; for (const k of big) sides.push(new Set(k === main ? [k, ...ks.filter(q => !big.includes(q))] : [k])); } else loose.push(...ks);
    }
    if (sides.length) { const main = sides.sort((a, b) => Math.max(...[...b].map(k => C.info[k].n)) - Math.max(...[...a].map(k => C.info[k].n)))[0]; loose.forEach(k => main.add(k)); }
  }
  if (sides.length < 2) return toast(closed ? "Nothing came loose" : "The cut has to go all the way through the paper");
  let hinge = null;                      // where the blades crossed the paper (the longest crossing): the pin, and a round of paper about it
  if (T.tab && sides.length === 2) {
    const runs = [[]], line = closed ? [...L, L[0]] : L;
    for (let i = 1; i < line.length; i++) for (let k = 0; k < 8; k++) {
      const x = line[i - 1][0] + (line[i][0] - line[i - 1][0]) * k / 8, y = line[i - 1][1] + (line[i][1] - line[i - 1][1]) * k / 8, X = Math.floor(x), Y = Math.floor(y);
      if (X >= 0 && Y >= 0 && X < w && Y < h && A[Y * w + X] > 40) runs[runs.length - 1].push([x, y]); else if (runs[runs.length - 1].length) runs.push([]);
    }
    const run = runs.sort((a, b) => lengthOf(b) - lengthOf(a))[0];
    if (run.length) { const p = run[run.length >> 1], far = Math.max(dist(p, run[0]), dist(p, run[run.length - 1])); hinge = {p, r: Math.max(TAB[0] / s, Math.min(TAB[1] / s, far))}; }
  }
  const ring = [[0, 0]]; for (let k = 0; k < 8; k++) ring.push([1.6 * Math.cos(k * Math.PI / 4), 1.6 * Math.sin(k * Math.PI / 4)]);
  const made = sides.map(set => {
    const m = canvas(w, h), mg = m.getContext("2d"), im = mg.createImageData(w, h); let n = 0, sx = 0, sy = 0;
    for (let i = 0; i < C.lab.length; i++) if (set.has(C.lab[i])) { im.data[i * 4 + 3] = 255; n++; sx += i % w; sy += Math.floor(i / w); }
    mg.putImageData(im, 0, 0);
    const out = canvas(w, h), og = out.getContext("2d"); for (const [dx, dy] of ring) og.drawImage(m, dx, dy);   // grown back over the cut
    if (hinge) { og.beginPath(); og.arc(...hinge.p, hinge.r, 0, 7); og.fill(); }                             // a round that turns in place on the pin
    og.globalCompositeOperation = "source-in"; og.drawImage(cv, 0, 0);
    return {cv: out, n, set, c: [sx / n, sy / n]};
  }).sort((a, b) => b.n - a.n);
  const home = ([x, y]) => { const l = C.lab[Math.floor(y) * w + Math.floor(x)]; const i = made.findIndex(q => l && q.set.has(l)); if (i >= 0) return i; return made.map((q, k) => [dist(q.c, [x, y]), k]).sort((a, b) => a[0] - b[0])[0][1]; };
  keep();
  const ids = made.map((_, i) => i ? nid() : p.id), out = [];
  const names = made.map((_, i) => i ? null : p.name);
  T.pins = T.pins.map(n => n.a === p.id ? {...n, a: ids[home(n.pa)]} : n.b === p.id ? {...n, b: ids[home(n.pb)]} : n);
  if (T.heart?.id === p.id) T.heart = {...T.heart, id: ids[home(T.heart.p)]};
  const at0 = T.pieces.findIndex(q => q.id === p.id), rest = T.pieces.filter(q => q.id !== p.id);
  if (hinge) T.pins = [...T.pins, {id: nid(), a: ids[0], b: ids[1], pa: hinge.p, pb: hinge.p}];
  made.forEach((q, i) => { const n = repaper({...p, id: ids[i], name: names[i] ?? "", tip: null, area: null}, q.cv, 0, 0); if (n) out.push(n); });
  T.pieces = [...rest.slice(0, at0), ...out, ...rest.slice(at0)];
  for (const n of out) if (!n.name) n.name = freeName("piece", n.id);
  T.sel = new Set([out[out.length - 1].id]); changed();
  toast(hinge ? "Cut, and pinned where the blades crossed: push it to swing it" : `Cut into ${out.length}`);
}

/* ------------------------------------------------------------------ brush and scraper */
function stroke(kind, pts, wide) {
  const s0 = [...T.sel], own = s0.length === 1 ? get(s0[0]) : null;
  const p = kind === "ink" ? own : (own && pts.some(w => covers(own, w)) ? own : pts.map(w => under(w)[0]).find(Boolean));
  if (kind === "scrape" && !p) return toast("There is no paper here to scrape");
  const pad = wide / 2 + 2, xs = pts.map(q => q[0]), ys = pts.map(q => q[1]), box = [Math.min(...xs) - pad, Math.min(...ys) - pad, Math.max(...xs) + pad, Math.max(...ys) + pad];
  const run = g => { g.lineCap = g.lineJoin = "round"; g.lineWidth = wide; trace(g, pts, false); g.stroke(); };
  keep();
  if (!p) {
    const x = Math.floor(box[0]), y = Math.floor(box[1]), cv = canvas(box[2] - x + 1, box[3] - y + 1), g = cv.getContext("2d"); g.translate(-x, -y); run(g);
    const n = piece(cv, move(x, y)); T.pieces = [...T.pieces, n]; T.sel = new Set([n.id]); return changed();
  }
  let x0 = 0, y0 = 0, x1 = p.cv.width, y1 = p.cv.height; const im = inv(p.m);
  if (kind === "ink") for (const c of [[box[0], box[1]], [box[2], box[1]], [box[0], box[3]], [box[2], box[3]]]) { const [x, y] = at(im, c); x0 = Math.min(x0, Math.floor(x)); y0 = Math.min(y0, Math.floor(y)); x1 = Math.max(x1, Math.ceil(x)); y1 = Math.max(y1, Math.ceil(y)); }
  const cv = canvas(x1 - x0, y1 - y0), g = cv.getContext("2d"); g.drawImage(p.cv, -x0, -y0);
  g.setTransform(...mul(move(-x0, -y0), im)); if (kind === "scrape") g.globalCompositeOperation = "destination-out"; run(g);
  const n = repaper(p, cv, x0, y0); if (n) { put(n); T.sel = new Set([n.id]); } else takeOff(new Set([p.id]));
  changed();
}

/* ------------------------------------------------------------------ glue, pins, and the rest of the hand's work */
function takeOff(ids) { T.pieces = T.pieces.filter(p => !ids.has(p.id)); T.pins = T.pins.filter(n => !ids.has(n.a) && !ids.has(n.b)); if (ids.has(T.body)) T.body = null; if (ids.has(T.heart?.id)) T.heart = null; }
function glue() {
  const ps = T.pieces.filter(p => T.sel.has(p.id)); if (ps.length < 2) return toast("Pick two or more pieces first (shift-click), then glue");
  keep();
  const [x0, y0, x1, y1] = boxOf(ps).map((v, i) => i < 2 ? Math.floor(v) : Math.ceil(v)), cv = canvas(x1 - x0, y1 - y0), g = cv.getContext("2d");
  for (const p of ps) { g.setTransform(...mul(move(-x0, -y0), p.m)); g.globalAlpha = p.tone; g.drawImage(p.cv, 0, 0); }
  const keepP = ps.slice().sort((a, b) => areaOf(b) - areaOf(a))[0], ids = new Set(ps.map(p => p.id)), seen = new Set(), M = Object.fromEntries(ps.map(p => [p.id, p.m]));
  const heart = ids.has(T.heart?.id) ? at(M[T.heart.id], T.heart.p) : null, body = ids.has(T.body);
  const world = (id, q) => { const [x, y] = at(M[id], q); return [x - x0, y - y0]; };
  T.pins = T.pins.flatMap(n => {
    const a = ids.has(n.a), b = ids.has(n.b); if (a && b) return []; if (!a && !b) return [n];
    const other = a ? n.b : n.a; if (seen.has(other)) return []; seen.add(other);
    return [a ? {...n, a: keepP.id, pa: world(n.a, n.pa)} : {...n, b: keepP.id, pb: world(n.b, n.pb)}];
  });
  const top = T.pieces.indexOf(ps[ps.length - 1]), n = {...keepP, cv, m: move(x0, y0), tone: 1, tip: null, area: null};
  T.pieces = T.pieces.flatMap((p, i) => i === top ? [n] : ids.has(p.id) ? [] : [p]);
  if (heart) T.heart = {id: n.id, p: [heart[0] - x0, heart[1] - y0]}; if (body) T.body = n.id;
  // two glued pieces may both have led to the same limb by different ways: keep the pins a tree
  const ok = []; for (const q of T.pins) { const all = T.pins; T.pins = ok; const loop = reach(q.a).has(q.b); T.pins = all; if (!loop) ok.push(q); } T.pins = ok;
  put(repaper(n, cv, 0, 0)); T.sel = new Set([n.id]); changed(); toast("Glued into one piece");
}
function pin(w) {
  const near = T.pins.find(n => dist(pinAt(n), w) < 11 / T.view.z);
  if (near) { keep(); T.pins = T.pins.filter(n => n !== near); changed(); return toast("Pin pulled out"); }
  const st = under(w);
  for (let i = 0; i < st.length - 1; i++) for (let k = i + 1; k < st.length; k++) if (!reach(st[i].id).has(st[k].id)) {
    keep(); const [a, b] = [st[k], st[i]]; T.pins = [...T.pins, {id: nid(), a: a.id, b: b.id, pa: at(inv(a.m), w), pb: at(inv(b.m), w)}]; changed(); return toast("Pinned: push either piece with the hand");
  }
  if (st.length && linked(st[0].id).length && bodyOf(st[0].id) === st[0].id) { keep(); T.body = st[0].id; T.heart = {id: st[0].id, p: at(inv(st[0].m), w)}; changed(); return toast("The whole puppet is now held from here"); }
  toast(st.length > 1 ? "These pieces already hang together" : "Lay two pieces so they overlap, then pin through both");
}
function handled() { const ids = new Set(); for (const id of T.sel) for (const o of swings(id)) ids.add(o); return ids; }
function pivotOfSel() { const ids = [...T.sel], n = ids.length === 1 && hang(ids[0]); if (n) return pinAt(n); const b = boxOf(ids.map(get)); return [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]; }
function flip() { if (!T.sel.size) return; keep(); applyTo(handled(), about(pivotOfSel(), [-1, 0, 0, 1, 0, 0])); changed(); }
function resize(f) { if (!T.sel.size) return; keep(); applyTo(handled(), about(pivotOfSel(), [f, 0, 0, f, 0, 0])); changed(); }
function rotate(a) { if (!T.sel.size) return; keep(); applyTo(handled(), about(pivotOfSel(), turn(a))); changed(); }
function bin() { if (!T.sel.size) return; keep(); takeOff(new Set(T.sel)); T.sel.clear(); changed(); }
function twice() {
  if (!T.sel.size) return; keep(); const map = new Map(), out = [];
  for (const p of T.pieces) if (T.sel.has(p.id)) { const q = {...p, id: nid(), name: "", m: mul(move(40, 40), p.m)}; map.set(p.id, q.id); out.push([q, p.name]); }
  for (const [q, n] of out) { T.pieces = [...T.pieces, q]; q.name = freeName(n, q.id); }
  T.pins = [...T.pins, ...T.pins.filter(n => map.has(n.a) && map.has(n.b)).map(n => ({...n, id: nid(), a: map.get(n.a), b: map.get(n.b)}))];
  T.sel = new Set(map.values()); changed();
}
function order(d) {
  if (!T.sel.size) return; keep(); const a = T.pieces.slice(), idx = a.map((p, i) => i).filter(i => T.sel.has(a[i].id)); if (d > 0) idx.reverse();
  for (const i of idx) { const j = i + d; if (j < 0 || j >= a.length || T.sel.has(a[j].id)) continue; [a[i], a[j]] = [a[j], a[i]]; } T.pieces = a; changed();
}

/* ------------------------------------------------------------------ pointer */
let space = false;
cvs.addEventListener("pointerdown", e => {
  if (T.busy) return; if (trying) stopTry();
  document.activeElement?.blur?.(); e.preventDefault(); cvs.setPointerCapture(e.pointerId);
  const w = toWorld(e), c0 = [e.clientX, e.clientY], v0 = {...T.view};
  const follow = (mv, up) => {
    const m = ev => { mv(toWorld(ev), ev); draw(); };
    const done = ev => { cvs.removeEventListener("pointermove", m); cvs.removeEventListener("pointerup", done); cvs.removeEventListener("pointercancel", done); live = null; if (up) up(ev, ev.type === "pointercancel"); draw(); };
    cvs.addEventListener("pointermove", m); cvs.addEventListener("pointerup", done); cvs.addEventListener("pointercancel", done);
  };
  const pan = click => { let moved = false; live = {drag: true}; follow((_, ev) => { const d = [ev.clientX - c0[0], ev.clientY - c0[1]]; if (Math.hypot(...d) > 3) moved = true; if (moved) T.view = {...v0, x: v0.x - d[0] / v0.z, y: v0.y - d[1] / v0.z}; }, () => { if (!moved && click) click(); }); };
  if (space || e.button === 1) return pan();
  if (e.button) return;
  if (T.tool === "cut" || T.tool === "ink" || T.tool === "scrape") {
    const kind = T.tool, pts = [w]; let anchor = null; live = {kind, pts};
    return follow((q, ev) => {
      if (ev.shiftKey) { anchor ??= pts.length; pts.length = anchor; pts.push(q); return; }          // shift: along a ruler
      anchor = null; for (const c of ev.getCoalescedEvents?.() ?? []) { const cw = toWorld(c); if (dist(cw, pts[pts.length - 1]) * T.view.z > 2) pts.push(cw); }
      if (dist(q, pts[pts.length - 1]) * T.view.z > 2) pts.push(q);
    }, (_, off) => { if (off) return; if (kind === "cut") cut(pts); else stroke(kind, pts, T.size); });
  }
  if (T.tool === "pin") return pin(w);
  const k = knob();
  const swing = (c, ids) => {            // turn a set of pieces about a point, following the hand
    const from = new Map(T.pieces.map(p => [p.id, p])), before = snap(), a0 = Math.atan2(w[1] - c[1], w[0] - c[0]); let moved = false; live = {drag: true};
    follow(q => { moved = true; let a = Math.atan2(q[1] - c[1], q[0] - c[0]) - a0; applyTo(ids, about(c, turn(a)), from); }, () => settle(moved, before));
  };
  const settle = (moved, before) => { if (moved) { undoS.push(before); redoS = []; changed(); } };
  if (k && dist(k.k, w) < 13 / T.view.z) return swing(k.c, swings(k.p.id));
  const hit = under(w)[0];
  if (!hit) {
    if (!e.shiftKey) return pan(() => { T.sel.clear(); changed(); });
    const box = [w, w]; live = {box};
    return follow(q => { box[1] = q; }, () => { const [a, b] = box, r = [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])]; for (const p of T.pieces) { const c = centre(p); if (c[0] > r[0] && c[0] < r[2] && c[1] > r[1] && c[1] < r[3]) T.sel.add(p.id); } changed(); });
  }
  if (e.shiftKey) { if (T.sel.has(hit.id)) T.sel.delete(hit.id); else T.sel.add(hit.id); return changed(); }
  if (!T.sel.has(hit.id)) { T.sel = new Set([hit.id]); drawHand(); }
  const n = hang(hit.id);
  if (n && T.sel.size === 1 && !e.altKey) return swing(pinAt(n), swings(hit.id));       // a pinned piece can only swing
  const only = e.altKey, ids = only ? new Set(T.sel) : new Set([...T.sel].flatMap(id => [...reach(id)]));
  const from = new Map(T.pieces.map(p => [p.id, p])), before = snap(), held = T.pins.map(p => [p, pinAt(p)]); let moved = false; live = {drag: true};
  follow((q) => {
    if (dist(q, w) * T.view.z > 2) moved = true; if (!moved) return; applyTo(ids, move(q[0] - w[0], q[1] - w[1]), from);
    if (only) T.pins = held.map(([p, c]) => ({...p, pa: at(inv(get(p.a).m), c), pb: at(inv(get(p.b).m), c)}));     // alt: slide the paper under its pins
  }, () => settle(moved, before));
});
cvs.addEventListener("pointermove", e => { if (live && !live.hover) return; live = {hover: toWorld(e)}; if (T.tool === "ink" || T.tool === "scrape") draw(); });
cvs.addEventListener("pointerleave", () => { if (live?.hover) { live = null; draw(); } });
cvs.addEventListener("wheel", e => {
  e.preventDefault(); const w = toWorld(e), v = T.view;
  if (e.ctrlKey || e.metaKey) zoomTo(v.z * Math.exp(-e.deltaY * (e.ctrlKey ? .012 : .004)), w); else { v.x += e.deltaX / v.z; v.y += e.deltaY / v.z; draw(); }
}, {passive: false});
function zoomTo(z, w = [T.view.x, T.view.y]) { const v = T.view; z = Math.max(.08, Math.min(6, z)); v.x = w[0] - (w[0] - v.x) * v.z / z; v.y = w[1] - (w[1] - v.y) * v.z / z; v.z = z; draw(); }
function fit() {
  const b = T.pieces.length ? boxOf(T.pieces) : [0, 0, 1100, 900], W = cvs.clientWidth, H = cvs.clientHeight;
  T.view = {x: (b[0] + b[2]) / 2, y: (b[1] + b[3]) / 2, z: Math.max(.08, Math.min(1.5, (W - 180) / (b[2] - b[0]), (H - 150) / (b[3] - b[1])))}; draw();
}
$("#zin").onclick = () => zoomTo(T.view.z * 1.4); $("#zout").onclick = () => zoomTo(T.view.z / 1.4); $("#zfit").onclick = fit;
new ResizeObserver(draw).observe(cvs);

/* ------------------------------------------------------------------ tools */
const TIPS = {hand: "Push pieces around; pinned ones swing. Alt slides a piece under its pins.",
  pin: "Click where two pieces overlap. Click a pin to pull it out."};
function setTool(t) {
  if (t === "glue") return glue(); T.tool = t; cvs.style.cursor = {hand: "grab", pin: "pointer"}[t] || "crosshair";
  document.querySelectorAll("#tools button").forEach(b => b.classList.toggle("on", b.dataset.t === t));
  const o = $("#opts");
  if (t === "cut") { o.innerHTML = `<label title="Both sides keep a little paper past the cut, so the joint has no gap when it bends"><input type="checkbox" id="tab"${T.tab ? " checked" : ""}> Leave a tab and pin it</label><span class="tip">Cut across a piece or around a shape. Shift: straight.</span>`; $("#tab").onchange = e => { T.tab = e.target.checked; e.target.blur(); }; }
  else if (t === "ink" || t === "scrape") { o.innerHTML = `<label>Width <input type="range" id="bw" min="2" max="140" value="${T.size}"></label><span class="tip">${t === "ink" ? (T.sel.size === 1 ? "Adds to the piece in hand. Esc first to start a new piece." : "Starts a new piece of paper.") : "Takes paper away."}</span>`; $("#bw").oninput = e => { T.size = +e.target.value; draw(); }; $("#bw").onchange = e => e.target.blur(); }
  else o.innerHTML = `<span class="tip" title="${esc(TIPS[t])}">${TIPS[t]}</span>`;
  draw();
}
$("#tools").onclick = e => { const b = e.target.closest("button"); if (b) setTool(b.dataset.t); };

/* ------------------------------------------------------------------ what is in hand */
const ROLES = {"Walks (seen from the side)": ["torso", "head", "arm", "hand", "thigh_f", "shin_f", "thigh_b", "shin_b"],
               "Dances (seen from the front)": ["torso", "head", "upper_l", "fore_l", "upper_r", "fore_r", "thigh_l", "shin_l", "thigh_r", "shin_r"], "Flies": ["body", "wing_f", "wing_b"]};
function drawHand() {
  $("#undo").disabled = !undoS.length; $("#redo").disabled = !redoS.length; $("#save").disabled = !T.pieces.length; $("#clear").disabled = !T.pieces.length && !T.guide;
  const el = $("#hand"), ids = [...T.sel];
  if (T.tool === "ink") setTool("ink");
  if (!ids.length) {
    const list = [...T.pieces].reverse().map(p => { const n = T.pins.length && linked(p.id).length; return `<li><button data-p="${p.id}">${esc(p.name)}<span>${!n ? "loose" : hang(p.id) ? "pinned" : "body"}</span></button></li>`; }).join("");
    el.innerHTML = T.pieces.length ? `<h2>On the table</h2><p>Top piece first.</p><ul class="list">${list}</ul>${T.guide ? `<div class="row" style="margin-top:14px"><button class="btn" id="noguide">Remove tracing guide</button></div>` : ""}` :
      `<h2>An empty table</h2><p><b>Cut</b> a shape on the bare table: it comes out of a fresh sheet of black card.</p><p><b>Drag</b> parts and papers here from the drawers, or bring in a picture and cut it out.</p><p><b>Cut</b> across a figure to make a joint. The scissors leave a tab on both sides and put the pin in.</p><p><b>Push</b> the pieces to see how it moves, then keep it: it joins the puppets in the studio.</p>${T.guide ? `<div class="row"><button class="btn" id="noguide">Remove tracing guide</button></div>` : ""}`;
    el.querySelectorAll("[data-p]").forEach(b => b.onclick = () => { T.sel = new Set([b.dataset.p]); draw(); drawHand(); });
    if ($("#noguide")) $("#noguide").onclick = () => { keep(); T.guide = null; changed(); };
    return;
  }
  const one = ids.length === 1 ? get(ids[0]) : null, isBody = one && linked(one.id).length && !hang(one.id);
  const used = new Set(T.pieces.filter(p => p !== one).map(p => p.name));
  el.innerHTML = `<h2>${one ? "In hand" : ids.length + " pieces"}</h2>` + (one ? `<input type="text" id="pname" value="${esc(one.name)}" aria-label="Name of this piece" spellcheck="false">
    <p style="margin-top:8px">${isBody ? "The body: everything hangs from it." : hang(one.id) ? "Swings on its pin." : "Loose: nothing is pinned to it."}</p>
    ${linked(one.id).length && !isBody ? `<div class="row"><button class="btn" id="asbody">Make this the body</button></div>` : ""}` : "") + `
    <div class="row"><button class="btn" id="flip">Turn over <kbd>F</kbd></button><button class="btn" id="twice">Copy <kbd>⌘D</kbd></button>
      <button class="btn" id="up" title="Bring forward (])">Up</button><button class="btn" id="down" title="Send back ([)">Down</button>
      <button class="btn" id="big" title="10% bigger, as on a photocopier">Bigger</button><button class="btn" id="small" title="10% smaller">Smaller</button>
      ${ids.length > 1 ? `<button class="btn" id="glue">Glue <kbd>G</kbd></button>` : ""}<button class="btn" id="bin">Take off</button></div>
    <div class="sec">Paper</div><div class="row">${[[1, "Card"], [.7, "Thick tissue"], [.4, "Tissue"]].map(([v, n]) => `<button class="chip${ids.every(i => get(i).tone === v) ? " on" : ""}" data-tone="${v}">${n}</button>`).join("")}</div>
    <div class="row"><button class="btn" id="stow">Put in the scraps drawer</button></div>` +
    (one ? `<div class="sec">Name it, and the studio knows how to move it</div>` + Object.entries(ROLES).map(([t, r]) => `<div class="sec" style="margin-top:10px">${t}</div><div class="row">${r.map(n => `<button class="chip${one.name === n ? " on" : ""}" data-role="${n}"${used.has(n) ? " disabled" : ""}>${n}</button>`).join("")}</div>`).join("") : "");
  const on = (id, f) => { const b = $("#" + id); if (b) b.onclick = f; };
  const named = v => { v = v.trim().toLowerCase().replace(/[^a-z0-9_]+/g, "_").replace(/^[^a-z]+/, "").slice(0, 40); if (!v || v === one.name) return drawHand(); if (used.has(v)) { toast(`Another piece is already called ${v}`); return drawHand(); } keep(); put({...get(one.id), name: v}); changed(); };
  if (one) { $("#pname").onkeydown = e => { e.stopPropagation(); if (e.key === "Enter") e.target.blur(); }; $("#pname").onchange = e => named(e.target.value); }
  el.querySelectorAll("[data-role]").forEach(b => b.onclick = () => named(b.dataset.role));
  el.querySelectorAll("[data-tone]").forEach(b => b.onclick = () => { keep(); T.pieces = T.pieces.map(p => T.sel.has(p.id) ? {...p, tone: +b.dataset.tone} : p); changed(); });
  on("asbody", () => { keep(); T.body = one.id; T.heart = null; changed(); }); on("flip", flip); on("twice", twice); on("up", () => order(1)); on("down", () => order(-1));
  on("big", () => resize(1.1)); on("small", () => resize(1 / 1.1)); on("glue", glue); on("bin", bin);
  on("stow", async () => {
    try { for (const id of ids) { const b = bake(get(id), move(0, 0)); await post("/api/scrap", {name: /^[a-z]/.test(get(id).name) ? get(id).name : "piece", img: b.cv.toDataURL("image/png")}); } await drawers(); toast(ids.length > 1 ? "Put in the scraps drawer" : `${get(ids[0])?.name ?? "It"} is in the scraps drawer`); }
    catch (e) { toast(e.message); }
  });
}

/* ------------------------------------------------------------------ keeping a puppet */
function bake(p, M) {                    // the piece as it lies, on a level sheet
  const m = mul(M, p.m), b = boxOf([{...p, m}]), x = Math.floor(b[0]), y = Math.floor(b[1]), cv = canvas(Math.ceil(b[2]) - x + 1, Math.ceil(b[3]) - y + 1), g = cv.getContext("2d");
  g.imageSmoothingQuality = "high"; g.globalAlpha = p.tone; g.setTransform(...mul(move(-x, -y), m)); g.drawImage(p.cv, 0, 0);
  return {cv, x, y};
}
function puppetIds() {                   // the pieces that make the puppet: those hanging together, the most of them
  if (T.body && get(T.body)) return reach(T.body);
  const left = new Set(T.pieces.map(p => p.id)); let best = null;
  while (left.size) { const c = reach([...left][0]); c.forEach(i => left.delete(i)); const s = [c.size, areaOf(get(bodyOf([...c][0])))]; if (!best || s[0] > best.s[0] || (s[0] === best.s[0] && s[1] > best.s[1])) best = {c, s}; }
  return best.c;
}
function specOf(ids) {
  const body = bodyOf([...ids][0]), ps = T.pieces.filter(p => ids.has(p.id)), b = boxOf(ps), M = move(20 - Math.floor(b[0]), 20 - Math.floor(b[1]));
  const joints = {}, parts = [], images = {};
  for (const p of ps) {
    const n = hang(p.id), k = bake(p, M), piv = at(M, n ? pinAt(n) : heartOf(body)); let tip = p.tip && at(M, at(p.m, p.tip));
    if (!tip || dist(tip, piv) < 5) { let far = -1; const a = alphaOf(k.cv), w = k.cv.width; for (let i = 0; i < a.length; i += 3) if (a[i] > 60) { const q = [i % w + k.x, Math.floor(i / w) + k.y], d = dist(q, piv); if (d > far) { far = d; tip = q; } } tip = [piv[0] + (tip[0] - piv[0]) * .85, piv[1] + (tip[1] - piv[1]) * .85]; }
    joints["pin_" + p.name] = piv; joints["tip_" + p.name] = tip; images[p.name] = png(k.cv);
    parts.push({name: p.name, parent: n ? get(n.a === p.id ? n.b : n.a).name : null, pivot: "pin_" + p.name, bone: ["pin_" + p.name, "tip_" + p.name], offset: [k.x, k.y]});
  }
  return {spec: {parts, joints, size: [Math.ceil(b[2] - b[0]) + 40, Math.ceil(b[3] - b[1]) + 40]}, images};
}
async function savePuppet() {
  if (T.busy) return;
  if (trying) stopTry();
  const name = $("#name").value.trim().toLowerCase().replace(/[^a-z0-9_]+/g, "_").replace(/^[^a-z]+/, "").replace(/_+$/, "");
  if (!name) { $("#name").focus(); return toast("Give the puppet a name first"); }
  $("#name").value = name; const ids = puppetIds(), loose = T.pieces.length - ids.size;
  T.busy = true; $("#save").disabled = true;
  try {
    const body = {name, ...specOf(ids)}; let r = await post("/api/puppet", body);
    if (r.taken) { if (!confirm(`Replace your puppet ${name}? The old one goes to the library's trash folder.`)) return; r = await post("/api/puppet", {...body, over: true}); }
    await drawers(); toast(`${esc(r.name)} is kept${loose ? `. ${loose} loose piece${loose > 1 ? "s" : ""} stayed behind on the table` : ""}. <a href="${$("#back").href}">Put it on the stage</a>`, true);
  } catch (e) { toast(e.message); } finally { T.busy = false; $("#save").disabled = false; }
}
$("#save").onclick = savePuppet;
$("#name").onkeydown = e => { e.stopPropagation(); if (e.key === "Enter") savePuppet(); };
$("#name").onchange = () => changed();

/* try it out: the studio's own gaits, on twos, on the pieces as they are pinned */
function tryOut() {
  if (trying) return stopTry(); if (!T.pieces.length) return;
  const ids = puppetIds(), body = bodyOf([...ids][0]), names = new Set([...ids].map(i => get(i).name));
  const gait = names.has("wing_f") || names.has("wing_b") ? "flap" : names.has("thigh_l") || names.has("thigh_r") ? "hop" : names.has("thigh_f") || names.has("thigh_b") ? "profile" : null;
  if (!gait) return toast("Name the pieces first: thigh_f and thigh_b to walk, thigh_l and thigh_r to dance, wing_f and wing_b to fly");
  clearTimeout(saveT); trying = {rest: T.pieces, k: 0}; $("#walk").classList.add("on"); $("#walk").textContent = "Stop";
  const kids = id => linked(id).filter(n => n !== hang(id)).map(n => n.a === id ? n.b : n.a), up = [body]; for (const i of up) up.push(...kids(i).filter(k => !up.includes(k)));
  trying.t = setInterval(() => {
    const k = ++trying.k, p = {x: 0, y: 0, face: 1, a: {}}; T.pieces = trying.rest; stepPose(p, gait, 7 * 480, 0, k % 480, 481);
    for (const id of up) { const a = p.a[get(id).name]; if (a && id !== body) applyTo(swings(id), about(pinAt(hang(id)), turn(a))); }
    applyTo(ids, move(0, p.y * 2)); draw();
  }, 1000 / 12);
}
function stopTry() { clearInterval(trying.t); T.pieces = trying.rest; trying = null; $("#walk").classList.remove("on"); $("#walk").textContent = "Try it out"; draw(); }
$("#walk").onclick = tryOut;

/* ------------------------------------------------------------------ the drawers */
const KINDS = [["all", "All"], ["puppet", "Puppets"], ["part", "Parts"], ["paper", "Papers"], ["scrap", "Scraps"]];
const artURL = (a, h) => a.kind === "puppet" ? `/api/thumb?puppet=${a.name}&v=${a.rev}` : `/api/asset?path=${encodeURIComponent(a.path)}&v=${a.rev}${h ? "&h=" + h : ""}`;
async function drawers() { T.assets = (await fetch("/api/assets").then(r => r.json())).assets; drawDrawers(); }
function drawDrawers() {
  $("#tabs").innerHTML = KINDS.map(([k, n]) => `<button data-k="${k}" class="${T.drawer === k ? "on" : ""}">${n}</button>`).join("");
  $("#tabs").querySelectorAll("button").forEach(b => b.onclick = () => { T.drawer = b.dataset.k; $("#grid").scrollTop = 0; drawDrawers(); });
  const words = T.find.toLowerCase().split(/[\s_]+/).filter(Boolean), hay = a => `${a.kind} ${a.group} ${a.name}`.toLowerCase();
  const list = T.assets.map((a, i) => ({...a, i})).filter(a => (T.drawer === "all" || a.kind === T.drawer) && words.every(w => hay(a).includes(w)));
  const groups = new Map(); for (const k of ["scrap", "puppet", "part", "paper"]) for (const a of list) if (a.kind === k) { const g = k === "scrap" ? "Scraps" : k === "puppet" ? "Puppets" : k === "part" ? `${a.group}, in parts` : `${a.group} papers`; groups.set(g, [...(groups.get(g) || []), a]); }
  $("#grid").innerHTML = [...groups].map(([g, as]) => `<h6>${esc(g.replace(/_/g, " "))}</h6><div class="cards">${as.map(a => `<div class="card ${a.kind}" data-i="${a.i}" tabindex="0" role="button" aria-label="${esc(`${a.group} ${a.name}`.trim().replace(/_/g, " "))}" title="${a.kind === "puppet" ? "Lay it out, pins and all" : "Drag it onto the table"}"><div class="pic"><img loading="lazy" alt="" src="${artURL(a, 150)}"></div><div class="nm">${esc(a.name.replace(/_/g, " "))}</div>${a.kind === "scrap" ? `<div class="acts"><button data-act="name" title="Rename" aria-label="Rename">✎</button><button data-act="bin" title="Throw away" aria-label="Throw away">×</button></div>` : ""}</div>`).join("")}</div>`).join("") ||
    `<div class="none">${words.length ? "Nothing here by that name." : "This drawer is empty. Pick a piece on the table and put it in the scraps drawer to use it again."}</div>`;
}
$("#find").oninput = e => { T.find = e.target.value; drawDrawers(); }; $("#find").onkeydown = e => e.stopPropagation();
$("#grid").addEventListener("keydown", e => { const c = e.target.closest(".card"); if (c && e.target === c && e.key === "Enter") { e.preventDefault(); e.stopPropagation(); lay(T.assets[+c.dataset.i]); } });
$("#grid").addEventListener("click", async e => {
  const act = e.target.dataset.act; if (!act) return; const a = T.assets[+e.target.closest(".card").dataset.i];
  try {
    if (act === "bin") { if (!confirm(`Throw ${a.name} away? It goes to the library's trash folder.`)) return; await post("/api/scrap_bin", {name: a.name}); }
    else {
      const nm = e.target.closest(".card").querySelector(".nm"); nm.innerHTML = `<input type="text" value="${esc(a.name)}" aria-label="New name" style="width:100%;padding:2px 6px;font-size:10px">`;
      const box = nm.firstChild; let done = false; box.focus(); box.select();
      const end = async ok => { if (done) return; done = true; const to = box.value.trim().toLowerCase().replace(/[^a-z0-9_]+/g, "_"); try { if (ok && to && to !== a.name) await post("/api/scrap_name", {name: a.name, to}); } catch (err) { toast(err.message); } await drawers(); };
      box.onkeydown = ev => { ev.stopPropagation(); if (ev.key === "Enter") end(true); if (ev.key === "Escape") end(false); }; box.onblur = () => end(true);
      return;
    }
    await drawers();
  } catch (err) { toast(err.message); }
});
$("#grid").addEventListener("pointerdown", e => {
  const c = e.target.closest(".card"); if (!c || e.button || e.target.dataset.act || e.target.matches("input")) return;
  const a = T.assets[+c.dataset.i], s = [e.clientX, e.clientY]; let ghost = null; e.preventDefault(); c.focus({preventScroll: true});
  const mv = ev => { if (!ghost && Math.hypot(ev.clientX - s[0], ev.clientY - s[1]) > 5) { ghost = c.querySelector("img").cloneNode(); ghost.className = "ghost"; ghost.style.maxHeight = "180px"; document.body.append(ghost); } if (ghost) { ghost.style.left = ev.clientX + "px"; ghost.style.top = ev.clientY + "px"; } };
  const up = ev => { removeEventListener("pointermove", mv); removeEventListener("pointerup", up); removeEventListener("pointercancel", up); ghost?.remove(); if (ev.type === "pointercancel") return;
    const r = cvs.getBoundingClientRect(), over = ev.clientX > r.left && ev.clientX < r.right && ev.clientY > r.top && ev.clientY < r.bottom; if (ghost && !over) return; lay(a, ghost ? toWorld(ev) : null); };
  addEventListener("pointermove", mv); addEventListener("pointerup", up); addEventListener("pointercancel", up);
});
async function lay(a, w) {
  if (trying) stopTry(); if (T.busy) return; T.busy = true;
  try {
    const empty = !T.pieces.length; let made, pins = [], heart = null, body = null;
    if (a.kind === "puppet") {
      const J = a.spec.joints, by = {}, src = T.assets.filter(x => x.kind === "part" && x.group === a.name);
      made = await Promise.all([...a.spec.parts].sort((p, q) => (p.z || 0) - (q.z || 0)).map(async p => { const cv = await picture(artURL(src.find(x => x.name === p.name))); return {p, cv}; }));
      made = made.map(({p, cv}) => { const [ox, oy] = p.offset, loc = j => [J[j][0] - ox, J[j][1] - oy], q = piece(cv, move(ox, oy), p.name, {tip: loc(p.bone[1])}); by[p.name] = {q, p, loc}; return q; });
      for (const {q, p, loc} of Object.values(by)) if (p.parent) { const o = by[p.parent]; pins.push({id: nid(), a: o.q.id, b: q.id, pa: o.loc(p.pivot), pb: loc(p.pivot)}); } else { body = q.id; heart = {id: q.id, p: loc(p.pivot)}; }
    } else { const cv = await picture(artURL(a)); made = [piece(cv, move(0, 0), a.name.replace(/[^a-z0-9_]+/g, "_"))]; }
    const b = boxOf(made), c = [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2], to = w || [T.view.x, T.view.y]; keep();
    T.pieces = [...T.pieces, ...made.map(p => ({...p, m: mul(move(to[0] - c[0], to[1] - c[1]), p.m)}))];
    T.pins = [...T.pins, ...pins]; if (!T.body && body) { T.body = body; T.heart = heart; }
    for (const p of made) { const q = repaper(get(p.id), p.cv, 0, 0); if (q) put(q); else takeOff(new Set([p.id])); }
    if (a.kind === "puppet" && !$("#name").value) $("#name").value = a.mine ? a.name : a.name + "_new";
    T.sel = a.kind === "puppet" ? new Set() : new Set([made[0].id]); setTool("hand"); changed(); if (empty) fit();
  } catch (e) { console.error(e); toast("That paper could not be opened"); } finally { T.busy = false; }
}

/* ------------------------------------------------------------------ bringing in a picture */
let lift = null;
$("#bring").onclick = () => $("#file").click();
$("#file").onchange = e => { const f = e.target.files[0]; e.target.value = ""; if (f) bringIn(f); };
addEventListener("dragover", e => e.preventDefault());
addEventListener("drop", e => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) bringIn(f); });
addEventListener("paste", e => { const f = [...e.clipboardData.files].find(f => f.type.startsWith("image/")); if (f) bringIn(f); });
async function bringIn(f) {
  const url = URL.createObjectURL(f);
  try {
    const im = new Image(); im.src = url; await im.decode(); const k = Math.min(1, 1400 / Math.max(im.naturalWidth, im.naturalHeight));
    const cv = canvas(im.naturalWidth * k, im.naturalHeight * k), g = cv.getContext("2d"); g.imageSmoothingQuality = "high"; g.drawImage(im, 0, 0, cv.width, cv.height);
    const d = g.getImageData(0, 0, cv.width, cv.height).data, n = cv.width * cv.height, lum = new Float32Array(n); let clear = 0; const hist = new Float64Array(256);
    for (let i = 0; i < n; i++) { if (d[i * 4 + 3] < 128) clear++; }
    const cut = clear > n * .02;         // already cut out: go by its own edges
    for (let i = 0; i < n; i++) { const al = d[i * 4 + 3] / 255; lum[i] = cut ? 1 - al : (.299 * d[i * 4] + .587 * d[i * 4 + 1] + .114 * d[i * 4 + 2]) / 255 * al + 1 - al; hist[Math.min(255, lum[i] * 255 | 0)]++; }
    let best = 0, thr = .5, sum = 0, sB = 0, wB = 0; for (let i = 0; i < 256; i++) sum += i * hist[i];                 // Otsu: the level that best parts dark from light
    for (let i = 0; i < 256; i++) { wB += hist[i]; if (!wB || wB === n) continue; sB += i * hist[i]; const v = wB * (n - wB) * (sB / wB - (sum - sB) / (n - wB)) ** 2; if (v > best) { best = v; thr = (i + .5) / 255; } }
    lift = {cv, lum, name: (f.name || "picture").replace(/\.[^.]*$/, "").toLowerCase().replace(/[^a-z0-9_]+/g, "_").replace(/^[^a-z]+/, "").slice(0, 30) || "picture"};
    $("#lthr").value = Math.max(.02, Math.min(.98, thr)); $("#linv").checked = false; drawLift(); $("#lift").showModal();
  } catch { toast("That file is not a picture this browser can open"); } finally { URL.revokeObjectURL(url); }
}
function drawLift() {
  const {lum, cv} = lift, c = $("#lcv"), t = +$("#lthr").value, neg = $("#linv").checked; c.width = cv.width; c.height = cv.height; const g = c.getContext("2d"), im = g.createImageData(c.width, c.height);
  for (let i = 0; i < lum.length; i++) { const u = Math.max(0, Math.min(1, ((neg ? 1 - lum[i] : lum[i]) - (t - .06)) / .12)); im.data[i * 4 + 3] = 255 * (1 - u * u * (3 - 2 * u)); } g.putImageData(im, 0, 0);
}
$("#lthr").oninput = $("#linv").onchange = drawLift; $("#lno").onclick = () => $("#lift").close(); $("#lift").onclose = () => { lift = null; };
$("#lyes").onclick = () => {
  const c = $("#lcv"), cv = canvas(c.width, c.height), g = cv.getContext("2d"), F = flood(alphaOf(copyOf(c)), c.width, c.height, 60), im = c.getContext("2d").getImageData(0, 0, c.width, c.height);
  for (let i = 0; i < F.lab.length; i++) if (F.lab[i] && F.info[F.lab[i]].n < 60) im.data[i * 4 + 3] = 0; g.putImageData(im, 0, 0);       // no dust
  if (!boundsOf(cv)) return toast("There is no paper left at this setting");
  const empty = !T.pieces.length; keep(); const p = piece(cv, move(T.view.x - cv.width / 2, T.view.y - cv.height / 2), lift.name); T.pieces = [...T.pieces, p]; put(repaper(p, cv, 0, 0)); T.sel = new Set([p.id]); $("#lift").close(); setTool("hand"); changed(); if (empty) fit();
};
const copyOf = c => { const n = canvas(c.width, c.height); n.getContext("2d").drawImage(c, 0, 0); return n; };
$("#lguide").onclick = () => { keep(); T.guide = {cv: lift.cv, m: move(T.view.x - lift.cv.width / 2, T.view.y - lift.cv.height / 2)}; $("#lift").close(); setTool("cut"); changed(); };

/* ------------------------------------------------------------------ buttons and keys */
$("#undo").onclick = () => back(undoS, redoS); $("#redo").onclick = () => back(redoS, undoS);
const setLight = () => { T.light = !T.light; $("#light").classList.toggle("on", T.light); draw(); };
$("#light").onclick = setLight;
$("#clear").onclick = () => { if (T.busy) return; if (trying) stopTry(); keep(); Object.assign(T, {pieces: [], pins: [], body: null, heart: null, guide: null}); T.sel.clear(); $("#name").value = ""; changed(); toast("The table is clear. Undo brings it back."); };
addEventListener("keydown", e => {
  if (e.target.matches("input[type=text],input[type=search]") || $("#lift").open) return;
  if (T.busy) return;
  const k = e.key.toLowerCase();
  if (e.metaKey || e.ctrlKey) {
    if (k === "z") { e.preventDefault(); e.shiftKey ? back(redoS, undoS) : back(undoS, redoS); } else if (k === "d") { e.preventDefault(); twice(); }
    else if (k === "a") { e.preventDefault(); T.sel = new Set(T.pieces.map(p => p.id)); draw(); drawHand(); } return;
  }
  if (k === " ") { if (e.target.matches("button")) return; e.preventDefault(); space = true; cvs.style.cursor = "grabbing"; return; }
  const f = {v: () => setTool("hand"), c: () => setTool("cut"), b: () => setTool("ink"), x: () => setTool("scrape"), p: () => setTool("pin"), g: glue, f: flip, l: setLight, "]": () => order(1), "[": () => order(-1),
    ",": () => rotate(-Math.PI / 36), ".": () => rotate(Math.PI / 36), delete: bin, backspace: bin, "0": fit, "=": () => zoomTo(T.view.z * 1.4), "+": () => zoomTo(T.view.z * 1.4), "-": () => zoomTo(T.view.z / 1.4),
    escape: () => { if (trying) stopTry(); T.sel.clear(); draw(); drawHand(); }}[k];
  if (f) { e.preventDefault(); if (trying && k !== "escape" && !"0=+-l".includes(k)) stopTry(); f(); }
});
addEventListener("keyup", e => { if (e.key === " ") { space = false; setTool(T.tool); } });
addEventListener("pagehide", () => { if (saveT) saveBench(); });

(async () => {
  setTool("hand");
  try { await openBench(); T.ready = true; T.busy = false; } catch (e) { console.error(e); toast("What was on the table could not be read, so nothing is saved for now. Reload to try again."); }
  drawHand(); fit();
  try { await drawers(); } catch (e) { console.error(e); toast("The drawers could not be opened. Reload to try again."); }
})();
