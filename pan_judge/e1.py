"""E1: relative scoring of the existing physics-lab clips (no new clips).

  python3 -m pan_judge.e1 [--root /Users/mns/developer/pan2-setup/runs/physics_lab]
"""
import argparse
import json
from pathlib import Path

from pan_judge import score as SC

DOCS = Path(__file__).resolve().parent.parent / "docs"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(SC.ROOT / "runs" / "physics_lab"))
    ap.add_argument("--out", default=str(DOCS / "pan-judge-e1.json"))
    a = ap.parse_args()
    clips = SC.load_clips(a.root)
    cases = {pid: SC.load_pair_cases(pid) for pid in clips}
    rows = []
    groups = [["S0"], ["S1"], ["S2"], ["S3"], ["S4"], ["S1", "S2"], ["S0", "S1", "S2", "S4"]]
    for strats in groups:
        for mode in ("valid", "both", "valid_contact"):
            for feat in SC.FEATURES:
                for agg in ("median", "mean", "min"):
                    r = SC.summarize(clips, cases, strats, feat, agg, mode)
                    if r["clips"]:
                        rows.append(r)
    for r in rows:
        if r["agg"] == "median" or r["feature"] == "full":
            print(f"{'+'.join(r['strategies']):12s} {r['mode']:13s} {r['feature']:5s} {r['agg']:6s} clips={r['clips']:3d} "
                  f"flips {r['flips_correct']}/{r['pairs']} (nocall {r['no_call']} noflip {r['no_flip']} wrong {r['wrong_flip']}) "
                  f"cases {r['cases_correct']}/{r['cases_called']} err T/F {r['median_err_true_m']}/{r['median_err_false_m']}")
    Path(a.out).write_text(json.dumps(rows, indent=1, default=float))


if __name__ == "__main__":
    main()
