# Prompt lab: how should Seer word a story for FastPAN2?

Status: **INTERIM** (12:30, 2026-12-13). Numbers come from `docs/prompt-lab.json`, made by
`python3 -m pan_prompts.lab report --out`. Clips, scores and contact sheets are in `runs/prompt_lab/` (gitignored).

## Setup

- Dev pairs (tuning): `leftturn_t10_j189a_v0_rA`, `tbone_t10_j23b_v0_rB`. Held-out (confirm only):
  `tbone_t10_j189a_v0_rB`, `leftturn_t10_j23a_v0_rA`.
- Each pair: clips for story A and story B from the `_tx` start frame, seeds 1-4, 8 s unless noted. Scored
  against both `_tx` and `_ty` aftermaths, so "end err true" is the clip of the true story against its own aftermath.
- Story arms are built only from the story (narrated speeds and actions) and from what the start frame shows
  (poses -> image regions through the homography, car models and colours). Nothing from the aftermath.
  Same template for both stories.
- Outcome-word rule (`collid|crash|hit|impact|strike|struck|spin|rest|damage|wreck`): checked on the caption PAN
  actually used. In rewrite mode that is `result.json data.clip.caption`. Clips whose used caption breaks it are
  counted as **tainted** and left out of every metric.
- Metrics: valid = both cars tracked to the end with no long gaps (physics/track.py colour tracker); contact = centres
  within 1.2 (r1 + r2) for 3 frames (an upper bound, a close pass counts); end err = mean over the two cars of the
  distance from the clip's ending to the real rest pose (m); pair flip = with the median D per story, does the pick
  change correctly between `_tx` and `_ty`; extra car = a video model (gemini-4-carbon, fps 8) saw a vehicle that is
  not one of the two cars.

Arms: R0 short plain prompt (rewrite mode); R1 medium plain prompt (rewrite); R2 PAN's own rewrite of R1 seed 1,
sent raw with seeds 1-4; R3 our rich raw caption (builder `rich`: layout in image terms, distances, models, masses,
km/h, physics wording); R4 R3 with 1 s slices and image-space paths (`rich_fine`); S1 physics-lab S1-style
(`base`); CC R3 with real CCTV wording (`rich_cctv`); ZM R3 on a 0.7x crop of the start frame upscaled to full size
(cars about 1.4x larger, homography remapped); RN R3 without the "arrive at the same spot / meet" sentences
(ablation); RT R3 plus nose direction per slice (turns); EA-ED extra-car wording (below); `R3@6`, `R3@12` lengths.

## Results so far (dev pairs only unless the pairs column says otherwise)

| arm | clips (clean) | tainted: outcome words in used caption | valid | contact | contact&valid | extra car (n checked) | end err true (m) | end err false (m) | pair flips correct |
|---|---|---|---|---|---|---|---|---|---|
| R0 | 16 (15) | 1 ['impact'] | 27% | 33% | 13% | 62% (8) | 12.73 | 13.28 | 0/2 |
| R1 | 15 (12) | 3 ['rest', 'rests'] | 75% | 33% | 33% | 40% (5) | 7.83 | 7.87 | 1/2 |
| R3 | 4 (4) scored | 0 | 100% | 100% | 100% | - | 5.75 | 2.62 | 0/1 |
| R4 | 4 (4) scored | 0 | 100% | 100% | 100% | - | 5.72 | 2.57 | 0/1 |
| S1 | 8 (8) | 0 | 50% | 25% | 25% | 0% (1) | 10.22 | 7.76 | 0/1 |
| CC | 5 (5) scored | 0 | 100% | 100% | 100% | - | 5.38 | 2.0 | 0/2 |
| ZM | 4 (4) scored | 0 | 100% | 75% | 75% | 0% (4) | 6.1 | 4.97 | 0/1 |

Scoring lags generation (the machine is shared and heavily loaded); about 190 clips are generated, about 60 scored.
The R3/R4/CC rows so far are the leftturn story-A clips only. The final table replaces this one.

## Findings so far

1. **Rewrite mode = rewrite, then a raw render.** R2 (PAN's own rewritten caption sent raw with the same seed) gave a
   pixel-identical clip to R1 (mean abs frame difference 0.0 on every sampled frame). So the seed sets both the
   rewrite and the render, and "rewrite vs raw" is entirely a caption question. R2 now fixes one rewrite and varies
   only the render seed.
2. **PAN's rewriter breaks the outcome rule on its own.** 4 of 31 harvested rewrites contain banned words ("rest",
   "rests", "impact") although our prompts do not; 3 more use "contact". In rewrite mode Seer cannot guarantee the
   rule; raw mode can.
3. **The rewriter sees the start frame.** A one-line R0 prompt came back with a detailed scene description (yellow
   box junction, columned stone building, storefront with a red sign) and split into 1-3 timed events.
4. **Short prompts let the cars drive away.** R0: valid 27%, contact 33%, extra car in 5 of 8 checked clips. The
   blue car often leaves the frame and a new car (often a similar colour) enters from a side road; the tracker then
   follows the wrong car. R1 does better (valid 75%) but contact stays at a third.
5. **Rich raw captions (R3/R4/CC) get the cars to meet every time on the clips scored so far**, and on the T-bone dev
   pair the R3 contact sheet looks plausible (the cars meet in the centre about 1.6 s in and slide together toward the
   lower middle, near where the real aftermath is). But R3 says the cars "arrive at the same spot ... at the same
   moment" and "meet; ... shoves the lighter ... sideways". That passes the word list but describes a meeting;
   the RN ablation (same caption without those sentences) is running to separate richness from that sentence.
6. **Builder bug found and fixed on the way:** the story kinematics kept turning a left-turning car at 30 deg/s
   for the whole clip (a U-turn), so for leftturn story B the paths never met and R3 had no meeting sentences. Turns
   are now capped at 90 deg and the closest approach (< 10 m) counts as the meeting point. The 16 affected clips were
   moved to `runs/prompt_lab/_superseded/` and regenerated.
7. **Rewrite mining (31 rewrites, confounded by story):** contact went with "closes/closing the gap" (71% with vs 12%
   without) and with "swerve"/"creep" (the leftturn story A wording); "turn" and "cross" went with less contact. These
   track which story was told more than phrasing; not enough to pick wording from.

## Extra cars (high-priority axis)

PAN often adds city traffic that is not in the CARLA frame. Variants (all R3 otherwise, dev pairs, K = 4):
EA positive wording only, restated in every event ("The road is closed and empty; only these two cars are present." /
"Only these two cars are on the road."); EB no mention at all; EC style "Aerial footage of a closed test road: an empty
early-morning city junction..."; ED subjects say "one of exactly two vehicles in the scene, present from the first
frame to the last". R3 (the current default) says "No other vehicles or people are on the road."
Counting: a frame-difference blob detector was tried first and dropped (PAN re-renders building, sidewalk and
zebra texture every frame, so car-sized blobs showed up everywhere); the count comes from gemini-4-carbon watching the
clip with a fixed JSON schema (checked by eye on one R0 clip: a light-blue car really does enter from the top road at
about 4.4 s after the blue car has left). Results: pending.

## Not done yet / caveats

- Held-out pairs, R2, RN, RT, EA-ED and lengths are generated or queued but not yet scored.
- n is small: 4 seeds x 2 stories x 2 dev pairs per arm. Treat differences under about 25 points as noise.
- Clips scored after 12:24 are tracked at 12 fps (every second frame) to keep up; earlier ones at 24 fps.
- The tracker uses CARLA blue/red HSV thresholds: a recoloured car counts as invalid.

## Reproduce

```
python3 -m pan_prompts.lab gen --pairs leftturn_t10_j189a_v0_rA tbone_t10_j23b_v0_rB --arms R0 R1 R3 R4 S1 CC ZM RN RT EA EB EC ED --k 4
python3 -m pan_prompts.lab gen --pairs leftturn_t10_j189a_v0_rA tbone_t10_j23b_v0_rB --arms R2 R3@6 R3@12 --k 4
python3 -m pan_prompts.lab gen --pairs tbone_t10_j189a_v0_rB leftturn_t10_j23a_v0_rA --arms R3 R1 --k 4
python3 -m pan_prompts.lab score && python3 -m pan_prompts.extras && python3 -m pan_prompts.lab report --out
python3 -m pan_prompts.lab mine; python3 -m pan_prompts.lab sheet <clip_dir>
```
