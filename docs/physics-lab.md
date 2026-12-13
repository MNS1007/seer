# Physics lab: can FastPAN2 render crash physics, and what closes the gap?

Seer stream 4. All numbers come from `docs/physics-lab.json` (made by `python3 -m physics.run_lab report`).
Clips and per-clip scores are in `runs/physics_lab/` (gitignored). Date: 2026-12-13.

## Headline

- **The sim decides.** A 150-line planar impulse-momentum sim with story-specific priors (ABC rejection, no video)
  picks the true story on **22 of 24 held-out cases at eps = 3 m** (Wilson 90% of called cases 0.78 to 0.97),
  and 4 of 4 dev cases. Both misses are the two sideswipe `_ty` cases; one sideswipe pair is labelled
  `separable: false` by the dataset (rest poses of the two stories differ by under 3 m).
  These numbers are from the 28 cases present at 11:10-11:25. The dataset has since grown to 58 cases; a rerun was cut
  off after the first 32 (all left-turn cases in sort order, no sideswipes or T-bones yet): 32/32 correct at eps 1.5 m
  and 3 m, 29/32 at 5 m (2 wrong, 1 tie). Rerun `python3 -m physics.run_lab abc --n 150` (about 20-40 min) for the
  full 58-case figure.
- **FastPAN2 alone does not reproduce where the cars end up.** For the true story, valid PAN endings land a median of
  6.6 to 13.7 m from the real rest positions (S0 to S4), against 2.7 m for the sim's typical draw. Valid true-story endings
  within 3 m of the real aftermath for both cars: S0 0/6, S1 1/21, S2 0/21, S4 2/7.
- **Physics wording helps PAN render a meeting of the cars, not the right ending.** Among lint-clean story arms,
  S1 (physics-explicit wording, K=6) beats S0 (cause-only, K=3): valid clips 88% vs 50%, cars meet 75% vs 17%,
  end error 6.6 m vs 13.7 m. S2 (sim-written caption) gets 88% valid and 96% "meet", but its endings sit a median
  of about 10 m from the sim rest pose its own caption describes, so PAN does not follow the stated outcome.
- **PAN story discrimination is weak and only shows up with the outcome spelled out.** On the 2 dev pairs at K=6,
  S2 flipped its pick correctly on both pairs (T-bone D margin about 9; left turn margins 0.6 and 0.3, which are noise).
  S1 flipped correctly on the T-bone pair only (margins 1.5 and 0.2). S2's story signal comes from the sim, which
  already gets these right without video. With 2 pairs, this is an anecdote, not a rate.

## How the cases are used (and why "accuracy" needs care)

Each dataset pair (`<pair>_tx`, `<pair>_ty`) shares one pre-crash state and the same two driver accounts; only which
account is true differs (stage 1, `carla/scenarios.py`). We generate clips once per pair from the `_tx` start frame and
score them against both aftermaths. A strategy that always prefers one story therefore scores exactly 50% on cases.
The honest unit is the pair: did the pick flip with the truth? (`pairs_flip_correct` in the JSON.)
The `_ty` start frame is a separate CARLA render of the same state (mean abs pixel difference about 2/255).

## Results

Dev pairs: `leftturn_t10_j189a_v0_rA`, `tbone_t10_j23b_v0_rB` (4 cases). Seeds paired across strategies:
S0 and S4 have K = 3 (seeds 1-3); S1 and S2 have K = 6 (seeds 1-6). Clips are 8 s (S2 up to 12 s), raw mode, the banned-word regex finds no hit in any non-outcome prompt (all keys),
`rewrite_status` = raw on every clip. 80 of the 120-clip budget used (S4 includes 8 critique-round clips).
Endings: overhead colour tracker on every frame -> last pose in the final 15% of frames.
D = sum over cars of (pos / 3.5 m)^2 + (heading mod 180 / 45 deg)^2 (playbook 3.6 weights).

| Strategy | Clips | Valid | Cars meet* | End err, true story (m) | Heading err (deg) | Jp | JE | Spatial IoU | ST-IoU | Pairs flipped correctly |
|---|---|---|---|---|---|---|---|---|---|---|
| Sim-only (ABC, no video) | 0 | - | - | 2.7 (typical draw) | 9 | - | - | - | - | 4/4 dev cases; 22/24 held-out cases |
| S0 plain cause-only | 12 | 50% | 17% | 13.7 (n=6) | 38 | 2.7 | 16.6 | 0.24 | 0.10 | 0/1 (1 no call) |
| S1 physics wording | 24 | 88% | 75% | 6.6 (n=21) | 30 | 0.29 | 0 | 0.28 | 0.11 | 1/2 |
| S2 sim-written (outcome caption) | 24 | 88% | 96% | 7.1 (n=21) | 25 | 0.21 | 0 | 0.31 | 0.14 | 2/2 (left turn margin is noise) |
| S3 S2 best-of-6 by physics checks | 4 | 100% | 100% | 7.2 (n=4) | 37 | 0.07 | 0 | 0.32 | 0.14 | 1/2 |
| S4 PhyT2V 2-round loop (Gemini) | 12 (+8 loop) | 58% | 25% | 7.2 (n=7) | 41 | 0.30 | 0 | 0.16 | 0.07 | 0/1 (1 no call) |
| CARLA truth clip (floor) | - | - | 36%** | 0 | 0 | 0.57 (log) / 0.38 (tracked) | 0 | 1 | 1 | - |

\* "Cars meet" = centres within 1.2 (r1 + r2) for 3 frames, r = equal-area radius (about 1.7 m): threshold about 4.1 m.
A close pass can count, and real front-to-front hits can be missed. \*\* On the real CARLA crashes this test fires on
only 36% of 58 cases (all 6 sideswipes, 12/18 T-bones, 3/34 left turns), so treat "cars meet" as a rough signal.
Jp (momentum residual) is 0.57 on CARLA truth (logged track) but only 0.2-0.3 on PAN clips, so Jp as implemented
does not separate physical from unphysical motion here. Our guess (untested) is that hard braking inside the wide
5-frame window and the coarse contact frame dominate it.
Jp / JE are computed only on clips flagged as contact, from tracked positions at 24 fps. JE = 0 means no energy gain
was measured, not that the collision is physical. S2/S3 captions describe the simulated outcome on purpose
(`outcome_caption: true` in `spec.json`), so never pool them with Seer's story arms.

### Sim validation (no video)

| Check | Result |
|---|---|
| Exact CARLA speeds, 3 old `carla_out` T-bones, constant speed then braking | median rest error 1.6 m, heading 17 deg (mu = 1.0, e = 0.1, mu_c = 0.6 picked on these 3 runs: in-sample) |
| Typical draw of the true story's prior, 28 contract cases (set at 11:07) | median rest error 2.7 m, heading 9 deg; same draws are 7.1 m from the false story's rest |
| ABC, 150 draws per story, accept if both cars within eps | eps 1.5 m: 22/24 held-out (1 wrong, 1 no call); eps 3 m: 22/24 (2 wrong); eps 5 m: 20/24 (3 wrong, 1 no call) |

Priors (in `physics/abc.py`, from story text only): narrated speeds +-15-20%, start pose +-0.5 m / 5 deg, runner
yaw rate for left turns -50..-10 deg/s, veering car steers toward the other at 20-80 deg/s once within 12-30 m,
mu 0.7-1.1, restitution 0.1-0.3, contact friction 0.3-0.8. They were adjusted while looking at the two dev pairs.

### Tracker validation

58 contract cases (both cars, aftermath image): found 116/116 cars, median error 0.39 m, max 1.5 m.
Along the real CARLA clip vs the logged truth track (every 0.1 s): median per-case error 0.44 m. These use the
ground-plane homography from the case; car tops project about 0.4 m off the ground point at this camera.

## What we learned about FastPAN2 (observations, small n)

- Cause-only captions (S0) usually let the cars pass each other or drive off; half the clips lose a car or recolour it
  (one blue car turned black).
- Physics wording (S1) makes the cars meet much more often and keeps them in frame, without outcome words.
- Spelling out the outcome (S2) gets contact every time, but the stopping place does not follow the text
  (median 10 m from the described rest pose).
- The PhyT2V-style loop (S4) produced longer, more abstract captions ("preserving vehicle mass, tyre grip") and did
  worse than plain S1 on validity and contact. Gemini's critiques were sensible (missed left turn, a third car,
  instant stops), but the rewrites did not fix them in 2 rounds.
- Stray coloured blobs (painted junction grid, buildings) appear in many clips; the tracker gates on the previous pose
  and ignores colours present in the start frame.

## Recommendation for the engine

1. Use the sim ABC as the physics judge and as a strong prior; it is the only component that beats chance here.
2. If PAN arms are kept for the demo, use S1-style wording (lint-clean) for story arms: it raises valid/contact rates.
3. Do not score PAN endings on absolute rest position alone at this camera; the error (about 7 m) is larger than
   the separation between the two stories' rests (dataset `rest_shift_m` is 3 to 9 m).
4. S2 is useful as a visualisation of "what the physics says", clearly labelled, not as evidence.

## Research summary (citations not re-checked today: marked unverified)

| Work | Idea we used | Status |
|---|---|---|
| PhysGen (Liu et al., ECCV 2024, github.com/stevenlsw/physgen) | rigid-body sim drives the motion, generator renders it | idea only; own code; unverified details |
| PhyT2V (Xue et al., 2024/25) | LLM critiques the video against the prompt and rewrites it, iterated | re-implemented as S4 with Gemini; unverified details |
| Video-T1 (test-time scaling for video, 2025) | best-of-N with a verifier | S3 uses physics checks only as the verifier; unverified details |
| CrashTwin (arXiv 2606.28757, github.com/phai-lab/CrashTwin) | momentum residual Jp, energy gain JE, contact = centres within 1.2(r1+r2) for 3 frames | re-implemented from the plan's description; exact radius and window not verified; their published Cosmos / Veo numbers not reproduced here |
| Kimbrough, SAE 2004-01-1222 | Monte-Carlo / ABC accident reconstruction, accept within eps | idea; unverified |
| NFI / Kager et al. (MC-Crash practice) | likelihood ratio between two scenarios, report at several eps | idea; unverified |
| Physics-IQ (google-deepmind/physics-IQ-benchmark, Apache-2.0) | spatial / spatiotemporal IoU of motion masks | re-implemented (frame differences, 10 Hz, 10 time bins), not the official code |

## Not done / caveats

- Only 2 dev pairs went to Reactor; no held-out PAN numbers. Sim-only numbers cover all 28 cases.
- Angular momentum residual (JH) not implemented.
- The dataset was being rebuilt while the lab ran; ABC rows reflect the case files at run time (11:10-11:25).
- CARLA's `impact_side` in the old `carla_out` runs came from the actor location, not the contact point, so it is not
  used for validation.
- Tracker uses fixed HSV thresholds tuned on CARLA blue/red; it will not transfer to real footage.

## Reproduce

```
python3 -m physics.run_lab sim
python3 -m physics.run_lab abc --n 150
python3 -m physics.run_lab track
python3 -m physics.run_lab gen --pairs leftturn_t10_j189a_v0_rA tbone_t10_j23b_v0_rB --strategies S0 S1 S2 --k 3
python3 -m physics.run_lab gen --pairs leftturn_t10_j189a_v0_rA tbone_t10_j23b_v0_rB --strategies S1 S2 --k 6   # seeds 4-6; 1-3 are cached
python3 -m physics.run_lab s4 --pairs leftturn_t10_j189a_v0_rA tbone_t10_j23b_v0_rB --k 3
python3 -m physics.run_lab score && python3 -m physics.run_lab report
```
