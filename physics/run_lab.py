"""Physics lab runner. Run from the repo root as a module (physics/abc.py shadows the stdlib name):

  python3 -m physics.run_lab sim                 # sim vs CARLA truth (carla_out + contract cases)
  python3 -m physics.run_lab abc [--n 200]       # sim-only ABC likelihood ratio on every case
  python3 -m physics.run_lab track               # tracker vs CARLA truth tracks/aftermaths + CARLA Jp/JE floor
  python3 -m physics.run_lab gen --pairs P1 P2 --strategies S0 S1 S2 --k 3 [--dry]   # Reactor clips (budgeted)
  python3 -m physics.run_lab s4 --pairs P1 P2 --k 3                                  # PhyT2V loop clips
  python3 -m physics.run_lab score               # track + metrics for every clip, S3 pick, table
  python3 -m physics.run_lab report              # docs/physics-lab.json (+ table for the md)

Clips: /Users/mns/developer/pan2-setup/runs/physics_lab/<pair_id>/<strategy>/<story>_s<seed>/
  spec.json (exact request + tags), output.mp4, last_frame.png, result.json, track.json, ending.json
One start frame per pair (the _tx case's pre_crash.png); clips are scored against both cases of the pair
(_tx and _ty share the pre-crash state and the two stories; only the true story differs).
"""
import argparse
import hashlib
import json
import math
import os
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from physics import abc as story_abc
from physics import metrics as M
from physics import strategies as S
from physics import track as T
from physics.cases import CAR_DIMS, ROOT, list_cases, load_carla_out, load_case, car_spec
from physics.sim import simulate

LAB = ROOT / "runs" / "physics_lab"
BUDGET = 120
DOCS = Path(__file__).resolve().parent.parent / "docs"
SIGMA_POS, SIGMA_H = 3.5, 45.0


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def jdump(obj, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(_clean(obj), indent=1, allow_nan=False, default=lambda o: o.item() if hasattr(o, "item") else str(o)))


def _clean(o):
    """NaN/inf -> None and numpy scalars -> python, so the JSON parses in a browser."""
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if hasattr(o, "item") and not hasattr(o, "__len__"):
        o = o.item()
    if isinstance(o, float) and not math.isfinite(o):
        return None
    return o


def safe_cases():
    """Load every case, skipping ones being rewritten by the dataset builder right now."""
    for cid in list_cases():
        try:
            yield cid, load_case(cid)
        except (OSError, ValueError, KeyError) as e:
            log(f"skip {cid}: {e}")


def pairs():
    by = defaultdict(list)
    for cid in list_cases():
        try:
            m = json.loads((ROOT / "data/cases" / cid / "meta.json").read_text())
        except (OSError, ValueError):
            continue
        by[m.get("pair_id", cid)].append(cid)
    return dict(sorted(by.items()))


def dims_masses(case):
    d = [CAR_DIMS.get(case["meta"]["cars"][k]["model"], (4.6, 2.0, 1600.0)) for k in "AB"]
    return [x[:2] for x in d], [x[2] for x in d]


# ---------------------------------------------------------------- sim validation
def cmd_sim(a):
    rows = []
    for n in ["tbone_0", "tbone_2", "tbone_j0"]:  # stage_crash runs with car-to-car contact, constant speeds
        c = load_carla_out(n)
        A, B = car_spec(c, "A"), car_spec(c, "B")
        for s, k in ((A, "A"), (B, "B")):
            s["actions"] = [{"t0": 0, "t1": 99, "type": "speed", "value": c["truth"]["speeds_mps"][k]}]
        r = simulate(A, B, mu=1.0, e=0.1, mu_c=0.6, yaw_k=1.2)
        err = M.end_error(r["rest"], c["truth"]["rest"])
        rows.append({"case": c["id"], "kind": "exact speeds", "contact": r["contact"] is not None,
                     "pos_m": {k: err[k]["pos_m"] for k in "AB"}, "heading_deg": {k: err[k]["heading_deg"] for k in "AB"}})
    for cid, c in safe_cases():  # contract cases: true story's typical sim draw (story params only)
        L = c["meta"]["true_story"]
        r = S.nominal_sim(c, L)
        err = M.end_error(r["rest"], c["truth"]["rest"])
        ferr = M.end_error(r["rest"], c["truth"]["false_rest"])
        rows.append({"case": cid, "kind": "story medoid", "crash_type": c["meta"]["crash_type"], "contact": r["contact"] is not None,
                     "pos_m": {k: err[k]["pos_m"] for k in "AB"}, "heading_deg": {k: err[k]["heading_deg"] for k in "AB"},
                     "pos_m_vs_false_rest": {k: ferr[k]["pos_m"] for k in "AB"}})
        log(f"sim {cid}: {rows[-1]['pos_m']}")
    def med(kind, key="pos_m"):
        v = [x for r in rows if r["kind"] == kind for x in r[key].values()]
        return float(np.median(v)) if v else None
    out = {"rows": rows, "summary": {
        "exact_speeds_median_pos_m": med("exact speeds"), "exact_speeds_median_heading_deg": med("exact speeds", "heading_deg"),
        "story_medoid_median_pos_m": med("story medoid"), "story_medoid_median_heading_deg": med("story medoid", "heading_deg"),
        "story_medoid_median_pos_m_vs_false_rest": med("story medoid", "pos_m_vs_false_rest"),
        "params": "mu=1.0 e=0.1 mu_c=0.6 yaw_k=1.2 picked on the 3 carla_out runs (in-sample); story priors in abc.py"}}
    jdump(out, LAB / "sim_validation.json")
    log(json.dumps(out["summary"], indent=1))


def cmd_abc(a):
    rows = []
    for cid, c in safe_cases():
        out, SA, SB = story_abc.abc_case(c, n=a.n)
        truth = c["meta"]["true_story"]
        row = {"case": cid, "crash_type": c["meta"]["crash_type"], "split": c["meta"].get("split"), "true_story": truth,
               "separable": c["meta"].get("separable"), **out}
        for eps, v in out["lr"].items():
            row.setdefault("correct", {})[eps] = None if v["acc_A"] == v["acc_B"] else ((v["LR_A_over_B"] > 1) == (truth == "A"))
        rows.append(row)
        log(f"abc {cid}: true {truth} " + " ".join(f"eps{e}:{v['acc_A']}/{v['acc_B']}" for e, v in out["lr"].items()))
    summ = {}
    for split in ("dev", "heldout", "all"):
        for eps in rows[0]["lr"] if rows else []:
            cs = [r["correct"][eps] for r in rows if split == "all" or r["split"] == split]
            k, w = sum(1 for x in cs if x), sum(1 for x in cs if x is False)
            summ.setdefault(split, {})[eps] = {"correct": k, "wrong": w, "cant_tell": sum(1 for x in cs if x is None), "n": len(cs),
                                               "wilson90_of_called": _wilson(k, k + w)}
    jdump({"n_samples_per_story": a.n, "rows": rows, "summary": summ}, LAB / "abc.json")
    log(json.dumps(summ))


# ---------------------------------------------------------------- tracker validation
def cmd_track(a):
    rows = []
    for cid, c in safe_cases():
        t, Hm = c["truth"], c["truth"]["pixel_to_ground"]
        dims, ms = dims_masses(c)
        row = {"case": cid}
        r = T.track_image(c["aftermath"], Hm, start=t["rest"])
        e = M.end_error({k: r[k] for k in "AB"}, t["rest"])
        row["aftermath_err_m"] = {k: e[k] and e[k]["pos_m"] for k in "AB"}
        row["aftermath_heading_err_deg"] = {k: e[k] and e[k]["heading_deg"] for k in "AB"}
        # CARLA floor for physics metrics from the logged truth track (no tracker)
        tr = t.get("track", {})
        if tr:
            traj = [{k: {"x": tr[k][i][1], "y": tr[k][i][2], "yaw": tr[k][i][3]} for k in "AB"} for i in range(min(len(tr["A"]), len(tr["B"])))]
            dt = tr["A"][1][0] - tr["A"][0][0]
            row["carla_truth_physics"] = M.physics_scores(traj, dims, ms, dt)
        clip = c["dir"] / "clip.mp4"
        if clip.exists() and tr:
            frames, fps = T.read_frames(clip)
            tc = T.track_clip(None, Hm, start=t["pre"], frames=frames, fps=fps)
            errs = []
            for k in "AB":
                for tt, x, y, _ in tr[k]:
                    i = int(round(tt * fps))
                    if 0 <= i < len(tc["frames"]) and tc["frames"][i][k]:
                        errs.append(math.hypot(tc["frames"][i][k]["x"] - x, tc["frames"][i][k]["y"] - y))
            row["clip_track_err_m_median"] = float(np.median(errs)) if errs else None
            row["clip_track_err_m_p90"] = float(np.percentile(errs, 90)) if errs else None
            row["clip_frames_found"] = {k: float(np.mean([f[k] is not None for f in tc["frames"]])) for k in "AB"}
            traj = [{k: f[k] for k in "AB"} for f in tc["frames"]]
            row["carla_tracked_physics"] = M.physics_scores(traj, dims, ms, 1 / fps)
            row["ending_tracked"] = T.ending(tc)
        rows.append(row)
        log(f"track {cid}: aftermath {row['aftermath_err_m']} clip median {row.get('clip_track_err_m_median')}")
    jdump({"rows": rows}, LAB / "track_validation.json")


# ---------------------------------------------------------------- Reactor generation
def clips_used():
    return sum(1 for p in LAB.glob("*/*/*/spec.json") if json.loads(p.read_text()).get("submitted"))


def pan():
    S.load_env()
    sys.path.insert(0, str(ROOT))
    import pan2  # reads REACTOR_API_KEY at import
    return pan2


def upload_start(pan2, pair_id, path):
    f = LAB / pair_id / "start.json"
    if f.exists():
        j = json.loads(f.read_text())
        if time.time() - j["t"] < 40 * 3600:
            return j["file_id"]
    fid = pan2.upload(path)
    jdump({"file_id": fid, "path": str(path), "sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(), "t": time.time()}, f)
    return fid


def run_clip(pan2, d, caption_str, seconds, seed, file_id, tags):
    """Submit once (spec.json written first, so a crash never double-spends), poll, cache."""
    d = Path(d)
    if (d / "output.mp4").exists():
        return "cached"
    spec_p = d / "spec.json"
    spec = json.loads(spec_p.read_text()) if spec_p.exists() else None
    if spec is None:
        if clips_used() >= BUDGET:
            return "budget"
        spec = {"request": {"model": "reactor/fast-pan2", "input": {"prompt": caption_str, "seconds": seconds, "seed": seed,
                "starting_frame": file_id, "prompt_mode": "raw"}}, **tags, "submitted": True, "t_submit": time.time()}
        jdump(spec, spec_p)
        try:
            gen = pan2.submit(caption_str, seconds, seed, file_id, True)
        except Exception as e:  # never auto-resubmit: it may already count
            spec["error"] = str(e)[:500]
            jdump(spec, spec_p)
            return "error"
        spec["gen_id"] = gen["id"]
        jdump(spec, spec_p)
    elif spec.get("error") or not spec.get("gen_id"):
        return "error"
    else:
        gen = {"id": spec["gen_id"], "status": "queued"}
    try:
        gen = pan2.wait_for(gen)
        clip = pan2.download(gen, d)
    except Exception as e:
        spec["error"] = str(e)[:500]
        jdump(spec, spec_p)
        return "error"
    spec["rewrite_status"] = clip.get("rewrite_status")
    spec["latency_s"] = round(time.time() - spec["t_submit"], 1)
    if spec["rewrite_status"] != "raw":
        spec["warning"] = "rewrite_status is not raw"
    jdump(spec, spec_p)
    return "ok"


def build_caption(case, strat, letter):
    if strat == "S0":
        c, s = S.s0(case, letter)
        return c, s, {"lint": True, "outcome_caption": False}
    if strat == "S1":
        c, s = S.s1(case, letter)
        return c, s, {"lint": True, "outcome_caption": False}
    if strat == "S2":
        c, s, r = S.s2(case, letter)
        return c, s, {"lint": False, "outcome_caption": True, "sim_rest": r["rest"],
                      "sim_contact": r["contact"] and {k: r["contact"][k] for k in ("t", "point", "sides")}}
    raise ValueError(strat)


def cmd_gen(a):
    pan2 = None if a.dry else pan()
    P = pairs()
    jobs = []
    for pid in a.pairs:
        case = load_case(sorted(P[pid])[0])
        for strat in a.strategies:
            for L in "AB":
                c, s, tags = build_caption(case, strat, L)
                seconds = int(round(float(c["events"][-1]["time_range_sec"].split(" to ")[1])))
                tags = {**tags, "strategy": strat, "story": L, "pair_id": pid, "start_case": case["id"], "caption": c}
                for seed in range(1, a.k + 1):
                    jobs.append((LAB / pid / strat / f"{L}_s{seed}", s, seconds, seed, tags, case))
    log(f"{len(jobs)} clip jobs, {clips_used()} of {BUDGET} used so far")
    if a.dry:
        for j in jobs[:4]:
            print(j[0], len(j[1]), j[2])
        return
    fids = {pid: upload_start(pan2, pid, load_case(sorted(P[pid])[0])["pre_crash"]) for pid in a.pairs}
    with ThreadPoolExecutor(max_workers=3) as ex:
        res = list(ex.map(lambda j: (j[0], run_clip(pan2, j[0], j[1], j[2], j[3], fids[j[4]["pair_id"]], j[4])), jobs))
    for d, r in res:
        log(f"{d.relative_to(LAB)}: {r}")
    log(f"{clips_used()} of {BUDGET} clips used")


def cmd_s4(a):
    pan2 = pan()
    P = pairs()
    for pid in a.pairs:
        case = load_case(sorted(P[pid])[0])
        fid = upload_start(pan2, pid, case["pre_crash"])
        def one(L):
            cap, s = S.s1(case, L)
            hist = []
            for rnd in (1, 2):
                d = LAB / pid / "S4" / f"{L}_round{rnd}"
                r = run_clip(pan2, d, s, 8, 100 + rnd, fid, {"strategy": "S4-round", "story": L, "pair_id": pid, "round": rnd,
                                                             "caption": cap, "lint": True, "outcome_caption": False})
                if r not in ("ok", "cached"):
                    return f"round {rnd}: {r}"
                cr = d / "critique.json"
                if cr.exists():
                    j = json.loads(cr.read_text()); cap, crit = j["new_caption"], j["critique"]; s = S.validate(cap, 8)
                else:
                    cap, s, crit = S.critique_and_rewrite(case[f"story_{L}"], cap, d / "output.mp4", 8)
                    jdump({"critique": crit, "new_caption": cap}, cr)
                hist.append(crit)
            for seed in range(1, a.k + 1):
                run_clip(pan2, LAB / pid / "S4" / f"{L}_s{seed}", s, 8, seed, fid,
                         {"strategy": "S4", "story": L, "pair_id": pid, "caption": cap, "lint": True, "outcome_caption": False})
            return "ok"
        with ThreadPoolExecutor(max_workers=2) as ex:
            log(f"S4 {pid}: {list(ex.map(one, 'AB'))}")
    log(f"{clips_used()} of {BUDGET} clips used")


# ---------------------------------------------------------------- scoring
def D(err):
    if not err or any(err[k] is None for k in "AB"):
        return None
    return sum((err[k]["pos_m"] / SIGMA_POS) ** 2 + (err[k]["heading180_deg"] / SIGMA_H) ** 2 for k in "AB")


def score_clip(d, cases_of_pair, ref_frames):
    spec = json.loads((d / "spec.json").read_text())
    case0 = load_case(spec.get("start_case") or sorted(cases_of_pair)[0])
    Hm, dims, ms = case0["truth"]["pixel_to_ground"], *dims_masses(case0)
    frames, fps = T.read_frames(d / "output.mp4")
    tr = T.track_clip(None, Hm, start=case0["truth"]["pre"], frames=frames, fps=fps)
    end = T.ending(tr)
    traj = [{k: f[k] for k in "AB"} for f in tr["frames"]]
    phys = M.physics_scores(traj, dims, ms, 1 / fps)
    # first-frame pop: frame 0 vs the start image
    start = T.cv2.imread(str(case0["pre_crash"]))
    pop = float(np.abs(frames[0].astype(float) - T.cv2.resize(start, frames[0].shape[1::-1]).astype(float)).mean()) if frames else None
    out = {"strategy": spec["strategy"], "story": spec["story"], "seed": spec["request"]["input"]["seed"],
           "outcome_caption": spec.get("outcome_caption"), "rewrite_status": spec.get("rewrite_status"),
           "ending": end, "physics": phys, "first_frame_mad": pop, "n_frames": len(frames), "per_case": {}}
    for cid in cases_of_pair:
        c = load_case(cid)
        err = M.end_error({k: end.get(k) for k in "AB"}, c["truth"]["rest"]) if end["valid"] else None
        pc = {"true_story": c["meta"]["true_story"], "err": err, "D": D(err)}
        if cid in ref_frames:
            pc["motion"] = M.motion_iou(frames, ref_frames[cid][0], fps, ref_frames[cid][1])
        out["per_case"][cid] = pc
    if spec.get("sim_rest") and end["valid"]:
        e = M.end_error({k: end[k] for k in "AB"}, spec["sim_rest"])
        out["dist_to_sim_rest_m"] = max(e[k]["pos_m"] for k in "AB")
    jdump(tr, d / "track.json")
    jdump(out, d / "ending.json")
    return out


def cmd_score(a):
    P = pairs()
    allrows = []
    for pid in sorted(p.name for p in LAB.iterdir() if p.is_dir() and p.name in P):
        cases = P[pid]
        ref = {}
        for cid in cases:
            cp = ROOT / "data/cases" / cid / "clip.mp4"
            if cp.exists():
                ref[cid] = T.read_frames(cp)
        for d in sorted((LAB / pid).glob("*/*")):
            if not (d / "output.mp4").exists() or "round" in d.name:
                continue
            if (d / "ending.json").exists() and not a.force:
                r = json.loads((d / "ending.json").read_text())
            else:
                r = score_clip(d, cases, ref)
                log(f"scored {d.relative_to(LAB)} valid={r['ending']['valid']} contact={r['physics']['contact']}")
            r["pair_id"], r["dir"] = pid, str(d)
            allrows.append(r)
    # S3: best-of-K among S2 clips by physics checks only (validity, contact, low JE/Jp, close to the sim's own rest)
    s3 = []
    for (pid, L), g in _group(allrows, "S2").items():
        def key(r):
            p = r["physics"]
            return (not r["ending"]["valid"], not p["contact"], p["JE"] if p["JE"] is not None else 9, p["Jp"] if p["Jp"] is not None else 9,
                    r.get("dist_to_sim_rest_m", 99))
        best = min(g, key=key)
        s3.append({**best, "strategy": "S3"})
    allrows += s3
    jdump(allrows, LAB / "clip_scores.json")
    log(f"{len(allrows)} rows (incl. {len(s3)} S3 picks)")


def _md(v):
    v = [float(x) for x in v if x is not None and math.isfinite(float(x))]
    return round(float(np.median(v)), 3) if v else None


def _mean(v):
    return round(float(np.mean([bool(x) for x in v])), 3) if v else None


def _group(rows, strat):
    g = defaultdict(list)
    for r in rows:
        if r["strategy"] == strat:
            g[(r["pair_id"], r["story"])].append(r)
    return g


def _wilson(k, n, z=1.645):
    if n == 0:
        return None
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [round(c - h, 3), round(c + h, 3)]


def summarize(rows):
    out = {}
    for strat in sorted({r["strategy"] for r in rows}):
        R = [r for r in rows if r["strategy"] == strat]
        valid = [r for r in R if r["ending"]["valid"]]
        true_err, true_h, Jp, JE, siou, stiou = [], [], [], [], [], []
        per_case = defaultdict(lambda: {"A": [], "B": []})
        match = defaultdict(lambda: {"A": [0, 0], "B": [0, 0]})
        for r in R:
            for cid, pc in r["per_case"].items():
                if pc["D"] is not None:
                    per_case[cid][r["story"]].append(pc["D"])
                if r["ending"]["valid"]:
                    match[cid][r["story"]][1] += 1
                    if pc["err"] and max(pc["err"][k]["pos_m"] for k in "AB") <= 3.0:
                        match[cid][r["story"]][0] += 1
                if r["story"] == pc["true_story"]:
                    if pc["err"]:
                        true_err += [pc["err"][k]["pos_m"] for k in "AB"]
                        true_h += [pc["err"][k]["heading180_deg"] for k in "AB"]
                    if pc.get("motion"):
                        siou.append(pc["motion"]["spatial_iou"]); stiou.append(pc["motion"]["spatiotemporal_iou"])
            if r["physics"]["contact"]:
                if r["physics"]["Jp"] is not None: Jp.append(r["physics"]["Jp"])
                if r["physics"]["JE"] is not None: JE.append(r["physics"]["JE"])
        cases = {}
        for cid, d in per_case.items():
            truth = next(pc["true_story"] for r in R for c2, pc in r["per_case"].items() if c2 == cid)
            if d["A"] and d["B"]:
                mD = {k: float(np.median(v)) for k, v in d.items()}
                pick = "A" if mD["A"] < mD["B"] else "B"
                cases[cid] = {"pick": pick, "truth": truth, "correct": pick == truth, "median_D": mD,
                              "margin_D": mD["B" if truth == "A" else "A"] - mD[truth], "n_valid": {k: len(v) for k, v in d.items()}}
            else:
                cases[cid] = {"pick": None, "truth": truth, "correct": None}
        # _tx/_ty share the clips, so a strategy that always prefers one story scores exactly 50%:
        # the honest unit is the pair -- does the pick flip with the truth?
        pair_res = {}
        for cid, v in cases.items():
            pair_res.setdefault(cid.rsplit("_t", 1)[0], []).append(v["correct"])
        pairs_flip = {p: (None if None in v else all(v)) for p, v in pair_res.items()}
        md = _md
        out[strat] = {"clips": len(R), "valid_rate": round(len(valid) / len(R), 3) if R else None,
                      "contact_rate": round(np.mean([r["physics"]["contact"] for r in R]), 3) if R else None,
                      "median_end_err_true_story_m": md(true_err), "median_heading_err_true_story_deg": md(true_h),
                      "median_Jp": md(Jp), "median_JE": md(JE), "median_spatial_iou": md(siou), "median_spatiotemporal_iou": md(stiou),
                      "n_valid_true_story_endings": len(true_err) // 2,
                      "story_accuracy_cases": {"correct": sum(1 for v in cases.values() if v["correct"]),
                                               "wrong": sum(1 for v in cases.values() if v["correct"] is False),
                                               "no_call": sum(1 for v in cases.values() if v["correct"] is None)},
                      "pairs_flip_correct": pairs_flip,
                      "match_rate_3m": {cid: v for cid, v in match.items()}, "cases": cases,
                      "outcome_caption": any(r.get("outcome_caption") for r in R)}
    return out


def cmd_report(a):
    out = {"generated": time.strftime("%Y-%m-%d %H:%M"), "clips_used": clips_used(), "budget": BUDGET}
    for name in ("sim_validation", "abc", "track_validation"):
        p = LAB / f"{name}.json"
        if p.exists():
            j = json.loads(p.read_text())
            out[name] = j.get("summary") if name != "track_validation" else _track_summary(j)
            if name == "abc":
                out[name] = _abc_summary(j)
    p = LAB / "clip_scores.json"
    if p.exists():
        out["strategies"] = summarize(json.loads(p.read_text()))
    jdump(out, DOCS / "physics-lab.json")
    print(json.dumps({k: v for k, v in out.items() if k != "strategies"}, indent=1))
    for s, v in out.get("strategies", {}).items():
        print(s, {k: v[k] for k in v if k not in ("cases", "match_rate_3m")})


def _abc_summary(j):
    rows, summ = j["rows"], {"n_samples_per_story": j.get("n_samples_per_story")}
    for split in ("dev", "heldout", "all"):
        R = [r for r in rows if split == "all" or r.get("split") == split]
        for eps in (rows[0]["lr"] if rows else []):
            cs = [r["correct"][eps] for r in R]
            k, w = sum(1 for x in cs if x), sum(1 for x in cs if x is False)
            summ.setdefault(split, {})[eps] = {"correct": k, "wrong": w, "cant_tell": sum(1 for x in cs if x is None),
                                               "n": len(cs), "wilson90_of_called": _wilson(k, k + w)}
    summ["misses"] = {r["case"]: {e: v for e, v in r["correct"].items() if v is not True} for r in rows
                      if any(v is not True for v in r["correct"].values())}
    return summ


def _track_summary(j):
    rows = j["rows"]
    aft = [x for r in rows for x in r["aftermath_err_m"].values() if x is not None]
    clip = [r["clip_track_err_m_median"] for r in rows if r.get("clip_track_err_m_median") is not None]
    jp = [r["carla_truth_physics"]["Jp"] for r in rows if r.get("carla_truth_physics", {}).get("Jp") is not None]
    je = [r["carla_truth_physics"]["JE"] for r in rows if r.get("carla_truth_physics", {}).get("JE") is not None]
    jpt = [r["carla_tracked_physics"]["Jp"] for r in rows if (r.get("carla_tracked_physics") or {}).get("Jp") is not None]
    jet = [r["carla_tracked_physics"]["JE"] for r in rows if (r.get("carla_tracked_physics") or {}).get("JE") is not None]
    md = _md
    return {"cases": len(rows), "aftermath_found": f"{len(aft)}/{2 * len(rows)}", "aftermath_median_err_m": md(aft),
            "aftermath_max_err_m": round(max(aft), 3) if aft else None,
            "clip_median_track_err_m": md(clip), "carla_log_contact_rate": _mean([(r.get("carla_truth_physics") or {}).get("contact", False) for r in rows]),
            "carla_log_median_Jp": md(jp), "carla_log_median_JE": md(je),
            "carla_tracked_median_Jp": md(jpt), "carla_tracked_median_JE": md(jet),
            "carla_tracked_contact_rate": _mean([(r.get("carla_tracked_physics") or {}).get("contact", False) for r in rows])}


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("sim")
    p = sp.add_parser("abc"); p.add_argument("--n", type=int, default=200)
    sp.add_parser("track")
    p = sp.add_parser("gen"); p.add_argument("--pairs", nargs="+", required=True); p.add_argument("--strategies", nargs="+", default=["S0", "S1", "S2"])
    p.add_argument("--k", type=int, default=3); p.add_argument("--dry", action="store_true")
    p = sp.add_parser("s4"); p.add_argument("--pairs", nargs="+", required=True); p.add_argument("--k", type=int, default=3)
    p = sp.add_parser("score"); p.add_argument("--force", action="store_true")
    sp.add_parser("report")
    a = ap.parse_args()
    {"sim": cmd_sim, "abc": cmd_abc, "track": cmd_track, "gen": cmd_gen, "s4": cmd_s4, "score": cmd_score, "report": cmd_report}[a.cmd](a)


if __name__ == "__main__":
    main()
