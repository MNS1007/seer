"""Sim-only ABC on every case (physics/abc.py: story-text priors, never the aftermath except as the observation).

  PJ_CASES=<cases dir> python3 -m pan_judge.abc_all --n 300 --workers 28 --out <json>
Rows: case, pair, split, true_story, acc_A/acc_B per eps (1.5 / 3 / 5 m). log LR_sim = log((acc_A + 1) / (acc_B + 1)).
"""
import argparse
import json
from concurrent.futures import ProcessPoolExecutor


def one(args):
    cid, n = args
    from pan_judge import paths
    paths.apply()
    from physics import abc as story_abc
    from physics.cases import load_case
    c = load_case(cid)
    out, _, _ = story_abc.abc_case(c, n=n)
    m = c["meta"]
    return {"case": cid, "pair_id": m.get("pair_id"), "true_story": m["true_story"], "separable": m.get("separable"),
            "crash_type": m["crash_type"], "lr": out["lr"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    from pan_judge import paths
    paths.apply()
    from physics.cases import list_cases
    with ProcessPoolExecutor(a.workers) as ex:
        rows = list(ex.map(one, [(c, a.n) for c in list_cases()]))
    json.dump({"n_per_story": a.n, "rows": rows}, open(a.out, "w"), indent=1)
    print(len(rows), "cases")


if __name__ == "__main__":
    main()
