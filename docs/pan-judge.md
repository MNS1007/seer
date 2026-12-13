# PAN as judge: can FastPAN2's own replays pick the true story?

Status log (newest first). Final table and go/no-go at the end once runs finish.

## 11:50 interim: E1 done (zero new clips), scoring rule frozen before any held-out clip is scored

E1 (`python3 -m pan_judge.e1`, rows in `docs/pan-judge-e1.json`): the 2 dev pairs' existing clips
(S0 3 seeds, S1 6, S2 6, S4 3 per story) re-scored pairwise. About 370 feature x aggregate x filter
configurations on n = 2 pairs, so any 2/2 is expected by chance (25% per pair for random picks): hypotheses only.

| Strategy | Clips | full / median / valid | disp / median / valid | pos | head | rel (between cars) | mid |
|---|---|---|---|---|---|---|---|
| S0 | 12 | 0/2 (1 no call) | 1/2 (1 no call) | 0/2 | 0/2 | 0/2 | 1/2 |
| S1 | 24 | 1/2 (1 wrong flip) | 2/2 | 1/2 | 0/2 (2 wrong) | 0/2 | 1/2 |
| S2 (outcome caption) | 24 | 2/2 | 2/2 | 2/2 | 2/2 | 0/2 | 1/2 |
| S4 | 12 | 0/2 (1 no call) | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 |

`disp` is per-car position error divided by that car's true travel from the pre-crash pose (min 3 m):
algebraically (e - pre) - (t - pre) = e - t, so it is position error that weights the car that barely moved more.
Not a direction feature. Relative pose between the cars alone (`rel`) carries no signal on dev.
"err T/F" in the JSON is the max over the two cars (why S0 reads about 21 m vs the lab's 13.7 m mean-car figure).

**Frozen for held-out (committed before any held-out clip is scored):**
- Primary: feature `full` (playbook D), aggregate median, clips = tracker-valid only, min 2 valid per story, else no call.
- Secondary (dev-chosen): feature `disp`, median, valid only.
- Arms reported separately, never pooled: S1 (story-only physics wording: the "PAN judges" arm) and S2
  (sim-written outcome caption). S2 gets a zero-clip control: the same flip rule on the caption's own `sim_rest`;
  if that alone flips, an S2 win belongs to the sim, not PAN.
- Held-out pairs (fixed rule: the 4 in the re-render request, then next alphabetically per type):
  tbone_t10_j189a_v0_rA, leftturn_t10_j532a_v0_rA, tbone_t10_j23c_v0_rA, sideswipe_t10_j10_v1_rA,
  leftturn_t10_j189a_v1_rA, leftturn_t10_j189a_v1_rB, leftturn_t10_j189b_v0_rA, tbone_t10_j189a_v0_rB,
  tbone_t10_j189a_v2_rB, tbone_t10_j189b_v2_rA, sideswipe_t10_j10_v1_rB (11 pairs). Third dev pair:
  tbone_t10_j23a_v0_rA. `sideswipe_t10_j10_v0_rA` (separable: false) is excluded from accuracy.

## 11:55 interim: oblique re-render request (E3) is ready for the VM

`carla/rerender_oblique.py` re-runs given pairs with the same spec, spawns and X/Y variants as
`carla/build_dataset.py` (stream/carla version: it imports `plan`, `run_episode`, `check`, `write_cases`),
with only the camera changed: 9 m (then 8, 10, 12 m) above the junction, pitched 30 deg down (then 25, 35, 40),
aimed at the planned contact point, first of 8 yaws that keeps both pre-crash cars and +-6 m around the contact
point in frame; falls back to the next framing if a car is hidden or out of frame (same `check` as the dataset).
`truth.json` gets the oblique camera's `pixel_to_ground`; `meta.json` gets `camera.preset = "oblique"`.

Run on the VM (from the folder with build_dataset.py and scenarios.py):

```
cd ~/seer/carla   # wherever build_dataset.py lives on the VM
python3 rerender_oblique.py leftturn_t10_j189a_v0_rA tbone_t10_j23b_v0_rB \
    tbone_t10_j189a_v0_rA leftturn_t10_j532a_v0_rA tbone_t10_j23c_v0_rA sideswipe_t10_j10_v1_rA
# then, from the laptop:
rsync -av <vm>:~/seer_data/cases_oblique/ /Users/mns/developer/pan2-setup/data/cases_oblique/
```

First two ids are the dev pairs, the other four are held-out (2 T-bone, 1 left turn, 1 sideswipe).
Any further pairs can be appended; each pair is two CARLA episodes (about 20-40 s).
