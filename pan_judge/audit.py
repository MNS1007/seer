"""PAN as auditor of the physics verdict (no new clips).

  python3 -m pan_judge.audit [--out docs/pan-judge-audit.json]

Physics verdict = sim ABC at eps 3 m, t = 0 (the tuned physics arm). Seer issues it only when PAN's per-case call
agrees; PAN disagrees -> flag for human review; PAN has no call -> (a) accept physics or (b) flag.
PAN rules: median-D (feature full, tracker-valid, >= 2 clips per story) and paired-seed vote (sign p < 0.1).
Rule chosen on dev + calibration only; held-out reported with it. Also reports whether PAN's per-case margin
(vote share, median-D gap) differs between physics-right and physics-wrong cases.
"""
import argparse
import json
import math
import os
from pathlib import Path

from pan_judge import score as SC
from pan_judge.fuse import CAL, DEV, HELD

R = Path("/Users/mns/developer/pan2-setup")
VIEWS = {  # view -> (cases dir, lab, abc file, strategies)
    "overhead": (R / "data/cases", R / "runs/physics_lab", R / "runs/pan_judge/abc_all.json", ["S1", "R3"]),
    "oblique": (R / "data/cases_oblique", R / "runs/pan_judge_oblique", R / "runs/pan_judge/abc_oblique.json", ["S1"]),
}
EPS = "3.0"


def complete(lab, pid, strat):
    for spec in Path(lab, pid, strat).glob("*/spec.json"):
        if not (spec.parent / "ending.json").exists() and not json.loads(spec.read_text()).get("error"):
            return False
    return True


def case_rows(view):
    cdir, lab, abcf, strats = VIEWS[view]
    os.environ["PJ_CASES"] = str(cdir)
    abc = {r["case"]: r["lr"][EPS] for r in json.loads(abcf.read_text())["rows"]}
    clips = SC.load_clips(str(lab), strategies=strats)
    rows = []
    for split, pairs in (("dev", DEV), ("cal", CAL), ("heldout", HELD)):
        for pid in pairs:
            try:
                cases = SC.load_pair_cases(pid, str(cdir))
            except (OSError, KeyError, TypeError):
                try:
                    cases = SC.load_pair_cases(pid)
                except (OSError, KeyError):
                    continue
            if not cases["tx"].get("separable", True):
                continue
            pan = {}
            for st in strats:
                cl = clips.get(pid, {}).get(st, [])
                if not cl or not complete(lab, pid, st):
                    continue
                md = SC.pair_decision(cl, cases, "full", "median", "valid")
                vd = SC.vote_decision(cl, cases, "full", "valid")
                pan[st] = (md, vd)
            for suf, cs in cases.items():
                r = abc.get(cs["id"])
                if r is None:
                    continue
                llr = math.log((r["acc_A"] + 1) / (r["acc_B"] + 1))
                row = {"view": view, "split": split, "case": cs["id"], "true": cs["true_story"],
                       "physics": "A" if llr > 0 else "B" if llr < 0 else None, "llr_sim": round(llr, 2), "pan": {}}
                for st, (md, vd) in pan.items():
                    m = md["cases"].get(cs["id"])
                    v = vd["cases"][cs["id"]]
                    vs = v["votes"]["A"] + v["votes"]["B"]
                    row["pan"][f"{st} median-D"] = {"call": m["pick"] if m else None,
                                                    "margin": round(abs(m["score"]["A"] - m["score"]["B"]), 2) if m else None}
                    row["pan"][f"{st} vote"] = {"call": v["majority"] if v["called"] else None,
                                                "margin": round(max(v["votes"].values()) / vs, 2) if vs else None,
                                                "votes": v["votes"]}
                rows.append(row)
    return rows


def audit(rows, rule, nocall):
    n = len(rows)
    out = {"n": n, "decided": 0, "right": 0, "wrong": 0, "phys_errors": 0, "errors_caught": 0, "correct_flagged": 0,
           "pan_coverage": 0}
    for r in rows:
        ph, t = r["physics"], r["true"]
        p = r["pan"].get(rule, {}).get("call")
        out["pan_coverage"] += p is not None
        if ph is not None and ph != t:
            out["phys_errors"] += 1
        issue = ph is not None and ((p is not None and p == ph) or (p is None and nocall == "accept"))
        if issue:
            out["decided"] += 1
            out["right" if ph == t else "wrong"] += 1
        elif ph is not None:
            if ph != t:
                out["errors_caught"] += 1
            else:
                out["correct_flagged"] += 1
    out["decided_pct"] = round(100 * out["decided"] / n, 1) if n else None
    out["acc_decided"] = round(out["right"] / out["decided"], 3) if out["decided"] else None
    out["wrong_rate_all"] = round(out["wrong"] / n, 3) if n else None
    return out


def physics_only(rows):
    d = [r for r in rows if r["physics"]]
    w = sum(r["physics"] != r["true"] for r in d)
    return {"n": len(rows), "decided": len(d), "decided_pct": round(100 * len(d) / len(rows), 1) if rows else None,
            "acc_decided": round((len(d) - w) / len(d), 3) if d else None, "wrong": w,
            "wrong_rate_all": round(w / len(rows), 3) if rows else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "docs" / "pan-judge-audit.json"))
    a = ap.parse_args()
    res = {"physics": f"sim ABC eps {EPS}, t 0", "views": {}}
    for view in VIEWS:
        rows = case_rows(view)
        tune = [r for r in rows if r["split"] in ("dev", "cal")]
        held = [r for r in rows if r["split"] == "heldout"]
        rules = sorted({k for r in rows for k in r["pan"]})
        V = {"physics_only": {"tune": physics_only(tune), "heldout": physics_only(held)}, "rules": {}}
        for rule in rules:
            for nc in ("accept", "flag"):
                # a rule is only scored on the cases whose pair has that PAN arm (others: no call)
                V["rules"][f"{rule} / no-call {nc}"] = {"tune": audit(tune, rule, nc), "heldout": audit(held, rule, nc)}
        # choose on dev+cal: fewest wrong verdicts, then most decided
        best = max(V["rules"], key=lambda k: (-V["rules"][k]["tune"]["wrong"], V["rules"][k]["tune"]["decided"]))
        V["chosen_on_tune"] = best
        # margin: does PAN's confidence differ when physics is right vs wrong?
        marg = {}
        for rule in rules:
            ok = [r["pan"][rule]["margin"] for r in rows if rule in r["pan"] and r["physics"] == r["true"] and r["pan"][rule]["margin"] is not None]
            bad = [(r["case"], r["pan"][rule]["margin"], r["pan"][rule]["call"]) for r in rows if rule in r["pan"] and r["physics"] and r["physics"] != r["true"]]
            ok.sort()
            marg[rule] = {"physics_right_n": len(ok), "physics_right_margin_median": ok[len(ok) // 2] if ok else None,
                          "physics_right_margin_range": [ok[0], ok[-1]] if ok else None, "physics_wrong_cases": bad}
        V["margin"] = marg
        V["rows"] = rows
        res["views"][view] = V
        print(f"\n## {view}: tune {len(tune)} cases ({physics_only(tune)['wrong']} physics errors), "
              f"held-out {len(held)} cases ({physics_only(held)['wrong']} physics errors); chosen on tune: {best}")
        print("| Rule | Split | Decided | Acc. on decided | Wrong (rate over all) | Physics errors caught | Correct calls flagged |")
        print("|---|---|---|---|---|---|---|")
        for sp in ("tune", "heldout"):
            p = V["physics_only"][sp]
            print(f"| physics only | {sp} | {p['decided']}/{p['n']} ({p['decided_pct']}%) | {p['acc_decided']} | {p['wrong']} ({p['wrong_rate_all']}) | - | - |")
        for k, v in V["rules"].items():
            for sp in ("tune", "heldout"):
                x = v[sp]
                print(f"| {k}{' (chosen)' if k == best else ''} | {sp} | {x['decided']}/{x['n']} ({x['decided_pct']}%) | {x['acc_decided']} | "
                      f"{x['wrong']} ({x['wrong_rate_all']}) | {x['errors_caught']}/{x['phys_errors']} | {x['correct_flagged']} |")
        for rule, m in marg.items():
            print(f"margin {rule}: physics-right n={m['physics_right_n']} median {m['physics_right_margin_median']} range {m['physics_right_margin_range']}; physics-wrong {m['physics_wrong_cases']}")
    Path(a.out).write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
