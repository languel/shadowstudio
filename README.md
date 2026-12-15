# Cutout studio (first demo: At the lake of Wak-Wak)

A digital version of Lotte Reiniger's process. Puppets and sets are cut from references, stick figures and keyed poses direct them, and a light box films them. Generative models help at two stations only:
- **Cutting table:** sketching new characters to cut.
- **Render pass:** the film lab.

The scene format and puppets don't depend on the renderer, so H3 or another diffusion pass can render the same scene later.

## Stations and files

| Station | File | What it does |
|---|---|---|
| Lift paper | `paper.py` | Alpha is how much backlight the paper blocks. The backlight is a smooth bright envelope, so tints and vignettes divide out. Thin set paper keeps its grey. |
| Cutting table | `cut_puppet.py`, `rigs/*.json` | Joints, bones and optional zones are marked on one frame. Each pixel goes to its nearest bone within its zone. Child parts get a round paper cap at the pivot (the hinge), sized by `cap`. |
| Cutting table (new characters) | `gen_character.py` | sd-turbo makes one-step sketches of a paper-cut character, which are then cut exactly like film frames. |
| Sets | `cut_set.py` | An empty plate is split into `front` (solid paper: palms, ground, mask) and `back` (translucent layers). |
| Puppets | `puppet.py` | Each part keeps its source-frame coordinates, so a pose is one rotation per part. `retarget()` turns a stick figure into a pose. |
| Stage | `stage.py` | Actors on paths, with a walk generated from distance travelled (`profile` or `hop` gait), keyed gestures (`_lean`, `_y`), props, and a stick-figure workbench view. |
| Light box | `lightbox.py` | Light is `tint * prod(1 - opacity * alpha)`, back to front. `Film` adds grain, flicker, gate weave, soft projection and dust. |
| Render pass | `train_pass.py` | A pix2pix UNet trained on (stage-style rebuild of a film frame → the real frame). It restores crisp scissor edges, uneven tint and paper layering. |
| Scene | `wakwak.py` | The demo scene, rendered with either the copied Sorcerer or the new Wild Man. `--pass model.pt` adds the render pass. |

## Run

```
A=$SCRATCH/achmed      # assets: full/, pup/, sets/, gen/
python cut_puppet.py rigs/achmed.json $A/full/f_533.png $A/pup/achmed
python cut_set.py $A/full/f_1044.png $A/sets/lake 0.58
python wakwak.py $A $A/out/wild wildman [--pass $A/pass.pt]
```

Sources: *Die Abenteuer des Prinzen Achmed* (1926), the BFI tinted print as hosted on English Wikipedia (1416×1080, 65 min). It is public domain in the US only and protected in the EU until the end of 2051. Frames used:

| Frame | Used for |
|---|---|
| 8:53 | Achmed |
| 7:35 | Sorcerer |
| 17:24 | Lake plate |
| 16:23 | Phoenix |

## Known limits
- **Cutting one picture into parts leaves seams** wherever the shape runs across a joint, such as hair, a cloak or a mane. Reiniger designed her puppets for jointing. The next cutting table should generate or draw characters as separate overlapping parts, like a character sheet with detached limbs.
- **Profile puppets can't turn their heads.** Turning is a card flip of the whole figure, as in the film.
- **Feet are cut off at the bottom of the source frames.** The ground strip of the set hides them, as Reiniger's ground rows often do.
