"""Pairwise story scoring of PAN endings: does the true story's ending set sit closer to each truth?

Reads already-scored clips (<root>/<pair_id>/<strategy>/<story>_s<seed>/ending.json, written by
physics.run_lab score or pan_judge.run) and the two cases of each pair (data/cases/<pair>_tx, _ty).
Nothing here selects or tunes on the aftermath: every clip that passes the clip filter is used.

Per pair and truth case, story s gets a set of distances d(clip, aftermath) over its clips; the pick is
the story with the lower aggregate (median / mean / min). The pair "flips correctly" if the pick is the true
story for both _tx and _ty (the two cases share the start frame and the clips; only the aftermath differs).
"""
import json
import math
import os
from collections import defaultdict
from itertools import combinations
from pathlib import Path

import numpy as np

ROOT = Path("/Users/mns/developer/pan2-setup")
SIG_P, SIG_H = 3.5, 45.0


def wrap180(a):
    return abs((a + 90.0) % 180.0 - 90.0)


def wrap360(a):
    return abs((a + 180.0) % 360.0 - 180.0)


# ---------------------------------------------------------------- features
def d_full(e, t):
    return sum((math.hypot(e[k]["x"] - t[k]["x"], e[k]["y"] - t[k]["y"]) / SIG_P) ** 2
               + (wrap180(e[k]["yaw"] - t[k]["yaw"]) / SIG_H) ** 2 for k in "AB")


def d_pos(e, t):
    return sum((math.hypot(e[k]["x"] - t[k]["x"], e[k]["y"] - t[k]["y"]) / SIG_P) ** 2 for k in "AB")


def d_head(e, t):
    return sum((wrap180(e[k]["yaw"] - t[k]["yaw"]) / SIG_H) ** 2 for k in "AB")


def d_rel(e, t):
    """Relative pose between the cars only (B minus A position, and relative heading): translation-free."""
    ve = np.array([e["B"]["x"] - e["A"]["x"], e["B"]["y"] - e["A"]["y"]])
    vt = np.array([t["B"]["x"] - t["A"]["x"], t["B"]["y"] - t["A"]["y"]])
    rh = wrap180((e["B"]["yaw"] - e["A"]["yaw"]) - (t["B"]["yaw"] - t["A"]["yaw"]))
    return (np.linalg.norm(ve - vt) / SIG_P) ** 2 + (rh / SIG_H) ** 2


def d_mid(e, t):
    """Midpoint of the two cars (where the wreck as a whole ended up)."""
    me = ((e["A"]["x"] + e["B"]["x"]) / 2, (e["A"]["y"] + e["B"]["y"]) / 2)
    mt = ((t["A"]["x"] + t["B"]["x"]) / 2, (t["A"]["y"] + t["B"]["y"]) / 2)
    return math.hypot(me[0] - mt[0], me[1] - mt[1])


def d_disp(e, t, pre):
    """Displacement-direction feature: compare each car's move from the shared pre-crash pose to its rest
    (vector difference), i.e. 'which way did each car go', normalised by the true move length."""
    s = 0.0
    for k in "AB":
        ve = np.array([e[k]["x"] - pre[k]["x"], e[k]["y"] - pre[k]["y"]])
        vt = np.array([t[k]["x"] - pre[k]["x"], t[k]["y"] - pre[k]["y"]])
        s += (np.linalg.norm(ve - vt) / max(3.0, np.linalg.norm(vt))) ** 2
    return s


FEATURES = {"full": d_full, "pos": d_pos, "head": d_head, "rel": d_rel, "mid": d_mid, "disp": None}
AGG = {"median": np.median, "mean": np.mean, "min": np.min}


# ---------------------------------------------------------------- data
def load_pair_cases(pid, cases_dir=None):
    cases_dir = cases_dir or os.environ.get("PJ_CASES") or ROOT / "data" / "cases"
    out = {}
    for suf in ("tx", "ty"):
        d = Path(cases_dir) / f"{pid}_{suf}"
        m = json.loads((d / "meta.json").read_text())
        t = json.loads((d / "truth.json").read_text())
        out[suf] = {"id": d.name, "true_story": m["true_story"], "rest": t["rest"], "pre": t["pre"],
                    "crash_type": m["crash_type"], "split": m.get("split"), "separable": m.get("separable")}
    return out


def load_clips(root, strategies=None, robust=False):
    """{pair_id: {strategy: [clip dict]}} from ending.json files (skips loop rounds).
    robust=True reads ending_robust.json (pan_judge.robust_track) where it exists, else ending.json."""
    out = defaultdict(lambda: defaultdict(list))
    for f in sorted(Path(root).glob("*/*/*/ending.json")):
        pid, strat, name = f.parts[-4], f.parts[-3], f.parts[-2]
        if "round" in name or (strategies and strat not in strategies):
            continue
        j = json.loads(f.read_text())
        if robust and (f.parent / "ending_robust.json").exists():
            j = {**json.loads((f.parent / "ending_robust.json").read_text()), "filters": j.get("filters"), "pick": j.get("pick")}
        e = j["ending"]
        strict = False
        if e.get("valid") and all((e.get(f"tail_move_m_{k}") or 0) <= 0.5 for k in "AB") and (f.parent / "track.json").exists():
            fr = json.loads((f.parent / "track.json").read_text())["frames"][-5:]
            strict = all(r.get("A") and r.get("B") for r in fr)
        out[pid][strat].append({"dir": str(f.parent), "story": j["story"], "seed": j["seed"], "valid": bool(e.get("valid")),
                                "strict": strict, "extras": _extras(f.parent),
                                "both": e.get("A") is not None and e.get("B") is not None,
                                "A": e.get("A"), "B": e.get("B"), "contact": bool((j.get("physics") or {}).get("contact")),
                                "pick": j.get("pick"), "filters": j.get("filters")})
    return out


def _extras(d):
    f = d / "extras.json"
    if not f.exists():
        return None
    try:
        j = json.loads(f.read_text())
    except ValueError:
        return None
    return j.get("extra_vehicles", 1) == 0 and j.get("blue_same_throughout") and j.get("red_same_throughout")


def clip_ok(c, mode):
    if mode == "valid":
        return c["valid"]
    if mode == "strict":  # post-hoc (12:35, found by looking at a clip, aftermath-blind): both cars seen in the
        return c["strict"]  # last 5 frames and neither moved more than 0.5 m over the tail (a car leaving frame fails)
    if mode == "screen":  # prompt lab's screen: tracker-valid and no extra / morphing car per the video model
        return c["valid"] and c.get("extras") is True
    if mode == "both":
        return c["both"]
    if mode == "valid_contact":
        return c["valid"] and c["contact"]
    if mode == "pick":  # physics best-of-K filter (never sees the aftermath), see pan_judge.run
        return bool(c.get("pick"))
    raise ValueError(mode)


# ---------------------------------------------------------------- decisions
def perm_p(true_d, false_d, n=4000, seed=0):
    """One-sided permutation p for 'true-story distances are smaller' (difference of medians)."""
    a, b = np.asarray(true_d), np.asarray(false_d)
    obs = np.median(b) - np.median(a)
    allv = np.concatenate([a, b])
    rng = np.random.default_rng(seed)
    idx = np.argsort(rng.random((n, len(allv))), axis=1)
    P = allv[idx]
    st = np.median(P[:, len(a):], axis=1) - np.median(P[:, :len(a)], axis=1)
    k = int((st >= obs - 1e-12).sum())
    return (k + 1) / (n + 1)


def pair_decision(clips, cases, feature="full", agg="median", mode="valid", min_n=2):
    """Pick per truth case and the flip outcome for one pair."""
    use = [c for c in clips if clip_ok(c, mode)]
    by = {s: [c for c in use if c["story"] == s] for s in "AB"}
    res = {"n": {s: len(by[s]) for s in "AB"}, "cases": {}}
    if min(res["n"].values()) < min_n:
        res["outcome"] = "no call"
        return res
    f = FEATURES[feature]
    picks = {}
    for suf, cs in cases.items():
        def dist(c):
            e = {k: c[k] for k in "AB"}
            return d_disp(e, cs["rest"], cs["pre"]) if feature == "disp" else f(e, cs["rest"])
        ds = {s: [dist(c) for c in by[s]] for s in "AB"}
        if agg == "paired":  # E6: same seed for both stories, median of per-seed differences
            sa = {c["seed"]: dist(c) for c in by["A"]}
            diffs = [sa[c["seed"]] - dist(c) for c in by["B"] if c["seed"] in sa]
            if len(diffs) < min_n:
                res["outcome"] = "no call"
                return res
            m = float(np.median(diffs))
            sc = {"A": m, "B": -m}
        else:
            sc = {s: float(AGG[agg](ds[s])) for s in "AB"}
        pick = min(sc, key=sc.get)
        T = cs["true_story"]; Fs = "B" if T == "A" else "A"
        picks[suf] = pick
        res["cases"][cs["id"]] = {"true": T, "pick": pick, "score": sc, "correct": pick == T,
                                  "median_true": float(np.median(ds[T])), "median_false": float(np.median(ds[Fs])),
                                  "perm_p": perm_p(ds[T], ds[Fs])}
    tx, ty = cases["tx"]["true_story"], cases["ty"]["true_story"]
    if picks["tx"] == tx and picks["ty"] == ty:
        res["outcome"] = "correct flip"
    elif picks["tx"] == picks["ty"]:
        res["outcome"] = "no flip"
    else:
        res["outcome"] = "wrong flip"
    return res


def wilson(k, n, z=1.96):
    if n == 0:
        return (None, None)
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (round(c - h, 3), round(c + h, 3))


def summarize(clips_by_pair, cases_by_pair, strategies, feature="full", agg="median", mode="valid", min_n=2):
    """One table row: clips, valid %, contact %, median end error true vs false (m), flips with Wilson 95%."""
    rows = []
    n_clips = n_valid = n_contact = n_strict = 0
    errs_t, errs_f = [], []
    outcomes = []
    cases_correct = cases_n = 0
    for pid, by in clips_by_pair.items():
        clips = [c for s in strategies for c in by.get(s, [])]
        if not clips or pid not in cases_by_pair:
            continue
        cases = cases_by_pair[pid]
        n_clips += len(clips)
        n_valid += sum(c["valid"] for c in clips)
        n_contact += sum(c["contact"] for c in clips)
        n_strict += sum(c.get("strict", False) for c in clips)
        for cs in cases.values():
            for c in clips:
                if not clip_ok(c, mode):
                    continue
                e = max(math.hypot(c[k]["x"] - cs["rest"][k]["x"], c[k]["y"] - cs["rest"][k]["y"]) for k in "AB")
                (errs_t if c["story"] == cs["true_story"] else errs_f).append(e)
        r = pair_decision(clips, cases, feature, agg, mode, min_n)
        r["pair_id"] = pid
        outcomes.append(r)
        for cr in r["cases"].values():
            cases_n += 1; cases_correct += cr["correct"]
    k = sum(o["outcome"] == "correct flip" for o in outcomes)
    n = len(outcomes)
    return {"strategies": strategies, "feature": feature, "agg": agg, "mode": mode, "clips": n_clips,
            "valid_pct": round(100 * n_valid / n_clips, 1) if n_clips else None,
            "contact_pct": round(100 * n_contact / n_clips, 1) if n_clips else None,
            "strict_pct": round(100 * n_strict / n_clips, 1) if n_clips else None,
            "median_err_true_m": round(float(np.median(errs_t)), 2) if errs_t else None,
            "median_err_false_m": round(float(np.median(errs_f)), 2) if errs_f else None,
            "flips_correct": k, "pairs": n, "wilson95": wilson(k, n),
            "no_call": sum(o["outcome"] == "no call" for o in outcomes),
            "wrong_flip": sum(o["outcome"] == "wrong flip" for o in outcomes),
            "no_flip": sum(o["outcome"] == "no flip" for o in outcomes),
            "cases_correct": cases_correct, "cases_called": cases_n, "per_pair": outcomes}


# ---------------------------------------------------------------- self-consistency vote (paired seeds)
def sign_p(k, n):
    """One-sided exact sign test: P(X >= k) for X ~ Binomial(n, 0.5)."""
    return sum(math.comb(n, i) for i in range(k, n + 1)) / 2 ** n if n else 1.0


def vote_decision(clips, cases, feature="full", mode="valid", alpha=0.1, k_max=None):
    """Each seed with both stories' clips passing `mode` votes for the story whose ending is closer (feature) to
    the case's aftermath; a seed with either clip failing abstains. Call the majority only if sign_p < alpha."""
    f = FEATURES[feature]
    by = {(c["story"], c["seed"]): c for c in clips}
    seeds = sorted({s for (_, s) in by})
    if k_max:
        seeds = [s for s in seeds if s <= k_max]
    res = {"seeds": len(seeds), "cases": {}}
    picks = {}
    for suf, cs in cases.items():
        votes = {"A": 0, "B": 0}
        abst = 0
        for s in seeds:
            a, b = by.get(("A", s)), by.get(("B", s))
            if not (a and b and clip_ok(a, mode) and clip_ok(b, mode)):
                abst += 1
                continue
            da = f({k: a[k] for k in "AB"}, cs["rest"])
            db = f({k: b[k] for k in "AB"}, cs["rest"])
            votes["A" if da < db else "B"] += 1
        n = votes["A"] + votes["B"]
        maj = max(votes, key=votes.get) if n else None
        k = votes[maj] if maj else 0
        p = sign_p(k, n) if n and votes["A"] != votes["B"] else 1.0
        called = p < alpha
        T = cs["true_story"]
        picks[suf] = maj if called else None
        res["cases"][cs["id"]] = {"true": T, "votes": votes, "abstain": abst, "majority": maj,
                                  "agreement": round(k / n, 3) if n else None, "sign_p": round(p, 4),
                                  "called": called, "majority_correct": maj == T if maj and votes["A"] != votes["B"] else None,
                                  "correct": called and maj == T}
    tx, ty = cases["tx"]["true_story"], cases["ty"]["true_story"]
    if picks["tx"] is None or picks["ty"] is None:
        res["outcome"] = "can't tell"
    elif picks["tx"] == tx and picks["ty"] == ty:
        res["outcome"] = "correct flip"
    elif picks["tx"] == picks["ty"]:
        res["outcome"] = "no flip"
    else:
        res["outcome"] = "wrong flip"
    # majority-only flip (ignores the sign-test gate), for reference
    mt = {suf: res["cases"][cs["id"]]["majority"] for suf, cs in cases.items()}
    res["majority_flip_correct"] = mt["tx"] == tx and mt["ty"] == ty and res["cases"][cases["tx"]["id"]]["majority_correct"] is not None \
        and res["cases"][cases["ty"]["id"]]["majority_correct"] is not None
    return res


def summarize_vote(clips_by_pair, cases_by_pair, strategy, feature="full", mode="valid", alpha=0.1, k_max=None):
    per, seeds_total, abst_total = [], 0, 0
    for pid, by in clips_by_pair.items():
        cl = by.get(strategy, [])
        if not cl or pid not in cases_by_pair:
            continue
        r = vote_decision(cl, cases_by_pair[pid], feature, mode, alpha, k_max)
        r["pair_id"] = pid
        per.append(r)
        for c in r["cases"].values():
            seeds_total += r["seeds"]; abst_total += c["abstain"]
    n = len(per)
    k = sum(r["outcome"] == "correct flip" for r in per)
    cases = [c for r in per for c in r["cases"].values()]
    called = [c for c in cases if c["called"]]
    # agreement vs correctness (majority, ungated), bucketed
    buckets = {}
    for lo, hi in ((0.5, 0.6), (0.6, 0.8), (0.8, 1.01)):
        g = [c for c in cases if c["agreement"] is not None and lo <= c["agreement"] < hi and c["majority_correct"] is not None]
        buckets[f"{lo:.1f}-{min(hi, 1.0):.1f}"] = {"n": len(g), "majority_correct": sum(c["majority_correct"] for c in g)}
    return {"strategy": strategy, "arm": f"{strategy} vote (paired seeds, sign p<{alpha})", "feature": feature, "mode": mode,
            "pairs": n, "flips_correct": k, "wilson95": wilson(k, n),
            "cant_tell": sum(r["outcome"] == "can't tell" for r in per), "no_flip": sum(r["outcome"] == "no flip" for r in per),
            "wrong_flip": sum(r["outcome"] == "wrong flip" for r in per),
            "majority_flips_correct": sum(r["majority_flip_correct"] for r in per),
            "cases_called": len(called), "cases_called_correct": sum(c["correct"] for c in called), "cases": len(cases),
            "seed_abstain_rate": round(abst_total / seeds_total, 3) if seeds_total else None,
            "agreement_vs_correct": buckets, "per_pair": per}
