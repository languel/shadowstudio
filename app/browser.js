// Static Pages runtime. Keep the same UI contract as the optional Python server.
window.studio = (() => {
  const $ = (s) => document.querySelector(s),
    thumbs = {},
    masks = {},
    tints = {
      amber: ["#edc240", "#8c4d0f"],
      rose: ["#db6b54", "#661a12"],
      night: ["#389efa", "#052154"],
      green: ["#9eb866", "#293d1a"],
    };
  const canvas = (w, h) =>
    Object.assign(document.createElement("canvas"), { width: w, height: h });
  const screen = canvas(944, 720);
  screen.id = "view";
  $("#view").replaceWith(screen);
  const storage = "shadowstudio/wakwak/v1";
  let sheet,
    library,
    specs,
    version = 1,
    playing = null,
    raf,
    ex = {},
    undo = [],
    redo = [];
  async function mask(path) {
    const im = new Image();
    im.src = "library/" + path + ".png";
    await im.decode();
    const ctx = canvas(im.width, im.height).getContext("2d");
    ctx.drawImage(im, 0, 0);
    const pixels = ctx.getImageData(0, 0, im.width, im.height),
      data = pixels.data;
    for (let i = 0; i < data.length; i += 4) {
      data[i + 3] = data[i];
      data[i] = data[i + 1] = data[i + 2] = 0;
    }
    ctx.putImageData(pixels, 0, 0);
    masks[path] = ctx.canvas;
  }
  async function json(path) {
    const response = await fetch(path);
    if (!response.ok) throw Error(path);
    return response.json();
  }
  async function init() {
    const [manifest, original] = await Promise.all([
      json("library.json"),
      json("sheet.json"),
    ]);
    sheet = original;
    try {
      sheet = JSON.parse(localStorage.getItem(storage)) || original;
    } catch {}
    specs = manifest.specs;
    const { sets, papers } = manifest;
    const jobs = papers.map((p) => mask("sets/" + p.slice(0, -4)));
    const puppets = Object.entries(specs).map(([id, s]) => {
      const prefix = "pup/" + id + "/";
      s.root = s.parts.find((p) => !p.parent).name;
      s.byName = Object.fromEntries(s.parts.map((p) => [p.name, p]));
      const variants = {};
      for (const part of s.parts) jobs.push(mask(prefix + part.name));
      for (const [part, list] of Object.entries(s.variants || {})) {
        variants[part] = Object.keys(list);
        for (const key of variants[part])
          jobs.push(mask(prefix + "variants/" + part + "/" + key));
      }
      return { id, root: s.root, parts: Object.keys(s.byName), variants };
    });
    await Promise.all(jobs);
    library = {
      sets,
      papers,
      puppets,
      tints: Object.keys(tints),
      long: papers.filter((p) => {
        const im = masks["sets/" + p.slice(0, -4)];
        return im.width > 1.6 * im.height;
      }),
    };
    for (const [id, s] of Object.entries(specs)) {
      const ctx = canvas(160, 160).getContext("2d"),
        [w, h] = s.size,
        depth = 150 / Math.max(w, h);
      const [x, y] = s.joints[s.byName[s.root].pivot];
      puppet(
        ctx,
        { puppet: id, depth },
        {
          x: 80 + (x - w / 2) * depth,
          y: 80 + (y - h / 2) * depth,
          face: 1,
          rot: 0,
          a: {},
        },
      );
      thumbs[id] = ctx.canvas.toDataURL();
    }
    $("#views [data-v=lab]").hidden = true;
    $("#tocut").remove(); // the cutting table and projects need the local server
    $("#films").remove();
    const label = document.createElement("div");
    label.id = label.className = "project";
    $("#project").replaceWith(label);
    $("#exp").title = "Record this sheet in real time. Keep this tab active.";
    const save = document.createElement("button");
    save.className = "btn";
    save.textContent = "Save JSON";
    save.onclick = () => {
      const a = document.createElement("a");
      a.download = "sheet.json";
      a.href = URL.createObjectURL(
        new Blob([JSON.stringify(sheet, null, 1)], {
          type: "application/json",
        }),
      );
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    };
    $("#project").after(save);
    $("#note").placeholder = "A note on this drawing…";
    const open = document.createElement("button"),
      input = document.createElement("input");
    open.className = "btn";
    open.textContent = "Open JSON";
    save.after(open);
    input.type = "file";
    input.accept = ".json";
    open.onclick = () => input.click();
    input.onchange = async () => {
      try {
        const next = JSON.parse(await input.files[0].text());
        const check = (ok) => {
          if (!ok) throw Error("Incompatible sheet");
        };
        check(
          next.size.join(",") === "944,720" &&
            next.fps > 0 &&
            next.fps <= 120 &&
            library.tints.includes(next.tint) &&
            next.drawings.length > 0,
        );
        const valid = (id) =>
          typeof id === "string" &&
          /^@?[a-zA-Z0-9_]+$/.test(id) &&
          !(id in Object.prototype);
        for (const [id, c] of Object.entries(next.cast)) {
          check(
            valid(id) &&
              Object.hasOwn(specs, c.puppet) &&
              Number.isFinite(c.depth) &&
              ["act", "mid"].includes(c.plane) &&
              ["profile", "flap", "hop"].includes(c.gait),
          );
        }
        for (const l of next.layers)
          check(
            valid(l.id) &&
              (["@mid", "@act"].includes(l.id)
                ? !l.src
                : papers.includes(l.src)) &&
              [l.density, l.parallax].every(
                (v) => v == null || Number.isFinite(v),
              ),
          );
        for (const d of next.drawings) {
          check(Number.isInteger(d.hold) && d.hold >= 1 && d.hold <= 48);
          if (d.cam)
            check(
              [d.cam.x, d.cam.y, d.cam.z].every(Number.isFinite) &&
                d.cam.z >= 0.05,
            );
          for (const o of Object.values(d.set || {}))
            check([o.dx, o.dy].every(Number.isFinite));
          for (const [id, c] of Object.entries(next.cast)) {
            const p = d.pose[id];
            check(
              [p.x, p.y, p.rot, p.face, ...Object.values(p.a)].every(
                Number.isFinite,
              ),
            );
            for (const [key, value] of Object.entries(p.swap || {}))
              if (value)
                check(
                  Object.hasOwn(specs[c.puppet].variants?.[key] || {}, value),
                );
          }
        }
        if (S.playing) $("#play").click();
        await api("/api/replace", { sheet: next });
        S.sel = S.layer = null;
        await load(false);
      } catch {
        toast(
          "Could not open this sheet. Choose a compatible studio JSON file.",
        );
      } finally {
        input.value = "";
      }
    };
  }
  function puppet(ctx, cast, p) {
    const s = specs[cast.puppet],
      j = s.joints,
      matrices = {};
    const [rx, ry] = j[s.byName[s.root].pivot];
    const root = new DOMMatrix()
      .translate(p.x, p.y)
      .rotate((p.rot * 180) / Math.PI)
      .scale(cast.depth * p.face, cast.depth)
      .translate(-rx, -ry);
    function matrix(name) {
      if (!name) return root;
      const part = s.byName[name],
        [x, y] = j[part.pivot];
      return (matrices[name] ??= matrix(part.parent)
        .translate(x, y)
        .rotate(((p.a[name] || 0) * 180) / Math.PI)
        .translate(-x, -y));
    }
    const parts = s.parts.map(({ name, parent, bone, offset }) => {
      const m = matrix(name),
        swap = p.swap?.[name];
      if (!p.hide) {
        ctx.save();
        ctx.transform(m.a, m.b, m.c, m.d, m.e, m.f);
        const key = swap ? "variants/" + name + "/" + swap : name;
        ctx.drawImage(
          masks["pup/" + cast.puppet + "/" + key],
          ...(swap ? s.variants[name][swap] : offset),
        );
        ctx.restore();
      }
      const [pivot, tip] = bone.map((k) => {
        const v = m.transformPoint(new DOMPoint(...j[k]));
        return [v.x, v.y];
      });
      return { name, parent, pivot, tip };
    });
    return { parts, root: s.root, hide: !!p.hide };
  }
  function frame(target, s, index, opts = {}, fade = 1) {
    const start = performance.now(),
      [w, h] = s.size,
      d = opts.drawing || s.drawings[index],
      layers = opts.layers || s.layers,
      film = opts.view === "film";
    const [left, top, rw, rh] = opts.region || [0, 0, w, h],
      width = Math.max(64, Math.min(2400, opts.out?.[0] || w)),
      scale = width / rw;
    target.width = width;
    target.height = Math.round(rh * scale);
    const ctx = target.getContext("2d"),
      rig = {};
    ctx.scale(scale, scale);
    ctx.translate(-left, -top);
    const grad = ctx.createRadialGradient(
      w / 2,
      h * 0.45,
      0,
      w / 2,
      h * 0.45,
      h * 0.9,
    );
    const [center, edge] = tints[s.tint];
    grad.addColorStop(0, center);
    grad.addColorStop(1, edge);
    ctx.fillStyle = grad;
    ctx.fillRect(left, top, rw, rh);
    if (film) ctx.translate(Math.random() - 0.5, Math.random() - 0.5);
    const cast = Object.entries(s.cast).sort((a, b) => a[1].z - b[1].z);
    for (const l of layers) {
      ctx.save();
      if (film && d.cam) {
        const { x, y, z } = cameraOf(d),
          f = l.src ? parallax(layers, l) : l.id === "@mid" ? 0.5 : 1;
        ctx.translate(w / 2, h / 2);
        ctx.scale(z, z);
        ctx.translate(-w / 2 - x * f, -h / 2 - y * f);
      }
      if (!l.src) {
        for (const [id, c] of cast)
          if ((c.plane === "mid") === (l.id === "@mid") && d.pose[id])
            rig[id] = puppet(ctx, c, d.pose[id]);
      } else if (l.visible !== false) {
        const im = masks["sets/" + l.src.slice(0, -4)],
          pw = (im.width * h) / im.height,
          { dx = 0, dy = 0 } = d.set?.[l.id] || {};
        ctx.globalAlpha = l.density ?? 1;
        const wrap = ["mirror", "repeat"].includes(l.wrap),
          inv = ctx.getTransform().inverse();
        const first = wrap ? Math.floor((inv.e - dx) / pw) : 0,
          last = wrap ? Math.ceil((inv.e + width * inv.a - dx) / pw) : 1;
        for (let k = first; k < last; k++) {
          ctx.save();
          ctx.translate(dx + k * pw, dy);
          if (l.wrap === "mirror" && k % 2) {
            ctx.translate(pw, 0);
            ctx.scale(-1, 1);
          }
          ctx.drawImage(im, 0, 0, pw, h);
          ctx.restore();
        }
      }
      ctx.restore();
    }
    if (!film)
      for (let i = 1; i <= Math.min(index, opts.onion || 0); i++) {
        const ghost = canvas(width, target.height).getContext("2d");
        ghost.setTransform(ctx.getTransform());
        for (const [id, c] of cast) {
          const p = s.drawings[index - i].pose[id];
          if (p) puppet(ghost, c, p);
        }
        ghost.globalCompositeOperation = "source-in";
        ghost.fillStyle = "#ff8c40";
        ghost.fillRect(left, top, rw, rh);
        ctx.globalAlpha = 0.45 / i;
        ctx.drawImage(ghost.canvas, left, top, rw, rh);
      }
    if (film) {
      ctx.globalAlpha = 1 - fade * (0.96 + 0.04 * Math.random());
      ctx.fillStyle = "black";
      ctx.fillRect(left - 2, top - 2, rw + 4, rh + 4);
    }
    return { rig, ms: Math.round(performance.now() - start) };
  }
  function timeline(s) {
    return s.drawings.flatMap((d, i) => Array(d.hold).fill(i));
  }
  function project(target, s, ids, k) {
    const [a, b] = s.fade || [];
    frame(
      target,
      s,
      ids[k],
      { view: "film" },
      Math.min(1, a ? k / s.fps / a : 1, b ? (ids.length - k) / s.fps / b : 1),
    );
  }
  function play(i, loop) {
    const s = sheet,
      ids = timeline(s),
      start = performance.now(),
      from = ids.indexOf(i);
    let prev = -1;
    function tick(now) {
      const n = from + Math.floor((Math.max(0, now - start) * s.fps) / 1000);
      if (n >= ids.length && !loop) {
        raf = null;
        playing = ids.at(-1);
        return;
      }
      const k = n % ids.length;
      if (k !== prev) {
        project(screen, s, ids, k);
        playing = ids[k];
        prev = k;
      }
      raf = requestAnimationFrame(tick);
    }
    tick(start);
  }
  function record() {
    if (ex.state === "running") return { error: "Already recording" };
    if (!window.MediaRecorder || !screen.captureStream)
      return { error: "Recording unavailable in this browser" };
    if (ex.url) URL.revokeObjectURL(ex.url);
    const s = structuredClone(sheet),
      ids = timeline(s),
      out = canvas(...s.size),
      // tick already paces the canvas. A second FPS cap can skip exposures.
      stream = out.captureStream(),
      chunks = [];
    const recorder = new MediaRecorder(stream, { videoBitsPerSecond: 6000000 });
    ex = { state: "running", done: 0, total: ids.length };
    recorder.ondataavailable = (e) => chunks.push(e.data);
    recorder.onerror = () => {
      ex.state = "error";
    };
    recorder.onstop = () => {
      stream.getTracks().forEach((t) => t.stop());
      if (!chunks.length || ex.state === "error") {
        ex.state = "error";
        return;
      }
      ex = {
        state: "done",
        url: URL.createObjectURL(new Blob(chunks, { type: recorder.mimeType })),
        ext: recorder.mimeType.includes("mp4") ? "mp4" : "webm",
      };
    };
    recorder.start();
    const start = performance.now();
    function tick() {
      if (recorder.state === "inactive") return;
      if (ex.done === ids.length) {
        recorder.stop();
        return;
      }
      project(out, s, ids, ex.done++);
      setTimeout(tick, start + (ex.done * 1000) / s.fps - performance.now());
    }
    tick();
    return {};
  }
  const ready = init();
  async function api(path, b = {}) {
    await ready;
    const op = path.slice(5);
    switch (op) {
      case "state":
        return {
          sheet: structuredClone(sheet),
          library,
          version,
          lab: false,
          project: "Wak-Wak · local",
        };
      case "version":
        return { version, playing, projecting: !!raf, export: ex };
      case "render":
        return frame(screen, sheet, b.index, b);
      case "cell": {
        const c = canvas(1, 1);
        frame(c, sheet, 0, { drawing: b.drawing, out: [b.w || 120] });
        return { img: c.toDataURL("image/jpeg", 0.8) };
      }
      case "stop":
        cancelAnimationFrame(raf);
        raf = null;
        playing = null;
        return {};
      case "export":
        try {
          return record();
        } catch (err) {
          ex.state = "error";
          return { error: err.message };
        }
    }
    let result;
    if (op === "undo" || op === "redo") {
      const [src, dst] = op === "undo" ? [undo, redo] : [redo, undo];
      if (src.length) {
        dst.push(sheet);
        sheet = src.pop();
      }
    } else {
      const next = op === "replace" ? b.sheet : structuredClone(sheet);
      if (op === "op")
        try {
          result = edit(next, b.op, b.args);
        } catch (err) {
          return { error: err.message };
        }
      else if (op === "drawing")
        next.drawings[b.index] = structuredClone(b.drawing);
      else if (op === "meta") {
        const { cast, ...meta } = structuredClone(b);
        Object.assign(next, meta);
        for (const [id, attrs] of Object.entries(cast || {}))
          Object.assign(next.cast[id], attrs);
      } else if (op !== "replace") throw Error(path);
      undo.push(sheet);
      if (undo.length > 40) undo.shift();
      redo = [];
      sheet = next;
    }
    try {
      localStorage.setItem(storage, JSON.stringify(sheet));
    } catch {
      toast("Autosave unavailable. Download your sheet.");
    }
    return { version: ++version, result };
  }
  return { api, thumbs, play };
})();
