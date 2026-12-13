"""PAN-ABC scoring: acceptance, LR and pair flips from scored clips (ending.json from pan_judge.score_clips on the VM).

  python3 -m pan_abc.score [--out docs/pan-abc.json]          # table + json
  python3 -m pan_abc.score --sanity                            # dev: tracked vs captioned speeds

Rule (docs/pan-abc.md, fixed before held-out generation): accept a clip for a case iff tracker-valid, contact and both
end positions within eps of that case's rest positions. LR = ((acc_A+1)/(n_A+2)) / ((acc_B+1)/(n_B+2)).
"""
import argparse
import json
import math
from collections import defaultdict
from pathlib import Path

LAB = Path("/Users/mns/developer/pan2-setup/runs/pan_abc")
CASES = Path("/Users/mns/developer/pan2-setup/data/cases")
SIM = Path("/Users/mns/developer/pan2-setup/runs/pan_judge/abc_all.json")
DEV = ["leftturn_t10_j189a_v0_rA", "tbone_t10_j23b_v0_rB"]
HELD = ["tbone_t10_j189a_v0_rA", "leftturn_t10_j532a_v0_rA", "tbone_t10_j23c_v0_rA", "sideswipe_t10_j10_v1_rA",
        "leftturn_t10_j189a_v1_rA", "leftturn_t10_j189a_v1_rB", "leftturn_t10_j189b_v0_rA", "tbone_t10_j189a_v0_rB",
        "tbone_t10_j189a_v2_rB", "tbone_t10_j189b_v2_rA", "sideswipe_t10_j10_v1_rB"]
# PAN fixed caption (S1 median-D, frozen rule) per held-out pair, from docs/pan-judge.md is aggregate only (3/11).


def load_clips(pid):
    out = []
    for d in sorted((LAB / pid / "PABC").glob("*_d*_s*")):
        sp = d / "spec.json"
        if not sp.exists():
            continue
        s = json.loads(sp.read_text())
        if "gen_status" not in s:
            continue  # still generating
        e = json.loads((d / "ending.json").read_text()) if (d / "ending.json").exists() else None
        out.append({"dir": d, "story": s["story"], "draw": s["draw"], "seed": s["request"]["input"]["seed"],
                    "gen_ok": s["gen_status"] in ("ok", "cached"), "spec": s, "e": e})
    return out


FIXED = Path("/Users/mns/developer/pan2-setup/runs/physics_lab")


def load_fixed(pid, strat):
    """Control: earlier fixed-caption clips (one parameter setting per story, seeds only) under the same ABC rule."""
    out = []
    for d in sorted((FIXED / pid / strat).glob("[AB]_s*")):
        if not (d / "ending.json").exists():
            continue
        s = json.loads((d / "spec.json").read_text())
        out.append({"dir": d, "story": s["story"], "draw": 0, "seed": s["request"]["input"]["seed"], "gen_ok": True,
                    "spec": s, "e": json.loads((d / "ending.json").read_text())})
    return out


def dist(c, cid):
    """Max per-car end distance (m) to case cid's rest, or None if invalid."""
    e = c["e"]
    if not e or not e["ending"]["valid"]:
        return None
    err = (e["per_case"].get(cid) or {}).get("err")
    if not err or any(err[k] is None for k in "AB"):
        return None
    return max(err[k]["pos_m"] for k in "AB")


def contact(c):
    return bool(c["e"] and (c["e"].get("physics") or {}).get("contact"))


def extras_ok(d):
    """pan_judge.score's screen: the video model saw no extra vehicle and both cars stayed one car (None = unscreened)."""
    f = d / "extras.json"
    if not f.exists():
        return None
    try:
        j = json.loads(f.read_text())
    except ValueError:
        return None
    return bool(j.get("extra_vehicles", 1) == 0 and j.get("blue_same_throughout") and j.get("red_same_throughout"))


def matched(clips, valid_only=False, screen=False):
    """Clips of (draw, seed) cells present for both stories, so n_A = n_B (as in physics/abc.py)."""
    ok = lambda c: (c["gen_ok"] and c["e"] and (c["e"]["ending"]["valid"] or not valid_only)
                    and (not screen or extras_ok(c["dir"]) is True))
    have = {L: {(c["draw"], c["seed"]): c for c in clips if c["story"] == L and ok(c)} for L in "AB"}
    cells = set(have["A"]) & set(have["B"])
    return {L: [have[L][k] for k in sorted(cells)] for L in "AB"}


def case_lr(clips, cid, eps=3.0, kernel=False, valid_only=False, screen=False):
    acc, n = {}, {}
    M = matched(clips, valid_only, screen)
    for L in "AB":
        S = M[L]
        n[L] = len(S)
        a = 0.0
        for c in S:
            d = dist(c, cid)
            if d is None or not contact(c):
                continue
            a += math.exp(-d * d / (2 * eps * eps)) if kernel else (1.0 if d <= eps else 0.0)
        acc[L] = a
    lr = ((acc["A"] + 1) / (n["A"] + 2)) / ((acc["B"] + 1) / (n["B"] + 2))
    if not kernel and acc["A"] == acc["B"]:
        lr = 1.0  # equal acceptances (incl. 0/0): no call
    return {"acc_A": round(acc["A"], 3), "acc_B": round(acc["B"], 3), "n_A": n["A"], "n_B": n["B"],
            "LR": lr, "log10_LR": math.log10(lr)}


def call(log10_lr):
    return "A" if log10_lr > 1e-9 else "B" if log10_lr < -1e-9 else None


def sim_rows():
    if not SIM.exists():
        return {}
    j = json.loads(SIM.read_text())
    return {r["case"]: r for r in j["rows"]}


def sim_log10(r, eps="3.0"):
    x = r["lr"][eps]
    return math.log10(((x["acc_A"] + 1) / (x["n_A"] + 2)) / ((x["acc_B"] + 1) / (x["n_B"] + 2)))


ARMS = {"eps3 (primary)": dict(eps=3.0), "eps5": dict(eps=5.0), "kernel3": dict(eps=3.0, kernel=True),
        "eps3 valid-only": dict(eps=3.0, valid_only=True), "eps3 extra-car screened": dict(eps=3.0, screen=True)}


EXTRA = ["sim", "fused (sim + PAN-ABC eps3)", "fixed R3 eps3", "fixed S1 eps3"]


def pair_report(pid, sims):
    clips = load_clips(pid)
    cases = sorted(p.name for p in CASES.iterdir() if p.name.startswith(pid + "_t"))
    ok = [c for c in clips if c["gen_ok"]]
    scored = [c for c in ok if c["e"]]
    row = {"pair": pid, "clips": len(clips), "gen_ok": len(ok), "scored": len(scored),
           "valid_rate": sum(c["e"]["ending"]["valid"] for c in scored) / max(1, len(scored)),
           "contact_rate": sum(contact(c) for c in scored) / max(1, len(scored)),
           "extras_screened": sum(extras_ok(c["dir"]) is not None for c in scored),
           "extras_fail": sum(extras_ok(c["dir"]) is False for c in scored),
           "per_story_n": {L: sum(c["story"] == L for c in scored) for L in "AB"}, "cases": {}, "arms": {}}
    for cid in cases:
        truth = json.loads((CASES / cid / "meta.json").read_text())["true_story"]
        cr = {"true_story": truth, "median_end_dist_m": {}, "claim": {}}
        mm = json.loads((CASES / cid / "meta.json").read_text())
        for L in "AB":  # diagnostic: how close this story's clips end to this case's aftermath (contact clips only)
            ds = sorted(d for c in scored if c["story"] == L and contact(c) for d in [dist(c, cid)] if d is not None)
            cr["median_end_dist_m"][L] = round(ds[len(ds) // 2], 2) if ds else None
            cr["claim"][L] = mm["claims"][L]
        for arm, kw in ARMS.items():
            cr[arm] = case_lr(scored, cid, **kw)
            cr[arm]["call"] = call(cr[arm]["log10_LR"])
        if cid in sims:
            s = sim_log10(sims[cid])
            cr["sim"] = {"log10_LR": s, "call": call(s)}
            f = s + cr["eps3 (primary)"]["log10_LR"]
            cr["fused (sim + PAN-ABC eps3)"] = {"log10_LR": f, "call": call(f)}
        for strat in ("R3", "S1"):
            fx = load_fixed(pid, strat)
            if fx:
                cr[f"fixed {strat} eps3"] = case_lr(fx, cid, 3.0)
                cr[f"fixed {strat} eps3"]["call"] = call(cr[f"fixed {strat} eps3"]["log10_LR"])
        row["cases"][cid] = cr
    for arm in list(ARMS) + EXTRA:
        cs = [cr for cr in row["cases"].values() if arm in cr]
        if len(cs) != 2:
            continue
        calls = [(cr[arm]["call"], cr["true_story"]) for cr in cs]
        row["arms"][arm] = {"flip": all(c == t for c, t in calls), "decided": sum(c is not None for c, _ in calls),
                            "right": sum(c == t for c, t in calls), "wrong": sum(c is not None and c != t for c, t in calls)}
    return row


def speeds(track, k, t_max=2.0):
    fr = track["frames"]
    fps = track.get("fps") or 24.0
    pts = [(i / fps, f.get(k)) for i, f in enumerate(fr) if f.get(k) and i / fps <= t_max]
    if len(pts) < 5:
        return None
    (t0, a), (t1, b) = pts[0], pts[-1]
    return math.hypot(b["x"] - a["x"], b["y"] - a["y"]) / max(1e-6, t1 - t0) * 2.23694  # mph


def sanity(pairs):
    import numpy as np
    out = {}
    for pid in pairs:
        rows = []
        for c in load_clips(pid):
            tp = c["dir"] / "track.json"
            if not c["gen_ok"] or not tp.exists():
                continue
            tr = json.loads(tp.read_text())
            cars = c["spec"]["story_json"]["cars"]
            for k in "AB":
                v = speeds(tr, k)
                if v is not None:
                    rows.append({"story": c["story"], "car": k, "draw": c["draw"], "seed": c["seed"], "cap_mph": cars[k]["speed_mph"],
                                 "trk_mph": v})
        res = {}
        # within story, same car and seed: does the higher captioned speed give the higher tracked speed?
        from itertools import combinations
        from math import comb
        agree = tot = 0
        by = defaultdict(list)
        for r in rows:
            by[(r["story"], r["car"], r["seed"])].append(r)
        for R in by.values():
            for a, b in combinations(R, 2):
                if abs(a["cap_mph"] - b["cap_mph"]) >= 0.5:
                    tot += 1
                    agree += (a["cap_mph"] - b["cap_mph"]) * (a["trk_mph"] - b["trk_mph"]) > 0
        p = sum(comb(tot, x) for x in range(agree, tot + 1)) / 2 ** tot if tot else None
        res["within_story_pairs"] = {"agree": agree, "n": tot, "one_sided_sign_p": p}
        # between stories: the runner's captioned speed differs a lot (creep vs drive)
        for k in "AB":
            for L in "AB":
                R = [r for r in rows if r["story"] == L and r["car"] == k]
                if R:
                    res[f"story{L}_car{k}"] = {"n": len(R), "cap_median": float(np.median([r["cap_mph"] for r in R])),
                                               "trk_median": float(np.median([r["trk_mph"] for r in R]))}
        out[pid] = res
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    ap.add_argument("--sanity", action="store_true")
    ap.add_argument("--split", default="dev", choices=["dev", "heldout"])
    a = ap.parse_args()
    if a.sanity:
        print(json.dumps(sanity(DEV if a.split == "dev" else HELD), indent=1))
        return
    sims = sim_rows()
    res = {"dev": [pair_report(p, sims) for p in DEV], "heldout": [pair_report(p, sims) for p in HELD]}
    for split in ("dev", "heldout"):
        rows = [r for r in res[split] if r["scored"]]
        need = 11 if split == "heldout" else 14  # >= ~90% of pass-1 N = 12 (held-out) / N = 16 (dev)
        complete = [r for r in rows if min(r["per_story_n"].values()) >= need]
        print(f"\n== {split}: {len(rows)} pairs with scored clips, {len(complete)} complete")
        print("pair | n A/B | valid | contact | case: acc A/B eps3, log10LR, call/truth | flips: PAN-ABC eps3 / eps5 / kernel / sim / fused")
        for r in rows:
            cs = "; ".join(f"{cid[-2:]} {cr['eps3 (primary)']['acc_A']:.0f}/{cr['eps3 (primary)']['acc_B']:.0f} "
                           f"{cr['eps3 (primary)']['log10_LR']:+.2f} {cr['eps3 (primary)']['call']}/{cr['true_story']}"
                           for cid, cr in r["cases"].items())
            fl = " / ".join(str(r["arms"].get(k, {}).get("flip")) for k in
                            ("eps3 (primary)", "eps5", "kernel3", "sim", "fused (sim + PAN-ABC eps3)"))
            print(f"{r['pair']} | {r['per_story_n']['A']}/{r['per_story_n']['B']} | {r['valid_rate']:.2f} | "
                  f"{r['contact_rate']:.2f} | {cs} | {fl}")
        summ = {}
        for arm in list(ARMS) + EXTRA:
            A = [r["arms"][arm] for r in complete if arm in r["arms"]]
            summ[arm] = {"pairs": len(A), "flips": sum(x["flip"] for x in A), "decided": sum(x["decided"] for x in A),
                         "right": sum(x["right"] for x in A), "wrong": sum(x["wrong"] for x in A)}
            print(f"  {arm}: flips {summ[arm]['flips']}/{len(A)}, decided {summ[arm]['decided']}/{2 * len(A)}, "
                  f"right {summ[arm]['right']}, wrong {summ[arm]['wrong']}")
        res[f"{split}_summary_complete_pairs"] = summ
        res[f"{split}_complete_pairs"] = [r["pair"] for r in complete]
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
