"""E5 chaining: clip 1 = an existing S1 story clip; clip 2 starts from clip 1's own frame 0.3 s before the cars
first meet (contact rule on clip 1's track; closest approach if they never meet) with one shared contact-moment
caption. Story information reaches clip 2 only through that frame. The end of clip 2 is scored as usual.

  python3 -m pan_judge.chain --pairs P1 P2 ... [--budget 680]

Clips: runs/physics_lab/<pair>/S5chain/<story>_s<seed>/ (+ chain_start.png, chain.json).
Reactor clips are at least 5 s, and time-to-contact from the pre-crash frame is about 2.5 s, so clip 1 cannot be
cut at contact by asking for a shorter clip; taking a mid-clip frame is the workaround.
"""
import argparse
import copy
import json
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from pan_judge import paths
from physics import run_lab as RL
from physics import strategies as S
from physics.cases import load_case

LEAD_S = 0.3
SECONDS = 6


def start_frame(clip_dir):
    """(frame index, poses) 0.3 s before first contact in clip 1, from its own track only."""
    e = json.loads((clip_dir / "ending.json").read_text())
    tr = json.loads((clip_dir / "track.json").read_text())
    fr, fps = tr["frames"], tr.get("fps", 24.0)
    ci = (e.get("physics") or {}).get("contact_index")
    if ci is None:  # closest approach
        d = [math.hypot(f["A"]["x"] - f["B"]["x"], f["A"]["y"] - f["B"]["y"]) if f.get("A") and f.get("B") else 1e9 for f in fr]
        ci = int(np.argmin(d))
    i = max(0, ci - int(round(LEAD_S * fps)))
    while i > 0 and not (fr[i].get("A") and fr[i].get("B")):
        i -= 1
    if not (fr[i].get("A") and fr[i].get("B")):
        return None
    j = max(0, i - int(round(0.25 * fps)))
    poses = {}
    for k in "AB":
        p, q = fr[i][k], fr[j].get(k) or fr[i][k]
        sp = math.hypot(p["x"] - q["x"], p["y"] - q["y"]) / max(1e-6, (i - j) / fps)
        poses[k] = {"x": p["x"], "y": p["y"], "yaw": p["yaw"], "speed": sp}
    return i, poses


def chain_caption(case, poses):
    c2 = copy.deepcopy(case)
    c2["truth"] = {**case["truth"], "pre": poses}
    A, B = S.SUBJ["A"], S.SUBJ["B"]
    events = [S.ev(0, 0, 1.5, "Both drivers hold their inputs as the two cars come together; they stay solid and never pass through each other.",
                   [f"{A} keeps the same driving input.", f"{B} keeps the same driving input."]),
              S.ev(1, 1.5, 4, "The cars are shoved apart along the direction of the faster car and slide with skidding tyres until both are stationary.",
                   [f"{A} slides with skidding tyres and slows down.", f"{B} slides with skidding tyres and slows down."]),
              S.ev(2, 4, SECONDS, "Both cars stay stopped; nothing else moves.", [f"{A} stays stopped.", f"{B} stays stopped."])]
    c = S.base_caption(c2, events, physics=True)
    return c, S.validate(c, SECONDS)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", nargs="+", required=True)
    ap.add_argument("--parent", default="S1")
    ap.add_argument("--budget", type=int, default=680)
    a = ap.parse_args()
    paths.apply()
    from pan_judge.gen import requeue
    RL.log(f"requeued {requeue(RL.LAB)} quota-refused clips")
    RL.BUDGET = a.budget
    pan2 = RL.pan()
    P = RL.pairs()
    jobs = []
    for pid in a.pairs:
        case = load_case(sorted(P[pid])[0])
        for par in sorted((RL.LAB / pid / a.parent).glob("?_s*")):
            if not (par / "track.json").exists():
                continue
            sf = start_frame(par)
            if sf is None:
                continue
            i, poses = sf
            L, seed = par.name.split("_s")[0], int(par.name.split("_s")[1])
            d = RL.LAB / pid / "S5chain" / par.name
            d.mkdir(parents=True, exist_ok=True)
            png = d / "chain_start.png"
            if not png.exists():
                cap = cv2.VideoCapture(str(par / "output.mp4"))
                cap.set(cv2.CAP_PROP_POS_FRAMES, i)
                ok, img = cap.read()
                if not ok:
                    continue
                cv2.imwrite(str(png), img)
            c, s = chain_caption(case, poses)
            (d / "chain.json").write_text(json.dumps({"parent": str(par), "frame_index": i, "poses": poses}, indent=1))
            tags = {"lint": True, "outcome_caption": False, "strategy": "S5chain", "story": L, "pair_id": pid,
                    "start_case": case["id"], "caption": c, "chain_parent": str(par), "chain_frame": i}
            jobs.append((d, s, seed, tags))
    RL.log(f"{len(jobs)} chain jobs, {RL.clips_used()} of {RL.BUDGET} used")

    def one(j):
        d, s, seed, tags = j
        if (d / "output.mp4").exists():
            return d, "cached"
        fid_f = d / "chain_file.json"
        fid = json.loads(fid_f.read_text())["file_id"] if fid_f.exists() else None
        if fid is None:
            fid = pan2.upload(d / "chain_start.png")
            fid_f.write_text(json.dumps({"file_id": fid}))
        return d, RL.run_clip(pan2, d, s, SECONDS, seed, fid, tags)
    with ThreadPoolExecutor(max_workers=2) as ex:
        for d, r in ex.map(one, jobs):
            RL.log(f"{d.relative_to(RL.LAB)}: {r}")


if __name__ == "__main__":
    main()
