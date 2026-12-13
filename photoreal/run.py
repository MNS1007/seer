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
        src = Path(sp.get("reused_from", "/nonexistent")) / "ending.json"
        if src.exists():  # same clip, already scored by physics.run_lab with the same tracker + metrics
            j = json.loads(src.read_text())
            out = {"arm": sp["arm"], "strategy": sp["arm"], "story": sp["story"], "seed": sp["seed"],
                   "rewrite_status": sp.get("rewrite_status"), "ending": j["ending"], "physics": j["physics"],
                   "n_frames": j.get("n_frames"), "scored_by": str(src)}
            (d / "ending.json").write_text(json.dumps(out, indent=1))
            if (src.parent / "track.json").exists() and not (d / "track.json").exists():
                os.link(src.parent / "track.json", d / "track.json")
            return str(d), bool(j["ending"]["valid"]), None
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
    todo.sort(key=lambda d: "/O-S1/" not in d)  # reused (already scored) clips first
    with ProcessPoolExecutor(a.workers) as ex:
        for d, v, err in ex.map(score_one, todo):
            print(Path(d).relative_to(CLIPS), "valid" if v else "-", err or "", flush=True)


ARMS = ("O-S1", "P-S1", "P-cctv", "O-cctv")


def paired_clips():
    """Keep only (pair, story, seed) triples that exist in every arm that has clips, so arms compare like for like."""
    from pan_judge import score as PS
    clips = PS.load_clips(CLIPS)
    arms = [a for a in ARMS if any(by.get(a) for by in clips.values())]
    keys = None
    for a in arms:
        k = {(p, c["story"], c["seed"]) for p, by in clips.items() for c in by.get(a, [])}
        keys = k if keys is None else keys & k
    out = {p: {a: [c for c in by.get(a, []) if (p, c["story"], c["seed"]) in keys] for a in arms} for p, by in clips.items()}
    return out, arms, len(keys or ())


def detection(dirs):
    """Tracker coverage per arm from track.json: frame-0 found rate and fraction of frames found, per car."""
    f0, frac = {"A": [], "B": []}, {"A": [], "B": []}
    for d in dirs:
        tp = Path(d) / "track.json"
        if not tp.exists():
            continue
        fr = json.loads(tp.read_text()).get("frames", [])
        if not fr:
            continue
        for k in "AB":
            f0[k].append(fr[0].get(k) is not None)
            frac[k].append(np.mean([f.get(k) is not None for f in fr]))
    r = lambda v: round(100 * float(np.mean(v)), 1) if v else None
    return {"frame0_found_pct": {k: r(f0[k]) for k in "AB"}, "frames_found_pct": {k: r(frac[k]) for k in "AB"}}


def paired_deltas(clips, arm, base="O-S1"):
    """Same pair/story/seed, arm vs base: contact both ways and the end error (m, max over cars) to the true aftermath."""
    from pan_judge import score as PS
    out = {"n": 0, "contact_gain": 0, "contact_loss": 0, "both_valid": 0, "err_base": [], "err_arm": []}
    for p, by in clips.items():
        cases = PS.load_pair_cases(p)
        b = {(c["story"], c["seed"]): c for c in by.get(base, [])}
        for c in by.get(arm, []):
            o = b.get((c["story"], c["seed"]))
            if not o:
                continue
            out["n"] += 1
            out["contact_gain"] += c["contact"] and not o["contact"]
            out["contact_loss"] += o["contact"] and not c["contact"]
            if c["valid"] and o["valid"]:
                out["both_valid"] += 1
                for cs in cases.values():
                    if cs["true_story"] != c["story"]:
                        continue
                    e = lambda x: max(math.hypot(x[k]["x"] - cs["rest"][k]["x"], x[k]["y"] - cs["rest"][k]["y"]) for k in "AB")
                    out["err_base"].append(e(o)); out["err_arm"].append(e(c))
    eb, ea = np.array(out.pop("err_base")), np.array(out.pop("err_arm"))
    out["true_story_end_err_m"] = {"n": int(len(eb)), "median_base": round(float(np.median(eb)), 2) if len(eb) else None,
                                   "median_arm": round(float(np.median(ea)), 2) if len(ea) else None,
                                   "arm_closer": int((ea < eb).sum()), "median_diff_arm_minus_base": round(float(np.median(ea - eb)), 2) if len(eb) else None}
    return out


def table():
    from pan_judge import score as PS
    clips, arms, nkeys = paired_clips()
    rows = {}
    for split, pids in (("dev", DEV), ("heldout", HELDOUT), ("all", PAIRS)):
        cases = {p: PS.load_pair_cases(p) for p in pids}
        for arm in arms:
            by = {p: clips[p] for p in pids if p in clips and clips[p].get(arm)}
            if not by:
                continue
            r = PS.summarize(by, cases, [arm], feature="full", agg="median", mode="valid")
            r2 = PS.summarize(by, cases, [arm], feature="disp", agg="median", mode="valid")
            r["secondary_disp_flips"] = f"{r2['flips_correct']}/{r2['pairs']}"
            r["tracker"] = detection([c["dir"] for p in by for c in by[p][arm]])
            if arm != "O-S1":
                r["paired_vs_O-S1"] = paired_deltas(by, arm)
            rows[(split, arm)] = r
    return rows, nkeys


def cmd_report(a):
    rows, nkeys = table()
    L = [f"{nkeys} (pair, story, seed) triples present in every arm; only those are counted.", "",
         "| split | arm | clips | valid % | contact % | median end err, true story (m) | false story (m) | flips (frozen rule) | no call | wrong flip | flips (disp) |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for (split, arm), r in rows.items():
        L.append(f"| {split} | {arm} | {r['clips']} | {r['valid_pct']} | {r['contact_pct']} | {r['median_err_true_m']} | "
                 f"{r['median_err_false_m']} | {r['flips_correct']}/{r['pairs']} | {r['no_call']} | {r['wrong_flip']} | {r['secondary_disp_flips']} |")
    L += ["", "Same pair, story and seed vs O-S1 (all 5 pairs):", "",
          "| arm | paired clips | contact gained | contact lost | both valid | true-story end err O-S1 -> arm (median m) | arm closer | median diff (m) |",
          "|---|---|---|---|---|---|---|---|"]
    for (split, arm), r in rows.items():
        q = r.get("paired_vs_O-S1")
        if split == "all" and q:
            e = q["true_story_end_err_m"]
            L.append(f"| {arm} | {q['n']} | {q['contact_gain']} | {q['contact_loss']} | {q['both_valid']} | "
                     f"{e['median_base']} -> {e['median_arm']} | {e['arm_closer']}/{e['n']} | {e['median_diff_arm_minus_base']} |")
    L += ["", "Tracker coverage (is the HSV tracker confounded by the restyle?):", "",
          "| arm | frame-0 found A / B (%) | frames found A / B (%) |", "|---|---|---|"]
    for (split, arm), r in rows.items():
        if split == "all":
            t = r["tracker"]
            L.append(f"| {arm} | {t['frame0_found_pct']['A']} / {t['frame0_found_pct']['B']} | {t['frames_found_pct']['A']} / {t['frames_found_pct']['B']} |")
    md = "\n".join(L)
    print(md)
    frames = {p: json.loads((PR / f"{p}_tx" / "photoreal.json").read_text())["validation"] for p in PAIRS}
    out = {"pairs": {"dev": DEV, "heldout": HELDOUT}, "seconds": SECONDS, "prompt_mode": "raw", "k": 4,
           "rule": "pan_judge frozen rule: feature full, median, tracker-valid clips, min 2 valid per story",
           "frames": frames, "paired_triples": nkeys, "rows": [{"split": s_, "arm": a_, **r} for (s_, a_), r in rows.items()]}
    DOCS.mkdir(exist_ok=True)
    (DOCS / "photoreal.json").write_text(json.dumps(out, indent=1, default=lambda x: x.item() if hasattr(x, "item") else str(x)))
    doc = DOCS / "photoreal.md"
    if doc.exists():
        t = doc.read_text()
        a_, b_ = "<!-- table -->", "<!-- /table -->"
        if a_ in t and b_ in t:
            doc.write_text(t[:t.index(a_) + len(a_)] + "\n" + md + "\n" + t[t.index(b_):])


def cmd_sheet(a):
    """Per pair, true story of the _tx case: one row per arm, same seeds in the same columns (paired), frames at
    fractions of the clip (0.45 ~ contact time, 1.0 = end), CARLA truth aftermath at the right. Display only."""
    import cv2
    from pan_judge import score as PS
    (RUN / "sheets").mkdir(parents=True, exist_ok=True)
    clips = PS.load_clips(CLIPS)
    W, H = 312, 176
    def lab(im, t):
        im = cv2.resize(im, (W, H))
        cv2.putText(im, t, (5, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 2)
        return im
    blank = np.zeros((H, W, 3), np.uint8)
    for pid in PAIRS:
        cs = PS.load_pair_cases(pid)["tx"]
        truth = cv2.imread(str(ROOT / "data/cases" / cs["id"] / "aftermath.png"))
        rows = []
        for arm in a.arms:
            by = {c["seed"]: c for c in clips[pid].get(arm, []) if c["story"] == cs["true_story"]}
            for frac in (0.45, 1.0):
                tiles = [lab(cv2.imread(str(frame(pid, arm))), f"{arm} start")]
                for seed in range(1, a.k + 1):
                    c = by.get(seed)
                    if not c:
                        tiles.append(lab(blank.copy(), f"s{seed} missing"))
                        continue
                    fr, _ = T.read_frames(Path(c["dir"]) / "output.mp4")
                    im = fr[min(len(fr) - 1, int(len(fr) * frac))] if fr else blank.copy()
                    tiles.append(lab(im, f"{arm} s{seed} {'end' if frac == 1 else 't~3.6s'} v{int(c['valid'])} c{int(c['contact'])}"))
                tiles.append(lab(truth, f"CARLA truth, story {cs['true_story']}"))
                rows.append(np.hstack(tiles))
        out = RUN / "sheets" / f"{pid}.jpg"
        cv2.imwrite(str(out), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 80])
        print(out, flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["gen", "score", "report", "sheet"])
    ap.add_argument("--arms", nargs="+", default=["O-S1", "P-S1", "P-cctv"])  # gen: which arms; sheet: rows
    ap.add_argument("--k", type=int, default=4)
    ap.add_argument("--cap", type=int, default=160, help="max new Reactor clips this invocation")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    {"gen": cmd_gen, "score": cmd_score, "report": cmd_report, "sheet": cmd_sheet}[a.cmd](a)


if __name__ == "__main__":
    main()
