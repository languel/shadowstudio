/* The sound track as heard in the studio. mix() in sound.py lays the same clips under the exported film:
   linear fades, then volume, then the sum. Keep the two the same. */
const Sound = (() => {
  const files = new Map();       // src -> {buf, peaks} | {error} | a promise of one
  let ctx = null, live = [], zero = null, cycle = 0, show = null, on = localStorage.getItem("shadowstudio/mute") !== "1";
  const ac = () => ctx ||= new AudioContext();
  const PEAKS = 48;              // per second

  function peaksOf(buf) {
    const n = Math.max(1, Math.ceil(buf.duration * PEAKS)), out = new Float32Array(n), step = buf.length / n;
    for (let c = 0; c < buf.numberOfChannels; c++) {
      const d = buf.getChannelData(c);
      for (let i = 0; i < n; i++) for (let k = Math.floor(i * step), e = Math.min(d.length, (i + 1) * step); k < e; k += 4) { const v = Math.abs(d[k]); if (v > out[i]) out[i] = v; }
    }
    return out;
  }
  function load(src, url) {
    if (!files.has(src)) files.set(src, fetch(url).then(r => { if (!r.ok) throw Error("missing"); return r.arrayBuffer(); })
      .then(b => ac().decodeAudioData(b)).then(buf => ({buf, peaks: peaksOf(buf)})).catch(e => ({error: e.message}))
      .then(f => { if (f.error) files.delete(src); else files.set(src, f); return f; }));
    return files.get(src);
  }
  const got = src => files.get(src)?.buf ? files.get(src) : null;

  /* clip c, whose first sample belongs at context time s, silent from `end` seconds into it */
  function lay(c, s, end = c.dur) {
    const f = got(c.src); if (!f) return;
    const now = ac().currentTime + 0.005, off = Math.max(0, now - s), stop = Math.min(end, c.dur, f.buf.duration - c.from); if (off >= stop) return;
    const t = Math.max(s, now), src = ctx.createBufferSource(), a = ctx.createGain(), b = ctx.createGain(), v = ctx.createGain();
    const [fi, fo] = c.fade || [0, 0], out = c.dur - fo;
    if (fi && off < fi) { a.gain.setValueAtTime(off / fi, t); a.gain.linearRampToValueAtTime(1, s + fi); }
    if (fo) { const u = Math.max(off, out); b.gain.setValueAtTime(1 - (u - out) / fo, s + u); b.gain.linearRampToValueAtTime(0, s + c.dur); }
    v.gain.value = c.gain ?? 1; src.buffer = f.buf;
    src.connect(a).connect(b).connect(v).connect(ctx.destination);
    src.start(t, c.from + off, stop - off); live.push(src); src.onended = () => { live = live.filter(x => x !== src); };
  }
  function hush() { for (const s of live) { s.onended = null; try { s.stop(); } catch {} } live = []; }
  function stop() { hush(); show = zero = null; }
  const late = () => ctx.outputLatency || ctx.baseLatency || 0;     // sound leaves the speaker this much after it is played

  return {
    load, got, stop, PEAKS,
    get on() { return on; },
    set on(v) { on = v; localStorage.setItem("shadowstudio/mute", v ? "0" : "1"); if (!v) hush(); zero = null; },
    wake() { return ac().resume(); },
    /* the projector is `clock` seconds into the film (loops count on): play along, and catch up if we drifted */
    follow(clock, {clips, fps, total, loop}) {
      if (!on || !clips.length || ac().state !== "running") return;
      const z = ctx.currentTime - clock - late();
      if (zero === null || Math.abs(z - zero) > 0.06 || show !== clips) { hush(); zero = z; show = clips; cycle = Math.floor(clock / total); }
      while (cycle < (loop ? Infinity : 1) && zero + cycle * total < ctx.currentTime + 1) {
        for (const c of clips) if (c.at / fps < total) lay(c, zero + cycle * total + c.at / fps, total - c.at / fps);
        cycle++;
      }
    },
    /* the sound under one drawing, as it is stepped over */
    scrub(clips, fps, from, secs) {
      if (!on || !clips.length) return; ac().resume(); hush();
      const now = ctx.currentTime + 0.01;
      for (const c of clips) {
        const a = c.at / fps; if (a + c.dur <= from || a >= from + secs) continue;
        const head = Math.max(0, from - a), wait = Math.max(0, a - from);
        lay({...c, from: c.from + head, dur: Math.min(c.dur - head, secs - wait), fade: [0.004, 0.01]}, now + wait);
      }
    },
    hear(c) { ac().resume(); hush(); lay(c, ctx.currentTime + 0.02); },
    hush,
  };
})();
