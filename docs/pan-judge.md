# PAN as judge: can FastPAN2's own replays pick the true story?

Status log (newest first). Final table and go/no-go at the end once runs finish.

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
