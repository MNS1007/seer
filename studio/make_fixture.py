"""Build demo fixture runs from the gate-1 clips so Studio is demoable before the engine lands.

    python3 studio/make_fixture.py            # writes runs/demo_gate1/fixture-canttell + fixture-decided

Everything not measured is labelled: run.json and verdict.json carry "fixture": true, endings carry
"fixture": true and a note. Real: the four gate-1 clips, their captions/result.json, the start frame
and the CARLA rest poses (carla_out/tbone_4, which is the same frame as runs/gate1/start.png).
Hand-placed: the per-seed rest positions (from the gate-1 notes), events, verdict numbers.
Eval ignores fixture runs. Story text is ours; gate 1 was NOT a car-to-car crash (docs/gate1.md).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--root", default="/Users/mns/developer/pan2-setup")
a = ap.parse_args()
ROOT = Path(a.root)
G = ROOT / "runs" / "gate1"
OUT = ROOT / "runs" / "demo_gate1"
TRUTH = ROOT / "carla_out" / "tbone_4" / "ground_truth.json"

CLIPS = {  # arm_seed -> gate-1 source dir
    "A_s1": G / "a/101513/seed-1", "A_s2": G / "a/101513/seed-2",
    "B_s1": G / "b/101513/seed-1", "B_s2": G / "b/101538/seed-2",
}
NOTE = "FIXTURE: rest position hand-placed from docs/gate1.md notes, not measured"
# Hand-placed endings in CARLA ground metres, from the gate-1 sheet notes.
ENDINGS = {
    "A_s1": {"flag": "still_moving", "valid": True, "match": 0, "rest": {"A": {"x": -46, "y": 70, "yaw": 160}, "B": {"x": -50, "y": 64, "yaw": 180}},
             "note": "cars pass each other"},
    "A_s2": {"flag": "valid", "valid": True, "match": 1, "rest": {"A": {"x": -54.5, "y": 65.5, "yaw": 178}, "B": {"x": -45, "y": 63, "yaw": 185}},
             "note": "blue crosses to the far kerb (same place as CARLA)"},
    "B_s1": {"flag": "no_contact", "valid": True, "match": 0, "rest": {"A": {"x": -41, "y": 74, "yaw": -90}, "B": {"x": -38, "y": 70, "yaw": 150}},
             "note": "side by side mid-road, possible touch"},
    "B_s2": {"flag": "still_moving", "valid": True, "match": 0, "rest": {"A": {"x": -41, "y": 80, "yaw": -90}, "B": {"x": -60, "y": 66, "yaw": 180}},
             "note": "blue waits, red drives on"},
}
STORY_A = ("I was pulling out of the side street onto the main road. The red car was coming from my "
           "right but it was far away, so I went. I kept going straight across.")
STORY_B = ("I was driving along the main road. The blue car was stopped at the side street, waiting. "
           "I moved over to the right a bit and then it was suddenly in front of me.")


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build(run_id: str, verdict: dict, label: str) -> Path:
    d = OUT / run_id
    if d.exists():
        shutil.rmtree(d)
    (d / "clips").mkdir(parents=True)
    start = G / "start.png"
    truth = json.loads(TRUTH.read_text())["gt"] if TRUTH.exists() else {}
    caps = {"A": json.loads((G / "story_a.json").read_text()), "B": json.loads((G / "story_b.json").read_text())}
    run = {
        "fixture": True, "label": label, "case_id": "demo_gate1", "run_id": run_id, "created": time.time(),
        "stories": {"A": STORY_A, "B": STORY_B}, "captions": caps,
        "start_frame": {"path": "runs/gate1/start.png", "sha256": sha(start), "file_id": None,
                        "made_by": "CARLA pre_crash, Town10HD junction 0, 1.6 s before contact (gate 1)"},
        "params": {"seconds": 5, "mode": "raw", "K": 2, "arms": ["A", "B"]},
        "case": {
            "note": "Gate-1 frame: CARLA logged car A hitting a building, not car B. Not an eval case.",
            "meta": {"case_id": "demo_gate1", "crash_type": "tbone (car-vs-building)", "true_story": None,
                     "map": "Town10HD_Opt", "junction": 0, "separable": None,
                     "cars": {"A": {"model": "tesla", "colour": "blue"}, "B": {"model": "sedan", "colour": "red"}},
                     "camera": dict(truth.get("camera", {}), width=1248, height=704)},
            "truth": {"hit_frame": truth.get("hit_frame"), "impact_side": truth.get("impact_side"),
                      "speeds_mps": {"A": truth.get("vA"), "B": truth.get("vB")},
                      "rest": {k: {kk: v[kk] for kk in ("x", "y", "yaw")} for k, v in truth.get("rest", {}).items()}},
            "story_A": STORY_A, "story_B": STORY_B,
            "pre_crash": "runs/gate1/start.png",
            "aftermath": "carla_out/tbone_4/at_rest.png",
        },
    }
    (d / "run.json").write_text(json.dumps(run, indent=2))

    events, t = [], 0.0

    def ev(dt, stage, model, summary, inp, out, lat, cost):
        nonlocal t
        t += dt
        events.append({"t": round(t, 2), "stage": stage, "model": model, "summary": "FIXTURE · " + summary,
                       "input": inp, "output": out, "latency_s": lat, "cost_usd": cost, "fixture": True})

    ev(0.5, "intake", "claude (fixture)", "two statements parsed into story JSON",
       {"A": STORY_A, "B": STORY_B},
       {"A": {"actor": "blue", "claim": "entered main road, red far away"},
        "B": {"actor": "red", "claim": "blue was stopped; red drifted right"},
        "contradictions": ["was blue moving or stopped?"]}, 3.1, 0.004)
    ev(1.0, "prefilter", "code", "both stories physically possible", None, {"A": "pass", "B": "pass"}, 0.01, 0)
    ev(1.0, "director", "claude (fixture)", "raw captions written for A and B (lint: no outcome words)",
       {"template": "7-key raw caption"}, caps, 4.2, 0.006)
    running = {"A": [0, 0], "B": [0, 0]}
    for i, name in enumerate(CLIPS):
        arm = name.split("_")[0]
        ev(4.5 if i else 2.0, "simulate", "reactor/fast-pan2", f"clip {name} landed",
           {"seed": int(name.split("_s")[1]), "seconds": 5, "mode": "raw"}, {"clip": name, "rewrite_status": "raw"},
           13.0, None)
        e = ENDINGS[name]
        running[arm][0] += e["match"]
        running[arm][1] += 1
        pa = {s: (running[s][0] + .5) / (running[s][1] + 1) for s in "AB"}
        P_A = pa["A"] / (pa["A"] + pa["B"])
        ev(0.6, "observe", "code+gemini (fixture)", f"{name}: {e['flag']} — {e['note']}", {"clip": name},
           {"flag": e["flag"], "match": e["match"]}, 2.4, 0.001)
        ev(0.3, "judge", "code", f"running P(A) = {P_A:.2f}", {"arms": running},
           {"P_A": round(P_A, 3), "clip": name}, 0.01, 0)
    ev(1.0, "judge", "gpt (fixture)", "blind judge: last frames vs aftermath", None,
       {"A_votes": 1, "B_votes": 0, "rationale": "A2's blue car ends at the far kerb like the aftermath"}, 5.0, 0.01)
    ev(0.5, "report", "claude (fixture)", "verdict written", None,
       {"P_A": verdict["P_A"], "cant_tell": verdict["cant_tell"], "reasons": verdict["reasons"]}, 3.0, 0.005)
    clip_times = [e["t"] for e in events if e["stage"] == "simulate"]
    # write files; replay.py uses event t + clip "landed_t" to stage them
    for (name, src), lt in zip(CLIPS.items(), clip_times):
        cdir = d / "clips" / name
        cdir.mkdir()
        for f in ("output.mp4", "last_frame.png", "result.json"):
            shutil.copy2(src / f, cdir / f)
        arm, seed = name.split("_s")
        cap = (src / "caption.json").read_text()
        (cdir / "spec.json").write_text(json.dumps({
            "model": "reactor/fast-pan2", "arm": arm, "seed": int(seed), "seconds": 5, "mode": "raw",
            "prompt": cap, "start_frame": {"path": "runs/gate1/start.png", "sha256": sha(start), "file_id": None},
            "source": str(src.relative_to(ROOT)), "landed_t": lt}, indent=2))
        e = dict(ENDINGS[name], fixture=True)
        e["note"] = NOTE + " — " + e["note"]
        (cdir / "ending.json").write_text(json.dumps(e, indent=2))
    with (d / "events.jsonl").open("w") as f:
        for e in events:
            f.write(json.dumps(e) + "\n")
    (d / "verdict.json").write_text(json.dumps(dict(verdict, fixture=True), indent=2))
    return d


arms = {"A": {"a": 1, "n": 2, "valid": 2}, "B": {"a": 0, "n": 2, "valid": 2},
        "neutral": {"a": 0, "n": 0, "valid": 0}, "wishful": {"a": 0, "n": 0, "valid": 0}}
base = {"arms": arms, "divergence_p": 0.33, "physics_judge": {"line": "FIXTURE: momentum judge not run"},
        "blind_judges": {"gpt": {"vote": "A", "fixture": True}, "claude": {"vote": "can't tell", "fixture": True}}}
p1 = build("fixture-canttell", dict(base, P_A=0.75, interval=[0.31, 0.97], cant_tell=True, reasons=[
    "Fewer than 3 valid seeds per story (rule 3)",
    "Divergence test p = 0.33 > 0.1: model did not separate the stories (rule 4)",
    "Gate-1 frame is car-vs-building, not a car-to-car case"]), "FIXTURE · gate-1 clips, honest can't-tell")
p2 = build("fixture-decided", dict(base, P_A=0.91, interval=[0.70, 0.99], cant_tell=False, reasons=[
    "FIXTURE layout check only: numbers are made up to show a decided verdict"]),
    "FIXTURE · decided-verdict layout (made-up numbers)")
print(p1)
print(p2)
