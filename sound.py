"""The sound track: files kept with the film (<project>/sound/), and the mix for the exported film.

sheet["sound"] is a list of clips, all optional fields filled in by clean():
  {"id", "src": file in sound/, "at": film frame it starts on, "from": seconds skipped at its head, "dur": seconds heard,
   "gain": 0..2, "fade": [in_s, out_s], "stick": True when it moves with the drawing it starts on, else it keeps its time}
The app plays the same clips with Web Audio, so mix() must do what app/sound.js does: linear fades, then gain, then the sum.
"""
import json, math, os, re, subprocess, tempfile, unicodedata

KEEP = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".flac": "audio/flac"}      # every browser reads these
FORMATS = "wav,w64,mp3,flac,aiff,ogg,aac,caf,mov,mp4,m4a,3gp,3g2,mj2,matroska,webm"   # real recordings only: no playlists that point elsewhere
SAFE = ["-protocol_whitelist", "file", "-format_whitelist", FORMATS]
RATE, MAX_BYTES, MAX_CLIPS = 48000, 200 * 2**20, 64


def folder(project): return os.path.join(project, "sound")


def files(project):
    d = folder(project)
    return sorted(f for f in os.listdir(d) if f[0] != "." and os.path.splitext(f)[1] in KEEP) if os.path.isdir(d) else []


def path(project, name):
    if name not in files(project): raise ValueError(f"The sound {name} is missing")
    return os.path.join(folder(project), name)


def length(f):
    r = subprocess.run(["ffprobe", "-v", "error", *SAFE, "-select_streams", "a:0", "-show_entries", "stream=codec_type:format=duration", "-of", "json", f],
                       capture_output=True, text=True, timeout=60)
    try: j = json.loads(r.stdout); d = float(j["format"]["duration"]); ok = bool(j["streams"])
    except (ValueError, KeyError): ok = False
    if r.returncode or not ok or not math.isfinite(d) or d <= 0: raise ValueError("There is no sound in that file that can be read")
    return d


def store(project, name, data):
    """Keep a sound with the film. Formats some browsers can't play, and films, are turned into flac. -> file name"""
    if not data: raise ValueError("That file is empty")
    stem, ext = os.path.splitext(os.path.basename(str(name))); ext = ext.lower()
    stem = re.sub(r"[^a-z0-9]+", "_", unicodedata.normalize("NFKD", stem).encode("ascii", "ignore").decode().lower()).strip("_")[:50] or "sound"
    d = folder(project); os.makedirs(d, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".new-", dir=d) as t:
        f = os.path.join(t, "in" + (ext if re.fullmatch(r"\.[a-z0-9]{1,5}", ext) else ""))
        with open(f, "wb") as o: o.write(data)
        length(f)
        if ext not in KEEP:
            g = os.path.join(t, "out.flac")
            if subprocess.run(["ffmpeg", "-v", "error", *SAFE, "-i", f, "-map", "0:a:0", "-map_metadata", "-1", g], capture_output=True).returncode:
                raise ValueError("There is no sound in that file that can be read")
            f, ext = g, ".flac"
        n, k = stem + ext, 2
        while os.path.exists(os.path.join(d, n)):
            with open(os.path.join(d, n), "rb") as a, open(f, "rb") as b:
                if a.read() == b.read(): return n               # brought in before
            n = f"{stem}_{k}{ext}"; k += 1
        os.chmod(f, 0o644); os.rename(f, os.path.join(d, n))
    return n


def clean(project, clips):
    """Check the clips sent by the app."""
    if not isinstance(clips, list) or len(clips) > MAX_CLIPS: raise ValueError(f"A film can hold {MAX_CLIPS} sounds")
    have, seen, out = set(files(project)), set(), []
    def num(v, lo, hi):
        v = float(v)
        if not math.isfinite(v): raise ValueError("A sound has a wrong number")
        return min(hi, max(lo, v))
    for c in clips:
        try:
            i, src = str(c["id"]), str(c["src"])
            if i in seen: raise ValueError("Two sounds have the same name")
            if os.path.basename(src) != src or (src not in have and os.path.splitext(src)[1] not in KEEP): raise ValueError("No such sound")
            seen.add(i); dur = num(c["dur"], 0.02, 36000)
            out.append({"id": i[:60], "src": src, "at": int(num(c.get("at", 0), 0, 10**7)), "from": num(c.get("from", 0), 0, 36000), "dur": dur,
                        "gain": num(c.get("gain", 1), 0, 2), "fade": [num(v, 0, dur) for v in (c.get("fade") or [0, 0])[:2]], "stick": bool(c.get("stick"))})
        except (KeyError, TypeError): raise ValueError("A sound is incomplete")
    return out


def mix(project, sheet, seconds):
    """ffmpeg arguments that lay the track under a film whose picture is input 0: (inputs, output options). Empty when silent."""
    clips = [c for c in sheet.get("sound", []) if c["at"] / sheet["fps"] < seconds and c.get("gain", 1) > 0]
    if not clips: return [], []
    ins, g = [], []
    for k, c in enumerate(clips, 1):
        ins += [*SAFE, "-i", path(project, c["src"])]
        fi, fo = c.get("fade") or [0, 0]; dur = c["dur"]
        f = [f"[{k}:a:0]aresample={RATE}", "aformat=sample_fmts=fltp", f"atrim=start={c.get('from', 0):.6f}:duration={dur:.6f}", "asetpts=PTS-STARTPTS"]
        # one channel is heard at full level on both sides, as Web Audio does
        f.append("pan=stereo|c0=c0|c1=c0" if channels(path(project, c["src"])) == 1 else "aformat=channel_layouts=stereo")
        if fi: f.append(f"afade=t=in:st=0:d={fi:.6f}:curve=tri")
        if fo: f.append(f"afade=t=out:st={dur - fo:.6f}:d={fo:.6f}:curve=tri")
        f.append(f"volume={c.get('gain', 1):.4f}")
        f.append(f"adelay=delays={round(c['at'] / sheet['fps'] * RATE)}S:all=1")
        g.append(",".join(f) + f"[a{k}]")
    n = len(clips)
    g.append("".join(f"[a{k}]" for k in range(1, n + 1)) + f"amix=inputs={n}:normalize=0:duration=longest,apad=whole_dur={seconds:.6f},"
             f"atrim=end={seconds:.6f},alimiter=limit=0.97:level=0:latency=1[mix]")
    return ins, ["-filter_complex", ";".join(g), "-map", "0:v", "-map", "[mix]", "-c:a", "aac", "-b:a", "192k"]


def channels(f):
    r = subprocess.run(["ffprobe", "-v", "error", *SAFE, "-select_streams", "a:0", "-show_entries", "stream=channels", "-of", "csv=p=0", f], capture_output=True, text=True)
    return int(r.stdout.strip().split("\n")[0].strip(",") or 2)
