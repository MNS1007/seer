"""Paired PAN comparison: original CARLA start frame vs its photoreal restyle, same captions and seeds.

  python3 -m photoreal.run gen   --arms P-S1 P-cctv [--k 4] [--cap 160]
  python3 -m photoreal.run score [--workers 6]
  python3 -m photoreal.run report          # docs/photoreal.json + table on stdout
  python3 -m photoreal.run sheet           # contact sheets under runs/photoreal/sheets/

Arms (frame x caption):
  O-S1    original frame, S1 physics-wording caption (reused from runs/physics_lab/<pair>/S1, same prompt + seed)
  P-S1    photoreal frame, the identical S1 caption string
  P-cctv  photoreal frame, S1 caption with video_style saying real CCTV footage (only that field changes)
  O-cctv  original frame, the P-cctv caption (control: caption change alone)
Clips: runs/photoreal/clips/<pair>/<arm>/<story>_s<seed>/ (ending.json in the pan_judge.score layout).
Captions use story text and the start frame's geometry only; aftermaths are read only by the scorer.
"""
import argparse
import hashlib
import json
import math
import os
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import numpy as np

from physics import metrics as M
from physics import strategies as S
from physics import track as T
from physics.cases import CAR_DIMS, load_case

ROOT = Path("/Users/mns/developer/pan2-setup")
RUN = ROOT / "runs" / "photoreal"
CLIPS = RUN / "clips"
LAB = ROOT / "runs" / "physics_lab"
PR = ROOT / "data" / "cases_photoreal"
DOCS = Path(__file__).resolve().parent.parent / "docs"
DEV = ["leftturn_t10_j189a_v0_rA", "tbone_t10_j23b_v0_rB"]
HELDOUT = ["tbone_t10_j189a_v0_rA", "leftturn_t10_j532a_v0_rA", "tbone_t10_j23c_v0_rA"]  # first 3 of the frozen list
PAIRS = DEV + HELDOUT
SECONDS = 8
CCTV_STYLE = ("Real CCTV traffic-camera footage of a real city street, recorded from a fixed camera high above the junction, "
              "one continuous uninterrupted shot.")


def caption(pid, L, arm):
    case = load_case(f"{pid}_tx")
    c, s = S.s1(case, L, SECONDS)
    if arm.endswith("cctv"):
        c = dict(c)
        c["video_style"] = c["video_style"].replace(
            "Realistic simulated traffic footage from a fixed overhead camera, one continuous uninterrupted shot.", CCTV_STYLE)
        assert c["video_style"].startswith("Real CCTV")
        s = S.validate(c, SECONDS)
    return c, s


def frame(pid, arm):
    return (PR if arm.startswith("P") else ROOT / "data" / "cases") / f"{pid}_tx" / "pre_crash.png"


def reuse_o_s1(pid, L, seed, d):
    """Link the existing physics_lab S1 clip if its prompt, seed, seconds and start frame match exactly."""
    src = LAB / pid / "S1" / f"{L}_s{seed}"
    if not (src / "output.mp4").exists():
        return False
    sp = json.loads((src / "spec.json").read_text())
    inp = sp["request"]["input"]
    st = json.loads((LAB / pid / "start.json").read_text())
    sha = hashlib.sha256(frame(pid, "O").read_bytes()).hexdigest()
    if inp["prompt"] != caption(pid, L, "O-S1")[1] or inp["seed"] != seed or inp["seconds"] != SECONDS or st["sha256"] != sha:
        return False
    d.mkdir(parents=True, exist_ok=True)
    for f in ("output.mp4", "last_frame.png", "result.json"):
        if (src / f).exists() and not (d / f).exists():
            os.link(src / f, d / f)
    (d / "spec.json").write_text(json.dumps({"arm": "O-S1", "pair_id": pid, "story": L, "seed": seed, "reused_from": str(src),
                                             "rewrite_status": sp.get("rewrite_status"), "prompt": inp["prompt"]}, indent=1))
    return True


def cmd_gen(a):
    S.load_env()
    from seer import reactor as R
    R.BUDGET = R.spent() + a.cap
    jobs = []
    for pid in PAIRS:
        for arm in a.arms:
            for L in "AB":
                for seed in range(1, a.k + 1):
                    d = CLIPS / pid / arm / f"{L}_s{seed}"
                    if arm == "O-S1":
                        print(pid, arm, L, seed, "reused" if reuse_o_s1(pid, L, seed, d) else "NOT REUSABLE", flush=True)
                        continue
                    jobs.append((pid, arm, L, seed, d))
    print(f"{len(jobs)} Reactor jobs; ledger at {R.spent()}, cap until {R.BUDGET}", flush=True)

    def one(j):
        pid, arm, L, seed, d = j
        if (d / "output.mp4").exists():
            return j, {"status": "exists"}
        spec = R.make_spec(caption(pid, L, arm)[1], seed, SECONDS, frame(pid, arm), "raw")
        res = R.generate(spec, d)
        sp = json.loads((d / "spec.json").read_text())
        sp.update({"arm": arm, "pair_id": pid, "story": L, "result": res, "rewrite_status": res.get("rewrite_status")})
        (d / "spec.json").write_text(json.dumps(sp, indent=1))
        return j, res
    with ThreadPoolExecutor(3) as ex:
        for j, res in ex.map(one, jobs):
            print(j[0], j[1], j[2], j[3], res.get("status"), res.get("error") or "", flush=True)
    print("ledger now", R.spent(), flush=True)


def dims_masses(case):
    d = [CAR_DIMS.get(case["meta"]["cars"][k]["model"], (4.6, 2.0, 1600.0)) for k in "AB"]
    return [x[:2] for x in d], [x[2] for x in d]


def score_one(d):
    d = Path(d)
    try:
        sp = json.loads((d / "spec.json").read_text())
        pid = sp["pair_id"]
        case = load_case(f"{pid}_tx")
        Hm, (dims, ms) = case["truth"]["pixel_to_ground"], dims_masses(case)
        frames, fps = T.read_frames(d / "output.mp4")
        tr = T.track_clip(None, Hm, start=case["truth"]["pre"], frames=frames, fps=fps)
        end = T.ending(tr)
        traj = [{k: f[k] for k in "AB"} for f in tr["frames"]]
        phys = M.physics_scores(traj, dims, ms, 1 / fps)
        out = {"arm": sp["arm"], "strategy": sp["arm"], "story": sp["story"], "seed": sp.get("seed") or int(d.name.split("_s")[1]),
               "rewrite_status": sp.get("rewrite_status"), "ending": end, "physics": phys, "n_frames": len(frames)}
        clean = lambda o: json.loads(json.dumps(o, default=lambda x: x.item() if hasattr(x, "item") else str(x)).replace("NaN", "null"))
        (d / "track.json").write_text(json.dumps(clean(tr)))
        (d / "ending.json").write_text(json.dumps(clean(out), indent=1))
        return str(d), bool(end["valid"]), None
    except Exception as ex:  # one bad clip must not stop the batch
        return str(d), None, repr(ex)[:200]


def cmd_score(a):
    todo = [str(p.parent) for p in sorted(CLIPS.glob("*/*/*/output.mp4"))
            if a.force or not (p.parent / "ending.json").exists()]
    with ProcessPoolExecutor(a.workers) as ex:
        for d, v, err in ex.map(score_one, todo):
            print(Path(d).relative_to(CLIPS), "valid" if v else "-", err or "", flush=True)


def table():
    from pan_judge import score as PS
    clips = PS.load_clips(CLIPS)
    rows = {}
    for split, pids in (("dev", DEV), ("heldout", HELDOUT), ("all", PAIRS)):
        cases = {p: PS.load_pair_cases(p) for p in pids}
        for arm in ("O-S1", "P-S1", "P-cctv", "O-cctv"):
            by = {p: clips[p] for p in pids if p in clips and clips[p].get(arm)}
            if not by:
                continue
            r = PS.summarize(by, cases, [arm], feature="full", agg="median", mode="valid")
            r2 = PS.summarize(by, cases, [arm], feature="disp", agg="median", mode="valid")
            r["secondary_disp_flips"] = f"{r2['flips_correct']}/{r2['pairs']}"
            rows[(split, arm)] = r
    return rows


def cmd_report(a):
    rows = table()
    print("| split | arm | clips | valid % | contact % | median err true (m) | false (m) | flips (full) | no call | wrong | flips (disp) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for (split, arm), r in rows.items():
        print(f"| {split} | {arm} | {r['clips']} | {r['valid_pct']} | {r['contact_pct']} | {r['median_err_true_m']} | "
              f"{r['median_err_false_m']} | {r['flips_correct']}/{r['pairs']} | {r['no_call']} | {r['wrong_flip']} | {r['secondary_disp_flips']} |")
    frames = {p: json.loads((PR / f"{p}_tx" / "photoreal.json").read_text())["validation"] for p in PAIRS}
    out = {"pairs": {"dev": DEV, "heldout": HELDOUT}, "seconds": SECONDS, "prompt_mode": "raw",
           "rule": "pan_judge frozen rule: feature full, median, tracker-valid clips, min 2 valid per story",
           "frames": frames, "rows": [{"split": s, "arm": a_, **r} for (s, a_), r in rows.items()]}
    DOCS.mkdir(exist_ok=True)
    (DOCS / "photoreal.json").write_text(json.dumps(out, indent=1, default=lambda x: x.item() if hasattr(x, "item") else str(x)))


def cmd_sheet(a):
    import cv2
    from pan_judge import score as PS
    (RUN / "sheets").mkdir(parents=True, exist_ok=True)
    clips = PS.load_clips(CLIPS)
    W, H = 416, 235
    lab = lambda im, t: cv2.putText(cv2.resize(im, (W, H)), t, (6, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)
    for pid in PAIRS:
        cases = PS.load_pair_cases(pid)
        rows = []
        for suf in ("tx",):
            cs = cases[suf]
            truth = cv2.imread(str(ROOT / "data/cases" / cs["id"] / "aftermath.png"))
            for arm in a.arms:
                cl = [c for c in clips[pid].get(arm, []) if c["story"] == cs["true_story"]]
                scored = sorted(cl, key=lambda c: PS.d_full({k: c[k] for k in "AB"}, cs["rest"]) if c["valid"] else 1e9)
                pick = [("best", scored[0]), ("worst", scored[-1])] if scored else []
                tiles = [lab(cv2.imread(str(frame(pid, arm))), f"{arm} start")]
                for tag, c in pick:
                    d = Path(c["dir"])
                    fr, fps = T.read_frames(d / "output.mp4")
                    mid = fr[int(len(fr) * 0.45)] if fr else np.zeros((H, W, 3), np.uint8)
                    tiles += [lab(mid, f"{tag} s{c['seed']} t~3.6s"), lab(fr[-1] if fr else mid, f"{tag} s{c['seed']} end v={int(c['valid'])} c={int(c['contact'])}")]
                tiles += [lab(truth, f"CARLA truth (story {cs['true_story']})")]
                while len(tiles) < 6:
                    tiles.append(np.zeros((H, W, 3), np.uint8))
                rows.append(np.hstack(tiles[:6]))
        cv2.imwrite(str(RUN / "sheets" / f"{pid}.jpg"), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 80])
        print(RUN / "sheets" / f"{pid}.jpg")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["gen", "score", "report", "sheet"])
    ap.add_argument("--arms", nargs="+", default=["O-S1", "P-S1", "P-cctv"])
    ap.add_argument("--k", type=int, default=4)
    ap.add_argument("--cap", type=int, default=160, help="max new Reactor clips this invocation")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    {"gen": cmd_gen, "score": cmd_score, "report": cmd_report, "sheet": cmd_sheet}[a.cmd](a)


if __name__ == "__main__":
    main()
