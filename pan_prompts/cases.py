"""Dataset adapters for the prompt lab: case -> (story_json in the seer/stories.py schema, start_frame_meta).

The story JSON is built from the narrated story (the dataset's per-story claim X/Y plus the narrated speeds,
which are the mph figures in story_A.txt / story_B.txt). Nothing from the aftermath is read.
"""
import json
import math
import os
from collections import defaultdict
from pathlib import Path

from pan_prompts import builder as B

ROOT = Path(os.environ.get("PROMPT_LAB_ROOT", "/Users/mns/developer/pan2-setup"))  # override on a scoring box
CASES = ROOT / "data" / "cases"
MPH = 2.23694


def load(cid):
    d = CASES / cid
    c = {"id": cid, "dir": d, "meta": json.loads((d / "meta.json").read_text()),
         "truth": json.loads((d / "truth.json").read_text()), "pre_crash": d / "pre_crash.png"}
    for k in "AB":
        c[f"story_{k}"] = (d / f"story_{k}.txt").read_text().strip()
    return c


def pairs():
    by = defaultdict(list)
    for d in sorted(CASES.iterdir()):
        if (d / "meta.json").exists():
            m = json.loads((d / "meta.json").read_text())
            by[m.get("pair_id", d.name)].append(d.name)
    return dict(by)


def story_from_case(case, letter, seconds=8):
    """seer story JSON for story `letter`: runner R / other O, claim X (runner goes in at speed) or Y (runner creeps,
    other steers toward it). Speeds = narrated mph."""
    m, t = case["meta"], case["truth"]
    spec = t.get("spec") or {}
    R = spec.get("runner") or m["runner"]
    O = "B" if R == "A" else "A"
    kind = m.get("crash_type")
    claim = m["claims"][letter]
    vm, vr = round(spec["v_main"] * MPH), round(spec["v_run"] * MPH)
    side = B._side_of(t["pre"][O], t["pre"][R])  # start-frame geometry only
    rside = B._side_of(t["pre"][R], t["pre"][O])
    cars = {}
    if claim == "X":
        cars[O] = {"speed_mph": vm, "actions": [{"t0": 0, "t1": seconds, "action": "cruise", "value": vm}]}
        act = {"tbone": "pull_out", "leftturn": "turn_left", "sideswipe": f"change_lane_{rside}"}[kind]
        cars[R] = {"speed_mph": vr, "actions": [{"t0": 0, "t1": seconds, "action": act, "value": vr}]}
    else:
        if kind == "sideswipe":
            cars[R] = {"speed_mph": vr, "actions": [{"t0": 0, "t1": seconds, "action": "cruise", "value": vr}]}
            cars[O] = {"speed_mph": vm, "actions": [{"t0": 0, "t1": 0.5, "action": "cruise", "value": vm},
                                                    {"t0": 0.5, "t1": seconds, "action": f"change_lane_{side}", "value": vm}]}
        else:
            cars[R] = {"speed_mph": 4, "actions": [{"t0": 0, "t1": 0.5, "action": "stop", "value": None},
                                                   {"t0": 0.5, "t1": seconds, "action": "creep", "value": 4}]}
            cars[O] = {"speed_mph": vm, "actions": [{"t0": 0, "t1": 0.5, "action": "cruise", "value": vm},
                                                    {"t0": 0.5, "t1": seconds, "action": f"swerve_{side}", "value": vm}]}
    return {"teller": letter, "crash_type": kind, "signal_claims": [], "cars": cars,
            "claimed_impact_side": {"A": None, "B": None}, "contradictions": []}


def sfm_from_case(case, scene_text=None):
    return B.start_frame_meta_from_case(case["meta"], case["truth"], scene_text)
