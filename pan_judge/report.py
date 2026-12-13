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
ARMS = [("S0", "valid"), ("S1", "valid"), ("S1", "pick"), ("S2", "valid"), ("S2", "pick"),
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
    sep = {p: c for p, c in cases.items() if c["tx"]["separable"]}
    split = {p: c["tx"]["split"] for p, c in sep.items()}
    simc = sim_control(a.root, sep)
    rows = []
    for sp in ("dev", "heldout"):
        cl = {p: v for p, v in clips.items() if split.get(p) == sp}
        cs = {p: v for p, v in sep.items() if split.get(p) == sp}
        arms = ARMS + [("S2sim", "valid")]
        for strat, mode in arms:
            src = {p: simc[p] for p in cl if p in simc} if strat == "S2sim" else cl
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
    for sp in ("dev", "heldout"):
        cl = {p: v for p, v in clips.items() if split.get(p) == sp}
        cs = {p: v for p, v in sep.items() if split.get(p) == sp}
        for strat in ("S1", "S2", "S1stop"):
            r = SC.summarize_vote(cl, cs, strat)
            if r["pairs"]:
                r["split"] = sp
                votes[f"{sp} {strat}"] = r
    # robust ending extraction (track-by-association, re-acquire lost cars): S1 vote + median-D, both splits
    rclips = SC.load_clips(a.root, robust=True)
    for sp in ("dev", "heldout"):
        cl = {p: v for p, v in rclips.items() if split.get(p) == sp}
        cs = {p: v for p, v in sep.items() if split.get(p) == sp}
        r = SC.summarize_vote(cl, cs, "S1")
        if r["pairs"]:
            r["split"] = sp
            r["arm"] += " [robust tracker]"
            votes[f"{sp} S1 robust"] = r
        r = SC.summarize(cl, cs, ["S1"], "full", "median", "valid")
        if r["clips"]:
            r.update(split=sp, arm="S1 valid [robust tracker]")
            rows.append(r)
    best = {s: best_clips({p: v for p, v in clips.items() if split.get(p) == "heldout"}, sep, s, "valid")
            for s in ("S1", "S2", "S1stop", "S5chain")}
    out = {"rows": rows, "vote": votes, "best_clips_heldout": best, "excluded_non_separable": sorted(set(cases) - set(sep))}
    Path(a.out).write_text(json.dumps(out, indent=1, default=float))
    print("| Split | Arm | Feature | Clips | Valid % | Contact % | Med end err true / false (m) | Pair flips | Wilson 95% | Cases right | no call / no flip / wrong flip |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['split']} | {r['arm']} | {r['feature']} | {r['clips']} | {r['valid_pct']} | {r['contact_pct']} | "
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
