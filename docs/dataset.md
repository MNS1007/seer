# Seer ground-truth dataset (CARLA)

Labelled car-to-car crashes staged in CARLA 0.9.16 on Town10HD_Opt. For each case we know which
driver's story is true, and we also have the aftermath the false story would have produced.

## How a case is made

Code: `carla/scenarios.py` (matrix and stories) and `carla/build_dataset.py` (simulation and
writing). Both run on the VM next to the CARLA server.

- A **pair** is two physical variants that start from one spawn state:
  - **X**: the runner car moves into the conflict at speed: it pulls out of the side street
    (`tbone`), turns left across oncoming traffic (`leftturn`), or moves into the next lane
    (`sideswipe`). The other car holds its lane and speed.
  - **Y**: the runner holds back. For `tbone` and `leftturn` it slows to walking pace (1.8 m/s);
    for `sideswipe` it keeps its lane. The other car veers into it.
- The runner's driver always claims Y and the other driver always claims X.
- One pair gives two cases, `<pair_id>_tx` (truth X) and `<pair_id>_ty` (truth Y). The story texts
  are the same in both; the aftermath differs. `true_story` is therefore exactly balanced, and the
  runner is car A in some pairs and car B in others, so neither the car letter nor the road role
  gives the label away. **Keep both cases of a pair in the same split.**
- Spawning: cars are placed so that both reach the path crossing about 3 s later. They drive for
  10 ticks (0.5 s), and that frame is `pre_crash.png`, nominally 2.5 s before contact (measured
  `hit_t_s` is about 2.0–2.3 s).
- The variants diverge only after the pre-crash frame, so both runs share it. The builder checks
  that the two runs' pre-crash poses agree within 0.3 m.
- Before contact the cars are driven kinematically (target velocity plus yaw rate along a waypoint
  path, or toward the other car when veering).
- After the first vehicle-vehicle collision event, both cars get full brake and handbrake and
  CARLA physics takes over. The run ends when both cars have been still for 1 s.

### Gates (a pair is dropped unless all pass)

- Both variants end in car-car contact within 8 s.
- No car rolls (|roll| or |pitch| > 45°).
- Both cars are inside the image (40 px margin) at the pre-crash frame and at the end, in both runs.
- Both cars are visible, not hidden by trees or buildings: at least 400 car-colour pixels in a
  140 px window around each projected car centre, in `pre_crash`, `aftermath` and
  `false_aftermath`.
- If a framing fails the in-image or visibility checks, up to 4 framings (camera yaws) are tried.

## Files (data contract)

`data/cases/<case_id>/`:
- `pre_crash.png`, `aftermath.png`, `false_aftermath.png`: 1248x704, same fixed camera.
- `clip.mp4`: the true run at 20 fps (H.264), starting at the pre-crash frame.
- `story_A.txt`, `story_B.txt`: first person, from templates. The outcome-word regex is asserted
  absent: `collid|crash|hit|impact|strike|struck|spin|rest|damage|wreck`.
- `meta.json`: contract fields, plus these extras:
  - `pair_id`, `split` (`dev` or `heldout`), `runner`, `truth_variant` (X or Y);
  - `claims` (which variant each driver claims);
  - `rest_shift_m`: per-car distance between the true and false rest positions. `separable` is
    true when either shift is over 3 m.
- `truth.json`:
  - `hit_frame`: index into `clip.mp4` (frame 0 = `pre_crash.png`). `hit_t_s` is the same in seconds.
  - `impact_side`: front, rear, left or right for each car.
  - `speeds_mps`: speed at the tick before contact.
  - `rest`, `false_rest`, `pre`: poses (`pre` also has `speed`).
  - `pixel_to_ground`, `ground_z`, `false_hit_frame`, `false_impact_side`.
  - `spec`: kind, runner, speeds.
  - `track`: per car, `[t, x, y, yaw]` every 0.1 s of the true run.

`data/manifest.csv` has one row per case. `data/contact_sheet.png` shows all cases small, and
`data/contact_sheet_<k>.png` shows 4 cases per sheet at a readable size. Each row is pre / aftermath /
false_aftermath, with truth poses projected back through the homography as circles (A blue,
B orange). `data/build_log.jsonl` records every attempted pair and why any were dropped.

## Coordinates

- Ground coordinates are **CARLA world x, y in metres**. CARLA is left-handed: z up, and y lies 90° clockwise from x seen from
  above.
- Yaw is in degrees, `atan2(dy, dx)` in that frame, so positive yaw turns clockwise seen from above.
- `pixel_to_ground` is the exact 3x3 homography from image (u, v) to ground (x, y) on the plane
  z = `ground_z` (road height at the crossing). It is built from the camera's pose and intrinsics:
  `f = W / (2 tan(fov/2))`, centre (W/2, H/2), and UE camera axes x forward, y right, z up mapped
  to `u = f*y/x + cx`, `v = -f*z/x + cy`.
- Apply it as `p = H @ [u, v, 1]; (x, y) = p[:2] / p[2]`. To map ground to pixels, use `inv(H)`.
- On the contact sheets, the projected circles sit on the cars, which is a visual check that the
  homography is right.
- A car centre maps to a pixel slightly off the car's roof in the image, because the centre sits
  about 0.7 m above the road. Use the footprint or the bottom-centre of the box when mapping
  detections to ground.

## Current set (Town10HD_Opt)

The set now has 58 cases (29 pairs). Use the dev / calibration / held-out lists in docs/pan-judge.md and
docs/benchmark.md, not the `split` field in meta.json, which predates them. The history below is from the first
28-case build.

### First build (28 cases, 14 pairs)

- **dev (4 cases):** `leftturn_t10_j189a_v0_rA`, `tbone_t10_j23b_v0_rB`.
  - The dev T-bone was built before the crossing-angle filter. In variant X the cars meet at about
    48°, more pull-out than a clean T-bone. Its variant Y meets at 108°.
- **heldout (24 cases):** 12 leftturn, 8 tbone, 4 sideswipe.
- **Balanced held-out core (12 cases, 4 per type, 6 true A and 6 true B):** pairs
  `tbone_t10_j189a_v2_rB`, `tbone_t10_j23c_v0_rA`, `leftturn_t10_j189b_v0_rB`,
  `leftturn_t10_j532a_v0_rA`, `sideswipe_t10_j10_v0_rA`, `sideswipe_t10_j10_v1_rA`.
- **Removed:** the ids `tbone_t10_j23a_v0_rA`, `tbone_t10_j23a_v1_rA` and `tbone_t10_j134b_v0_rB`
  were published briefly and then deleted (`tbone_t10_j23a_v0_rA` was later rebuilt and is now a dev pair). Their runner merged into the other car's lane (about 20°
  at contact), so they were not T-bones. Drop any cached runs for those ids.

## Cars

- A = `vehicle.tesla.model3`, blue (0,40,255); story text calls it the "blue sedan".
- B = `vehicle.audi.tt`, red (255,10,10); story text calls it the "red coupe".
- Parked-vehicle map layer is unloaded, so only these two cars are on the road.

## Rebuild

```bash
SSH="ssh -i ~/.ssh/lambda_ed25519 -o IdentitiesOnly=yes"
scp -i ~/.ssh/lambda_ed25519 -o IdentitiesOnly=yes carla/scenarios.py carla/build_dataset.py ${SEER_VM:-ubuntu@<vm-ip>}:~/
$SSH ${SEER_VM:-ubuntu@<vm-ip>} 'python3 build_dataset.py 14 ~/seer_data/cases'    # skips pairs already built
rsync -az -e "$SSH" ${SEER_VM:-ubuntu@<vm-ip>}:~/seer_data/cases/ data/.staging/    # then mv only NEW case dirs into data/cases/
python3 carla/contact_sheet.py                                               # manifest + sheets
```

Filters: `ONLY=tbone,leftturn`, `SKIP=<pair_id>,...`, `START=k`, `N_DEV_PAIRS=2`, `MIN_PX=400`,
`PRE_T=2.5`. The builder never calls `load_world`; it uses whatever map is loaded.

## Known limitations

- One map so far (Town10HD_Opt), so junctions repeat: 189 (4-way), 23, 134 and 532 (T-junctions),
  plus one straight two-lane road for sideswipes. Town05 has not been run.
- `impact_side` is approximate. It is the side of each car facing the other car's centre at the
  contact tick, normalised by bounding box, so corner contacts can read as side contacts.
- Sideswipe rest positions differ by only about 3 m, so these cases sit near the separable
  threshold. They are good "can't tell" tests.
- **Sites repeat across splits.** Held-out `leftturn_t10_j189a_v1_rA` uses the same junction, paths
  and runner as dev `leftturn_t10_j189a_v0_rA`, at different speeds. There are only about five
  distinct sites, so held-out accuracy is not site-independent.
- **The story Y wording is ahead of the sim.** The T-bone and left-turn Y stories say the runner
  "stopped at the line, then eased forward" or was "waiting". In the sim, the runner is still
  moving at its approach speed at the pre-crash frame and brakes (4 m/s²) to walking pace after it.
- All 4 sideswipes come from one road with runner A.
- The builder unloads the ParkedVehicles map layer on the shared server, and it stays unloaded for
  the live view.
- Pre-impact motion is kinematic, so the cars do not drive realistically before contact.
  Post-impact motion is CARLA physics.
