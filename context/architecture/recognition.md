# Recognition: from the camera to a counted card

What both apps do with a camera frame until a card lies on the pile, and every value on that way that
decides what is shown or counted: where it is set, whether iOS and Android agree, and whether it is
measured or set by hand. It follows both code paths step by step.

## The premise

**Rather nothing than wrong.** A card counted that is not on the pile weighs far more than a card
missed. The player sees a missing card and adds it by hand; a wrong card goes unnoticed and the score is
off. Every value below is judged by false counts first, and so is every change to the training data.

## The way, and its values

| # | Step | Value | iOS | Android | Basis |
|---|---|---|---|---|---|
| 1 | Camera | back camera, wide lens; ultra-wide when chosen in the settings | the physical wide or ultra-wide camera | CameraX's back camera; the ultra-wide as a camera of its own or by zooming out | choice |
| 2 | Capture size | 1280×720; 1920×1080 with the ultra-wide lens | a fixed preset; the ultra-wide falls back to 720 | a request CameraX may answer with another size, which is not recorded | choice, not measured |
| 3 | Late frames | a frame that arrives during an inference is dropped | `alwaysDiscardsLateVideoFrames` | `KEEP_ONLY_LATEST` | same |
| 4 | Analysed square | the largest centred square of the frame: 720 or 1080 px | Vision's region of interest; with the colour correction, the same rectangle (`FrameGeometry`) copied out of the frame | CameraX's 1:1 viewport | same geometry |
| 5 | Colour correction | the colour of the light taken out before the model: one gain per channel makes the square's white neutral and keeps its mean brightness. The white is the mean of the brightest **10 %** (by r+g+b) of the candidate points of a **64×64** grid; a candidate is unclipped (brightest channel below **250**), not dark (at least **64**) and nearly grey (**chroma 0.3**: brightest minus darkest channel at most 0.3 of the brightest), so a white is found up to R/B 1.43. A frame with fewer than **1 %** candidates keeps the gains. Each frame moves the gains a tenth of the way to its white (**smoothing 0.1**, per analysed frame: 90 % after 22 frames, about 0.9 s at 25 frames a second, 2.2 s at 10); after the start of a count and after the torch is switched, the first **15** frames with a white take it directly. The gains are bounded to **0.67-1.5**, which the chroma limit never lets them reach (0.8-1.29). On by default; *Farbkorrektur* in the developer tools switches it off | `ColorCorrection`, `ColorCorrector`: a lookup table per channel (vImage) copies the square into a buffer of its own, which Vision analyses whole | `ColorCorrection`, `ColorCorrector`: a `ColorMatrixColorFilter` on the paint that draws the square into the model input | measured offline on 10 sessions: the chroma limit by stronger warm casts, smoothing and the brightest share in-sample; the grid, 250, 64, 1 %, the 15 frames and the neutral target set by hand (see "What is measured"); not measured on a device |
| 6 | Model input | 640×640 RGB, values divided by 255, the square scaled to fit | Vision crops and scales (`.scaleFit`); the corrected square it only scales | bilinear `Canvas.drawBitmap` | same size, different resampler, not measured |
| 7 | Model | YOLO11n detector over 72 classes, variant C, both files exported from the same `best.pt`; the bundled `models.json` names the run and commit | Core ML with built-in NMS, stored in **FP16** (5.3 MB) - Ultralytics stores every model with NMS that way - on Neural Engine, GPU or CPU as Core ML decides (`computeUnits = .all`) | LiteRT without NMS, **FP32** in the file (10.7 MB); on the GPU delegate where the phone supports it, otherwise on the CPU with four threads | different precision, not measured; no 8-bit quantisation on either side |
| 8 | Candidates | a box is considered when its best class scores above 0.25 | inside the Core ML NMS stage | `TensorDecoding`, called by `DetectorRecognizer` | Ultralytics default |
| 9 | Suppression | per class, overlaps above IoU 0.7 removed | the Core ML NMS stage | `TensorDecoding`, strongest first, then at most 20 boxes | Ultralytics default |
| 10 | Confidence | the best class's score, 0 to 1 | `observation.confidence × labels.first.confidence` - Vision's own confidence is the sum over all classes, its labels are those scores normalised to 1 | the score in the tensor | same |
| 11 | Live threshold | **0.6**: a detection below it does not exist for the app | `minConfidence` in `LiveDetectionModel`, applied in `DetectorRecognizer` | the same | set by hand, not measured |
| 12 | Deck filter | cards of the deck not in play are dropped before the stability rule sees them | `LiveDetectionModel` | the same | a round is played with one deck, chosen in the start sheet |
| 13 | Top card | the remaining detection with the highest confidence | `LiveDetectionModel` | the same | same |
| 14 | Stability rule | **Run** (*Serie*, default): the same top card in N frames in a row. **Majority** (*Mehrheit*): N of the last 2N−1 frames, with no other card that is not yet counted appearing more than once. N is 3, adjustable from 1 to 10 | `PileTracker`, `StabilityRule` | the same | both defaults set by hand, not measured; which rule is the better trade is reasoning, not a measurement |
| 15 | Pile | a card counts once; a card removed by hand is not counted again until another card, or none, has been on top; *Reset* empties the pile | `PileTracker` | the same | same, `check_pile.swift` and `PileTrackerTest` |
| 16 | Feedback | the tap and the tick sound for a counted card - never for a mere detection | `Haptics`, `CardSound` | the same | same |

The live threshold (11) and the stability rule (14) are what stand between a detection and a count. The
threshold decides which detections exist at all; the rule decides how long one has to last.

## Where the two apps differ

| Difference | What it can change | Known |
|---|---|---|
| Precision: iOS FP16, Android FP32 in the file - computed in FP16 on the GPU delegate, in FP32 on the CPU | scores differ from about the second decimal, so a card close to a threshold can go either way | not measured on devices; sessions of the same pile on several devices would show it |
| Model at release: with `run_id` blank, each platform's job of the Release workflow looks up the newest finished run by itself | a run that finishes between the two jobs gives the apps different models | pinning `run_id` avoids it |
| Torch: iOS at 60 %; Android at 60 % only where the phone reports strength levels, otherwise at full power | a burnt-out card face on Android phones without strength levels | not measured |
| Resampling from 720 or 1080 to 640: Vision's scaler against bilinear filtering without mipmaps | fine pips and indices alias differently, most with the ultra-wide lens | not measured |
| Capture size: a preset against a request | an Android phone may analyse another resolution than asked for, and nothing records it | not recorded |
| Pixel format: iOS asks AVFoundation for BGRA, Android asks CameraX for RGBA - each platform converts from the sensor's YUV itself | small shifts in colour, red against orange suits | not verified |
| Whether Core ML's NMS stage ranks and thresholds by the summed score | two overlapping boxes could resolve differently | not verified |
| Android keeps at most 20 detections | nothing in practice: the app reads one top card | accepted |
| Colour correction: iOS multiplies the full-resolution square through a lookup table before Vision scales it; Android multiplies the 640 input after bilinear scaling, through a colour matrix | the same gains, applied before or after the scaling; a value differs only by rounding, and where a channel reaches 255 | white, gains and smoothing agree to 10⁻⁹ in the shared cases; Android's colour matrix gives round(v·g) or one less on the emulator; replayed through each platform's code, the warm session counts the same cards |
| The torch going out by itself: Android follows the camera's reports, iOS knows only what it switched - a torch a hot iPhone turns off stays on in the light log, and the gains do not catch up at once | the correction follows the changed light at 0.1 per frame instead of at once | not measured |

## What is measured

- **Inference time per frame** of variant C: iPhone 17 Pro Max 15 ms, iPhone 14 Pro 30 ms, Pixel 7a
  50 ms, Nexus 5X about 3000 ms. The target is under 50 ms.
- **Accuracy** of the detector on the real validation set (`data/real/val`, 813 frames): mAP@50 0.908
  for the model trained on 200 000 images. This is the model alone, at Ultralytics' validation
  settings - not the apps' threshold and stability rule - and on the frames as they are stored, in the
  camera's colours, while the apps give the model the colour-corrected square. Corrected one frame at a
  time (no smoothing), the shipped model's reading at the apps' threshold names the right card on 481
  of the 513 frames with a card instead of 449, misses 22 instead of 47, and names a card that is not
  there on 21 frames instead of 18 (2 instead of 3 on frames with a card, 19 instead of 15 on frames
  without one). The validation set stays in the camera's colours, as the cases the apps save do.
- **Compute units** move a confidence in the second or third decimal: the same Core ML model on the
  Neural Engine against the CPU. In Python, GPU and CPU give the same values.
- **Colour correction**, offline on 10 recorded sessions of one iPhone (203 laid cards, the shipped
  model), scored against verified ground truth. Wrong counts - false and premature together, the false
  ones in brackets - and missed cards:

  | Rule | Without | With |
  |---|---|---|
  | each session's own | 15 (6) wrong, 21 missed | 7 (2) wrong, 22 missed |
  | Majority 3 | 15 (7), 20 | 6 (3), 18 |
  | Run 3 | 13 (5), 22 | 4 (2), 19 |

  Under each session's own rule it removes 10 of the 15 wrong counts, keeps 5 - three of them come
  earlier - and adds 2: a card counted before it lay and a card still in a hand. Most of the gain is in
  the two sessions under a warm lamp. Replayed through the iOS code on a Mac (Vision, Core ML, vImage)
  the own-rule numbers are 14 (5) → 6 (2) wrong and 18 → 24 missed. The worst warm session, replayed
  frame by frame through the Android code on the emulator, counts its 8 cards and 1 false card with
  the correction, as through the iOS code and in Python, against 4 right, 4 false, 2 too early and 2
  missed without it. Fed to the app in the simulator, the same recording gives 8 right and 1 false with
  the correction and 4 right, 3 false, 2 too early and 2 missed without it, in three runs each at about
  25 analysed frames a second.
- **The stand session** (ultra-wide lens, small cards close to the threshold) loses cards: 18 → 21
  missed offline, 14 → 23 through the iOS code. It is not the direction of the correction: on its
  frames after the camera's white balance settled, 20 of 26 cards reach the threshold in three frames
  or more; with 4.5 % more blue 13 do, with 4.5 % less blue 5, and with 3 % less brightness 19. The
  model is that sensitive to colour there, and the correction moves the colour by 4-7 %.
- **How the constants were chosen.** In-sample, 80 variants of smoothing, gain range, chroma limit,
  brightest share, grid, statistic and target all land at 5 to 8 wrong counts, so the sessions alone do
  not pick one; a leave-one-session-out choice among the first 74 gives 8 wrong and 23 missed. Smoothing
  0.1 and the brightest 10 % come from the in-sample table at chroma 0.2, where smoothing 0.1 and 0.2
  give the fewest wrong counts. The chroma limit decides how warm a light can still be corrected - with
  a limit c a white is found up to R/B 1/(1-c), 1.25 at 0.2 and 1.43 at 0.3 - and was chosen by laying
  the measured lamp cast and two stronger ones over every session (wrong, missed; each session's own
  rule):

  | Cast laid over | Without | Chroma 0.2 | Chroma 0.3 |
  |---|---|---|---|
  | nothing | 15, 21 | 6, 23 | 7, 22 |
  | blue ×0.875, green ×0.944 (measured) | 20, 93 | 6, 22 | 8, 23 |
  | blue ×0.8, green ×0.908 | 20, 128 | 12, 13 | 7, 24 |
  | blue ×0.75, green ×0.883 | 17, 152 | 13, 25 | 6, 21 |
  | red ×0.9, green ×0.97 (cool) | 8, 25 | 8, 24 | 7, 24 |

  Under Majority 3 and Run 3 chroma 0.3 has as few wrong counts as 0.2 or fewer in every row. Its price:
  a bright, warm surface passes for the white more often - in 4.4 % of all frames the white is warmer
  than R/B 1.25 (none at 0.2), varnished wood in the lamp's reflection among them, and the gains then
  make the picture up to 26 % bluer. In-sample, chroma 0.3 counts one card too early that 0.2 does not
  under each session's own rule, and changes nothing under Majority 3 and Run 3. The 15 frames taken
  directly at the start of a count changed no count.
- **Under a cool light** the correction does not help: 8 → 7 wrong under each session's own rule,
  6 → 7 under Majority 3, and the false counts among them rise from 2 to 3 and 4.
- **The target** is neutral. Moving the white only into the colour range of the validation set - B/R
  0.943-1.031 and G/B 0.980-1.053, the p10-p90 of this white on `data/real/val` - gives 7 wrong and 19
  missed, but 5 false counts against 2, and under the measured lamp cast 12 wrong against 6: fewer
  misses bought with more false counts.
- **Not measured on a device**, and no session was recorded with the torch on: the 15 frames taken
  directly after a switch of the torch are set by hand.
- **Cost of the colour correction**: 0.2-0.3 ms per frame on an M4 Max Mac (release build), 0.2 ms on
  the Android emulator; on a phone not measured.

The live threshold, the number of frames and the choice of the default rule are **not** among them:
they are set by hand.

## How a value is checked

- **On real sessions.** Record with *Session aufzeichnen*. The dataset tool's **Analyse sessions**
  replays the open sessions with another threshold and stability rule (tab *Settings*), exactly as
  `PileTracker` decides, lists the weakest cards (tab *Cards*), and shows from the session info which
  device, app, model and settings each session came from. See `context/architecture/data-pipeline.md`,
  "Session recordings".
- **With and without the colour correction.** *Farbkorrektur* in the developer tools switches it off;
  the session info records which way a session was counted (`color_correction`), the light log the
  torch and the gains of every frame, and the recorded video keeps the camera's colours, so one session
  can be replayed both ways in the simulator.
- **On the models.** `src/tools/compare_capture.py` runs a capture through both model files. It checks
  the models, not the apps: Vision's scaling, the Neural Engine's FP16, each app's resampling and the
  colour correction are not part of it. A capture holds the square in the camera's colours while the
  label in its name comes from the corrected square, whose gains are not saved with it.
