"""Run and score the steering experiment.

  python3 -m steer.run gen --pairs leftturn_t10_j189a_v0_rA tbone_t10_j23b_v0_rB --seeds 1 2 3 \
      --arms V0 V0r V1c2.5 V1c1.0 V1c1.0k V1c1.0kr V1c1.0krt V2 [--workers 3]   (k keep last, r re-roll, t no LLM)
  python3 -m steer.run score [--pairs ...] [--jobs 4]     # -> runs/steering/scores.jsonl + docs/steering.json
  python3 -m steer.run sheet --pair P --seed 1 --arms V0 V1c1p0 V2   # contact sheet PNG

Clips live in runs/steering/<pair>/<arm>/<story>_s<seed>/ (stitched.mp4, chain.json, events.jsonl).
Scoring uses the same tracker -> ending pipeline on every arm's stitched video. Truth rest poses are read here only,
after generation, for the end-error metric.
"""
import argparse
import json
import math
import os
import statistics as st
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from steer import loop as L
from physics import metrics as M
from physics import track as T

DOCS = Path(__file__).resolve().parent.parent / "docs"
if os.environ.get("STEER_CASES"):  # scoring on another machine (VM): point at its copy of the cases and clips
    L.C.CASES = Path(os.environ["STEER_CASES"])
if os.environ.get("STEER_OUT"):
    L.OUT = Path(os.environ["STEER_OUT"])
SIGMA_POS, SIGMA_H = 3.5, 45.0
ADH_T = (0.5, 1.0, 1.5, 2.0)


def arm_dir(arm):
    return arm if not arm.startswith("V1c") else "V1c" + arm[3:].replace(".", "p")


def cmd_gen(a):
    jobs = []
    for seed in a.seeds:
        for pair in a.pairs:
            for arm in a.arms:
                for letter in "AB":
                    jobs.append((pair, letter, seed, arm))

    def one(j):
        pair, letter, seed, arm = j
        try:
            if arm in ("V0", "V0r"):
                return j, L.run_v0(pair, letter, seed, retry=arm == "V0r")
            if arm.startswith("V1c"):
                fl = arm[3:].lstrip("0123456789.p")
                return j, L.run_chain(pair, letter, seed, "V1", float(arm[3:].rstrip("krt").replace("p", ".")),
                                      retry="r" in fl, keep_last="k" in fl, use_llm="t" not in fl)
            return j, L.run_chain(pair, letter, seed, "V2")
        except Exception as e:  # noqa: BLE001
            return j, f"ERROR {type(e).__name__}: {e}"
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        for j, r in ex.map(one, jobs):
            print("DONE", j, r, flush=True)
    print("clips charged by steering:", L.ledger_count("ledger.jsonl"), "llm calls:", L.ledger_count("llm_ledger.jsonl"))


def D(err):
    if not err or any(err[k] is None for k in "AB"):
        return None
    return sum((err[k]["pos_m"] / SIGMA_POS) ** 2 + (err[k]["heading180_deg"] / SIGMA_H) ** 2 for k in "AB")


def score_one(d):
    d = Path(d)
    out_f = d / "score.json"
    if out_f.exists() and out_f.stat().st_mtime > (d / "stitched.mp4").stat().st_mtime:
        return json.loads(out_f.read_text())
    ch = json.loads((d / "chain.json").read_text())
    pair, letter = ch["pair"], ch["story"]
    tx = L.C.load(pair + "_tx")
    Hm, pre, dm = tx["truth"]["pixel_to_ground"], tx["truth"]["pre"], L.dims(tx)
    frames, fps = T.read_frames(d / "stitched.mp4")
    tr = T.track_clip(None, Hm, start=pre, frames=frames, fps=fps)
    end = T.ending(tr)
    g = L.gaps(tr, dm)
    contact_i = next((i for i, x in enumerate(g) if x is not None and x <= 0.3), None)
    gate_i = next((i for i, x in enumerate(g) if x is not None and x <= L.GATE_M), None)
    dup_frames = sum(1 for f in tr["frames"] if max(f["dupes"].values()) > 1)
    sim = L.StorySim(tx, letter)
    adh = []
    for t in ADH_T:
        i = int(round(t * fps))
        p = sim.pose(t)
        if p is None or i >= len(tr["frames"]) or (gate_i is not None and i > gate_i):
            continue
        f = tr["frames"][i]
        for k in "AB":
            if f.get(k):
                adh.append(math.hypot(f[k]["x"] - p[k]["x"], f[k]["y"] - p[k]["y"]))
    res = {"dir": str(d.relative_to(L.OUT)), "pair": pair, "arm": d.parent.name, "story": letter, "seed": ch["seed"],
           "steered_steps": ch.get("steered_steps", 0), "retries": ch.get("retries", 0), "n_frames": len(frames), "seconds": round(len(frames) / fps, 2),
           "valid": end["valid"], "reasons": end.get("reasons"), "notes": end.get("notes", []),
           "vanished": any("missing" in r or "not visible" in r for r in end.get("reasons", [])),
           "extra_car": dup_frames > 0.1 * max(1, len(frames)) or any("more than one" in n for n in end.get("notes", [])),
           "dup_frame_frac": round(dup_frames / max(1, len(frames)), 3),
           "still_moving_end": any("still moving" in n for n in end.get("notes", [])),
           "contact": contact_i is not None, "contact_t": None if contact_i is None else round(contact_i / fps, 2),
           "min_gap_m": min([x for x in g if x is not None], default=None),
           "adherence_m": round(float(np.mean(adh)), 2) if adh else None, "n_adh": len(adh), "per_case": {}}
    for suffix in ("_tx", "_ty"):
        c = L.C.load(pair + suffix)
        err = M.end_error({k: end.get(k) for k in "AB"}, c["truth"]["rest"]) if end["valid"] else None
        res["per_case"][pair + suffix] = {"true_story": c["meta"]["true_story"], "D": D(err),
                                          "pos_max_m": max(err[k]["pos_m"] for k in "AB") if err else None}
    L.jdump(tr, d / "track.json")
    L.jdump(res, out_f)
    return res


def med(v):
    v = [x for x in v if x is not None]
    return round(st.median(v), 2) if v else None


def rate(rows, key):
    return f"{sum(1 for r in rows if r[key])}/{len(rows)}" if rows else "-"


def sign_p(k, n):
    """One-sided exact sign test: P(X >= k) for X ~ Bin(n, 1/2)."""
    return sum(math.comb(n, i) for i in range(k, n + 1)) / 2 ** n


def summarize(rows, arms, pairs, alpha=0.1):
    table, per_pair = [], {}
    for arm in arms:
        R = [r for r in rows if r["arm"] == arm and r["pair"] in pairs]
        if not R:
            continue
        flips, calls, votes_ok, votes_n, end_t, end_f = 0, 0, 0, 0, [], []
        vc_called, vc_wrong, vc_cases, vote_detail = 0, 0, 0, {}
        for pair in pairs:
            P = [r for r in R if r["pair"] == pair]
            case_ok = []
            for cid in (pair + "_tx", pair + "_ty"):
                if not P:
                    continue
                ts = P[0]["per_case"][cid]["true_story"]
                fs = "B" if ts == "A" else "A"
                dt = [r["per_case"][cid]["D"] for r in P if r["story"] == ts and r["valid"]]
                df = [r["per_case"][cid]["D"] for r in P if r["story"] == fs and r["valid"]]
                end_t += [r["per_case"][cid]["pos_max_m"] for r in P if r["story"] == ts and r["valid"]]
                end_f += [r["per_case"][cid]["pos_max_m"] for r in P if r["story"] == fs and r["valid"]]
                ok = None
                if len(dt) >= 2 and len(df) >= 2:
                    ok = st.median(dt) < st.median(df)
                case_ok.append(ok)
                # paired seed vote (abstain if either story's clip is tracker-invalid)
                vt = vf = 0
                for s in sorted({r["seed"] for r in P}):
                    a = [r for r in P if r["seed"] == s and r["story"] == ts and r["valid"]]
                    b = [r for r in P if r["seed"] == s and r["story"] == fs and r["valid"]]
                    if a and b:
                        votes_n += 1
                        win = a[0]["per_case"][cid]["D"] < b[0]["per_case"][cid]["D"]
                        votes_ok += win
                        vt += win
                        vf += not win
                n = vt + vf
                pv = sign_p(max(vt, vf), n) if n and vt != vf else 1.0
                vc_cases += 1
                if pv < alpha:
                    vc_called += 1
                    vc_wrong += vf > vt
                vote_detail[cid] = {"true": vt, "false": vf, "abstain": len({r["seed"] for r in P}) - n,
                                    "p": round(pv, 3), "call": None if pv >= alpha else ("correct" if vt > vf else "WRONG")}
            per_pair.setdefault(arm, {})[pair] = case_ok
            if case_ok and all(x is not None for x in case_ok):
                calls += 1
                flips += all(case_ok)
        table.append({"arm": arm, "videos": len(R), "steered_steps_mean": round(np.mean([r["steered_steps"] for r in R]), 2),
                      "seconds_median": med([r["seconds"] for r in R]),
                      "tracker_valid": rate(R, "valid"), "extra_car": rate(R, "extra_car"), "vanished": rate(R, "vanished"),
                      "contact": rate(R, "contact"), "still_moving_end": rate(R, "still_moving_end"),
                      "adherence_median_m": med([r["adherence_m"] for r in R]),
                      "end_err_true_m": med(end_t), "end_err_false_m": med(end_f),
                      "pair_flips": f"{flips}/{len(pairs)} ({calls} called)",
                      "paired_seed_votes_correct": f"{votes_ok}/{votes_n}",
                      "vote_cases_decided": f"{vc_called}/{vc_cases}", "vote_cases_wrong": vc_wrong,
                      "vote_detail": vote_detail})
    return table, per_pair


def cmd_score(a):
    dirs = sorted(str(p.parent) for p in L.OUT.glob("*/*/*/stitched.mp4") if (p.parent / "chain.json").exists()
                  and (not a.pairs or p.parent.parent.parent.name in a.pairs))
    with ProcessPoolExecutor(max_workers=a.jobs) as ex:
        rows = list(ex.map(score_one, dirs))
    (L.OUT / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    arms = [x for x in ("V0", "V0r", "V1c2p5", "V1c1p0", "V1c1p0k", "V1c1p0kr", "V1c1p0krt", "V2") if any(r["arm"] == x for r in rows)]
    pairs = sorted({r["pair"] for r in rows})
    trows = [r for r in rows if not a.seeds or r["seed"] in a.seeds]  # matched seeds across arms for the table
    table, per_pair = summarize(trows, arms, pairs)
    for t in table:
        print(json.dumps(t))
    out = {"pairs": pairs, "seeds": a.seeds, "table": table, "per_pair_case_correct": per_pair,
           "clips_charged": L.ledger_count("ledger.jsonl"), "llm_calls": L.ledger_count("llm_ledger.jsonl"),
           "rows": rows}
    f = DOCS / "steering.json"
    allj = json.loads(f.read_text()) if f.exists() else {}
    if "table" in allj:  # older single-set layout
        allj = {}
    allj[a.set] = out
    L.jdump(allj, f)


def cmd_sheet(a):
    """Rows = arm x story, columns = frames at fixed times of the stitched video."""
    times = [0, 1, 2, 3, 4, 6, 8]
    rows = []
    for arm in a.arms:
        for letter in "AB":
            p = L.OUT / a.pair / arm / f"{letter}_s{a.seed}" / "stitched.mp4"
            if not p.exists():
                continue
            frames, fps = T.read_frames(p)
            tiles = []
            for t in times:
                i = min(len(frames) - 1, int(round(t * fps)))
                im = cv2.resize(frames[i], (312, 176))
                cv2.putText(im, f"{arm} {letter} t={len(frames) and i / fps:.1f}", (4, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.42,
                            (255, 255, 255), 1, cv2.LINE_AA)
                tiles.append(im)
            rows.append(np.hstack(tiles))
    out = Path(a.out or (L.OUT / f"sheet_{a.pair}_s{a.seed}.png"))
    cv2.imwrite(str(out), np.vstack(rows))
    print(out)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gen")
    g.add_argument("--pairs", nargs="+", required=True)
    g.add_argument("--seeds", nargs="+", type=int, default=[1, 2, 3])
    g.add_argument("--arms", nargs="+", default=["V0", "V1c2.5", "V1c1.0", "V2"])
    g.add_argument("--workers", type=int, default=3)
    s = sub.add_parser("score")
    s.add_argument("--pairs", nargs="*")
    s.add_argument("--jobs", type=int, default=4)
    s.add_argument("--seeds", nargs="*", type=int)
    s.add_argument("--set", default="dev", help="key in docs/steering.json (dev / heldout)")
    h = sub.add_parser("sheet")
    h.add_argument("--pair", required=True)
    h.add_argument("--seed", type=int, default=1)
    h.add_argument("--arms", nargs="+", default=["V0", "V1c2p5", "V1c1p0", "V2"])
    h.add_argument("--out")
    a = ap.parse_args()
    {"gen": cmd_gen, "score": cmd_score, "sheet": cmd_sheet}[a.cmd](a)


if __name__ == "__main__":
    main()
