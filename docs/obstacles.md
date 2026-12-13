# Obstacle stress test: does the scene matter?

Status: interim (3 pairs). Numbers are in `docs/obstacles.json`.

## Why

Our 2D impulse sim (`physics/sim.py`, `physics/abc.py`) models two cars on open, flat asphalt. Every main-dataset
case is that. A world model's selling point is that it sees the whole scene. This is a **designed stress test**:
put a solid object where it changes the outcome of one variant, then check who notices.

## Cases (`carla/obstacle_scenarios.py`, `data/cases_obstacle/`)

- Same pairs, spawns and X/Y stories as `build_dataset.py` (same contract: `_tx`/`_ty`, statements with no
  outcome words, truth.json, overhead camera).
- A parked white Mercedes Sprinter van (handbrake on, physics on) is placed broadside across one car's
  post-contact path in one variant. The other variant's cars never come within 2.2 m of it. It is visible in
  `pre_crash.png`.
- A pair is kept only if the van is first touched after the car-car contact, is untouched in the other variant,
  and moves that car's rest position by at least 2 m. That shift is measured against a no-van run of the same
  variant. Measured shifts: 11.4 m, 3.7 m and 3.3 m.
- **Change from the main dataset:** the cars brake 1.5 s after contact (`brake_delay_s`), not on the contact tick.
  With an immediate brake the cars move only 0.1 to 3.7 m after contact, so no van placement could matter.
  This changes the physical setting the sim was scored on.
- Built: 3 pairs, all T-bones (`tbone_t10_j189a_v0_rB`, `tbone_t10_j189a_v2_rB`, `tbone_t10_j189b_v2_rA`).
  The left-turn and sideswipe pairs had no van placement that was clear of the other variant.

## Results (pair flips: a correct flip means both `_tx` and `_ty` pick the true story)

| pair | van stops | sim ABC eps 3 m (with van) | sim, no-van control | VLM astra | VLM fable | PAN median-D | PAN paired vote |
|---|---|---|---|---|---|---|---|
| tbone_t10_j189a_v0_rB | Y, car A | correct | no call | correct | correct | correct (weak) | can't tell |
| tbone_t10_j189a_v2_rB | Y, car A | no call (eps 5: correct) | no call (eps 5: correct) | correct | correct | correct (weak) | can't tell |
| tbone_t10_j189b_v2_rA | X, car A | correct | correct | correct | correct | no flip | can't tell |

How each column was run:
- Sim: `physics/abc.py abc_case`, run as built (it knows nothing about the van), 300 draws per story.
- No-van control: the same sim scored against the no-van rest poses of the true variant.
- VLM: the `baseline/vlm.py` prompt with `pre_crash.png`, `aftermath.png` and both statements. Run in both story
  orders; every verdict was the same in both orders.
- PAN: FastPAN2, pan_prompts BEST (rich, raw, 8 s) plus one sentence naming the parked van and its frame region,
  read from the start frame. K = 8 seeds per story (45 of 48 clips; 3 were refused by the session quota).
  Endings were scored with the existing tracker on the VM. Median-D and paired vote follow `pan_judge/score.py`
  (feature `full`, tracker-valid clips).

## Honest reading

- **The van did not break the sim.** It went the other way. The sim brakes both cars at contact, so it predicts
  short slides. The van also cuts the slide short, so the true rest pose with the van sits *closer* to the sim's
  prediction than the no-van rest pose does. In pair 1 the sim makes no call without the van and gets it right
  with the van. A van only fools the sim if it turns a car toward where the *other* story leaves it. Stopping a
  car early does not do that.
- **The frontier VLMs get all 12 cases right** (astra 12/12, fable 12/12, both orders). These cases are not hard
  for a VLM.
- **PAN is weak here:** median-D gets 2 of 3 pairs, with small margins (5.3 vs 5.7, 3.0 vs 4.6). The paired vote
  calls none.
- Contact sheets: the white van is clearly visible in every pre-crash frame. In the true aftermath of the blocked
  variant, the car sits against the van.
