"""Case loading for the physics lab: the shared data contract, plus an adapter for old carla_out runs.

Contract cases live in /Users/mns/developer/pan2-setup/data/cases/<id>/ (truth.json, meta.json, ...).
carla_out/<run>/ground_truth.json (stage_crash.py output before the contract existed) is adapted in
memory to the same truth shape; its homography is computed from the camera block.
"""
import json
import math
from pathlib import Path

import numpy as np

ROOT = Path("/Users/mns/developer/pan2-setup")
CASES = ROOT / "data" / "cases"
CARLA_OUT = ROOT / "carla_out"
W, H = 1248, 704
# CARLA blueprint footprints (bounding-box extents x2). Masses are typical kerb weights, not read from CARLA.
CAR_DIMS = {"vehicle.tesla.model3": (4.79, 2.16, 1850.0), "vehicle.audi.tt": (4.18, 1.99, 1400.0)}


def camera_homography(cam, ground_z=0.0):
    """3x3 H mapping image px (u, v, 1) -> ground metres (x, y, 1) for a CARLA pinhole camera."""
    w, h = cam.get("width", W), cam.get("height", H)
    f = w / (2 * math.tan(math.radians(cam.get("fov", 90)) / 2))
    p, y = math.radians(cam["pitch"]), math.radians(cam.get("yaw", 0))
    fwd = np.array([math.cos(p) * math.cos(y), math.cos(p) * math.sin(y), math.sin(p)])
    right = np.array([-math.sin(y), math.cos(y), 0.0])
    up = np.cross(right, fwd) * -1  # UE is left-handed: up = fwd x right with the sign flipped
    up = up if up[2] > 0 else -up
    C = np.array([cam["x"], cam["y"], cam["z"]])
    # pixel = K [x_c, y_c, z_c] with u = cx + f*y_c/x_c, v = cy - f*z_c/x_c
    # for ground point (X, Y, ground_z): camera coords are linear in (X, Y, 1)
    M = np.zeros((3, 3))
    for i, axis in enumerate((fwd, right, up)):
        M[i] = [axis[0], axis[1], axis @ (np.array([0, 0, ground_z]) - C)]
    K = np.array([[w / 2, f, 0], [h / 2, 0, -f], [1, 0, 0]])  # rows: u*x_c, v*x_c, x_c
    Hg = K @ M  # ground -> pixel
    Hp = np.linalg.inv(Hg)
    return (Hp / Hp[2, 2]).tolist()


def to_ground(Hm, u, v):
    q = np.asarray(Hm) @ np.array([u, v, 1.0])
    return q[0] / q[2], q[1] / q[2]


def to_pixel(Hm, x, y):
    q = np.linalg.inv(np.asarray(Hm)) @ np.array([x, y, 1.0])
    return q[0] / q[2], q[1] / q[2]


def _pose(p):
    return {"x": p["x"], "y": p["y"], "yaw": p["yaw"], "speed": p.get("speed", 0.0)}


def load_carla_out(name, pre_s=2.0):
    """Adapt carla_out/<name>/ground_truth.json to the contract truth shape (in memory only)."""
    d = json.loads((CARLA_OUT / name / "ground_truth.json").read_text())
    gt, log = d["gt"], d["log"]
    car_hit = any(e["other"].startswith("vehicle") for e in gt.get("events", []))
    hi = next((i for i, r in enumerate(log) if r["frame"] >= gt["hit_frame"]), len(log) - 1) if gt.get("hit_frame") else None
    pre_i = max(0, hi - int((pre_s or 1.0) / 0.05)) if hi is not None else 0
    cam = {**gt["camera"], "width": W, "height": H}
    truth = {
        "hit_frame": gt.get("hit_frame"), "hit_index": hi, "car_to_car": car_hit,
        "impact_side": gt.get("impact_side"), "speeds_mps": {"A": gt["vA"], "B": gt["vB"]},
        "rest": {k: _pose(gt["rest"][k]) for k in "AB"},
        "pre": {k: _pose(log[pre_i][k]) for k in "AB"}, "pre_index": pre_i,
        "pixel_to_ground": camera_homography(cam), "log": log,
    }
    # stage_crash.py tbone: A comes out of the side street at speed, B holds the main road. Self-authored
    # story roles for the lab: runner A, truth = X (runner moved in at speed), so story B (claims X) is true.
    truth["spec"] = {"kind": gt["kind"], "runner": "A", "v_main": gt["vB"], "v_run": gt["vA"]}
    meta = {"case_id": f"carla_out/{name}", "crash_type": gt["kind"], "camera": cam, "source": "carla_out",
            "claims": {"A": "Y", "B": "X"}, "true_story": "B", "runner": "A",
            "cars": {"A": {"model": "vehicle.tesla.model3", "colour": "blue"}, "B": {"model": "vehicle.audi.tt", "colour": "red"}}}
    return {"id": f"carla_out/{name}", "dir": CARLA_OUT / name, "truth": truth, "meta": meta,
            "pre_crash": CARLA_OUT / name / "pre_crash.png", "aftermath": CARLA_OUT / name / "at_rest.png"}


def load_case(cid):
    d = CASES / cid
    c = {"id": cid, "dir": d, "truth": json.loads((d / "truth.json").read_text()),
         "meta": json.loads((d / "meta.json").read_text()), "pre_crash": d / "pre_crash.png", "aftermath": d / "aftermath.png"}
    for k in ("A", "B"):
        p = d / f"story_{k}.txt"
        c[f"story_{k}"] = p.read_text().strip() if p.exists() else ""
    return c


def list_cases():
    return sorted(p.name for p in CASES.glob("*") if (p / "truth.json").exists() and (p / "meta.json").exists())


def car_spec(case, k, pose=None):
    """Sim car spec from a case: pose (default truth.pre) + blueprint footprint + mass."""
    model = case["meta"].get("cars", {}).get(k, {}).get("model", "")
    L, Wd, m = CAR_DIMS.get(model, (4.6, 2.0, 1600.0))
    p = pose or case["truth"]["pre"][k]
    return {"x": p["x"], "y": p["y"], "yaw": p["yaw"], "speed": p.get("speed", 0.0), "length": L, "width": Wd, "mass": m}
