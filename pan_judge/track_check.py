"""Tracker check for a case set: track pre_crash.png and aftermath.png, compare with truth (metres, degrees).

  python3 -m pan_judge.track_check [/Users/mns/developer/pan2-setup/data/cases_oblique]
Gate for E3: report oblique flip numbers only if the median aftermath error is under 1.5 m.
"""
import json
import math
import sys
from pathlib import Path

import numpy as np

from physics import track as T


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "/Users/mns/developer/pan2-setup/data/cases_oblique")
    errs = []
    for d in sorted(p for p in root.iterdir() if (p / "truth.json").exists()):
        t = json.loads((d / "truth.json").read_text())
        Hm = t["pixel_to_ground"]
        row = [d.name]
        for img, key in (("pre_crash.png", "pre"), ("aftermath.png", "rest")):
            tr = T.track_image(d / img, Hm, start=t["pre"])
            for k in "AB":
                b = tr.get(k)
                if b is None:
                    row.append(f"{key}{k}=miss"); errs.append((key, 99.0)); continue
                e = math.hypot(b["x"] - t[key][k]["x"], b["y"] - t[key][k]["y"])
                errs.append((key, e)); row.append(f"{key}{k}={e:.2f}m")
        print(" ".join(row))
    for key in ("pre", "rest"):
        v = [e for k, e in errs if k == key]
        if v:
            print(key, "median err m", round(float(np.median(v)), 2), "max", round(max(v), 2), "n", len(v))


if __name__ == "__main__":
    main()
