# 3D counting sequences (src/tools/render3d)

Renders a counting sequence from a phone's point of view. A hand tosses a card onto the pile or
places it gently. The card turns in flight, slides and stops. In other sequences the hand takes cards
off the pile, and often another hand holds cards beside it. Blender renders it with the shadows of
the hand and the phone - hard under a small lamp, soft under ceiling lamps and a window - real
motion blur, glossy cards and tables that mirror a lamp over the table, and a tone curve and
exposure like a phone's. A frame's label starts from the scene's geometry, with the 2D generator's
rules. A glare check on two small extra renders then turns a card whose value a mirrored lamp washes
out into a negative. Why this exists, what it showed and how it relates to the 2D generator is in
"3D counting sequences" in
[context/architecture/data-pipeline.md](../../../context/architecture/data-pipeline.md).

| File | What it does |
|---|---|
| `scene.py` | Decides what a seed means: cards, pile, the path of a laid card or of the cards taken away, the hand, the cards another player holds, table, the cards' finish, lamps and white balance, camera and its shake; holds the tone curve, the highlight roll-off, the exposure rule and the glare rule. Pure Python, no Blender. |
| `render_table.py` | Runs inside Blender: builds the scene `scene.py` resolved, meters the exposure, renders the frames asked for as linear light and puts them through the tone curve, measures glare on the top card and writes the labels. |
| `hand.py` | Defines the joints of the two grips, builds the Blender armature and keys the wrist and fingers. |
| `hand_mesh.py` | Builds the continuous skin, nails and materials and assigns the skin weights. |
| `check_hand.py` | Checks the deformed mesh and its grip inside Blender. |
| `interior.py` | Builds the table, chairs, floor and room in the table's coordinate system. |
| `materials.py` | Sets up the Principled BSDF shared by the Blender scripts. |
| `make_dataset.py` | Renders a dataset of many sequences in the layout of the 2D generator. |
| `test_scene.py` | Checks `scene.py` without Blender; CI runs it. |

## Prerequisites

Blender 4.2 or newer - it was built and measured with **Blender 5.2.1 LTS**. `make_dataset.py` and
the Dataset Tool look for `$BLENDER`, then `/Applications/Blender.app`, then `blender` on the path.
Nothing else: the scripts use Blender's own Python with the numpy it ships, the standard library,
and the card scans in `data/cards`.

## Reference recordings and motion

The local recordings in `output/sessions/` are useful for comparing timing, framing and light.
They are not inputs to the renderer. The ten CSV logs have 186 rows with `committed=1`.
The longer side of the detected box, `max(w,h)`, spans 34 / 39 / 57 % of the frame at the
10th / 50th / 90th percentiles. Those are detections and can include mistakes. In
`20261009-211211` the card enters from the left around frame 435 and reaches the pile by
frame 441. Frame 65 of `20261009-203218` shows the grip on the rim, the curled fingers,
the wood grain and a place mat. Frames 170–183 of `20261009-205651` show the table edge,
the chair beside it and a reflection crossing the print. Frame numbers here start at zero.

The following choices approximate those observations. The shares and speeds are assumptions.

- A toss (70 %) leaves the hand 40–65 mm above the pile at 0.7–1.2 m/s horizontally.
  A gentle placement starts its fall at 25–31 mm and 0.06–0.19 m/s. Both keep their horizontal
  speed in flight, fall under gravity and slow to a stop over 55 ms on the pile. This is a
  prescribed path with rigid cards. The pile stays still on impact.
- The thumb presses from above and the index finger supports the card. The hand opens at release
  with a smaller movement for a gentle placement. The extra height above the pile leaves the
  index finger space to withdraw. Hand size, skin tone, curl and handedness vary. Most hands
  are light. In the recordings the linear colour of the skin is 0.45-0.73 / 0.25-0.38 / 0.20-0.34
  (red / green / blue) of the card paper beside it; a light rendered hand measured
  0.68 / 0.36 / 0.25.
- In 60 % of the scenes (`HELD_SHARE`) another player holds one to nine open cards the round has not
  dealt, swaying by about a centimetre. Half of them are a **fan**, spread by 8-17° per card, beside
  or over the pile and 3-17 cm above the table. The other half are a **packet** (`PACKET_SHARE`): the
  cards lie on each other within 0-3° per card and 2 mm, upright or sideways in the hand, with the
  thumb across the top card, which shows almost its whole face. The card's centre is put 55-90 % of
  the way from the middle of the picture to its border and at most 35 % of the way up to the phone,
  so it is in view and mostly beside the pile. Frames 149-275 of `20261009-203218` show such a
  packet, and new models counted its king. Held cards never carry a label: only the card on top of
  the pile does. `held_fan: false` leaves them out and changes nothing else in the scene.
- In a fifth of a dataset's sequences (`TAKE_SHARE` in `make_dataset.py`) the hand lays nothing and
  **takes cards away**: one to four from the top of the pile, half the time the whole pile like a
  trick (`TRICK_SHARE`). The hand comes in open, the near rim rises by at least 24 mm to make room for
  the finger underneath, the grip closes, and the cards move as one rigid stack: dragged by 2-11 cm
  for 0.65 s, then out of the picture. The stack turns about the card on top and stays above the rest
  of the pile. Cards that stick out more than 3 cm behind the grip stay on the table, so fewer than
  asked for may be taken. Frames 200-275 of the same session show it. Taken cards lose their label
  when the rim starts to rise; until the grip has closed, 0.18 s later, the frame is ambiguous and
  left out. From then on the label belongs to the next card, if it lies free.
- The pile radius varies from 0.20 to 0.48 card heights. The camera aims up to 0.29 card
  heights off centre on each axis. It favours views from above, particularly on the steady path.
  A fixed horizontal reference keeps the phone from spinning as it crosses the vertical.
- The wood shader bends fibres around a knot and sometimes adds a dark join between boards.
  The pores break up the reflection.
  EEVEE adds short-range ambient occlusion. Metering uses the luminance of the paper patch
  so the blue cast of the scans does not drive up the exposure.

### Hand rig

The armature has 21 bones. The forearm and wrist carry five metacarpals. The thumb has
two phalanges and each other finger has three. The bind pose grips the rim at the origin,
with the card extending along +X and its printed face towards +Z. The joint positions in
`hand.py` are estimates in millimetres. Mirroring the skeleton, skin and rotations gives
the other hand. One closed mesh spans the wrist, palm, webbing and fingertips. The nails
are faces of that mesh. The armature deforms the mesh before subdivision, using weights
blended across each joint. Pores and joint folds follow the skin during flexion.

`scene.joint_angles` drives each joint. The wrist rotation is compensated at the root so
the pads stay on the card during approach. At release the thumb lifts, the index uncurls
and the other three fingers open with a short delay between them. Blender also keys the
card and grip at the instant of release and through the first 65 ms, even between frames.
Contact follows a prescribed motion. There is no soft tissue or contact force simulation.
Taking cards away plays the same release backwards, at 0.7 of its speed.

Held cards need a second grip, `CRADLE` in `hand.py`: the index, middle and ring finger lie behind
the cards and the thumb reaches 32-52 mm across the face, at most 45 mm on a card held sideways. Its
fingers are lowered by the thickness of the packet. The skin comes from the same builder.

Run the pose checks from the project root. The second command needs a Blender render device.

```bash
python3 src/tools/render3d/test_scene.py
blender --background --factory-startup --python-exit-code 1 --python src/tools/render3d/check_hand.py
```

The Blender check covers both hands, throws, placements, taking cards away and held packets. It
checks topology, weights, mesh self-intersection and table clearance in 84 sampled poses. It also
checks the closest vertices on both sides of the card during the grip and a 0.1 mm tolerance for
penetration. These checks cover a sample of the possible poses.

### Framing

The tabletop is 0.80–1.03 m wide, 1.45–2.15 m long and 0.72–0.77 m high, with a 29–49 mm
thick top and a rounded edge. A chair, parquet, sometimes a rug, and a sideboard with books
sit beyond the edge. The camera focuses at the pile. The lens blurs surfaces farther away.
The dimensions, furnishings and split between views are assumptions.

| `framing` | View |
|---|---|
| `random` | Draws `edge` (55 %) or `centre` (45 %) once per sequence. |
| `centre` | Counts near the middle of the table, usually with the tabletop filling the frame. |
| `edge` | Positions the pile close to a long edge, allowing for card scatter and the rounded lip. |
| `room` | Looks across the cards towards the opposite chair at 53–59° from vertical. This more oblique view is opt-in. |

For a repeatable preview use `deck=german`, `played=5`, `table=wood` and `light=ceiling`.
Try `edge` with seeds 14 and 28 for the grip, seed 1 for a toss, and `room` with seed 7 for a
placement. The 600-image dataset and glare comparison below predate the furnished room, the hand,
the held cards and the taking of cards.

## A dataset

```bash
python3 src/tools/render3d/make_dataset.py --count 3000 --out output/dataset3d
src/training/.venv/bin/python src/tools/check_dataset.py output/dataset3d
src/training/.venv/bin/python src/training/train.py --variant c --train-data output/dataset3d
```

| Option | Default | |
|---|---|---|
| `--count` | required | images to write |
| `--out` | `output/dataset3d` | replaced unless `--keep` |
| `--seed` | `1` | decides every scene, in order |
| `--framing` | `random` | `random`, `edge`, `centre` or `room` (see [Framing](#framing)) |
| `--frames-per-sequence` | `2` | at most this many frames of each sequence, at least one, chosen from the seed |
| `--engine` | `eevee` | `eevee` is what the exposure metering and the glare check were validated on and renders about ten times faster; `cycles` traces the light |
| `--samples` | 16 for EEVEE, 32 for Cycles | per pixel |
| `--blender` | found | the Blender binary |

Four of five sequences lay one card, the fifth takes one to four away. The deck alternates, so half
the sequences are French and half German, like a 2D run; the pile holds 0-34 cards, a hand lays the
card in 90 % of the sequences that lay one, and the camera is held by hand in 70 %, steady in 15 %
and sweeps sideways in 15 %. The rest - table, light, finish, tilt, distance - is drawn per
sequence. Each sequence gives one or two frames, 1.5 on average; when cards are taken away, they
come from the time between the hand's arrival and the cards' departure. In a dataset from before the
packets and the taking, 600 images came from about 460 distinct scenes. Of 712 frames chosen for 600
images, 111 (16 %) were ambiguous and left out unrendered (`KEPT_SHARE` in `make_dataset.py` sizes
the last batch by that); of the 600 images, 62 % are positives, 10 % negatives because glare washes
the card out, and the rest negatives by geometry - covered, cut off, smeared, or no card on the
table yet.

The output is `images/`, `detect/labels/`, `locate/labels/` and `classes.txt`, the source of truth
of a generated dataset; at the end the script runs the CLI's `rebuild`, which derives the
classification folders and `data.yaml` from it as for any dataset. `render3d.jsonl` records every
chosen frame - what it was and why, how long it took, on which device, and the sequence's framing, light,
exposure and metered paper - and `render3d-summary.json` adds it up.

To train on such a dataset in the cloud it is rendered once and put into the run store; see
[src/training/pipeline.md](../../training/pipeline.md#the-fine-tuning-recipe).

## A job, as the Dataset Tool writes it

```bash
blender --background --factory-startup --python src/tools/render3d/render_table.py -- job.json
```

```json
{
  "cards_root": "data/cards",
  "output": "output/simulate",
  "mode": "preview",
  "engine": "eevee",
  "samples": 16,
  "sequences": [
    { "stem": "french-8-seed3",
      "params": { "deck": "french", "played": 8, "laid": 1, "table": "random", "light": "random",
                  "hand": true, "camera": "handheld", "framing": "edge", "seed": 3, "fps": 30, "size": 640 },
      "frames": null }
  ]
}
```

`frames` lists the frames to render, `null` meaning all of them. In `preview` mode the frames go to
`output/<stem>/NNN.jpg` with a `frames.json` beside them; in `dataset` mode to `output/images/` with
their label files, and the ambiguous frames are left out without being rendered. `engine` and
`samples` default to `eevee` and 16.

`params` are those of the *Simulate table* page: `deck` (`french`, `german`), `played` (cards
already on the pile), `laid` (cards laid during the sequence, 1.6 s each), `table` (`felt`, `solid`,
`speckle`, `checker`, `tartan`, `wood`, `laminate`), `light` (`ceiling`, `lamp`, `diffuse`, `hdri`),
`hand`, `camera` (`handheld`, `steady`, `sweep`), `framing` (defaults to `random`), `seed`, `fps` and `size`. `random` draws a value
from the seed. Two more are not on that page: `taken` (cards the hand takes away instead, up to
`played`; needs `laid` 0 and `hand`) and `held_fan`.

## Light, finish and tone

The values in this table are named constants in `scene.py`. A value is *measured* where the row says
what it was measured on, *calibrated* where it was fitted to real glare (below), and an assumption
otherwise.

| What | Value |
|---|---|
| Light (`LIGHT_WEIGHTS`) | `ceiling` 50 %, `lamp` 15 % (a lamp of 1-6 cm radius, 60-160 W, 0.7-1.6 m up and up to 1.1 m to the side, with hard shadows), `diffuse` 15 % (a 1.8 m source like a window), `hdri` 20 % (one of Blender's eight studio panoramas) |
| Ceiling lamps | 1, 2 or 3 (60 / 30 / 10 %), discs or rectangles 20-60 cm, drawn towards small (`0.2 + 0.4 u²` m), 40-150 W; pendants 0.7-1.2 m above the pile in 30 %, ceiling lights 1.4-2.0 m otherwise; the first within 35 cm of the pile, the others 0.45-1.2 m from it; the room adds 20-60 % of the light on the pile |
| Glare aimed at the pile (`GLARE_SHARE`, `AIMED_LAMP_SIZE`) | 30 % of all sequences (60 % of the ceiling ones): the first lamp is a small one, 5-15 cm across like a bulb or a spot (calibrated), put where the camera sees its mirror image on the laid card, on a point within 40 % of the card's width and height from its centre, at most 1.5 m to the side (lower if needed). Up to 8 points are tried for one the phone does not hide; when it hides all eight, the lamp stays at the last and `aim_seen` is false - 3 of the 3010 aimed sequences among 10 000 that `make_dataset.py` draws |
| Colour temperature | 2700-6500 K, drawn towards warm (`2700 + 3800 u²`, median 3650 K) |
| White balance | removes 20-70 % of the light's cast; the original renders had card white B/R 0.85 / 0.99 / 1.10 (10th / 50th / 90th percentile), measured on rendered positives, against 0.92 / 0.96 / 1.03 in `data/real/val` |
| Deck finish | glossy 60 %: a coat of weight 0.2-0.5 and roughness 0.1-0.22 (calibrated) over a base of roughness 0.4-0.6; matte 40 %: no coat, roughness 0.45-0.7 |
| Tables | felt 15 %, solid 10 %, speckle 10 %, checker 10 %, tartan 10 % (cloth, roughness 0.9), wood 30 % (roughness 0.35-0.6), laminate 15 % (roughness 0.3-0.5), both with a coat of weight 1.0 and roughness 0.05-0.3 and 0.1-0.35 |
| Tone curve | Blender's *Khronos PBR Neutral*: colours kept up to the paper, everything brighter compressed towards white. `scene.py` holds the curve itself and `render_table.py` applies it to the linear render; Blender's own view transform, a lookup table, differs from it by at most 1.4 levels in 255, at paper-like colours (`test_scene.py` checks ten colours) |
| Highlight roll-off (`ROLL_OFF_KNEE`, `ROLL_OFF_CEILING`) | above level 238 every channel bends smoothly towards 248, without a kink, so a mirrored lamp becomes a soft wash instead of a clipped spot, as on a phone. 238 is the real paper's 90th percentile below; 248 is measured: the cores of the real glare reach 244-247 in the darkest channel, and in `data/real/val` the darkest channel's 99.5th percentile inside a label box is at most 248 in 99 % of the boxes |
| Exposure (`PAPER_LEVELS`, `PAPER_CEILING`) | metered per sequence on a 2 cm patch of paper rendered at the pile: a neutral grey of the same luminance targets a level drawn from the real paper (quantiles 0 / 1 / 5 / 10 / 25 / 50 / 75 / 90 / 99 / 100 % = 133 / 145 / 162 / 203 / 221 / 229 / 234 / 238 / 240 / 244: the 90th percentile of the darkest channel in the 513 label boxes of `data/real/val`, measured), and no channel of the paper goes above 246, the 99th percentile of the real paper's brightest channel (measured) |
| Paper and ink | paper is the scans' measured colour (linear RGB 0.51 / 0.61 / 0.63 French, 0.47 / 0.60 / 0.64 German); ink is a tenth of it |

AgX and Filmic were tried and not taken: at the real paper level AgX turns the bells' yellow into
beige, and both squeeze the card white's B/R into 0.94-1.03, so a warm evening cast cannot be shown.

In the earlier 600-image dataset, paper on positives reached 182 / 229 / 240 (10th / 50th / 90th
percentiles of the darkest channel, against 203 / 229 / 238 real). Its brightest channel reached
246 / 247 (50th / 90th percentiles) against 236 / 243 real. That meter targeted the weakest
channel of the scanned paper, which made the ceiling decide exposure in about two thirds of scenes.

Blender writes every frame as linear OpenEXR without the exposure; `render_table.py` multiplies it
by the metered exposure, applies the tone curve and the roll-off with numpy and writes the JPEG at
quality 90. Before a job it checks that its numpy copy of the curve gives what `scene.py` gives.

## What a frame says

`frames.json` holds the sequence's scene, the renderer, the `exposure` (in stops) and the
`metered_paper` (the linear paper colour at the pile before it), and one record per frame:

| Field | |
|---|---|
| `kind` | `positive`, `negative` or `difficult` |
| `reason` | why: `lies still and free`, `covered`, `smeared by motion`, `cut off by the border`, `touches the border`, `partly covered`, `blurred`, `no card on the table`, `glare washes out every corner`, `glare washes out pips`, `glare washes out the picture`, `glare over the pips`, `glare over the picture`, `being picked up` |
| `card`, `class_id` | the card on top of the pile - a laid card counts once it has settled |
| `corners` | its four corners in pixels: top left, top right, bottom right, bottom left of the scan |
| `visibility` | share of its face the camera sees, the least over the open shutter |
| `in_frame` | share of its bounding box inside the picture |
| `travel`, `motion` | how far its corners move while the shutter is open, in card heights: `still`, `slight`, `blurred`, `moving` |
| `flying_card` | a laid card is in the air |
| `taking` | where the cards to be taken away are: `resting`, `loosening` or `held`; `null` when none are taken |
| `glare` | for a card that lies still and free: the share of the face outside the corners that is `washed` out and `faint`, how many corners are washed out (`corners_washed`), the `least_contrast` left, the `peak` of the mirrored light against the paper on the card (its median), and the `spot`, the diameter of the area where the mirrored light reaches half its peak, in card widths |

The rules are the 2D generator's: a positive lies 3 px clear of the border, at least 95 % visible
and smeared by no more than 0.09 card heights; at most 85 % in frame, at most 70 % visible or
smeared by 0.25 or more is a negative; everything between is `difficult` and stays out of a dataset.

## Glare

A frame that passes those rules is checked for glare. Two renders at half size (`GLARE_SCALE`),
without motion blur and with 4 samples on EEVEE or 16 on Cycles (`GLARE_SAMPLES`), show the top card
printed as plain paper and as ink, both with the deck's gloss. At the 12 × 18 sample points, their
difference is the print and what they share is the mirrored light; both are kept at zero or above,
so a noisy render cannot give negative light. Through the tone curve and the roll-off, the darkest
channel of paper and ink gives the share of the print's contrast that is left, between 0 and 1 - the
same statistic the limit below was measured with. Below 0.15 a point is washed out, below 0.35 faint
(`WASHED_CONTRAST`, `FAINT_CONTRAST`).

| Card | Negative | Difficult |
|---|---|---|
| any | all four corners washed out - a corner is the outer 25 % of the width and 17 % of the height, washed out when half its points are | |
| value counted in pips: French 6-10, German 6-9 | 4 % of the face outside the corners washed out | any point washed out or faint |
| pictures, aces, German 10 | 35 % washed out | 10 % washed out, or 35 % faint |

**The washed-out limit is measured** on the glare that made the shipped model read a Schellen 9 as a
6, in frames 76, 79, 82 and 85 of the evening session `20261009-203218` (corners of the card marked
by hand, its face warped onto the scan and compared with it). The darkest channel's spread (5th to
95th percentile) inside a disc on the glare, against the spread in a ring 0.55-0.8 card widths
across around it, is 0.06-0.11 / 0.13-0.17 / 0.19-0.26 / 0.30-0.35 for discs 0.22 / 0.31 / 0.40 /
0.49 card widths across; point by point, in windows 0.2 card widths wide against the same windows of
the scan, the least that is left is 0.03-0.08. The core of that glare keeps about a tenth of the
print or less, its rim a fifth to a third, and 0.15 lies at the edge of the core. The faint limit,
the shares in the table and the area of a pip are assumptions. Any faint point on a pip card leaves
the frame out: that costs training images of cards under a light glare - more misses - so that a 9
with one faint pip is never taught as a readable 9. The rule does not ask where the pips are and
measures a grey ink, which red and yellow pips may keep better, so a readable card is sometimes a
negative rather than one counted wrong.

**Rendered glare against real glare.** The size of the aimed lamp and the coat of the glossy decks
are calibrated so that the rendered glare looks like the glare of the evening sessions. Measured the
same way on both - the card's face warped onto the scan, the darkest channel's spread in windows 0.2
card widths wide against the scan's, relative to the face's 90th percentile:

| | washed print, % of the face | bright spot, card widths | label boxes with ≥ 5 % of the darkest channel at 250+ |
|---|---|---|---|
| real, 8 frames of `20261009-203218` and `20261009-204652` | 4 / 13 / 21 % | 0.60 / 0.70 / 0.79 | 0 % |
| rendered glare negatives, 61 of a 600-image dataset | 0 / 4 / 19 % | 0.36 / 0.74 / 1.05 | 0 % |

The numbers are the 10th / 50th / 90th percentile. The mirrored light itself, before the tone curve,
reaches half its peak over 0.25 / 0.38 / 0.72 card widths; the tone curve and the roll-off widen it
in the picture. Larger ceiling lamps or a full coat make the glare broader and brighter than any
real glare measured. What is still different: the real sample is two sessions on one phone; renders
sometimes lay a broad veil of a large ceiling lamp over the whole card, which the window measure
cannot see and the real sample does not contain; and the check's own washed share (11 / 39 / 81 %)
is larger than the image measure's, because it counts the blank paper between the pips as well and
is meant to err towards a negative. The real frames were measured outside the repository, on the
session recordings.

**The check against full renders.** On 20 scenes - aimed and other ceiling lamps, panoramas, a
window and a small lamp, on glossy and matte decks - the half-size check with 4 samples on EEVEE
agrees with full-size renders at 32 samples, both without motion blur, to 0.005 at the 99th
percentile of the 4320 points; 5 points land on the other side of a limit, and all 20 verdicts are
the same. On Cycles, half size at 16 samples against full size at 64, the difference is 0.019 at the
99th percentile, 32 points cross a limit, all 20 verdicts are the same, and no contrast falls below
0. Because the check and the exposure are measured on renders, a frame near a limit can be labelled
differently by EEVEE and Cycles or on another GPU; the scene itself stays the same. Between the
engines, 19 of those 20 verdicts agree - a matte ace is a positive on EEVEE and ambiguous on Cycles,
which mirrors a little more light off the matte base - and the metered exposure differs by 0.02
stops in the median and 0.37 at most.

## Speed

A dataset with packets and taken cards renders at about 1 image/s in each of four processes side by
side on an Apple M4 Max on mains power, so 24 000 images take about 1 h 40 min.

On an Apple M4 Max at 640 × 640, EEVEE with 16 samples took about 16 s for 36 preview frames
including metering and labels. The same job took about 12 s with the earlier hand and flat plane.
It used the German deck, five cards, wood, ceiling light and seeds 1, 7 and 13 with frames
4, 24, 29, 31, 33–36, 38, 42, 48 and 57 for each seed. Framing and the number of glare checks
can change, so the difference covers the whole update. The four full previews listed under
[Framing](#framing) took 121 s for 264 frames combined.

The following figures are from the earlier renderer on an M4 Max (40 GPU cores) at 640 × 640,
one card laid per sequence, with the GPU shared with other work.

| Renderer | Rendering alone | Everything | |
|---|---|---|---|
| EEVEE, 16 samples | 8 frames/s | a dataset at 2.5 images/s (600 images from 460 scenes in 240 s); a whole 66-frame sequence in 11-12 s | the default, and what the exposure and the glare check were validated on |
| Cycles on Metal, 32 samples, denoised | about 1 frame/s | not measured with the metering and the glare check | closer to a photo in reflections and soft light |

"Rendering alone" is a frame from Blender's render to the written JPEG; "everything" adds Blender's
start-up, building each scene, metering its exposure, the labels and the two glare renders of every
frame that would be a positive. A whole sequence takes longer when many of its frames need glare
renders.

The first frame of a Blender process takes a few seconds for EEVEE and about a minute and a half for
Cycles on Metal, which compiles its kernels once and keeps them. On an A100 nothing has been
measured yet: by Blender's benchmark database (Cycles, Blender 4.5, median scores) an A100 scores
about 3600-4200, an M4 Max with 40 GPU cores 5270, so Cycles would run at 0.7-0.8 frames/s there.
How to measure it on a pod is below.

## On a GPU pod

The training image carries no Blender. On a pod - Linux with an NVIDIA GPU - Blender is fetched as
it is published and run in the checkout:

```bash
curl -L https://download.blender.org/release/Blender5.2/blender-5.2.1-linux-x64.tar.xz | tar -xJ -C /opt
BLENDER=/opt/blender-5.2.1-linux-x64/blender python3 src/tools/render3d/make_dataset.py --count 300 --out /tmp/eevee
BLENDER=/opt/blender-5.2.1-linux-x64/blender python3 src/tools/render3d/make_dataset.py --count 300 --engine cycles --out /tmp/cycles
```

`render3d-summary.json` of each run says how fast it was and on which device. Cycles picks OptiX,
then CUDA; EEVEE needs the GPU's EGL, which NVIDIA's driver brings.
