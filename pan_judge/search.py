"""Ending-feature / story-bias-correction search for PAN alone. Rule chosen on dev + calibration only.

  python3 -m pan_judge.search            # tune: rank all rules on dev+cal, write docs/pan-judge-search.json
  python3 -m pan_judge.search --apply    # apply the frozen rule (FROZEN below) once to held-out

Data: overhead S1 and R3 (runs/physics_lab), oblique S1 (runs/pan_judge_oblique); complete (pair, arm) groups only.
Rule = feature x clip filter x statistic x debias. Per case, each story gets a score from its clips' distances to
that case's aftermath; lower wins; a tie or < 2 clips per story is no call.
Debias options:
  none     - score as is
  paired   - median over seeds of D_A(seed) - D_B(seed) (same seed for both stories cancels the seed effect)
  cf       - score_s(this aftermath) - score_s(the pair's other aftermath). The other aftermath is the 2D sim's ending
             for the other story, so this rule uses the sim counterfactual: it is PAN + sim, not PAN alone.
"""
import argparse
import itertools
import json
import math
import os
from pathlib import Path

import numpy as np

from pan_judge import score as SC
from pan_judge.fuse import CAL, DEV, HELD

R = Path("/Users/mns/developer/pan2-setup")
ARMS = [("overhead", "S1", R / "data/cases", R / "runs/physics_lab"),
        ("overhead", "R3", R / "data/cases", R / "runs/physics_lab"),
        ("oblique", "S1", R / "data/cases_oblique", R / "runs/pan_judge_oblique")]
FROZEN = ("dir", "strict", "mean", "none")      # primary, PAN alone: best non-counterfactual rule on dev+cal
FROZEN_CF = ("full", "strict", "median", "cf")  # secondary, PAN + sim counterfactual: best rule overall on dev+cal


def d_dir(e, t, pre):
    """Direction of each car's move from the pre-crash pose: 1 - cos(angle) per car (moves under 1 m count as 0 m/s)."""
    s = 0.0
    for k in "AB":
        ve = np.array([e[k]["x"] - pre[k]["x"], e[k]["y"] - pre[k]["y"]])
        vt = np.array([t[k]["x"] - pre[k]["x"], t[k]["y"] - pre[k]["y"]])
        ne, nt = np.linalg.norm(ve), np.linalg.norm(vt)
        s += 1.0 if ne < 1 or nt < 1 else 1 - float(ve @ vt) / (ne * nt)
    return s


FEATS = {"full": lambda e, t, p: SC.d_full(e, t), "pos": lambda e, t, p: SC.d_pos(e, t),
         "head": lambda e, t, p: SC.d_head(e, t), "rel": lambda e, t, p: SC.d_rel(e, t),
         "mid": lambda e, t, p: SC.d_mid(e, t), "disp": lambda e, t, p: SC.d_disp(e, t, p), "dir": d_dir}
MODES = ["valid", "strict"]
STATS = ["median", "mean", "k0.5", "k1", "k2", "k4"]   # kN: mean kernel weight exp(-D / (N * median D over all clips))
DEBIAS = ["none", "paired", "cf"]


def complete(lab, pid, strat):
    return all((s.parent / "ending.json").exists() or json.loads(s.read_text()).get("error")
               for s in Path(lab, pid, strat).glob("*/spec.json"))


def groups(split_pairs):
    out = []
    for view, strat, cdir, lab in ARMS:
        clips = SC.load_clips(str(lab), strategies=[strat])
        for pid in split_pairs:
            cl = clips.get(pid, {}).get(strat, [])
            if not cl or not complete(lab, pid, strat):
                continue
            try:
                cases = SC.load_pair_cases(pid, str(cdir))
            except (OSError, KeyError):
                continue
            if not cases["tx"].get("separable", True):
                continue
            out.append({"arm": f"{view} {strat}", "pid": pid, "clips": cl, "cases": cases})
    return out


def sim_groups(split_pairs, k=8):
    """Zero-PAN control: same groups, but each story's 'clips' are k draws of the 2D sim from the story text
    (physics/abc.py run_story; story priors only, never the aftermath). Draw i of A and of B share the index as 'seed'."""
    from pan_judge import paths
    from physics import abc as story_abc
    from physics import cases as PCS
    out = []
    for view, cdir in (("overhead", R / "data/cases"), ("oblique", R / "data/cases_oblique")):
        os.environ["PJ_CASES"] = str(cdir)
        paths.apply()
        for pid in split_pairs:
            try:
                cases = SC.load_pair_cases(pid, str(cdir))
                c = PCS.load_case(f"{pid}_tx")
            except (OSError, KeyError, FileNotFoundError):
                continue
            if not cases["tx"].get("separable", True):
                continue
            cl = []
            for L in "AB":
                for i, d in enumerate(story_abc.run_story(c, L, n=k, seed=1)):
                    cl.append({"story": L, "seed": i + 1, "valid": True, "strict": True, "both": True, "contact": d["contact"],
                               "pick": True, "A": d["rest"]["A"], "B": d["rest"]["B"]})
            out.append({"arm": f"{view} sim-control", "pid": pid, "clips": cl, "cases": cases})
    return out


def stat(ds, how, scale):
    ds = np.asarray(ds)
    if how == "median":
        return float(np.median(ds))
    if how == "mean":
        return float(np.mean(ds))
    h = float(how[1:]) * scale
    return -float(np.mean(np.exp(-ds / h)))


def decide_group(g, feat, mode, how, deb):
    use = [c for c in g["clips"] if SC.clip_ok(c, mode)]
    by = {s: [c for c in use if c["story"] == s] for s in "AB"}
    if min(len(v) for v in by.values()) < 2:
        return {cs["id"]: None for cs in g["cases"].values()}
    f = FEATS[feat]
    D = {}
    for suf, cs in g["cases"].items():
        D[suf] = {s: {c["seed"]: f({k: c[k] for k in "AB"}, cs["rest"], cs["pre"]) for c in by[s]} for s in "AB"}
    out = {}
    for suf, cs in g["cases"].items():
        other = "ty" if suf == "tx" else "tx"
        allv = [v for s in "AB" for v in D[suf][s].values()]
        scale = max(1e-6, float(np.median(allv)))
        if deb == "paired":
            common = sorted(set(D[suf]["A"]) & set(D[suf]["B"]))
            if len(common) < 2:
                out[cs["id"]] = None
                continue
            if how in ("median", "mean"):
                diffs = [D[suf]["A"][k] - D[suf]["B"][k] for k in common]
            else:
                h = float(how[1:]) * scale
                diffs = [math.exp(-D[suf]["B"][k] / h) - math.exp(-D[suf]["A"][k] / h) for k in common]
            m = float(np.median(diffs)) if how == "median" else float(np.mean(diffs))
            sc = {"A": m, "B": -m}
        else:
            sc = {s: stat(list(D[suf][s].values()), how, scale) for s in "AB"}
            if deb == "cf":
                oscale = max(1e-6, float(np.median([v for s in "AB" for v in D[other][s].values()])))
                sc = {s: sc[s] - stat(list(D[other][s].values()), how, oscale) for s in "AB"}
        out[cs["id"]] = None if sc["A"] == sc["B"] else min(sc, key=sc.get)
    return out


def evaluate(gs, rule):
    feat, mode, how, deb = rule
    res = {"pairs": 0, "flips": 0, "wrong_flips": 0, "no_flip": 0, "no_call": 0, "cases_right": 0, "cases_called": 0, "by_arm": {}}
    for g in gs:
        d = decide_group(g, feat, mode, how, deb)
        a = res["by_arm"].setdefault(g["arm"], {"pairs": 0, "flips": 0, "wrong_flips": 0, "cases_right": 0, "cases_called": 0})
        picks = {}
        for suf, cs in g["cases"].items():
            p = d[cs["id"]]
            picks[suf] = p
            if p:
                res["cases_called"] += 1; a["cases_called"] += 1
                if p == cs["true_story"]:
                    res["cases_right"] += 1; a["cases_right"] += 1
        res["pairs"] += 1; a["pairs"] += 1
        tx, ty = g["cases"]["tx"]["true_story"], g["cases"]["ty"]["true_story"]
        if None in picks.values():
            res["no_call"] += 1
        elif picks["tx"] == tx and picks["ty"] == ty:
            res["flips"] += 1; a["flips"] += 1
        elif picks["tx"] == picks["ty"]:
            res["no_flip"] += 1
        else:
            res["wrong_flips"] += 1; a["wrong_flips"] += 1
    res["wilson95"] = SC.wilson(res["flips"], res["pairs"])
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "docs" / "pan-judge-search.json"))
    a = ap.parse_args()
    if a.apply:
        assert FROZEN, "freeze a rule first"
        gs = groups(HELD)
        ctl = sim_groups(HELD)
        rows = {}
        for rule in [tuple(FROZEN), tuple(FROZEN_CF), ("full", "valid", "median", "none")]:
            rows[" / ".join(rule)] = evaluate(gs, rule)
            rows[" / ".join(rule) + " [zero-PAN sim control, K=8]"] = evaluate(ctl, rule)
        p = Path(a.out).with_name("pan-judge-search-heldout.json")
        p.write_text(json.dumps(rows, indent=1, default=float))
        for k, v in rows.items():
            print(k, {x: v[x] for x in ("pairs", "flips", "wrong_flips", "no_flip", "no_call", "cases_right", "cases_called", "wilson95")})
            for arm, b in v["by_arm"].items():
                print("   ", arm, b)
        return
    gs = groups(DEV + CAL)
    print("tune groups", len(gs), {arm: sum(g["arm"] == arm for g in gs) for arm in {g["arm"] for g in gs}})
    res = []
    for rule in itertools.product(FEATS, MODES, STATS, DEBIAS):
        r = evaluate(gs, rule)
        res.append((rule, r))
    key = lambda x: (x[1]["flips"] - 2 * x[1]["wrong_flips"], x[1]["cases_right"] - (x[1]["cases_called"] - x[1]["cases_right"]))
    res.sort(key=key, reverse=True)
    for rule, r in res[:15]:
        print(" / ".join(rule), {x: r[x] for x in ("pairs", "flips", "wrong_flips", "no_flip", "no_call", "cases_right", "cases_called")},
              {k: f"{v['flips']}/{v['pairs']}" for k, v in r["by_arm"].items()})
    base = [r for rule, r in res if rule == ("full", "valid", "median", "none")][0]
    print("baseline full/valid/median/none", {x: base[x] for x in ("pairs", "flips", "wrong_flips", "no_flip", "cases_right", "cases_called")})
    nocf = [(rule, r) for rule, r in res if rule[3] != "cf"]
    print("best without the sim counterfactual:", " / ".join(nocf[0][0]), {x: nocf[0][1][x] for x in ("pairs", "flips", "wrong_flips", "cases_right", "cases_called")})
    Path(a.out).write_text(json.dumps([{"rule": rule, **r} for rule, r in res], indent=1, default=float))


if __name__ == "__main__":
    main()
