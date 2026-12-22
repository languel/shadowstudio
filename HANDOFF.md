# Handoff: Shadow Studio

Read this first in a new session. It covers what the project is, how to run it, how the user likes to work and what is open. `README.md` has the full feature reference.

## What it is
This is a digital version of Lotte Reiniger's *Prince Achmed* process: paper-cutout puppets and sets on a light box, shot one drawing at a time on an exposure sheet. Generative models are only renderers and helpers:
- **Cutting table:** sd-turbo sketches for new characters and spare parts.
- **Lab view:** a fast pix2pix render pass that makes the light box look like the film.

The user wants three modes from the same scenes:
- **Live performance.** Real time.
- **Workbench.** Near real time, but the product is a film. This is the studio app.
- **Non-realtime film.** A heavier offline render. MiniMax H3, possibly with style and editing LoRAs, is the planned baseline or alternative, and it may become the whole non-realtime studio.

The user previously performed live with **vcanvas**, their own non-AI Max/MSP app (example: `~/Downloads/For India2.mp4`). It is in the synced Drive at `Shared drives/kevork/vcanvas25a.zip` and uses Syphon. Integration would mean Syphon in/out plus OSC. None of it is built yet.

## Run
```
cd ~/dev/shadowstudio
.venv/bin/python server.py          # http://localhost:8765 (defaults: library/, the project opened last, library/pass.pt)
```
- The preview launch config is in `.claude/launch.json` (name `shadowstudio`, port 8766).
- **Python 3.12 venv** (uv): numpy, opencv and torch 2.5+ with MPS. To set it up again: `uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt`.
- **The sd-turbo helpers** need `requirements-gen.txt`. Their weights download from Hugging Face on first use; they are not on disk now.
- **Speed on the M4 Max** (40-core GPU, 64 GB):

| View | Time per frame |
|---|---|
| Table | 5–15 ms |
| Zoomed region | about 30 ms |
| Lab | 2.6 s to load the model, then about 50 ms |

  Exporting 576 frames takes about 6 s.

## Layout
- `server.py`: stdlib HTTP server. It renders on demand, streams MJPEG projection, exports `film.mp4` with ffmpeg, keeps undo and redo, and reloads the sheet when it changes on disk.
- `app/index.html`: the room, a single file in a dark Looom-like style. The user asked for "clean and elegant… looom".
- `films.py`: the projects folder: list, start, duplicate and bin. Every API request names its project (`?project=<folder>`) and changes without one are refused, so two tabs can't write into each other's film. All open projects share one `Table` and one lock.
- `sound.py`, `app/sound.js`: the sound track. `mix()` (ffmpeg, for the film) and `Sound` (Web Audio, for the studio) must apply the same rule: linear fades, volume, sum. Run ops through `sheet.apply()` / `edit()`, not `OPS` directly, so sounds that stick follow their drawing. `/api/version` gives the projector's `clock`, which the sound follows.
- `sheet.py`: the exposure sheet, its ops and the `Table` renderer. There's a CLI for every op.
- `app/cut.html`, `app/cut.js`, `cutting.py`: the cutting table (`/cut`), where puppets are made by hand, and its asset drawers.
- `app/browser.js`, `app/operations.js`: the Pages runtime. Every sheet op exists in both `sheet.py` and `operations.js`; keep them the same.
- `puppet.py`, `lightbox.py`, `paper.py`, `stage.py`: puppets, light, paper alpha, and the scripted-scene stage.
- `cut_puppet.py`, `cut_set.py`, `cut_long.py`, `bend_test.py`, `rigs/`: the cutting table.
- `gen_character.py`, `gen_parts.py`, `doodles/`, `assets/spares/`: the sd-turbo helpers.
- `train_pass.py`, `genp.py`: the render pass.
- `wakwak.py`: the original scripted scene.
- `projects/wakwak/sheet.json`: the first project, 288 drawings, including the user's own edits.
- `library/`:
  - `pup/`: four puppets (achmed, sorcerer, wildman, phoenix).
  - `sets/`: lake (one frame wide) and shore (four frames wide, wraps).
  - `pass.pt`, `full/` (21 source frames) and `train/` (1951 film frames for the render pass) are on disk but **gitignored**.

## How the sheet works (essentials)
- **Drawings.** A drawing holds full poses for every cast member, each held for 1–4 exposures. Nothing is interpolated at render time. In-betweens, travel and the camera ops write real drawings.
- **Set papers.** They live in `sheet.layers`, back to front. `@mid` and `@act` are the two cast planes.
  - Each drawing can slide a paper: `drawing.set[id] = {dx, dy}`.
  - A paper can carry `wrap` (repeat or mirror) and `parallax`.
- **Camera.** Each drawing can set `cam = {x, y, z}`. Film, Lab and export are shot through it, with per-plane parallax: the front cast plane moves ×1, the back cast plane ×0.5, and papers move by their own parallax. Zoom is the lens.
- **Ops** (in the app and the CLI): `shoot`, `delete`, `hold`, `inbetween`, `travel`, `add_cast`, `remove_cast`, `layer_all`, `pan`, `walk_in_place`, `camera`, `follow`.
  - Run them as `.venv/bin/python sheet.py projects/wakwak/sheet.json <op> args…`.
  - The open app reloads outside edits within a second.
- **Notes on drawings** are directions for Claude.

## The user's style rules (durable; apply them everywhere)
- **Turning round is a cut,** not a slow turn.
- **Stop-motion frame cuts, not smooth motion.** Shoot on twos and hold drawings.
- **Never scale a puppet** unless it represents movement along the camera axis. Depth is fixed per cast member, and only the lens zoom scales.
- **A flying bird beats its wings** up and down. It doesn't grow and shrink.
- **Performance matters more than realism** for the live and workbench modes.
- **Downloads are fine** ("you can download whatever you need") **but clean up after.**

## Working conventions
- **Testing.** Don't test in the user's own studio tab. Back up `sheet.json` before UI tests, restore it afterwards, and say so.
- **The server restart clears undo,** so tell the user to reload their tab.
- **Commits** were made with author `realtime-style-bench <noreply@anthropic.com>` and a `Co-Authored-By: Claude …` trailer. There's no remote and nothing is pushed.
- **Copyright.** *Prince Achmed* (1926) is public domain in the US but protected in the EU until the end of 2051. The puppets and sets are cut from it, so keep `library/` private unless the user decides otherwise.

## Where it came from
The studio was split out of the `realtime-style-bench` experiments (H3 reproduction attempts, realtime style-transfer benchmarks, pose models) with its git history (`git subtree split`). That repo lives in a temporary folder the Claude app made for the original session, which goes away with that session. The large leftovers there need deleting at cleanup:
- the source film (4.2 GB)
- sd-turbo and other model weights (about 21 GB)
- render outputs

Everything the studio needs is in this folder now.

## Open / next
- **Camera polish.**
  - Follow `vertical=1` is only available from the CLI.
  - The camera op accepts zooms below 1×, which shows bare table edges.
  - There is no "hold the camera" / keyframe list view yet.
- **Long papers.** The shore repeats every couple of frames. Cut more groves from other plates (see `cut_long.py` with a frame count and seed).
- **Projects.** They aren't in the Pages build, which still edits one sheet per browser. Frame size (944×720) and 24 fps are fixed in the UI, and new films have no fade in or out (`fade` can only be set in `sheet.json`).
- **Sound.** Recording from a microphone while projecting isn't built, and the Pages build is silent.
- **Undo** that survives a server restart.
- **Cutting table.** Spares can't be made there yet, and it isn't in the Pages build.
- **A spare-parts library per character.** Mouths are subtle at film scale.
- **Cutting table.** The Sorcerer's skirt hem still has a straight cut. The generated characters are busier than Reiniger's contours; steer them with film frames or a LoRA.
- **H3 non-realtime baseline,** for comparison, as an alternative render of the same sheet.
- **vcanvas integration** (Syphon/OSC) for live performance.
- **A host app.** `~/dev/artistmodelstudio` was mentioned; the user chose to build from scratch first.
