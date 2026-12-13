"""PAN-ABC clip generation: FastPAN2 as the simulator inside the same ABC as physics/abc.py.

  SEER_CLIP_BUDGET=3000 python3 -m pan_abc.gen --pairs P1 P2 ... --draws 6 --seeds 4 [--workers 3] [--dry]

Per pair and story, `draws` parameter draws x `seeds` seeds. A draw samples the story's unknowns from the same prior
ranges physics/abc.py uses (other car speed x U(0.85, 1.15); runner speed x U(0.8, 1.2) in an X story; creep speed
x U(0.5, 1.5) in a Y story; onset of the steer / lane change U(0.2, 0.8) s). Draw d uses the same uniforms for both
stories (common random numbers), so shared unknowns (the other car's speed, the onset) match between A and B.
The sampled values are written into the story JSON and the caption is built with pan_prompts.builder ("rich", raw,
full start frame, 8 s): story text + start frame only, same template for both stories.

Clips: runs/pan_abc/<pair>/PABC/<story>_d<draw>_s<seed>/ (spec.json is pan_judge.score_clips-compatible).
"""
import argparse
import copy
import json
import random
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pan_prompts import builder as PB
from pan_prompts import cases as PCases
from physics import strategies as S

LAB = Path("/Users/mns/developer/pan2-setup/runs/pan_abc")
SECONDS = 8
VARIANT = "rich"


def draw_uniforms(pid, d):
    r = random.Random(f"pan-abc-{pid}-d{d}")
    return {"u_vm": r.uniform(0.85, 1.15), "u_vr": r.uniform(0.8, 1.2), "u_creep": r.uniform(0.5, 1.5),
            "onset": r.uniform(0.2, 0.8)}


def sampled_story(case, letter, u, seconds=SECONDS):
    """Nominal story JSON (narrated speeds) with this draw's unknowns written in. Never reads the aftermath."""
    st = copy.deepcopy(PCases.story_from_case(case, letter, seconds))
    m = case["meta"]
    R = (case["truth"].get("spec") or {}).get("runner") or m["runner"]
    O = "B" if R == "A" else "A"
    claim, kind = m["claims"][letter], m["crash_type"]
    o, r = st["cars"][O], st["cars"][R]
    vm = round(o["speed_mph"] * u["u_vm"], 1)
    o["speed_mph"] = vm
    for a in o["actions"]:
        if isinstance(a.get("value"), (int, float)):
            a["value"] = vm
    if claim == "X":
        vr = round(r["speed_mph"] * u["u_vr"], 1)
        r["speed_mph"] = vr
        r["actions"][0]["value"] = vr
        if kind == "sideswipe":  # runner holds its lane, then changes lane at the onset
            act = r["actions"][0]["action"]
            r["actions"] = [{"t0": 0, "t1": round(u["onset"], 1), "action": "cruise", "value": vr},
                            {"t0": round(u["onset"], 1), "t1": seconds, "action": act, "value": vr}]
    else:
        if kind == "sideswipe":  # runner holds its lane at its claimed speed
            vr = round(r["speed_mph"] * u["u_vr"], 1)
            r["speed_mph"] = vr
            r["actions"][0]["value"] = vr
        else:
            c = round(4 * u["u_creep"], 1)
            r["speed_mph"] = c
            r["actions"][1]["value"] = c
        o["actions"][0]["t1"] = o["actions"][1]["t0"] = round(u["onset"], 1)
    return st


def build(case, letter, u):
    st = sampled_story(case, letter, u)
    c = PB.build_caption(st, PCases.sfm_from_case(case), VARIANT, SECONDS)
    return c, S.validate(c, SECONDS), st


def jobs_for(pairs, draws, seeds):
    P = PCases.pairs()
    out = []
    for pid in pairs:  # pair order, so partial results are usable
        case = PCases.load(sorted(P[pid])[0])
        for d in range(draws):
            u = draw_uniforms(pid, d)
            for L in "AB":
                cap, s, st = build(case, L, u)
                for seed in range(1, seeds + 1):
                    out.append({"dir": LAB / pid / "PABC" / f"{L}_d{d}_s{seed}", "caption_str": s, "caption": cap,
                                "seed": seed, "pid": pid, "story": L, "draw": d, "u": u, "story_json": st,
                                "start_case": case["id"], "frame": str(case["pre_crash"])})
    return out


def run(job, R):
    d = Path(job["dir"])
    sp = d / "spec.json"
    if (d / "output.mp4").exists() and sp.exists() and "rewrite_status" in json.loads(sp.read_text()):
        return "have"
    spec = R.make_spec(job["caption_str"], job["seed"], SECONDS, job["frame"], "raw")
    for attempt in range(30):
        res = R.generate(spec, d)
        if res["status"] in ("ok", "cached"):
            break
        if res["status"] == "error" and "429" in str(res.get("error")):  # not accepted, not charged: wait and retry
            time.sleep(20 + 5 * attempt)
            continue
        break
    j = json.loads(sp.read_text())
    j.update({"strategy": "PABC", "story": job["story"], "pair_id": job["pid"], "start_case": job["start_case"],
              "draw": job["draw"], "u": job["u"], "story_json": job["story_json"], "caption_obj": job["caption"],
              "request": {"input": {"seed": job["seed"], "seconds": SECONDS}}, "submitted": True,
              "gen_status": res["status"], "gen_error": res.get("error"), "latency_s": res.get("latency_s")})
    if res["status"] in ("ok", "cached"):
        j["rewrite_status"] = res.get("rewrite_status")  # checked: result.json says raw
    sp.write_text(json.dumps(j, indent=1))
    return res["status"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", nargs="+", required=True)
    ap.add_argument("--draws", type=int, default=6)
    ap.add_argument("--seeds", type=int, default=4)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    jobs = jobs_for(a.pairs, a.draws, a.seeds)
    print(time.strftime("%H:%M:%S"), len(jobs), "clip jobs", flush=True)
    if a.dry:
        for j in jobs[:: a.seeds][:8]:
            print(j["dir"].relative_to(LAB), {k: round(v, 2) for k, v in j["u"].items()},
                  json.dumps(j["story_json"]["cars"]))
        return
    from seer import reactor as R
    with ThreadPoolExecutor(a.workers) as ex:
        for j, r in zip(jobs, ex.map(lambda j: run(j, R), jobs)):
            print(time.strftime("%H:%M:%S"), j["dir"].relative_to(LAB), r, flush=True)


if __name__ == "__main__":
    main()
