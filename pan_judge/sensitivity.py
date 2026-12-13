"""Does the story text move PAN's endings more than the seed does?

  python3 -m pan_judge.sensitivity [--strategies S1 S2]

For clips with both cars tracked: same seed, different story (A_s vs B_s) vs same story, different seed.
Distance = mean over the two cars of end-position difference (m). Ratio < 1 means the seed dominates the story.
"""
import argparse
import itertools
import json
import math

import numpy as np

from pan_judge import score as SC


def dist(a, b):
    return float(np.mean([math.hypot(a[k]["x"] - b[k]["x"], a[k]["y"] - b[k]["y"]) for k in "AB"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(SC.ROOT / "runs" / "physics_lab"))
    ap.add_argument("--strategies", nargs="+", default=["S1", "S2", "S1stop", "S5chain"])
    a = ap.parse_args()
    clips = SC.load_clips(a.root)
    out = {}
    for strat in a.strategies:
        cross, within, same_pix = [], [], 0
        for pid, by in clips.items():
            cl = [c for c in by.get(strat, []) if c["both"]]
            s = {(c["story"], c["seed"]): c for c in cl}
            for (L, seed), c in s.items():
                if L == "A" and ("B", seed) in s:
                    d = dist(c, s[("B", seed)])
                    cross.append(d); same_pix += d < 1.0
            for L in "AB":
                g = [c for c in cl if c["story"] == L]
                within += [dist(x, y) for x, y in itertools.combinations(g, 2)]
        if cross and within:
            out[strat] = {"same_seed_cross_story_m": round(float(np.median(cross)), 2),
                          "same_story_cross_seed_m": round(float(np.median(within)), 2),
                          "n_seed_pairs": len(cross), "seed_pairs_within_1m": same_pix,
                          "ratio": round(float(np.median(cross) / np.median(within)), 2)}
            print(strat, out[strat])
    print(json.dumps(out))


if __name__ == "__main__":
    main()
