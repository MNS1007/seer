# Seer-Crash: a counterfactual crash-testimony benchmark for world models

Two drivers give conflicting statements about a crash. Exactly one is true. Given the scene a few seconds
before the crash and the two statements, can a world model roll out each statement and tell which one
matches where the cars actually stopped?

Seer-Crash is a small, fully labelled set of CARLA crashes built for that question. Every number below
comes from a file in this repo, cited next to it. No new experiments were run for this page.

## Why it is useful

- **Paired counterfactuals.** Each pair has two cases with the same two statements and (nearly) the same
  start frame. In one case the aftermath comes from story X's real run, in the other from story Y's. A
  model has to read the aftermath to get both right, so the unit of scoring is the **pair flip**: the
  pick changes correctly with the truth.
- **The false story's real outcome is included.** Every case ships `false_aftermath.png` and
  `false_rest`, the aftermath the untrue story actually produces in the simulator. Real crash data
  almost never has this.
- **Metric ground truth.** Rest poses, tracks every 0.1 s, contact frame, impact side and an exact
  image-to-ground homography, so rollouts can be scored in metres, not just pixels.

## What is in it

| Set | Size on disk | Notes | Source |
|---|---|---|---|
| Main (`data/cases/`) | 58 cases = 29 pairs (17 left turn, 9 T-bone, 3 sideswipe) | 1248x704 overhead camera, CARLA 0.9.16, Town10HD_Opt | directory count; `docs/vlm-baseline.md` ("All 58 cases (29 pairs)") |
| Oblique (`data/cases_oblique/`) | 44 cases = 22 pairs | same crashes re-rendered from an oblique camera; 9 of the 11 held-out pairs | `docs/pan-judge.md` (13:06 / FINAL) |
| Photoreal (`data/cases_photoreal/`) | 10 cases = 5 pairs | start frame restyled to look like CCTV, cars kept within 0.2 m | `docs/photoreal.md` |
| Obstacle (`data/cases_obstacle/`) | 6 cases = 3 pairs | in progress; no doc and no results yet | none |

Crash types: T-bone, left turn across traffic, and sideswipe. Two cars only: a blue Tesla Model 3 (car A,
"blue sedan") and a red Audi TT (car B, "red coupe").

`docs/dataset.md` is the source for the file contract and how cases are built. Its "Current set" and
"Removed" sections are stale (28 cases): `tbone_t10_j23a_v0_rA` is on disk and is a dev pair.

**The data is not in git.** `data/` is gitignored. It can be rebuilt with the scripts in `carla/`
(see "Rebuild" in `docs/dataset.md`) or shared on request.

### Files per case

`data/cases/<pair_id>_tx/` and `_ty/` (full contract in `docs/dataset.md`):

- `pre_crash.png`: the scene about 2.5 s before contact (measured contact is 2.0–2.3 s later).
- `story_A.txt`, `story_B.txt`: first-person statements. The outcome-word regex
  `collid|crash|hit|impact|strike|struck|spin|rest|damage|wreck` is asserted absent.
- `aftermath.png`: where the cars stopped in the true run. `false_aftermath.png`: where they stop in the
  false story's run.
- `clip.mp4`: the true run at 20 fps.
- `meta.json`: `true_story`, `pair_id`, car models and colours, `rest_shift_m`, `separable`.
- `truth.json`: `pre`, `rest`, `false_rest` poses (CARLA world metres, yaw in degrees), `hit_frame`,
  `impact_side`, `speeds_mps`, `track`, and `pixel_to_ground` (3x3 homography).

The true story is balanced by construction (one `_tx` and one `_ty` per pair), and the runner is car A
in some pairs and car B in others, so neither letter nor road role gives the label away.

### Splits

Fixed in `docs/pan-judge.md` (held-out frozen 11:50, calibration 12:50) and in `pan_judge/fuse.py`
(`DEV`, `CAL`, `HELD`). Keep both cases of a pair in the same split.

- **Dev, 3 pairs:** `leftturn_t10_j189a_v0_rA`, `tbone_t10_j23b_v0_rB`, `tbone_t10_j23a_v0_rA`.
- **Calibration, 14 pairs:** `leftturn_t10_j189b_v0_rB`, `leftturn_t10_j189b_v1_rB`,
  `leftturn_t10_j23a_v0_rA`, `leftturn_t10_j23a_v1_rA`, `leftturn_t10_j23a_v1_rB`,
  `leftturn_t10_j532a_v1_rB`, `leftturn_t10_j532b_v0_rA`, `leftturn_t10_j532b_v1_rB`,
  `leftturn_t10_j719a_v0_rA`, `leftturn_t10_j719a_v1_rB`, `leftturn_t10_j719b_v0_rA`,
  `leftturn_t10_j719b_v1_rB`, `tbone_t10_j23a_v2_rA`, `tbone_t10_j23c_v2_rA`.
- **Held-out, 11 pairs (report only):** `tbone_t10_j189a_v0_rA`, `leftturn_t10_j532a_v0_rA`,
  `tbone_t10_j23c_v0_rA`, `sideswipe_t10_j10_v1_rA`, `leftturn_t10_j189a_v1_rA`,
  `leftturn_t10_j189a_v1_rB`, `leftturn_t10_j189b_v0_rA`, `tbone_t10_j189a_v0_rB`,
  `tbone_t10_j189a_v2_rB`, `tbone_t10_j189b_v2_rA`, `sideswipe_t10_j10_v1_rB`
  (same list as `HELDOUT_PAIRS` in `baseline/vlm.py`).
- **Excluded, 1 pair:** `sideswipe_t10_j10_v0_rA` (`separable: false`; the two stories' rest poses differ
  by under 3 m).

The `split` field inside `meta.json` predates this split (it reads `dev` for 6 cases and `heldout` for 52).
Use the lists above, not that field.

## Tasks and metrics

### 1. Story pick

Input: `pre_crash.png`, `aftermath.png`, both statements, car colours. Output: A, B or can't tell.

- **Pair flips** (primary): pairs where both `_tx` and `_ty` are called correctly. Chance for a random
  picker is 25% per pair. A wrong flip is a pair where both are called wrong.
- **Wrong-verdict rate**: wrong calls over all cases.
- **Abstain rate**, and accuracy on decided cases.
- Report Wilson 95% intervals; n is small.

A model that always prefers one story scores exactly 50% of cases and 0 pair flips, which is why cases
alone are not reported as accuracy (`docs/physics-lab.md`, "How the cases are used").

### 2. World-model rollout quality

Roll out each statement from the start frame, track both cars, and compare with the real aftermath.

- **Valid track %**: both cars tracked to the end with few gaps, no vanishing or recolouring
  (`physics/track.py`, `ending()`).
- **Contact %**: centres within 1.2 (r1 + r2) for 3 frames, r = equal-area radius (about 1.7 m), so the
  threshold is about 4.1 m. This is an upper bound: a close pass counts (`docs/physics-lab.md`).
- **Extra-car %**: a vehicle not in the start frame appears (judged by a video VLM in
  `pan_prompts/extras.py`; `docs/steering.md` instead counts duplicate blue or red car-sized blobs).
- **End error (m)**: mean distance over the two cars from the clip's last tracked pose to the real rest
  pose, for the true story and for the false story.
- **Still moving at end %**: a car moved more than 0.5 m over the last 15% of the clip
  (`tail_move_m_*` in `physics/track.py`). The `strict` filter in `pan_judge/score.py` also requires both
  cars in the last 5 frames.

### 3. Rewriter outcome leakage

If a model rewrites the prompt before rendering (as FastPAN2's rewrite mode does), lint the caption it
actually used for the outcome-word regex above. A caption that adds outcome words writes the ending into
the prompt, so the clip no longer tests the story. Report the share of rewrites that leak.

## Leaderboard

Every row states its evaluation set. "Frozen 11" is the held-out split above (22 cases). Wrong flips and
wrong cases are separate columns: a system can have 0 wrong flips and still miss cases.

### Story pick

| System | Set | Pair flips (Wilson 95%) | Wrong flips | Cases wrong | Source |
|---|---|---|---|---|---|
| gpt-6.3-astra (high), two stills + statements | Frozen 11 | 11/11 (0.74–1.00) | 0 | 0/22 | `docs/vlm-baseline.md` |
| gemini-4-carbon, same input | Frozen 11 | 11/11 (0.74–1.00) | 0 | 0/22 | `docs/vlm-baseline.md` |
| claude-fable-5-2 (high), same input | Frozen 11 | 11/11 (0.74–1.00) | 0 | 0/22 | `docs/vlm-baseline.md` |
| Physics sim ABC, 300 draws per story, eps 3 m (no video) | Frozen 11 | 9/11 | 0 | 2/22 | `docs/pan-judge.md` (FINAL controls; 13:40 audit table) |
| Same sim, K = 8 draws per story, frozen PAN rule | Frozen 11 | 6/11 | 0 | not stated | `docs/pan-judge.md` (FINAL controls) |
| FastPAN2, R3 rich captions K = 8, frozen rule | Frozen 11 | 6/11 (0.28–0.79) | 0 | not stated | `docs/pan-judge.md` (FINAL, headline and Fusion bullet) |
| FastPAN2, R3, pre-declared `disp` feature | Frozen 11 | 8/11 (0.43–0.90) | 0 | not stated | `docs/pan-judge.md` (FINAL) |
| FastPAN2, S1 physics wording K = 10, frozen rule | Frozen 11 | 3/11 (0.10–0.57) | 0 | not stated | `docs/pan-judge.md` (FINAL) |
| FastPAN2, oblique camera O1 K = 8, frozen rule | Oblique 8 of frozen 11 | 1/8 (0.02–0.47) | 0 | not stated | `docs/pan-judge.md` (FINAL) |
| Physics sim ABC, 150 draws, eps 3 m | Old held-out, 24 cases (28-case set at 11:10) | not reported | – | 2/24 | `docs/physics-lab.md` |

Read with these caveats (all from `docs/pan-judge.md`, FINAL):

- **R3 leakage.** The R3 caption style was chosen in the prompt lab after seeing 3 held-out pairs
  (`tbone_t10_j189a_v0_rA`, `leftturn_t10_j532a_v0_rA`, `tbone_t10_j23c_v0_rA`). Without them, the frozen
  rule gets 4/8 (fails the pre-registered bar) and `disp` gets 5/8.
- **Zero-PAN control.** The same frozen rule on K = 8 sim draws, with no video at all, also gets 6/11. R3's
  captions carry story-derived kinematics, so FastPAN2 performs about like a small story-driven simulation.
- **Fusion.** Adding R3 to the physics sim changed 0 physics calls. In that fusion analysis, PAN-alone R3
  decides 20/22 cases with 6 wrong (a different call from the frozen pair rule above).
- **Go bar.** Written before held-out scoring: Wilson lower bound above 0.25 with 0 wrong flips. R3 (6/11)
  passes; S1 and oblique fail.

Single-image ablations show what the VLM numbers rest on (`docs/vlm-baseline.md`, post-hoc, frozen 11):

| Input | Pair flips | Cases wrong |
|---|---|---|
| Astra, pre-crash still only | 0/11 | 7 |
| Carbon, pre-crash still only | 0/11 | 6 |
| Astra, aftermath only | 2/11 | 3 |
| Carbon, aftermath only | 8/11 | 3 |
| Any model, both stills | 11/11 | 0 |

### Rollout quality (FastPAN2)

| Arm | Set | Clips | Valid % | Contact % | Extra car % | End err true / false (m) | Source |
|---|---|---|---|---|---|---|---|
| R3 rich raw caption, K = 8 | Frozen 11 | 176 | 88.1 | 92.0 | – | 5.89 / 7.78 (median) | `docs/pan-judge.md` |
| S1 physics wording, K = 10 | Frozen 11 | 219 | 91.3 | 80.8 | – | 7.63 / 7.80 (median) | `docs/pan-judge.md` |
| O1 oblique, K = 8 | Oblique held-out | 130 | 90.0 | 70.0 | – | 9.14 / 9.11 (median) | `docs/pan-judge.md` |
| R0 short plain, rewrite mode | Prompt-lab dev, 2 pairs | 16 (15 clean) | 27 | 27 | 60 | 12.68 / 13.28 | `docs/prompt-lab.md` |
| R1 medium plain, rewrite mode | Prompt-lab held-out, 6 pairs | 48 (31 clean) | 68 | 58 | 26 | 8.91 / 9.34 | `docs/prompt-lab.md` |
| R3 rich raw caption | Prompt-lab dev, 2 pairs | 16 | 94 | 88 | 31 | 3.83 / 5.93 | `docs/prompt-lab.md` |
| R3 rich raw caption | Prompt-lab held-out, 6 pairs | 48 | 81 | 83 | 35 | 5.29 / 7.66 | `docs/prompt-lab.md` |
| RN = R3 minus the "cars meet" sentence | Prompt-lab dev, 2 pairs | 16 | 50 | 19 | 50 | 7.55 / 8.16 | `docs/prompt-lab.md` |
| S1 on CARLA frame (O-S1) | Photoreal set, 5 pairs | 40 | 90.0 | 85.0 | – | 7.98 / 9.67 (median) | `docs/photoreal.md` |
| S1 on photoreal frame (P-S1) | Photoreal set, 5 pairs | 40 | 75.0 | 65.0 | – | 8.23 / 8.70 (median) | `docs/photoreal.md` |
| V0 single 8 s clip (`rich_pos`) | First 3 of frozen 11 | 60 | 95 (57/60) | 93 (56/60) | 17 (10/60, duplicate blob) | 4.88 / 8.72 | `docs/steering.md` |
| V1 steered (Carbon watches, Astra rewrites) | Dev, 2 pairs, K = 10 | 40 | 100 (40/40) | 95 (38/40) | 20 (8/40, duplicate blob) | 5.54 / 7.18 | `docs/steering.md` |

The prompt-lab "held-out 6 pairs" include `leftturn_t10_j23a_v0_rA`, which is a calibration pair in the
final split. Extra-car % means a VLM-judged new vehicle in prompt-lab rows and a duplicate blue or red blob
in steering rows; the two are not comparable.

**Still moving at end.** Sourced only in two places: on the frozen 11, 54% of S1 clips pass `strict`
against 92% "valid", so about 40% of valid clips end with a car still moving or just leaving the frame
(`docs/pan-judge.md`, 12:40 note). On the steering dev table, V0 has 2/40 and the steered arm 5/40
(`docs/steering.md`). It was not measured for the prompt-lab arms.

### Rewriter leakage (FastPAN2 rewrite mode)

| Set | Rewrites | Leaked outcome words | Source |
|---|---|---|---|
| Prompt-lab held-out, R1 | 48 | 17 (35%): collide(s), colliding, impact, rest, resting, rests | `docs/prompt-lab.md`, `docs/talking-points.md` |
| Prompt-lab dev, R0 + R1 | 32 | 4 (impact; rest, rests) | `docs/prompt-lab.md` |

Our own prompts contain none of these words. Sending PAN's rewrite back in raw mode (arm R2) gave 67% valid
and 58% contact on dev, against 94% / 88% for the rich raw caption.

Further findings with their sources are listed in `docs/talking-points.md`.

## How to evaluate your world model on Seer-Crash

### Inputs you may use

Per pair, from the `_tx` case: `pre_crash.png`, `story_A.txt`, `story_B.txt`, car models and colours from
`meta.json`, and the start poses `truth.json` `pre` plus `pixel_to_ground` (to describe where the cars
are in the image). `pan_prompts/builder.py` `start_frame_meta_from_case()` whitelists exactly these.

Never give the model `aftermath.png`, `false_aftermath.png`, `clip.mp4`, `rest`, `false_rest`, `track`,
`hit_frame` or `true_story`.

### Build a caption

`pan_prompts/builder.py` `build_caption(story_json, start_frame_meta, variant="rich", seconds=8)` turns a
statement (`pan_prompts/cases.py` `story_from_case`) into a timed, structured FastPAN2 caption. `BEST` in
that file is the configuration used for R3: variant `rich`, raw mode, full start frame, 8 s, K >= 4 seeds.
`lint()` checks the outcome-word rule. Adapt the serialisation if your model takes plain text.

### Generate

For each pair, render story A and story B from the `_tx` start frame with K paired seeds, 8 s each.
Score every clip against both the `_tx` and `_ty` aftermaths. Lay clips out as:

```
<root>/<pair_id>/<arm>/<story>_s<seed>/output.mp4
<root>/<pair_id>/<arm>/<story>_s<seed>/spec.json   # strategy, story, request.input.seed, rewrite_status
```

### Score

```
python3 -m pan_judge.score_clips --root <root> --workers 6    # tracker + validity + contact per clip
python3 -m pan_judge.report --root <root> --out <out.json>    # pair flips per split
python3 -m pan_prompts.lab score && python3 -m pan_prompts.lab report   # reproduces our prompt-lab tables (runs/prompt_lab only)
python3 -m baseline.vlm run    # VLM story-pick baseline (paid API calls; cached in runs/vlm_baseline/)
python3 -m baseline.vlm score  # re-score from the cache only
```

- Set `PJ_CASES` (and `PJ_LAB` for the clip root) to another case folder (for example `data/cases_oblique`) to score a different view.
- `pan_judge/report.py` tables only the arm names in its `ARMS` list. Add yours there, or call
  `pan_judge.score.summarize()` directly.
- The frozen story-pick rule is in `pan_judge/score.py` `pair_decision()`: feature `full`, median over
  tracker-valid clips, at least 2 valid clips per story, else no call.

If you are not using our generation code, call the tracker directly (as `physics/run_lab.py` `score_clip`
does). `pixel_to_ground` maps image (u, v) to ground (x, y); `start` seeds the tracker with the start poses:

```python
from physics import track as T
tr = T.track_clip("output.mp4", truth["pixel_to_ground"], start=truth["pre"])  # truth.json of the _tx case
end = T.ending(tr)   # valid, reasons, A/B final pose {x, y, yaw}, tail_move_m_A/B
```

Then compare `end["A"]`, `end["B"]` with `truth["rest"]` of the `_tx` and `_ty` cases.

### Budget per run

- Clips = 2 stories × K seeds × pairs. The frozen 11 at K = 8 is 176 clips (R3); at K = 10 it is 220 (S1
  used 219) (`docs/pan-judge.md`).
- The VLM baseline main run cost $7.09 for 3 models (`docs/vlm-baseline.md`).
- Seconds and price per FastPAN2 clip are not recorded in the docs.

## Known limitations

- **One map, about five sites.** Town10HD_Opt only. Sites repeat across splits (for example, held-out
  `leftturn_t10_j189a_v1_rA` uses the same junction and runner as a dev pair), so held-out accuracy is not
  site-independent (`docs/dataset.md`).
- **Rigid bodies.** CARLA has no deformation, so there is no crush damage to read. Pre-impact motion is
  kinematic; post-impact motion is CARLA physics.
- **Colour-threshold tracker.** Fixed HSV thresholds tuned on CARLA blue and red at this camera. It will not
  transfer to real footage. Validation on the 58 aftermaths: 116/116 cars found, median error 0.39 m, max
  1.5 m (`docs/physics-lab.md`).
- **Start frames differ slightly between `_tx` and `_ty`.** The builder checks poses agree within 0.3 m
  (`docs/dataset.md`); the mean absolute pixel difference is about 2/255 (`docs/physics-lab.md`); 0.03–0.24%
  of pixels differ (`docs/vlm-baseline.md`). So a correct flip does not by itself prove the model read the
  wreck. The pre-crash-only ablation (0/11 flips for two VLMs) is the empirical check.
- **Contact is an upper bound.** A close pass counts, and on real CARLA crashes the test fires on only 36%
  of 58 cases (`docs/physics-lab.md`).
- **The task may be easier than real claims.** False stories move the rest position by several metres
  (`rest_shift_m`), and the start frame is taken from the true run (`docs/vlm-baseline.md`).
- **Story wording runs ahead of the sim** for some Y stories ("stopped at the line"), while the sim runner
  is still moving at the pre-crash frame (`docs/dataset.md`).
- **Small n.** 11 held-out pairs; all held-out sideswipes come from one road.

## Licence

- **Rendered images and clips** come from CARLA 0.9.16. The CARLA README states: "CARLA specific code is
  distributed under MIT License" and "CARLA specific assets are distributed under CC-BY License";
  Unreal Engine follows its own licence terms. This was read from the README on CARLA's main branch;
  confirm the wording and attribution against the 0.9.16 tag before release. Vehicle makes (Tesla, Audi)
  are named as in CARLA's blueprint library.
- **Photoreal start frames** are outputs of an image-editing model (`docs/photoreal.md`); its output terms
  have not been checked.
- **Our code** (this repo): licence to be chosen. There is no LICENSE file yet.
