# Stress tests: obstacle, chain reaction, equal travel

Numbers per case are in `docs/obstacles.json`. These are **designed stress tests**. Each tries to break a
shortcut: the sim's open-road assumption, or a VLM reading "who travelled further".

## Why

Our 2D impulse sim (`physics/sim.py`, `physics/abc.py`) models two cars on flat open asphalt. Every main-dataset
case is exactly that. Frontier VLMs given both stills and both statements pick the true story on 58/58 main
cases. A world model's selling point is that it sees the whole scene and replays the dynamics. Three families
of cases test that.

## Cases (`carla/obstacle_scenarios.py`)

All three keep the dataset contract (`_tx`/`_ty`, statements with no outcome words, truth.json, overhead
camera), and use the same spawns and X/Y stories as `build_dataset.py`.

| family | folder | pairs | what changes | physics vs main dataset |
|---|---|---|---|---|
| obstacle van (`MODE=van`) | `data/cases_obstacle/` | 3 (T-bone) | parked white Sprinter van across one car's post-contact path in one variant; the other variant's cars never come within 2.2 m of it; must change that car's rest by at least 2 m (measured 11.4, 3.7, 3.3 m) | **brake 1.5 s after contact** |
| chain reaction (`MODE=chain`) | `data/cases_hard/*_chain` | 2 (1 T-bone, 1 left turn) | black Sprinter van driving at 5.5 m/s, visible in pre_crash; in one variant it makes a second impact on the wreck (rest shift 2.5 m; 1.6 m on each car) and in the other it misses | same (brake on contact) |
| equal travel (`MODE=equal VRUNS=3`) | `data/cases_hard/*_eq3p0` | 5 (T-bone) | runner speed lowered to 3 m/s so each car's travel (pre_crash to rest) differs by at most 2.5 m between X and Y, while rest poses differ by more than 3 m for some car | same |

Notes on the build:
- **Brake delay (obstacle only).** With the main dataset's brake-on-contact, cars move only 0.1 to 3.7 m after
  contact, so no van placement could matter. The 1.5 s delay is a change from the regime the sim was scored on.
  The sim's own model slides both cars at friction mu after contact (`post_brake`).
- **Equal-travel threshold.** The coordinator's 2.0 m gave no pairs: the X runner drives at v_run and the Y
  runner creeps at 1.8 m/s, so the gap is built in. A brake-delay sweep cannot close it. At v_run = 3 m/s the gap
  is 2.2 to 2.5 m, so the threshold is 2.5 m. A sideswipe pair passed at 2.0 m, but it is the main-dataset pair
  `sideswipe_t10_j10_v0_rA`, so it was dropped as a duplicate.
- **Case ids.** The `_chain` and `_eq3p0` ids are suffixed so they don't collide with `data/cases`. The
  `cases_obstacle` ids are the same as main-dataset ids, so any cache keyed by case id needs its own directory.
- **Contact sheets.** Every pair was read. The van is visible in every pre-crash frame; the black van sits in
  shadow but can be made out. In the blocked variant's true aftermath the car sits against the van. The X and Y
  aftermaths of the equal-travel pairs look very alike.
- **Tracker on the true aftermaths.** Median error 0.46 m (obstacle) and 0.51 m (hard). The exception is
  `tbone_t10_j189b_v2_rA`: the red car's rest is mistracked by 19 to 23 m next to the white van, so PAN scores on
  that pair are unreliable.

## Results (pair flips: a correct flip means both `_tx` and `_ty` pick the true story)

| pair | family | sim ABC eps 3 m | VLM astra (both orders) | VLM fable (both orders) | VLM carbon (both orders) | PAN median-D | PAN paired vote |
|---|---|---|---|---|---|---|---|
| tbone_t10_j189a_v0_rB | van | correct (thin: `_ty` is 0 vs 2 accepted of 300) | correct | correct | correct | correct (5.3 vs 5.7) | can't tell |
| tbone_t10_j189a_v2_rB | van | no call (eps 5: correct) | correct | correct | correct | correct | can't tell |
| tbone_t10_j189b_v2_rA | van | correct | correct | correct | correct | no flip (tracker unreliable) | can't tell |
| leftturn_t10_j189b_v1_rB_chain | chain | correct | correct | correct | correct (1 call timed out) | correct (4.5 vs 5.3) | can't tell |
| tbone_t10_j189a_v0_rB_chain | chain | correct | correct | correct | correct | no flip | can't tell |
| tbone_t10_j189a_v0_rB_eq3p0 | equal | correct | correct | correct | correct (1 call timed out) | correct | can't tell |
| tbone_t10_j189a_v2_rB_eq3p0 | equal | correct | correct | correct | correct | wrong flip | can't tell |
| tbone_t10_j189b_v0_rA_eq3p0 | equal | correct | correct | correct | correct | no flip | can't tell |
| tbone_t10_j23a_v0_rA_eq3p0 | equal | correct | correct | correct | correct | no flip | can't tell |
| tbone_t10_j23a_v2_rA_eq3p0 | equal | correct | correct | correct | correct | no flip | can't tell |
| **total (10 pairs)** | | **9 correct, 1 no call** | **10/10** | **10/10** | **10/10 (2 timeouts)** | **4 correct, 5 no flip, 1 wrong** | **0 called** |

Case-level VLM: 120 of 120 answered calls were correct (astra 40/40, fable 40/40, carbon 38/38; 2 carbon
calls timed out).

How each column was run:
- **Sim:** `physics/abc.py abc_case`, run as built (no obstacle, no third car), 300 draws per story. For the van
  pairs it was also scored against the no-van rest poses as a control. At eps 3 m the control makes no call on
  pair 1 and pair 2, and is correct on pair 3.
- **VLM:** the `baseline/vlm.py` prompt (pre_crash, aftermath, both statements), run in both story orders. Same
  prompt, separate cache.
- **PAN:** FastPAN2 with pan_prompts BEST (rich, raw, 8 s).
  - Van and chain pairs get one more sentence naming the van, its frame region, and for the chain van its
    heading and speed. All of this is read from the start frame and the van's spec, never from the outcome.
  - K = 8 seeds per story; all 160 clips were generated (48 van, 32 chain, 80 equal travel).
  - Endings were scored with the existing tracker on the VM. Median-D (feature `full`) and paired-seed vote
    follow `pan_judge/score.py`.

## Honest reading

- **None of the three designs made a case that a frontier VLM gets wrong.** The VLMs answer from rest geometry,
  not only travel distance: which lane the struck car ends in, the angle of contact, and the travel ratio with
  perspective allowed for. A 2 to 5 m difference in rest pose is easy for them to see from overhead.
- **The sim is not broken by these designs either.** Stopping a car early with a van moves the rest pose toward
  what the sim predicts with its brake at contact, not toward the other story. A second impact of 1.5 to 2.5 m,
  or matched travel, still leaves the true story's sim cloud closer.
  - To fool the sim, a scene object would have to *redirect* a car toward where the other story leaves it. These
    designs never did that.
- **PAN is the weakest of the three here:** 4 of 10 by median-D, often by small margins, and no seed vote is
  called. Last frames of the van pairs:
  - `tbone_t10_j189b_v2_rA` story B: PAN treats the van as solid. In seeds 2, 3, 4 and 6 the cars pile up
    against it, as in the true run.
  - Seeds 6 and 7 add a phantom car.
  - `tbone_t10_j189a_v0_rB`: no seed carries a car to the van at the kerb. The cars stop mid-junction, so neither
    story's `_ty` clips land near the van-stopped truth (median D 20.5 vs 21.8).
- One line: on designed scene-dependent cases the hand-built sim still wins, frontier VLMs are perfect, and
  FastPAN2 is at chance. A VLM-hard case needs stories that differ in something the stills cannot show
  (timing, speed), not in where the cars end up.

## Example clips

- True CARLA run, car stopped by the van: `data/cases_obstacle/tbone_t10_j189a_v0_rB_ty/clip.mp4`
- PAN stacking the cars against the van: `runs/pan_obstacle/tbone_t10_j189b_v2_rA/R3van/B_s2/output.mp4` and
  `B_s3/output.mp4`
- Chain reaction, true run (black van rear-ends the red car): `data/cases_hard/leftturn_t10_j189b_v1_rB_chain_ty/clip.mp4`
