# Prompt lab: how should Seer word a story for FastPAN2?

Final, 2026-12-13 13:25. Numbers come from `docs/prompt-lab.json` (`python3 -m pan_prompts.lab report --out`).
Clips, scores, extra-car checks and contact sheets are in `runs/prompt_lab/` (gitignored). 440 Reactor clips used.

## Headline

Robust results (they hold on dev and on held-out pairs):

- **What makes PAN render the meeting is one sentence.** The rich caption says the two paths reach one spot at one
  time ("Both cars arrive at the same spot in the centre of the frame at the same moment", then "the two solid cars
  meet ..."). Remove just those sentences (RN) and it falls back to plain-prompt levels: valid 50%, contact 19%
  (rich R3: 94% / 88%). Layout detail, masses, km/h, 1 s slices (R4) and nose directions (RT) change little.
- **Raw beats rewrite mode.** Rewrite mode (R0/R1): valid 27-77%, contact 27-58%, true-story end error 6-13 m.
  Raw rich captions: valid 81-94%, contact 83-100%, end error about 4-5 m (dev and held-out).
- **PAN's rewriter writes outcome words itself.** 17 of 48 held-out R1 rewrites broke Seer's no-outcome rule,
  although our prompt does not use those words (all 80 R0/R1 rewrites: 8 with collide/impact-type words, 13 more
  with "rest" words only, 9 using "contact"). Raw mode is the only way to keep story arms clean. So the
  organisers are right that PAN's rewriter makes a nice clip from a short prompt, but it is the wrong tool for Seer.
- **Extra cars break tracks, and screening seeds fixes that.** On held-out R3 clips, valid was 97% without an extra
  car and 53% with one. Wording about other vehicles did not change the extra-car rate (negative, positive-only, no
  mention and "exactly two vehicles" all 31-38% on dev). "Closed test road" and "real CCTV footage" made it worse
  (50-56%).

Not robust:

- **Story discrimination by PAN is still unproven.** The pair flip (story pick changes correctly with the truth) was
  2/2 dev for several arms, but on the 3 fresh held-out pairs generated after the pick, R3 and ZM each flipped 1 of 3
  and R1 0 of 3. Over all 6 held-out pairs: ZM 3/6, R3 1/6 (2/5 on screened seeds), R1 0/6.
- **The zoomed start frame (ZM) is not better than the full frame.** It looked better on dev (extra cars 12% vs 31%,
  flips 2/2) and on the first held-out pairs, but on the fresh pairs it had more extra cars (29% vs 21%) and lower
  validity (83% vs 92%), and on the sideswipe pair the cars drove out of the crop (story B 0/4 valid).

**Pick: `builder.BEST` = variant `rich`, raw mode, full start frame, 8 s, K >= 4 seeds, drop seeds with an extra car.**
The zoom helper stays available (`builder.zoom_start_frame`) but is not the default.

## Setup

- Dev pairs (all tuning): `leftturn_t10_j189a_v0_rA`, `tbone_t10_j23b_v0_rB`. Held-out (confirm only):
  `tbone_t10_j189a_v0_rB`, `leftturn_t10_j23a_v0_rA`, `sideswipe_t10_j10_v1_rA`, `tbone_t10_j189a_v0_rA`,
  `leftturn_t10_j532a_v0_rA`, `tbone_t10_j23c_v0_rA`.
- Per pair: story A and story B, both from the `_tx` start frame, seeds 1-4, 8 s unless marked `@6`/`@12`.
  Seeds are paired across arms. Each clip is scored against both the `_tx` and `_ty` aftermaths.
- Captions use only the story (narrated speeds and driver actions, via `pan_prompts/cases.py`) and what the start
  frame shows (start poses mapped to image regions through the homography, car models and colours). Nothing from the
  aftermath. Same template for both stories. The zoom crop is centred on the two cars' start positions with a fixed
  0.7 factor chosen before any results; it was not tuned on rest poses.
- Outcome-word rule (`collid|crash|hit|impact|strike|struck|spin|rest|damage|wreck`, full words): checked on the
  caption PAN actually used (rewrite mode: `result.json data.clip.caption`). Clips that break it are **tainted** and
  excluded from every metric.
- Metrics. valid: both cars tracked to the end with few gaps (`physics/track.py`, 12 fps). contact: centres within
  1.2 (r1 + r2) for 3 frames (an upper bound; a close pass counts). end err: mean distance over the two cars from the
  clip's last pose to the real rest pose, true story vs its own aftermath and vs the other aftermath. pair flip: per
  case, pick the story with the lower median D (position and heading, physics-lab weights); "flip correct" = the pick
  follows the truth in both `_tx` and `_ty`; "same pick" = one of two right. extra car: gemini-4-carbon watched
  the clip (fps 8, fixed JSON schema) and saw a vehicle other than the two cars.

Arms: R0 short plain prompt (rewrite mode); R1 medium plain prompt (rewrite); R2 PAN's own rewrite of R1 seed 1,
sent raw with seeds 1-4; R3 our rich raw caption (`rich`); R4 `rich_fine` (1 s slices, image-space paths); RT
`rich_turn` (adds nose direction per slice); RN `rich_nomeet` (R3 without the meet sentences); S1 physics-lab S1
style (`base`); CC `rich_cctv` (real CCTV wording); ZM R3 on the zoomed start frame; EA-ED extra-car wording.

## Results

Dev pairs (2 pairs, 16 clips per arm):

| arm | clips (clean) | tainted | valid | contact | contact & valid | extra car | end err true (m) | end err false (m) | pair flips correct |
|---|---|---|---|---|---|---|---|---|---|
| R0 short plain, rewrite | 16 (15) | 1 ['impact'] | 27% | 27% | 13% | 60% | 12.68 | 13.28 | 0/2 |
| R1 medium plain, rewrite | 16 (13) | 3 ['rest', 'rests'] | 77% | 38% | 38% | 54% | 7.99 | 6.78 | 1/2 |
| R2 PAN rewrite sent raw | 12 (12) | 0 | 67% | 58% | 50% | 67% | 6.86 | 8.83 | 1/2 |
| S1 physics-lab S1 | 16 (16) | 0 | 56% | 44% | 31% | 69% | 8.74 | 8.17 | 0/2 |
| R3 rich raw | 16 (16) | 0 | 94% | 88% | 81% | 31% | 3.83 | 5.93 | 1/2 |
| R3@6 | 16 (16) | 0 | 94% | 94% | 88% | 25% | 4.49 | 5.03 | 1/2 |
| R3@12 | 16 (16) | 0 | 100% | 100% | 100% | 44% | 4.04 | 5.32 | 2/2 |
| R4 rich, 1 s slices | 16 (16) | 0 | 94% | 100% | 94% | 31% | 4.91 | 3.78 | 1/2 |
| RT rich + nose direction | 16 (16) | 0 | 94% | 94% | 88% | 25% | 2.99 | 5.78 | 1/2 |
| **RN rich without meet sentences** | 16 (16) | 0 | **50%** | **19%** | 19% | 50% | 7.55 | 8.16 | 0/2 |
| CC real CCTV wording | 16 (16) | 0 | 94% | 100% | 94% | 50% | 3.24 | 6.52 | 1/2 |
| ZM rich + zoomed frame | 16 (16) | 0 | 94% | 94% | 88% | 12% | 5.12 | 6.54 | 2/2 |
| ZM@12 | 16 (16) | 0 | 94% | 100% | 94% | 25% | 4.99 | 7.13 | 1/2 |
| EA positive "only two cars", every event | 16 (16) | 0 | 94% | 94% | 88% | 31% | 3.19 | 5.78 | 2/2 |
| EB never mention other vehicles | 16 (16) | 0 | 81% | 100% | 81% | 31% | 2.91 | 5.68 | 2/2 |
| EC closed test road style | 16 (16) | 0 | 94% | 94% | 88% | 56% | 4.42 | 6.32 | 1/2 |
| ED "one of exactly two vehicles" | 16 (16) | 0 | 94% | 100% | 94% | 38% | 2.97 | 5.77 | 2/2 |

Held-out pairs (R1, R3, ZM on 6 pairs; RT and ZM@12 on 2):

| arm | clips (clean) | tainted | valid | contact | contact & valid | extra car | end err true (m) | end err false (m) | pair flips correct |
|---|---|---|---|---|---|---|---|---|---|
| R1 medium plain, rewrite | 48 (31) | 17 ['collide(s)', 'colliding', 'impact', 'rest', 'resting', 'rests'] | 68% | 58% | 39% | 26% | 8.91 | 9.34 | 0/6 |
| R3 rich raw | 48 (48) | 0 | 81% | 83% | 75% | 35% | 5.29 | 7.66 | 1/6 |
| ZM rich + zoomed frame | 48 (48) | 0 | 75% | 98% | 75% | 23% | 5.18 | 5.56 | 3/6 (1 no call) |
| RT | 16 (16) | 0 | 88% | 75% | 75% | 25% | 9.3 | 8.89 | 0/2 |
| ZM@12 | 16 (16) | 0 | 100% | 100% | 100% | 44% | 5.67 | 7.81 | 0/2 |

Fresh held-out pairs only (`tbone_t10_j189a_v0_rA`, `leftturn_t10_j532a_v0_rA`, `tbone_t10_j23c_v0_rA`,
generated after the first pick was made):

| arm | clips (clean) | tainted | valid | contact | contact & valid | extra car | end err true (m) | end err false (m) | pair flips correct |
|---|---|---|---|---|---|---|---|---|---|
| R1 | 24 (16) | 8 ['colliding', 'rest', 'resting'] | 75% | 50% | 31% | 12% | 5.98 | 8.57 | 0/3 |
| R3 | 24 (24) | 0 | 92% | 88% | 88% | 21% | 3.96 | 7.3 | 1/3 |
| ZM | 24 (24) | 0 | 83% | 96% | 83% | 29% | 4.51 | 5.23 | 1/3 |

Seed screening (usable = valid and no extra car), held-out: R3 usable 62%, valid 97% without an extra car vs 53% with
one, flips on usable seeds 2/5; ZM usable 58%, 76% vs 73%, flips 3/6; R1 usable 52%, flips 1/6. Dev: R3 62%, ZM 81%,
R0 20%, S1 12%, RN 25%. All in `seed_screening` in the JSON.

Reading the numbers:
- Rich raw captions bring the true-story end error to about 3-5 m on dev and 5 m on held-out, against 8-13 m for
  rewrite-mode prompts and 7-14 m in the physics lab.
- 12 s clips are the most valid (100%) but pick up more extra cars (44%) and did not flip held-out pairs. The
  extra 4 s give traffic time to drive in. Stay at 8 s.
- RT and R4 (more timing and direction detail) do not beat R3. The rewriter's own captions sent raw (R2) are worse
  than ours on every column.
- Flip margins are thin: in two of ZM's flipped pairs the stories' median D differ by only about 1-2. ZM@12 on the
  same frames did not flip the held-out pairs. More seeds per story would settle it.

## Best caption, verbatim

The `rich` caption for `tbone_t10_j189a_v0_rB`, story A, as sent with the zoomed frame (ZM; on the full frame
only the image regions in `init_frame_visual_description` and the actions differ). Seed 3 ended 1.2 m
from the real rest positions, cars side by side in the same order as the real aftermath; the contact sheet looks
like a plausible T-bone followed by a short shared slide (`runs/prompt_lab/tbone_t10_j189a_v0_rB/ZM/A_s3/sheet.jpg`).

```
{"video_style":"Realistic 3D-rendered traffic scene from a fixed overhead camera, one continuous uninterrupted shot. Vehicles behave like solid objects with real mass and momentum and never pass through each other.","lighting":"Bright clear daylight, sun high, crisp dark shadows of trees and poles on dry asphalt.","perspective_view":"Static high oblique overhead view looking steeply down at the junction; the camera never moves, zooms or shakes.","subjects_lifecycle":[{"subject_id":"<|Subject1|>","display_name":"Blue sedan","subject_attribute":"blue Tesla Model 3 four-door sedan, about 1850 kg; keeps the same colour and shape throughout"},{"subject_id":"<|Subject2|>","display_name":"Red coupe","subject_attribute":"red Audi TT two-door coupe, about 1400 kg; keeps the same colour and shape throughout"}],"init_frame_visual_description":"A wide city road junction seen from a high fixed camera: dark asphalt, white lane lines and zebra crossings, kerbs and paved sidewalks, traffic lights on poles, trees and their shadows. The blue Tesla Model 3 four-door sedan (about 4.7 m long, about 1850 kg) is in the top-right of the frame, nose pointing toward the bottom-left of the frame. The red Audi TT two-door coupe (about 4.2 m long, about 1400 kg) is in the top-left of the frame, nose pointing toward the bottom-right of the frame. The two cars are about 28 m apart. Their current headings meet in the bottom centre of the frame, about 22 m ahead of the blue sedan and 17 m ahead of the red coupe. No other vehicles or people are on the road.","events":[{"event_index":0,"time_range_sec":"0 to 1","event_description":"The blue sedan keeps driving straight at about 32 km/h (20 mph), while the red coupe pulls out into the junction without stopping at about 26 km/h (16 mph).","camera_motion":[{"time_range_sec":"0 to 1","camera_motion":["static"]}],"contained_actions":[{"time_range_sec":"0 to 1","action":"<|Subject1|> keeps driving straight at about 32 km/h (20 mph); moves about 9 m toward the bottom-left of the frame, from the top-right to the middle right."},{"time_range_sec":"0 to 1","action":"<|Subject2|> pulls out into the junction without stopping at about 26 km/h (16 mph); moves about 7 m toward the bottom-right of the frame, from the top-left to the middle left."}]},{"event_index":1,"time_range_sec":"1 to 2","event_description":"Both cars arrive at the same spot in the centre of the frame at the same moment; neither driver has time to brake.","camera_motion":[{"time_range_sec":"1 to 2","camera_motion":["static"]}],"contained_actions":[{"time_range_sec":"1 to 2","action":"<|Subject1|> keeps the same input; moves about 9 m toward the bottom-left of the frame, from the middle right to the centre."},{"time_range_sec":"1 to 2","action":"<|Subject2|> keeps the same input; moves about 7 m toward the bottom-right of the frame, from the middle left to the centre."}]},{"event_index":2,"time_range_sec":"2 to 4","event_description":"In the centre of the frame the two solid cars meet; momentum is conserved, the heavier blue sedan keeps most of its momentum and shoves the lighter red coupe sideways along its direction of travel.","camera_motion":[{"time_range_sec":"2 to 4","camera_motion":["static"]}],"contained_actions":[{"time_range_sec":"2 to 4","action":"<|Subject1|> is jolted and pushed along by the other car's momentum, tyres skidding."},{"time_range_sec":"2 to 4","action":"<|Subject2|> is jolted and pushed along by the other car's momentum, tyres skidding."}]},{"event_index":3,"time_range_sec":"4 to 8","event_description":"Friction brings both cars to a stop and they stay stationary; nothing else moves.","camera_motion":[{"time_range_sec":"4 to 8","camera_motion":["static"]}],"contained_actions":[{"time_range_sec":"4 to 8","action":"<|Subject1|> comes to a stop and stays still."},{"time_range_sec":"4 to 8","action":"<|Subject2|> comes to a stop and stays still."}]}],"quality":{"video_quality":"Sharp, stable footage with consistent vehicle shapes and colours.","text_logos_overlays":null,"artifacts":null}}
```

The R1 (rewrite-mode) prompt for the same story, for comparison:

```
Fixed overhead traffic camera looking down at a city road junction in bright daylight, 8 seconds. The blue Tesla Model 3 four-door sedan starts in the top-right of the frame heading toward the bottom-left; its driver keeps driving straight at about 20 mph (from 0 s). The red Audi TT two-door coupe starts in the top-left of the frame heading toward the bottom-right; its driver pulls out into the junction without stopping at about 16 mph (from 0 s). The cars are solid with real mass and momentum; drivers brake and the cars slow to a stop on skidding tyres. The camera never moves.
```

Its PAN rewrite for seed 1 on the other story of this pair contained: "the impact shoves the coupe a short distance
ahead and rotates ...".

## What we learned about FastPAN2

1. **Rewrite mode is a rewrite followed by a raw render.** R1 seed s and "R1's rewritten caption sent raw with seed s"
   gave pixel-identical clips (mean abs frame difference 0.0). The seed drives both the rewrite and the render.
2. **The rewriter sees the start frame.** A one-line R0 prompt came back with a detailed scene (yellow box junction,
   columned stone building, storefront with a red sign) split into 1-3 timed events.
3. **The rewriter adds outcomes.** It writes "collides", "impact", "comes to rest" and "contact" on its own (above).
4. **Without a stated meeting, PAN's cars pass each other or drive off**, and new traffic often comes in. With the
   meet sentence they meet in 88-100% of clips (RN vs R3). The meeting is stated as a fact of both accounts (each
   driver says the cars met), with no outcome words; the doc calls it what it is: a statement that the paths meet.
5. **Left turns are not rendered as turns.** In leftturn story B the blue car usually goes straight and meets the red
   car head-on rather than turning across its lane, even with explicit nose directions (RT).
6. **Extra cars come in two kinds:** traffic driving in from a side road (often in the last seconds), and a
   duplicate of a subject ("a second blue car pops into existence" at contact, "a second red car splits off").
   They depend partly on the seed: tbone story B seed 4 spawned traffic under R3, EA and EB alike.
7. **Rewrite mining** (first 31 rewrites, dev): contact went with "closes/closing the gap" (71% with vs 12% without) and with
   "swerve"/"creep". Those words track which story was told more than phrasing, so we did not build on them.
8. A builder bug found on the way: the story kinematics kept turning a left-turning car for the whole clip
   (a U-turn), so the leftturn story-B paths never met and R3 lacked the meet sentences there. Turns are now capped
   at 90 deg and the closest approach (< 10 m) counts as the meeting point. The 16 affected clips were moved to
   `runs/prompt_lab/_superseded/` and regenerated. Before the fix those clips showed the cars passing each other;
   after it they meet (same seeds): another view of finding 4.

## Extra cars (high-priority axis)

Variants (R3 otherwise, dev, 16 clips each): EA positive only, restated in every event ("The road is closed and
empty; only these two cars are present." / "Only these two cars are on the road."); EB no mention; EC style "Aerial
footage of a closed test road: an empty early-morning city junction ..."; ED subjects say "one of exactly two
vehicles in the scene, present from the first frame to the last". R3 says "No other vehicles or people are on the
road."

| arm | extra car, dev | extra car, held-out |
|---|---|---|
| R3 negative sentence | 31% | 35% |
| EA positive, restated | 31% | - |
| EB no mention | 31% | - |
| ED exactly two subjects | 38% | - |
| EC closed test road | 56% | - |
| CC real CCTV | 50% | - |
| R0 / R1 / S1 / RN | 60% / 54% / 69% / 50% | R1 26% |
| ZM zoomed frame | 12% | 23% (fresh pairs 29%, R3 21%) |

Counting method: a frame-difference blob detector was tried first and dropped, because PAN re-renders building,
sidewalk and zebra texture every frame and car-sized blobs showed up everywhere. The count comes from gemini-4-carbon
(the anomaly pick in `docs/models.md`). Spot check by eye, frames around the stated times: 3 of 4 flagged clips
clearly show the extra car (a light-blue car from the top road, a second blue car at the top road, a red duplicate
splitting off in a sideswipe); one flag ("a dark blue car enters from the bottom-right") was not visible in the
sampled frames. 2 of 2 unflagged clips had no extra car. Gemini is known to over-call contact; treat the rates as
roughly right, not exact.

Builder decision: no wording won, so the default text is unchanged (the variants stay as `rich_pos`, `rich_none`,
`rich_closed`, `rich_subj`). Cropping helped on dev but not on fresh pairs. The lever that works is screening
seeds with `pan_prompts.extras` and dropping the ones with an extra car.

## Recommendation for the engine and the judge

1. Story arms: `build_caption(story, sfm, "rich", 8)` in raw mode on the full start frame. Generate K >= 4 seeds per
   story, drop seeds where `pan_prompts.extras` sees an extra car or the track is invalid, and compare the survivors.
   On held-out R3 clips that keeps 62% of seeds, and 97% of the kept ones have a valid track.
2. Do not use rewrite mode for story arms: it is less valid, and its own captions break the outcome rule.
3. Keep 8 s (12 s adds traffic, 44% extra cars). Do not use CCTV or closed-road style wording.
4. If you use `zoom_start_frame`, track with the sfm it returns (its `pixel_to_ground` is remapped) and do not use it
   when the cars travel fast in parallel (sideswipe): they leave the crop.
5. Say plainly in the demo that the caption states the two paths meet, because both drivers say so. The story
   difference lives in the driver inputs (who pulled out, who swerved, speeds) and the start-frame geometry.
6. `swerve_*` is always phrased and simulated as steering toward the other car. That matches this dataset's claim Y,
   but it is wrong for an evasive swerve in a real `seer/stories.py` story; check that before using real intake.
7. The sim ABC remains the discriminator (22/24 held-out cases). PAN arms give plausible pictures of each story and
   much smaller end errors than before, but they have not shown that they can tell the stories apart.

## Caveats

- 4 seeds per story; the dev pairs were used to pick arms. Held-out numbers cover 6 pairs for R1/R3/ZM and 2 for the
  rest.
- The tracker uses CARLA blue/red HSV thresholds: a recoloured car counts as invalid. It runs at 12 fps (every second
  frame); contact is an upper bound.
- Story JSON comes from the dataset's claim labels plus narrated speeds (`pan_prompts/cases.py`), not from the LLM
  intake in `seer/stories.py`. `build_caption` was also checked against every action in `seer/captions.ACTIONS` and
  against null fields.
- "rest" in the rule also catches harmless phrases ("for the rest of the clip"); of 80 rewrites, 13 hit only
  "rest" words (some harmless, many "come to rest") and 8 had real collision words.

## Reproduce

```
D="leftturn_t10_j189a_v0_rA tbone_t10_j23b_v0_rB"
H="tbone_t10_j189a_v0_rB leftturn_t10_j23a_v0_rA"
H2="tbone_t10_j189a_v0_rA leftturn_t10_j532a_v0_rA tbone_t10_j23c_v0_rA"
python3 -m pan_prompts.lab gen --pairs $D --arms R0 R1 R3 R4 S1 CC ZM RN RT EA EB EC ED R3@6 R3@12 ZM@12 --k 4
python3 -m pan_prompts.lab gen --pairs $D --arms R2 --k 4            # after R1
python3 -m pan_prompts.lab gen --pairs $H --arms R1 R3 ZM RT ZM@12 --k 4
python3 -m pan_prompts.lab gen --pairs sideswipe_t10_j10_v1_rA $H2 --arms R1 R3 ZM --k 4
python3 -m pan_prompts.lab score --workers 4     # or on another box: PROMPT_LAB_ROOT=<repo with data/> ...
python3 -m pan_prompts.extras                    # needs GEMINI_API_KEY
python3 -m pan_prompts.lab report --out; python3 -m pan_prompts.lab mine; python3 -m pan_prompts.lab sheet <clip_dir>
```
