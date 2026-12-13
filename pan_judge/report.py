"""Experiment table for the PAN judge: docs/pan-judge.json (+ markdown table on stdout).

  python3 -m pan_judge.report [--root runs/physics_lab]

Rows per arm x split (dev / held-out). Primary rule (frozen 11:50): feature full, median, tracker-valid clips.
Secondary: feature disp. "pick" rows use the E2 physics filter (valid + contact + no teleport; never sees the
aftermath). "S2 sim-only control" applies the same rule to the S2 captions' own sim rest poses (zero clips).
"""
import argparse
import json
import os
from collections import defaultdict
from pathlib import Path

from pan_judge import score as SC

DOCS = Path(__file__).resolve().parent.parent / "docs"
ARMS = [("S0", "valid"), ("S1", "valid"), ("S1", "strict"), ("S1", "screen"), ("S1", "pick"), ("R3", "valid"),
        ("R3", "strict"), ("R3", "screen"), ("S2", "valid"), ("S2", "pick"),
        ("S4", "valid"), ("S1stop", "valid"), ("S1stop", "pick"), ("S5chain", "valid"), ("S5chain", "pick")]


def sim_control(root, pids):
    """{pid: {"S2sim": [clip-like dicts from spec sim_rest]}}"""
    out = defaultdict(lambda: defaultdict(list))
    for pid in pids:
        for L in "AB":
            f = Path(root) / pid / "S2" / f"{L}_s1" / "spec.json"
            if not f.exists():
                continue
            r = json.loads(f.read_text()).get("sim_rest")
            if r:
                out[pid]["S2sim"].append({"story": L, "valid": True, "both": True, "contact": True, "pick": True,
                                          "A": r["A"], "B": r["B"], "dir": str(f.parent)})
    return out


def abc_flips(cases, eps="3.0"):
    """Zero-clip reference: the physics lab's sim-only ABC (runs/physics_lab/abc.json) on the same pairs."""
    f = Path(os.environ.get("PJ_ABC", SC.ROOT / "runs" / "pan_judge" / "abc_all.json"))   # pan_judge.abc_all, current dataset, 300 draws per story
    if not f.exists() or not cases:
        return None
    lr = {r["case"]: r["lr"][eps] for r in json.loads(f.read_text())["rows"]}
    k = n = 0
    for pid, cs in cases.items():
        if any(c["id"] not in lr for c in cs.values()):
            continue  # abc.json predates the dataset rebuild: only pairs it covers count
        picks = []
        for c in cs.values():
            r = lr[c["id"]]
            picks.append(None if r["acc_A"] == r["acc_B"] else ("A" if r["acc_A"] > r["acc_B"] else "B"))
        n += 1
        k += picks == [cs["tx"]["true_story"], cs["ty"]["true_story"]]
    if not n:
        return None
    return {"arm": f"Sim-only ABC (eps {eps} m, no video)", "feature": "-", "clips": 0, "valid_pct": None, "contact_pct": None,
            "median_err_true_m": None, "median_err_false_m": None, "flips_correct": k, "pairs": n, "wilson95": SC.wilson(k, n),
            "cases_correct": None, "cases_called": None, "no_call": None, "no_flip": None, "wrong_flip": None, "strategies": []}


def best_clips(clips, cases, strat, mode):
    """Per held-out case: the true story's clip whose ending is nearest the aftermath (display only)."""
    out = {}
    for pid, by in clips.items():
        if pid not in cases:
            continue
        for cs in cases[pid].values():
            cand = [c for c in by.get(strat, []) if SC.clip_ok(c, mode) and c["story"] == cs["true_story"]]
            if cand:
                b = min(cand, key=lambda c: SC.d_full({k: c[k] for k in "AB"}, cs["rest"]))
                out[cs["id"]] = {"dir": b["dir"], "D": round(SC.d_full({k: b[k] for k in "AB"}, cs["rest"]), 2)}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.environ.get("PJ_LAB", str(SC.ROOT / "runs" / "physics_lab")))
    ap.add_argument("--out", default=str(DOCS / "pan-judge.json"))
    a = ap.parse_args()
    clips = SC.load_clips(a.root)
    cases = {}
    for pid in list(clips):
        try:
            cases[pid] = SC.load_pair_cases(pid)
        except (OSError, KeyError):
            pass
    # a (pair, strategy) group enters the table only when every clip it has asked for is resolved (scored or failed)
    partial = []
    for pid in list(clips):
        for strat in list(clips[pid]):
            for spec in Path(a.root, pid, strat).glob("*/spec.json"):
                if not (spec.parent / "ending.json").exists() and not json.loads(spec.read_text()).get("error"):
                    partial.append(f"{pid}/{strat}")
                    clips[pid].pop(strat)
                    break
    screened = {p: {s: v for s, v in by.items() if all(c.get("extras") is not None for c in v)} for p, by in clips.items()}
    sep = {p: c for p, c in cases.items() if c["tx"]["separable"]}
    incomplete = sorted(p for p in sep if any(not (d.parent / "ending.json").exists()
                                              and not json.loads((d.parent / "spec.json").read_text()).get("error")
                                              for d in Path(a.root, p, "S1").glob("*/output.mp4")))
    for p in incomplete:  # a pair enters the table only when every S1 clip it has is scored
        sep.pop(p)
    from pan_judge.fuse import CAL, DEV, HELD  # the fixed split (docs/pan-judge.md, 11:50 and 12:50)
    split = {p: ("dev" if p in DEV else "heldout" if p in HELD else "cal" if p in CAL else None) for p in sep}
    simc = sim_control(a.root, sep)
    rows = []
    for sp in ("dev", "cal", "heldout"):
        cl = {p: v for p, v in clips.items() if split.get(p) == sp}
        cs = {p: v for p, v in sep.items() if split.get(p) == sp}
        arms = ARMS + [("S2sim", "valid")]
        for strat, mode in arms:
            src = ({p: simc[p] for p in cl if p in simc} if strat == "S2sim" else
                   {p: screened[p] for p in cl} if mode == "screen" else cl)
            mn = 1 if strat == "S2sim" else 2
            for feat in ("full", "disp"):
                r = summarize_min(src, cs, strat, feat, mode, mn)
                if r["clips"]:
                    r.update(split=sp, arm=f"{strat} {mode}")
                    rows.append(r)
        for strat in ("S1", "S2"):  # E6 exploratory: seed-paired comparison
            r = SC.summarize(cl, cs, [strat], "full", "paired", "valid")
            if r["clips"]:
                r.update(split=sp, arm=f"{strat} valid seed-paired (E6)")
                rows.append(r)
    votes = {}
    for sp in ("dev", "cal", "heldout"):
        cl = {p: v for p, v in clips.items() if split.get(p) == sp}
        cs = {p: v for p, v in sep.items() if split.get(p) == sp}
        for strat, mode in (("S1", "valid"), ("S1", "strict"), ("S1", "screen"), ("R3", "valid"), ("R3", "strict"),
                            ("R3", "screen"), ("S2", "valid"), ("S1stop", "valid"), ("S5chain", "valid")):
            r = SC.summarize_vote({p: screened[p] for p in cl} if mode == "screen" else cl, cs, strat, mode=mode)
            if r["pairs"]:
                r["split"] = sp
                r["arm"] += f" [{mode}]"
                votes[f"{sp} {strat} {mode}"] = r
        abc = abc_flips(cs)
        if abc:
            abc["split"] = sp
            rows.append(abc)
    # robust ending extraction (pan_judge.robust_track) is not reported: on visual check its "rescued" seeds had
    # latched onto background blobs (awning, crosswalk) after the blue car really vanished.
    best = {s: best_clips({p: v for p, v in clips.items() if split.get(p) == "heldout"}, sep, s, "valid")
            for s in ("S1", "R3", "S2", "S1stop", "S5chain")}
    out = {"rows": rows, "vote": votes, "incomplete_pairs_left_out": incomplete, "partial_groups_left_out": partial, "best_clips_heldout": best, "excluded_non_separable": sorted(set(cases) - set(sep))}
    Path(a.out).write_text(json.dumps(out, indent=1, default=float))
    print("| Split | Arm | Feature | Clips | Valid % | Strict-valid % | Contact % | Med end err true / false (m) | Pair flips | Wilson 95% | Cases right | no call / no flip / wrong flip |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['split']} | {r['arm']} | {r['feature']} | {r['clips']} | {r['valid_pct']} | {r.get('strict_pct')} | {r['contact_pct']} | "
              f"{r['median_err_true_m']} / {r['median_err_false_m']} | {r['flips_correct']}/{r['pairs']} | "
              f"{r['wilson95'][0]}-{r['wilson95'][1]} | {r['cases_correct']}/{r['cases_called']} | "
              f"{r['no_call']} / {r['no_flip']} / {r['wrong_flip']} |")
    print_votes(votes)


def summarize_min(src, cs, strat, feat, mode, min_n):
    return SC.summarize(src, cs, [strat], feat, "median", mode, min_n)



def print_votes(votes):
    print()
    print("| Split | Arm | Pairs | Correct flips | Wilson 95% | can't tell / no flip / wrong | Majority-only flips | Cases called (right) | Seed abstain | Agreement vs majority right |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for key, r in votes.items():
        ag = ", ".join(f"{b}: {v['majority_correct']}/{v['n']}" for b, v in r["agreement_vs_correct"].items())
        print(f"| {r['split']} | {r['arm']} | {r['pairs']} | {r['flips_correct']} | {r['wilson95'][0]}-{r['wilson95'][1]} | "
              f"{r['cant_tell']} / {r['no_flip']} / {r['wrong_flip']} | {r['majority_flips_correct']}/{r['pairs']} | "
              f"{r['cases_called']} ({r['cases_called_correct']}) of {r['cases']} | {r['seed_abstain_rate']} | {ag} |")
    print()
    print("| Split | Arm | Pair | _tx true: votes A-B (abstain) p | _ty true: votes A-B (abstain) p | Outcome |")
    print("|---|---|---|---|---|---|")
    for key, r in votes.items():
        for pp in r["per_pair"]:
            cells = []
            for cid, c in sorted(pp["cases"].items()):
                cells.append(f"{c['true']}: {c['votes']['A']}-{c['votes']['B']} ({c['abstain']}) p={c['sign_p']}")
            print(f"| {r['split']} | {key.split(' ', 1)[1]} | {pp['pair_id']} | {cells[0]} | {cells[1]} | {pp['outcome']} |")


if __name__ == "__main__":
    main()
