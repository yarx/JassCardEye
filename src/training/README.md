# Training

Trains the approaches to recognising the top card of a pile. One script, `train.py`, covers all of
them and runs on CUDA, Apple MPS or CPU - whichever the machine offers. How the training data is made
and what the variants' label formats are is in
[data-pipeline.md](../../context/architecture/data-pipeline.md); how a run happens on a rented GPU is
in [src/training/pipeline.md](pipeline.md).

The thesis compares three approaches, A, B and C, on the same data. After the thesis **only C, the
detector, is pursued.** A and B stay in the code and stay trainable - `train.py`,
`src/scripts/run_training.sh` and the `train` workflow accept them - but only C is developed further,
and only C ships in the apps. Their documentation stays, because the thesis rests on it.

| `--variant` | Approach | Task | Classes | Data | After the thesis |
|---|---|---|---|---|---|
| `c` | C: detector | detect | 72, or the cards of one deck | `detect/` | pursued - both apps ship one model per deck |
| `b1` | B, stage 1: oriented localisation | obb | 1 (`card`) | `locate/` | trainable, not pursued |
| `b2` | B, stage 2: classify the rectified crop | classify | 72 | `classify_crop/` | trainable, not pursued |
| `a` | A: classify the whole image | classify | 73, including `none` | `classify_full/` | trainable, not pursued |

Each starts from Ultralytics' pretrained YOLO11 weights of the chosen size - `yolo11n.pt`,
`yolo11n-obb.pt` and `yolo11n-cls.pt` for size `n` - which Ultralytics downloads into the working
directory on first use. They are not versioned.

By default **the synthetic dataset trains and the real photos validate**. That split is deliberate:
measuring on real frames is the only number that says anything about the domain gap. If the
validation set is missing, `train.py` warns and validates on the training data instead, and the
number it reports then says nothing about that gap.

## Setup

Prerequisites: .NET 10 (for the dataset) and Python 3.10 or newer.

```bash
# Python environment (macOS / Linux)
python3 -m venv src/training/.venv
src/training/.venv/bin/python -m pip install -r src/training/requirements.txt
```

```powershell
# Python environment (Windows)
py -m venv src\training\.venv
src\training\.venv\Scripts\python -m pip install -r src\training\requirements.txt
```

**NVIDIA GPU (Windows/Linux):** install the CUDA build of PyTorch *before* the requirements,
otherwise pip pulls the CPU-only wheel:

```bash
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
```

CUDA 12.4 is also what the pipeline's container image is built on.

**Apple Silicon:** nothing extra - the default wheel supports MPS and `--device auto` picks it up.

Ultralytics is pinned to the version the container image installs, so a run on a laptop and a run in
the cloud stay comparable.

### Data

`train.py` expects a generated dataset in `output/dataset/` and the real validation set in
`data/real/val/` with its derived parts rebuilt. How to generate a dataset and rebuild one is in
[src/tools/dataset/README.md](../tools/dataset/README.md). The shortest way to all of it is the
pipeline's own script, which generates, rebuilds, checks and trains in one go:

```bash
src/scripts/run_training.sh --variant c --count 500 --epochs 3 --no-upload
```

It **deletes `output/dataset/` first** and puts a dataset of the requested size in its place. It is a
bash script and has been run on macOS and Linux only.

## Running

```bash
src/training/.venv/bin/python src/training/train.py --variant c
```

Runs 20 epochs unless told otherwise - the same default the pipeline uses. The batch is not the
same: 16 here, 64 in `src/scripts/run_training.sh` and the `train` workflow.

| Option | Default | |
|---|---|---|
| `--variant` | required | `c`, `b1`, `b2` or `a` |
| `--deck` | `both` | `c`: `french` or `german` trains on this deck's cards only, numbered from 0; see [pipeline.md](pipeline.md#a-model-for-one-deck) |
| `--epochs` | `20` | |
| `--size` | `n` | model size `n`, `s`, `m` or `l`; the `train` workflow offers `n`, `s` and `m` |
| `--model` | | explicit weights; overrides `--size` |
| `--imgsz` | `640` | |
| `--batch` | `16` | |
| `--device` | `auto` | `auto`, `cpu`, `mps`, or a CUDA device such as `0` |
| `--workers` | Ultralytics' | dataloader processes; Ultralytics uses 0 on MPS, which makes decoding the bottleneck - try 8 there |
| `--close-mosaic` | Ultralytics' (10) | epochs at the end that run without mosaic augmentation |
| `--warmup-epochs` | Ultralytics' (3) | epochs spent ramping the learning rate up |
| `--fine-tune-rate` | | with `--model`: start at this low learning rate and train on instead of afresh |
| `--extra-data`, `--extra-repeat` | none, `1` | `c` and `b1`: a second training dataset, and how often an epoch sees it |
| `--whole-cards` | off | `c`: a card that mosaic or scaling cuts off loses its label |
| `--camera-colours` | off | `c`: the hues of the print vary as far as they do on [real cameras](#the-colours-of-a-camera) |
| `--camera-effects` | off | `c`: blur, noise, exposure, compression and a lamp's reflection on the training images |
| `--save-period` | off | keep the weights of every n-th epoch |
| `--train-data` | `output/dataset` | |
| `--val-data` | `data/real/val` | |
| `--name` | the variant | the name of the output folder |
| `--smoke` | off | one epoch at 160 px and batch 4, only to prove that everything runs |
| `--run-id`, `--artifacts`, `--report-as` | | the pipeline's hook for its per-epoch report; not needed by hand |

`--close-mosaic` and `--warmup-epochs` count epochs, not fractions, and are handed to Ultralytics
only when given. On a short run that matters: with 10 epochs, the default of 10 switches mosaic off
for the whole training, and three warm-up epochs are 30 % of it - pass about 2-3 and 1.5 there.

Results land in `output/training/<name>/` (git-ignored): `<variant>` by default, `<run id>-<variant>`
when `src/scripts/run_training.sh` calls it, which then copies the folder to `artifacts/<variant>/`.
The datasets are staged for Ultralytics under `output/training/_stage/<variant>/`. With `--deck`, the images
and labels of that deck are there as well: hard links to the images, and labels with the new numbers.

## Fine-tuning for fewer wrong counts

A wrong count costs more than a missed card, so what counts is a model that rather says nothing than
something wrong. The recipe that gets there trains on from a finished model for a few epochs instead of
starting afresh:

| Part | What it is for |
|---|---|
| Train on from the shipped model, four epochs, SGD from 0.002 down to a tenth, batch 32 | The model already knows the cards; it only has to unlearn guessing. |
| `--whole-cards` | The generator labels only cards that lie completely in the picture, but mosaic and scaling cut them afterwards and Ultralytics keeps the label. In a sample of 800 images 61 % of the labels lay on a card cut by more than 5 %, so the model learned to name a rank from half a card. |
| `--camera-effects` | Motion blur, defocus, a low-resolution readout, exposure, noise and compression, each on a quarter of the images. A lamp's reflection falls on 15 % of the cards; where it washes out a patch as large as a pip, the card loses its label. |
| Warm light, glare and wooden tables in the generated images | What the recorded sessions show; see [data-pipeline.md](../../context/architecture/data-pipeline.md#light-colour). |
| `--extra-data` with 3D sequences, as many images as generated ones | Hands, cards held open beside the pile and cards in flight, which the 2D generator does not draw. |
| `--close-mosaic 1` | The last epoch sees whole pictures. |

The exact command and the 3D dataset are in
[pipeline.md, "The fine-tuning recipe"](pipeline.md#the-fine-tuning-recipe).

Counted on the recorded sessions with `evaluate_sessions.py --rule run --frames 5`, the apps' default
rule, out of 203 laid cards. *Wrong* is false and premature together:

| Run | Trained on | Correct | Wrong | Missed |
|---|---|---|---|---|
| `20260917-0000-75d6401`, shipped | 200 000 2D images, 20 epochs | 166 | 10 | 30 |
| `20261222-2348-5c82469` | the same afresh, with today's generator and whole cards | 201 | 1 | 2 |
| `20261222-2350-5c82469` | the same, with camera effects as well | 198 | 2 | 4 |
| `20261223-0235-36ef0d5` | on from the shipped model, 60 000 2D | 181 | 0 | 22 |
| `20261223-0230-36ef0d5` | the same and 10 000 3D | 195 | 0 | 8 |
| `20261223-0329-914822c` | on from the shipped model, 10 000 2D and 10 000 3D | 195 | 1 | 7 |
| `20261223-0335-914822c` | the same with another seed | 198 | 0 | 5 |
| **`20261223-0413-914822c`** | on from the shipped model, 20 000 2D and 20 000 3D | 196 | 0 | 7 |
| `20261223-0417-914822c` | the same with another seed | 195 | 0 | 8 |

The runs of `914822c` also have the lamp's reflection among the camera effects; the earlier ones do not.

- **As recorded, the sessions hardly separate these models; harder pictures do.** They were counted again
  with darkness, blur, warm light, noise and smaller cards laid over them, 1218 laid cards with the
  originals. There `20261223-0413-914822c` counts none wrong and misses 42, the shipped model 61 and 532.
  Today that is `evaluate_sessions.py --conditions all`; it misses 44 instead of 42, because it draws other
  noise and rounds each picture to whole colour values, as a camera does.
- **On the real validation frames it holds as well.** `evaluate_real.py` finds 7 false counts instead of the
  shipped model's 19 in 813 frames (−1.5 points [−2.5 to −0.4]) and 491 instead of 448 of 513 cards. The two
  full trainings have 21 and 14 false counts there, no fewer than the shipped model beyond chance. These
  frames also pick each run's best epoch.
- **3D sequences keep the model from going shy.** Without them it stops counting wrong as well, but misses
  22 cards instead of 8.
- **A full training from the start is not enough.** It misses fewest cards on the sessions, but still counts
  one or two wrong.
- **What this does not show.** The recipe was chosen on these ten sessions of one iPhone, so they cannot
  confirm it. That takes new recordings, under a warm lamp, with both decks and on a second phone.

`src/tools/test_augmentation.py` checks which cards keep their label.

## Figures for the documentation

Runs of the box heads (`c`, `b1`) write publication-ready plots into their output folder:

| File | Shows |
|---|---|
| `results.png` | losses and metrics over the epochs (train and validation) |
| `confusion_matrix.png`, `confusion_matrix_normalized.png` | which cards get confused with which |
| `PR_curve.png`, `P_curve.png`, `R_curve.png`, `F1_curve.png` | precision/recall behaviour over the confidence threshold |
| `val_batch*_pred.jpg` vs `val_batch*_labels.jpg` | predictions next to the ground truth - good qualitative examples |
| `labels.jpg` | class distribution of the training data |
| `results.csv` | the raw numbers |

The classifiers (`a`, `b2`) write only `results.csv` and their weights: Ultralytics 8.3.155 cannot
plot classification training batches, so `train.py` turns plots off for them.

## Counting the recorded sessions

`evaluate_sessions.py` judges a model the way a counting app is judged: by what lands on the pile. It
runs the model over every frame of the sixteen recorded test sessions, takes the top card as the apps do,
counts it on a port of the app's pile with each session's own threshold and stability rule, and scores
every counted card against the verified ground truth in `data/real/sessions` - false, premature, early,
correct, and the laid cards it missed, false counts first. What each outcome means is in
[data-pipeline.md, "The session test set"](../../context/architecture/data-pipeline.md#the-session-test-set).

```bash
src/training/.venv/bin/python src/training/evaluate_sessions.py output/training/c/weights/best.pt --device mps
src/training/.venv/bin/python src/training/evaluate_sessions.py old/best.pt new/best.pt -v --json sessions.json
src/training/.venv/bin/python src/training/evaluate_sessions.py best.pt --rule majority --frames 3
src/training/.venv/bin/python src/training/evaluate_sessions.py french.pt --deck french --conditions all
```

The videos are not in the repository. The YARX Dropbox holds one ZIP per session; unzip them into
`output/sessions/`, where each becomes a folder `session_<time>_<discipline>/` with the `.mov`, `.csv`
and `.json` the app wrote, or point `--videos` at the folders. The detections of a model are cached in
`<videos>/_detections/`, keyed by the weights file's content and the device, so the first run of a
model decodes and detects all 16 987 frames - about three minutes on an M4 Max with `--device mps`, and
five times as many with `--conditions all` - and every later replay with another `--threshold`, `--rule` or `--frames` takes seconds. Ultralytics stops
non-maximum suppression after a time limit and returns an empty frame when it is exceeded, which
happens when other jobs share the GPU; the script lifts that limit.

| Option | Default | |
|---|---|---|
| `weights` | required | one or more `best.pt`; each is scored in turn |
| `--videos` | `output/sessions` | the folder holding the session folders |
| `--truth` | `data/real/sessions` | the ground truth |
| `--sessions` | all | only sessions whose name contains one of these |
| `--deck` | all | only the sessions played with this deck; a model of one deck is asked this way |
| `--conditions` | `clean` | the pictures to ask: `clean`, `dark`, `blur`, `hot`, `noise`, `far`, or `all` ([what they are](../../context/architecture/data-pipeline.md#the-session-test-set)) |
| `--threshold`, `--rule`, `--frames` | as recorded | instead of each session's own threshold, rule (`run`, `majority`) and number of frames |
| `--device` | Ultralytics' choice | `cpu`, `mps` or a CUDA device |
| `-v` | off | list every false, premature, early and missed card |
| `--json` | none | write every number and every counted card there |

The first ten sessions are what the generator's light colour and glare were measured on, so a gain on them
has to be confirmed on the six recorded after that.
## Counting on the real frames

Ultralytics' validation ranks boxes and classes (mAP). What a counting app does on a frame is harsher:
the best detection of the deck in play above the threshold of 0.6 names the right card, the wrong one, or
nothing. `evaluate_real.py` asks every frame of `data/real/val` exactly that and counts the answers:

```bash
src/training/.venv/bin/python src/training/evaluate_real.py output/training/c/weights/best.pt output/training/other/weights/best.pt
```

| Column | |
|---|---|
| `correct` | the card on the frame, out of the frames with a card |
| `missed` | nothing above the threshold, on a frame with a card; the next frame can still count it |
| `false counts` | a card named that is not on the pile and is not the next one to be laid, out of all frames |
| `on a card`, `on empty` | the false counts on frames with a card and on frames without one, out of each |
| `harmless` | frames that named another card than the label, but one already on the pile or the one about to be laid |

A video shows one pile laid in order, so for every frame it is known which cards already lie on the pile -
those labelled on it or before it - and which comes next. Naming one of them puts nothing wrong on the
slate: the pile counts a card once, and the card in the hand is on it a moment later. Every other card is
a false count. A photo is a pile of its own, so there any other card is one. The videos lay a whole deck,
so late in a video most cards are already on the pile; on a smaller pile - one team's tricks - more of
the harmless frames would be false counts.

The frames come from 15 recordings, and the frames of one video are not independent. Every rate is
therefore given with a 95 % interval from 2000 resamplings of the recordings (seed 0), and with several
models the difference of each to the first is resampled on the same recordings; a difference whose
interval spans zero is marked *could be chance*.

Single frames: the stability rule, which needs several frames to agree, is not applied, so these are the
raw errors it has to catch. A `.tflite` - the model the Android app ships - is read through LiteRT and the
app's own decoding instead of Ultralytics; that needs `ai-edge-litert`, which the export environment for
Android has. `--json` writes every number, the intervals, and the outcome of every frame.

## Holding a new model against the old one

The apps ship one model per deck, and a new one replaces it only when it is at least as good on the same
data. The models are asked the way the apps are set - threshold 0.6, *Serie* of 5 - and each only with the
sessions and frames of its deck:

```bash
src/training/.venv/bin/python src/training/evaluate_sessions.py old/best.pt new/best.pt \
    --deck french --conditions all --rule run --frames 5 --device mps
src/training/.venv/bin/python src/training/evaluate_real.py old/best.pt new/best.pt --deck french --device mps
```

| Data | The new model must |
|---|---|
| the first ten sessions, as recorded and under the five harder conditions | count nothing wrong and miss no more cards than the old one |
| the six sessions of December 2026, the same way | count no more wrong and miss no more than the old one |
| `data/real/val` | have no more false counts and name no fewer cards than the old one |

What there is to beat is run `20261223-0413-914822c`, the last model over both decks. *Wrong* is false and
premature together:

| Deck | Data | Cards | Right | Wrong | Missed |
|---|---|---|---|---|---|
| French | first ten sessions, six conditions | 648 | 645 | 0 | 3 |
| French | December, six conditions | 432 | 432 | 0 | 0 |
| French | `data/real/val`, frames | 305 | 294 | 1 | 9 |
| German | first ten sessions, six conditions | 570 | 529 | 0 | 41 |
| German | December, six conditions | 864 | 860 | 0 | 4 |
| German | `data/real/val`, frames | 208 | 197 | 6 | 6 |

The false counts on `data/real/val` include those on frames without a card, 175 asked for the French deck and
139 for the German one. Its card-free photos belong to no deck and are asked for both.

The first run per deck, `20261227-1119-f36f92c-62605` for the French and `20261227-1125-f36f92c-56329` for the
German one, trained as [pipeline.md](pipeline.md) describes, does not meet the rule:

| Deck | Data | Right | Wrong | Missed | |
|---|---|---|---|---|---|
| French | first ten sessions, six conditions | 636 | 6 | 6 | worse |
| French | December, six conditions | 429 | 0 | 3 | worse |
| French | `data/real/val`, frames | 301 | 0 | 3 | better |
| German | first ten sessions, six conditions | 535 | 0 | 35 | better |
| German | December, six conditions | 853 | 0 | 11 | worse |
| German | `data/real/val`, frames | 193 | 6 | 11 | worse |

- **Neither names a card that was not there on the sessions.** The six wrong counts are one card, the eight of
  spades of `20260914-214608-110_obenabe`, once in each condition: it lies free beside the pile and is counted
  63 frames before it is laid on it. The count would end right.
- **What they miss more often are few cards**: in the December sessions the nine of clubs, three times, the
  six of bells, five times, and the nine of roses, three times. On `data/real/val` it is the tens of the
  German deck, missed or misnamed on 11 of 23 frames instead of 4.
- **The tens fail on [the colours of real cameras](#the-colours-of-a-camera)**, which the training images do
  not show.
- **`--whole-cards` in the base training makes them worse.** Two base trainings on the same 200 000 images
  fail on 4 of these frames without the option (`20261222-2341-5c82469`) and on 11 with it
  (`20261222-2348-5c82469`); with camera effects as well it is 12 for the new model and 13 for
  `20261222-2350-5c82469`. Fine-tuning alone does not repair it: both models fine-tuned from such a base fail
  on 11.
  The last model and four more runs of its series started from an older base training without the option,
  which fails on 8, and fail on 2 to 5 themselves.
- **The French deck shows the same pattern, less clearly.** As recorded and with noise, the two models from
  such a base miss 6 and 7 cards of the first ten sessions and count the eight of spades too early; the five
  others miss 2 to 5, and one of them counts cards too early as well. Every one of these is a single
  training, and the last model is the best of its series, chosen on the first ten sessions and
  `data/real/val`.
- **Another epoch does not help.** None of the four fine-tuning epochs and neither base training meets the rule.
- **With the wrong deck chosen, a model of one deck counts wrong cards**, because it knows no others: on
  eight of the sessions, as recorded, the French one counts 32 while 180 German cards are laid, the German one
  14 while 108 French cards are laid. The last model knew both decks and counted none.

## The colours of a camera

A camera does not only tint the paper, which the generator's
[light colour](../../context/architecture/data-pipeline.md#light-colour) covers. It moves the hues of the
print, each in its own direction and with the paper still white. In degrees, as medians over the cards of a
recording in `data/real/val` and in the recorded sessions:

| Print | Scans | Real recordings | Drawn by `--camera-colours` |
|---|---|---|---|
| Red | 2-6 | -8 to 30 | -10 to 30 |
| Yellow | 42-48 | 44 to 62 | 44 to 62 |
| Green | 136-148 | 90 to 146 | 90 to 150 |
| Blue | 198-204 | 192 to 224 | 192 to 224 |

The German tens carry a red banner, and a model that knows only the scans' red loses them. Shown generated
images with a typical camera's hues, the German model `20261227-1125-f36f92c-56329` names 20 of 34 tens instead
of all 34, and 12 cards wrongly instead of none.

`--camera-colours` draws one hue per colour and image. Five German fine-tunings of four epochs, the same in
everything the table does not name, show what it does and what it costs. The sessions are the first ten and the
December ones under six conditions:

| Fine-tuned from | `--camera-colours` | `data/real/val`: right of 208 | tens of 23 | wrong card | Sessions: right of 1434 | wrong | missed |
|---|---|---|---|---|---|---|---|
| the new model's base | no | 191 | 11 | 5 | 1393 | 0 | 41 |
| the new model's base | yes | 206 | 22 | 0 | 1387 | 3 | 45 |
| the new model's base, with the 3D sequences twice per epoch | yes | 204 | 21 | 2 | 1390 | 2 | 43 |
| a base without `--whole-cards` and `--camera-effects` | yes | 205 | 23 | 0 | 1382 | 5 | 47 |
| the new model's base, with 3D sequences that show held packets and cards being taken away | yes | 206 | 21 | 2 | 1389 | 0 | 45 |

- **Misread cards become rare**: none or two on the frames with a card instead of five. The frames of
  `data/real/val` helped to set the hues, so an independent recording has to confirm it.
- **Cards in the hand are counted instead, as long as the 3D sequences do not show them.** All ten wrong
  counts are in `20261009-203218`, on a card held beside the pile or being taken off it, and all ten name that
  card correctly. With the option every epoch counts one to six cards wrongly there, without it none does.
  Showing the same 3D sequences twice as often hardly helps.
- **Showing them helps.** The last row used 24 000 images with [held packets and cards being taken
  away](../tools/render3d/README.md) in place of the 20 000 of `table3d-20k`, about 16 000 of either with a
  labelled card. It counts nothing wrong, and it is the first German model that meets the rule above: on both
  groups of sessions it counts and misses exactly as many cards as the last model, on `data/real/val` it names
  206 instead of 197 with 5 false counts instead of 6. The margin is thin: no epoch counts the held card any
  more, but the first three count one or two others wrongly, with noise or with smaller cards. It is one
  training, made for the very session that showed the fault.
- **A base without the strict options is not better**, so nothing here speaks for leaving them out of the base
  training. It is one training, and its base had learned both decks.
- **The French deck does not meet the rule with either.** Fine-tuned with the option it names 303 of 305 cards
  of `data/real/val` right, 301 without it. On the sessions it counts 1 card of 1080 wrong instead of 6 and
  misses 15 instead of 9. With the new 3D sequences as well it names 300, counts 2 wrong and misses 11. The
  wrong counts are always the eight of spades lying free on the table beside the pile. Neither generator draws
  such a card.

The option is therefore not part of a recipe yet.

## Exporting for the apps

Both apps run the same weights: `export.py` turns one `best.pt` into Core ML for iOS and macOS and
into LiteRT for Android, and puts each into the folder its app bundles.

| `--format` | Writes into | Files | |
|---|---|---|---|
| `coreml` (default) | `src/app/ios/Models/` | `JassCardEye-<variant>.mlpackage` | NMS is requested for the box heads: built in for the detector, so the app receives ready boxes, while Ultralytics leaves it out for the oriented box and the app decodes that tensor itself; a model with NMS is FP16 even without `--half` (Ultralytics does that), `--half` asks for FP16 for the others |
| `litert` | `src/app/android/app/src/main/assets/models/` | `JassCardEye-<variant>.tflite` and `.labels.txt` | no NMS - the app decodes the raw tensor; always FP32, so `--half` is refused |

Each format has an environment of its own, separate from the training one, because each exporter
needs a different PyTorch: the Core ML set an older one with a `coremltools` that matches it, the
LiteRT set a far newer one for `litert-torch`. Both are pinned, verified on Python 3.13, and use
Ultralytics 8.4.108 while training uses 8.3.155 - the weights file is the same either way. The
comments in the two requirements files record how each set was verified and which combination fails.

```bash
python3.13 -m venv src/training/.venv-export
src/training/.venv-export/bin/pip install -r src/training/requirements-export.txt
src/training/.venv-export/bin/python src/training/export.py --variant c --deck french

python3.13 -m venv src/training/.venv-export-android
src/training/.venv-export-android/bin/pip install -r src/training/requirements-export-android.txt
src/training/.venv-export-android/bin/python src/training/export.py --format litert --variant c --deck french
```

By default `export.py` takes `output/training/<variant>/weights/best.pt`, which is where a direct
`train.py` run leaves it. Weights from anywhere else need `--weights <path>` with a single
`--variant` - or come through `src/training/fetch_run.py`, which downloads a training run and exports it in
one step: `--approved` for the models a release ships, `--run-id <id> --export` for any other. Only that
way also writes `models.json`, the record of which run a bundled model came from
([src/training/pipeline.md](pipeline.md#getting-a-model-back-onto-the-phone)). `--out <dir>` exports somewhere
else, without touching what an app bundles.

The models carry fixed names because the apps look for them: `JassCardEye-c-french` and
`JassCardEye-c-german`, `JassCardEye-a`, and for the two-stage B `JassCardEye-b1` plus `JassCardEye-b2`.
`--deck` gives a detector the name of its deck, and `export.py` refuses weights that know other cards than
that deck's. A release bundles `c` for both decks and nothing else; the app READMEs describe how one is
prepared.

## Proposing a label for the Dataset Tool

`propose.py` lets the Dataset Tool have a label placed by variant B instead of clicked:
B₁ finds the oriented box, B₂ names the card on the rectified crop. The tool starts it once and keeps
it alive, and talks to it in JSON lines - one request, one answer:

```bash
src/training/.venv/bin/python src/training/propose.py --serve --b1 <best.pt> --b2 <best.pt>
# and, to see whether a set of weights answers at all:
src/training/.venv/bin/python src/training/propose.py --op locate --image photo.jpg --b1 … --b2 …
```

It runs the models and nothing else. Which box to take, how to order its corners, which way up the
card is, whether a confidence is good enough to preselect a class - all of that is the tool's
decision and lives in `src/tools/dataset/Viewer/Predict/`, where CI can check it without weights.
The weights come from a run that trained both stages, for example
`fetch_run.py --run-id <run-id> --variant b1 b2 --weights-only`; the tool takes the newest
downloaded run holding both. On CPU by default, which is fast enough for one photo at a time.

## In the cloud and in CI

`src/scripts/run_training.sh` runs the whole thing: the dataset once, every requested variant, the
results collected in `artifacts/` and uploaded to Azure when that is configured. The `train`
workflow runs the same script on a rented GPU. Its inputs, where the results end up and how to fetch
a run back are in [src/training/pipeline.md](pipeline.md).

`ci.yml` trains nothing - GitHub-hosted runners have no GPU - but on every pull request and on main
it generates a small dataset, and one per deck, and checks them, so a change that breaks what a training needs fails there
first.

## Notes

- Horizontal and vertical flips are disabled (`fliplr=0`, `flipud=0`). A mirrored card is a different
  card, so those augmentations would teach the model wrong labels.
- **Class names.** The detector (`c`) takes them from the dataset's `classes.txt`, in the class-ID
  order that `JassCardEye.Dataset.Cards` defines, so its indices are the class IDs. Trained for one deck, it
  has that deck's names only, in the same order, so its indices count from 0. `b1` has the
  single class `card`. The classifiers (`a`, `b2`) take their classes from the class folders, which
  Ultralytics numbers alphabetically, so their indices are *not* the class IDs. Every exported model
  carries its own names - in the Core ML metadata, in the LiteRT `.labels.txt` - and the apps read
  those, so the labels match end to end either way.
- **Hard links, not symlinks.** The staged datasets point at the generated images with hard links, or
  copies where a link is impossible. Ultralytics resolves a symlink before it derives a
  classification class from the parent folder, which would throw the class away.
- **Both splits of a classifier get the same class folders**, empty ones included. Ultralytics
  numbers the classes from the training folders alone, so a class that only occurs in validation
  would otherwise be out of range; `train.py` warns when validation holds a class the training data
  lacks.

## Files

| File | Purpose |
|---|---|
| `train.py` | trains one variant |
| `decks.py` | the decks, their cards, and a dataset narrowed to one of them |
| `dataset_files.py` | class names and file links, shared by `train.py` and `decks.py` |
| `augmentation.py` | the detector's own augmentation: whole cards, camera effects and a lamp's reflection |
| `export.py` | Core ML and LiteRT export, with one table of formats |
| `fetch_run.py` | lists training runs in Azure, fetches one, and exports it with its provenance |
| `notify.py` | the pipeline's Telegram messages |
| `propose.py` | runs B₁ and B₂ for the Dataset Tool's label proposals |
| `evaluate_sessions.py` | counts a model end to end on the recorded test sessions, false counts first |
| `conditions.py` | the harder pictures it can ask the same sessions with |
| `evaluate_real.py` | counts what a model names on each frame of `data/real/val` |
| `requirements.txt` | the training environment, `.venv` |
| `requirements-export.txt` | the Core ML export environment, `.venv-export` |
| `requirements-export-android.txt` | the LiteRT export environment, `.venv-export-android` |
