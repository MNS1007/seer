"""Re-run given dataset pairs with a low, oblique CCTV-style camera. Runs ON the VM next to CARLA.

  python3 rerender_oblique.py PAIR_ID [PAIR_ID ...]          # -> ~/seer_data/cases_oblique/<case_id>/
  OUT=~/seer_data/cases_oblique DEV_PAIRS=id1,id2 python3 rerender_oblique.py ...

Same scenario spec, spawns and variants as build_dataset.py (it imports plan/run_episode/check/write_cases),
only the camera differs: 8-12 m high, pitched 25-40 deg down, aimed at the planned contact point, so the cars
are several times larger than in the 21-28 m / 62 deg overhead view. Each episode is re-simulated, so rest
poses can differ by a few cm from data/cases; truth.json in the oblique folder is self-consistent
(pixel_to_ground is the oblique camera's ground homography). meta.json gets camera.preset = "oblique".
Never calls load_world.
"""
import json
import math
import os
import sys
import time

import carla

import build_dataset as B
import scenarios as S

HEIGHTS = (9.0, 8.0, 10.0, 12.0)
PITCHES = (-30.0, -25.0, -35.0, -40.0)
YAWS = (0, 90, 180, 270, 45, 135, 225, 315)


def oblique_cameras(center, z0, must, n=6):
    """Candidate oblique framings, lowest/flattest first, that keep `must` (ground points) in frame."""
    out = []
    for z in HEIGHTS:
        for pitch in PITCHES:
            for yaw in YAWS:
                tf = B.cam_transform(center, z, yaw, pitch=pitch)
                if B.inside(B.ground_to_pixel_H(tf, z0), must, 40):
                    out.append(tf)
    return out[:n]


def must_points(spec, pl):
    """Ground points that must be visible: both cars at the pre-crash frame + 6 m around the contact point."""
    pm, pr = spec["path_main"], spec["path_run"]
    if spec["kind"] == "sideswipe":
        s0 = 45.0 - spec["v_main"] * B.SETTLE * B.DT - 10.0
        pre_m = S.point_at(pm, s0 + spec["v_main"] * B.SETTLE * B.DT)
        pre_r = S.point_at(pr, s0 + 1.5 + spec["v_run"] * B.SETTLE * B.DT)
    else:
        sM, sR = S.crossing(pm, pr)
        pre_m = S.point_at(pm, sM - spec["v_main"] * B.PRE_T)
        pre_r = S.point_at(pr, sR - spec["v_run"] * B.PRE_T)
    cx, cy, _ = pl["center"]
    return B.car_box(*pre_m) + B.car_box(*pre_r) + [(cx + dx, cy + dy) for dx in (-6, 6) for dy in (-6, 6)]


def main():
    ids = sys.argv[1:]
    if not ids:
        sys.exit(__doc__)
    out = os.path.expanduser(os.environ.get("OUT", "~/seer_data/cases_oblique"))
    os.makedirs(out, exist_ok=True)
    dev = set(filter(None, os.environ.get("DEV_PAIRS", "leftturn_t10_j189a_v0_rA,tbone_t10_j23b_v0_rB,"
                                                         "tbone_t10_j23a_v0_rA").split(",")))
    client = carla.Client("localhost", 2000); client.set_timeout(60)
    world = client.get_world()
    town = world.get_map().name.split("/")[-1]
    try:
        world.unload_map_layer(carla.MapLayer.ParkedVehicles)
    except RuntimeError:
        pass
    orig = world.get_settings()
    s = world.get_settings()
    s.synchronous_mode = True; s.fixed_delta_seconds = B.DT
    s.substepping = True; s.max_substep_delta_time = 0.01; s.max_substeps = 10
    world.apply_settings(s)
    log = open(os.path.join(out, "..", "oblique_log.jsonl"), "a")
    try:
        m, bp = world.get_map(), world.get_blueprint_library()
        specs = {x["pair_id"]: x for x in S.matrix(m, town="t10" if "Town10" in town else town.lower())}
        for pid in ids:
            t0 = time.time()
            rec = dict(pair_id=pid)
            spec = specs.get(pid)
            pl = B.plan(m, spec) if spec else None
            if pl is None:
                rec["why"] = "unknown pair_id or no plan"
                print(json.dumps(rec), flush=True); log.write(json.dumps(rec) + "\n"); continue
            cams = oblique_cameras(pl["center"], pl["z0"], must_points(spec, pl))
            why = "no oblique framing keeps both cars in view"
            for cam_tf in cams:
                pl["cam_tf"] = cam_tf
                runs, why, retry = {}, None, False
                for v in ("X", "Y"):
                    r = B.run_episode(world, bp, spec, pl["spawns"], cam_tf, v)
                    if not r["ok"]:
                        why = f"{v}: {r['why']}"; break
                    bad = B.check(pl, r)
                    if bad:
                        why, retry = f"{v}: {bad[0]}", bad[1]; break
                    runs[v] = r
                if not retry:
                    break
                print(json.dumps(dict(pair_id=pid, retry_camera=why,
                                      cam=dict(z=round(cam_tf.location.z - pl["z0"], 1),
                                               pitch=cam_tf.rotation.pitch, yaw=cam_tf.rotation.yaw))), flush=True)
            if why:
                rec["why"] = why
            else:
                written = B.write_cases(out, spec, pl, runs, town, "dev" if pid in dev else "heldout")
                ct = pl["cam_tf"]
                for cid, meta, _ in written:
                    meta["camera"].update(preset="oblique", height_above_ground=round(ct.location.z - pl["z0"], 2))
                    json.dump(meta, open(os.path.join(out, cid, "meta.json"), "w"), indent=1)
                rec.update(cases=[w[0] for w in written], camera=written[0][1]["camera"],
                           px={v: runs[v]["px"] for v in runs})
            rec["secs"] = round(time.time() - t0, 1)
            print(json.dumps(rec), flush=True)
            log.write(json.dumps(rec) + "\n"); log.flush()
    finally:
        for old in world.get_actors().filter("vehicle.*"):
            old.destroy()
        orig.synchronous_mode = False
        world.apply_settings(orig)


if __name__ == "__main__":
    main()
