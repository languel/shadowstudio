# Shadow Studio

[Open the browser editor](https://languel.github.io/shadowstudio/) · [Watch the film](https://languel.github.io/shadowstudio/film.html) · [GitHub Actions](https://github.com/languel/shadowstudio/actions)

The browser editor runs entirely in JavaScript and Canvas. Click a puppet to pose it, press Return to shoot a drawing, and press Space to play. Edits autosave in this browser. Use **Save JSON** to back up your sheet and **Open JSON** to restore it. **Shoot film** records in real time using MediaRecorder. Keep the tab active during recording. The browser approximates the film effects. The model-based Lab view, projects, the cutting table and the asset preparation tools need the local Python server.

Run `node build.mjs` to generate the static editor in `dist/`, then serve that directory over HTTP. CI tests the editor in Chrome, renders the committed sheet with Python, and checks the MP4. Successful main builds publish both to Pages. Browser edits stay on your device.

A silhouette-animation studio after Lotte Reiniger (first project: *At the lake of Wak-Wak*).

A digital version of Lotte Reiniger's process. Puppets and sets are cut from references, stick figures and keyed poses direct them, and a light box films them. Generative models help at two stations only:
- **Cutting table:** sketching new characters to cut.
- **Render pass:** the film lab.

The scene format and puppets don't depend on the renderer, so H3 or another diffusion pass can render the same scene later.

## Stations and files

| Station | File | What it does |
|---|---|---|
| Lift paper | `paper.py` | Alpha is how much backlight the paper blocks. The backlight is a smooth bright envelope, so tints and vignettes divide out. Thin set paper keeps its grey. |
| Cutting table | `cut_puppet.py`, `rigs/*.json`, `bend_test.py` | Joints and bones are marked on one frame. The cut has three steps. First, at each joint, a **seam** at the narrowest crossing of the paper, stopping where the paper ends. Second, every other pixel goes to the bone it reaches by travelling **along the paper**, so a strand of hair goes with what it grows from. Third, **overlapping tabs** on both sides of each joint plus a round hinge cap (`cap`, `tab`). Zones are optional; only the Sorcerer's skirt needs one. `bend_test.py` bends every joint about 30° both ways to show tears. |
| Spare parts | `gen_parts.py`, `doodles/make_doodles.py` | Replacement parts, as Reiniger cut them. Doodle the change on the part's canvas (`--canvas`): black adds paper, white cuts, grey keeps. sd-turbo img2img (2 steps, strength 0.5) redraws it as a scissor cut, only inside the doodled area, pinned to the same pivot. `--pick k` installs one. Scenes cue them with `swaps=[(t, {part: name})]`: cut in, never tweened. |
| Cutting table (new characters) | `gen_character.py` | sd-turbo makes one-step sketches of a paper-cut character, which are then cut exactly like film frames. |
| Sets | `cut_set.py` | An empty plate is split into `front` (solid paper: palms, ground, mask) and `back` (translucent layers). |
| Long papers | `cut_long.py` | For pans and walks in place: the groves of a set's front paper are cut free along the paper (whole pieces, no straight cuts through fronds; frame-border cuts torn ragged; the iris removed), some turned over, and laid along a strip N frames wide on a new ground row with sloping mounds and grass tufts. The back's distant forest band is laid end to end with soft joins, its holes where the near palms stood inpainted. Everything wraps, so the two ends meet. |
| Puppets | `puppet.py` | Each part keeps its source-frame coordinates, so a pose is one rotation per part. `retarget()` turns a stick figure into a pose. |
| Stage | `stage.py` | Shot on twos by default (`Scene(on=2)`): paper moves, then holds two frames while the film effects keep running. Turning round is a cut. Props are jointed puppets too (the phoenix beats its wings through held drawings); nothing is scaled. Actors on paths, with a walk generated from distance travelled (`profile` or `hop` gait), keyed gestures (`_lean`, `_y`), props, and a stick-figure workbench view. |
| Light box | `lightbox.py` | Light is `tint * prod(1 - opacity * alpha)`, back to front. `Film` adds grain, flicker, gate weave, soft projection and dust. |
| Render pass | `train_pass.py`, `genp.py` | A pix2pix UNet trained on (stage-style rebuild of a film frame → the real frame). It restores crisp scissor edges, uneven tint and paper layering. |
| Scene | `wakwak.py` | The demo scene, rendered with either the copied Sorcerer or the new Wild Man. `--pass model.pt` adds the render pass. |

## The studio app (trick table)

```
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt   # once
.venv/bin/python server.py            # http://localhost:8765; opens the last project; defaults: --assets library --pass library/pass.pt
.venv/bin/python server.py --project <folder> --port 8766    # open this one first (made if it is not there); its parent is the projects folder
```

A local web app for building a sequence by hand, Reiniger-style. Files: `server.py` (stdlib HTTP, renders on demand), `app/index.html` (the room), `sheet.py` (the exposure sheet and its operations, plus a CLI).

- **Projects** (header, beside the title): every film is a folder in `projects/`. Open one, start a new one (name, set, light), duplicate one to try a variant, or throw one away.
  - The title is only in the sheet, so renaming a film (click its title) keeps its folder name.
  - The film is in the address (`/?project=<folder>`), so two tabs can hold two films. Each keeps its own undo until the server restarts.
  - Duplicating copies the sheet and its sounds, not the shot `film.mp4`. Thrown-away projects go to `projects/.trash/`; move the folder back to restore one.
- **The exposure sheet** (`projects/<name>/sheet.json`) is the film: a list of drawings, each held for 1–4 exposures. A drawing records every cast member's position, tilt, facing, joint angles, spare parts and visibility. What is on the sheet is exactly what is shot; nothing is interpolated at render time. Depth (scale) is fixed per cast member.
- **Shelf:** the cast on the table (paper discs, each with its thread colour) and the paper library to add more.
- **Table:** drag a hinge to bend a limb, drag the square to move a puppet (shift keeps the height). Views: Table (bare light box, onion skin), Film (camera artefacts), Lab (the render pass).
- **Shoot** (return) keeps the drawing and lays out a copy to move next. **In-between** inserts stepped drawings towards the next one (facing and spares hold, then cut). **Travel** (T, then click) lays out a walk, hop or wingbeat with the puppet's own gait, turning as a cut.
- **The strip** shows every drawing as a picture (the slider sets their size). Drag across it or shift-click to pick several drawings; ⇧←/→ stretches the pick, ⌘A takes all, Esc goes back to one.
  - **What you change with several picked changes in all of them.** Moves, bends, slides and camera moves are added to what each drawing already has, so a walk keeps walking; spares and visibility are set; "Rest pose" and "Back to place" give all of them the same. 1–4 sets every hold.
  - **Drag the picked drawings** along the strip to move them. ⌘C, ⌘X, ⌘V, ⌘D and Delete copy, cut, paste after, duplicate and remove. ⌥←/→ jumps 12 drawings.
  - CLI: `delete_range <i> <j>`, `hold_range <i> <j> <hold>`, `move_range <i> <j> <to>`.
- **Pan and zoom** the work view: drag the empty table or scroll to pan, pinch or ⌘-scroll to zoom, `=`/`-`/`0`. Zoomed regions are re-rendered from the full-resolution paper, so edges stay sharp; Film and Lab views are shot whole and cropped.
- **Set papers** (right panel when no puppet is held): the stack front to back, cast planes included. Show/hide, density (tissue to card), reorder, add or remove papers, and slide a paper by dragging on the table. Slides are stored per drawing (`drawing.set[id] = {dx, dy}`), so in-betweens turn them into pans and parallax; "Same in all drawings" pins it. Sheet-level stack: `sheet.layers`.
- **Endless papers and pans:** a paper's edges can be bare, `repeat` (tiled) or `mirror` (folded, so there is no seam): a wrapping paper can slide forever, like a cycled pan background behind a walk in place. "Pan from this drawing" slides the selected paper steadily by N px over the next drawings and leaves it there (`python sheet.py <sheet> pan <i> <paper> <dx> <n>`); it adds to existing slides, so run it on two papers with different distances for parallax.
- **Walk in place** (puppet panel): the camera follows the puppet. It walks or flies N px with its own gait (as Travel, 7 px a drawing) but stays where it is; the papers scroll the other way by their parallax (default ×1 in front of the back cast plane, ×0.5 behind it; set per paper), and the rest of the cast moves with the world. Later drawings keep the scrolled world. CLI: `python sheet.py <sheet> walk_in_place <i> <cast> <signed dx> <n>`. Papers wider than 1.6 frames are long papers: they keep their shape on the table and are laid with repeat on; a `back.png` gets parallax 0.5.
- **Camera** (top of the table panel): each drawing can carry `cam = {x, y, z}`. On the table it shows as a frame: drag its edge to move it, a corner to zoom (1–4×), or select it and drag anywhere on the empty table. Film, Lab, projection and export are shot through it, and each plane slides by its own parallax (papers by theirs, the front cast plane ×1, the back cast plane ×0.5), so a camera move is a multiplane move; the zoom is the lens, the same for every plane (moving along the camera axis, the one place scale is allowed). In-betweens move the camera too; "Camera move from this drawing" lays an eased move over N drawings and the camera stays there (CLI: `python sheet.py <sheet> camera <i> <dx> <dy> <zoom x> <n>`). In Film view, dragging grabs the picture.
- **Camera follows** (puppet panel): from this drawing until the puppet stands still for 4 drawings or cuts away (a jump), the camera keeps it where it is in the frame, trailing a little as a hand on the crank would (lag 0.5), at the puppet's own parallax. Pair it with Travel and a long wrapping paper for a tracking shot; the other way round, Walk in place keeps the camera still and scrolls the world. Repeating papers now also wrap when the camera looks past their end. CLI: `python sheet.py <sheet> follow <i> <cast> [n] [lag] [vertical]`.
- **Project** (space) plays the sheet at film speed, holds included. **Shoot film** writes `film.mp4` (576 frames in about 6 s without the pass).
- **Sound:** drop an audio file (or a film, for its sound) on the studio, or pick "+ lay a sound…" in the table panel. It lies on a track under the strip. Drop it on the strip to start it on that drawing.
  - Drag a sound to move it, drag an end to trim it. Its panel has volume, fades, cut in two, and start here. Edges snap to drawings.
  - "Stays with its drawing" (the default under 10 s) moves a sound along when drawings are added, held or moved; "keeps its time" is for music.
  - Projection plays it in step, and stepping with ←/→ lets you hear what lies under each drawing. M turns sound off.
  - **Shoot film** mixes it into `film.mp4`; what runs past the last drawing is cut. The film is not shot if a file is missing.
  - Files are kept in `projects/<name>/sound/` and are not gitignored: check you may publish them before you push. The list is `sheet.sound` (see `sound.py`). The Pages editor keeps the track but does not play, show or record it.
- **Working with Claude:** notes on drawings are directions; Claude edits `sheet.json` or runs `.venv/bin/python sheet.py <sheet> <op> args…` (`shoot`, `delete`, `hold`, `inbetween`, `travel`, `add_cast`, `remove_cast`, `layer_all`, `pan`, `walk_in_place`, `camera`, `follow`). The app reloads outside edits within a second. Undo (⌘Z) covers both.
- `projects/wakwak_to_sheet.py` turned the scripted Wak-Wak scene into the first project: 288 drawings on twos.

## The cutting table (making puppets by hand)

Open it from the studio's header, or at `/cut`. It needs the local server; the Pages build does not have it. Files: `app/cut.html`, `app/cut.js`, `cutting.py`.

- **Drawers** (left): everything in `library/`, with search and tabs: puppets, their parts and spares, set papers, and your own scraps. Click or drag to lay something on the table. A puppet is laid out in pieces with its pins in.
- **Cut:** a shape drawn on the bare table comes out of fresh black card. A line across a piece splits it; a loop takes a shape out. With "Leave a tab and pin it" both sides keep a round of paper about the cut and the pin goes in, so one cut makes a working joint. A cut that does not go all the way through does nothing.
- **Draw** and **Scrape** add and remove paper. **Glue** joins the picked pieces. **Pin** goes through two overlapping pieces; click a pin to pull it out.
- **Hand:** a pinned piece swings on its pin with everything that hangs from it, the body carries the whole figure, loose pieces slide. ⌥ slides a piece under its pins.
- **Bring in a picture** (button, drop or paste): lift the dark or light parts as paper, or lay it under the table as a tracing guide.
- **Names make it move.** `thigh_f`/`thigh_b` (and shins) walk, `thigh_l`/`thigh_r` dance, `wing_f`/`wing_b` fly. "Try it out" plays the gait on the table. Draw side views facing right.
- **Keep puppet** writes an ordinary puppet to `library/pup/<name>/`; it appears on the studio's shelf at once. The way it lies is its rest pose. The original puppets can be opened and saved under a new name, but not saved over. Spares are not carried over.
- The table is kept in `library/bench.json`; whatever is replaced or thrown away goes to `library/.trash/` (both gitignored).

## Run

```
A=library            # pup/ (cut puppets), sets/ (set papers), full/ (source frames), train/ (render-pass training frames), pass.pt
P=.venv/bin/python
$P cut_puppet.py rigs/achmed.json $A/full/f_533.png $A/pup/achmed
$P cut_set.py $A/full/f_1044.png $A/sets/lake 0.58
$P cut_long.py $A/sets/lake $A/sets/shore 4 1       # a 4-frame shore that wraps (5664x1080)
$P wakwak.py $A out/wild wildman [--pass $A/pass.pt]  # the scripted scene, as a film
$P train_pass.py $A/train $A/pass.pt 4000             # retrain the render pass (pass.pt: 4000 iters, 0.165 s/iter, about 11 min on an M4 Max)
# sd-turbo sketching helpers (gen_character.py, gen_parts.py): uv pip install -r requirements-gen.txt
```

Sources: *Die Abenteuer des Prinzen Achmed* (1926), the BFI tinted print as hosted on English Wikipedia (1416×1080, 65 min). It is public domain in the US only and protected in the EU until the end of 2051. Frames used:

| Frame | Used for |
|---|---|
| 8:53 | Achmed |
| 7:35 | Sorcerer |
| 17:24 | Lake plate |
| 16:23 | Phoenix |

## Known limits
- **The second-pass cutter fixes most tears at joints** (see `bend_test.py`). What remains is a short straight cut at the Sorcerer's skirt hem.
- **Spares are doodled one at a time.** There's no library per character yet. Mouths are subtle at film scale.
- **Recutting a puppet keeps the spare registrations, but not their positions.** If a recut moves a part's crop, regenerate its spares.
- **Profile puppets can't turn their heads.** Turning is a card flip of the whole figure, as in the film.
- **Feet are cut off at the bottom of the source frames.** The ground strip of the set hides them, as Reiniger's ground rows often do.
