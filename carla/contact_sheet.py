"""Contact sheet + manifest for the Seer dataset. Runs on the Mac after rsync.

  python3 carla/contact_sheet.py [CASES_DIR] [--per-sheet 4]

Writes <data>/manifest.csv, <data>/contact_sheet.png (all cases, small) and
<data>/contact_sheet_<k>.png (4 cases per sheet, readable). Each row: pre_crash | aftermath |
false_aftermath. Markers are truth.json poses projected back through pixel_to_ground (homography
check): circles = rest (true run) on aftermath, false_rest on false_aftermath, pre on pre_crash.
A marker sitting on its car means the homography is right.
"""
import csv
import json
import os
import sys

import cv2
import numpy as np

ROOT = "/Users/mns/developer/pan2-setup/data"
COL = {"A": (255, 120, 0), "B": (0, 140, 255)}  # BGR: A blue-ish, B orange


def g2p(p2g, x, y):
    H = np.linalg.inv(np.array(p2g))
    u = H @ np.array([x, y, 1.0])
    return int(round(u[0] / u[2])), int(round(u[1] / u[2]))


def tile(path, poses, p2g, label):
    im = cv2.imread(path)
    if im is None:
        im = np.zeros((704, 1248, 3), np.uint8)
    for L, p in poses.items():
        u, v = g2p(p2g, p["x"], p["y"])
        cv2.circle(im, (u, v), 14, COL[L], 3)
        cv2.putText(im, L, (u + 16, v), cv2.FONT_HERSHEY_SIMPLEX, 1.0, COL[L], 2)
    cv2.putText(im, label, (12, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (255, 255, 255), 3)
    return im


def row(d):
    m = json.load(open(f"{d}/meta.json")); t = json.load(open(f"{d}/truth.json"))
    p2g = t["pixel_to_ground"]
    lab = f"{m['case_id']} true={m['true_story']} sep={int(m['separable'])}"
    r = np.hstack([tile(f"{d}/pre_crash.png", t["pre"], p2g, lab),
                   tile(f"{d}/aftermath.png", t["rest"], p2g, "aftermath"),
                   tile(f"{d}/false_aftermath.png", t["false_rest"], p2g, "false_aftermath")])
    return m, t, r


def main():
    cases = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else f"{ROOT}/cases"
    per = int(sys.argv[sys.argv.index("--per-sheet") + 1]) if "--per-sheet" in sys.argv else 4
    data = os.path.dirname(cases.rstrip("/"))
    ids = sorted(x for x in os.listdir(cases) if os.path.exists(f"{cases}/{x}/truth.json"))
    rows, recs = [], []
    for cid in ids:
        m, t, r = row(f"{cases}/{cid}")
        rows.append(cv2.resize(r, (r.shape[1] // 3, r.shape[0] // 3)))
        recs.append(dict(case_id=cid, pair_id=m.get("pair_id"), split=m.get("split"), crash_type=m["crash_type"],
                         true_story=m["true_story"], separable=m["separable"], map=m["map"], junction=m["junction"],
                         runner=m.get("runner"), hit_t_s=t.get("hit_t_s"), impact_A=t["impact_side"]["A"],
                         impact_B=t["impact_side"]["B"], speed_A=t["speeds_mps"]["A"], speed_B=t["speeds_mps"]["B"],
                         shift_A=m.get("rest_shift_m", {}).get("A"), shift_B=m.get("rest_shift_m", {}).get("B")))
    with open(f"{data}/manifest.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(recs[0].keys()))
        w.writeheader(); w.writerows(recs)
    cv2.imwrite(f"{data}/contact_sheet.png", np.vstack(rows))
    for k in range(0, len(rows), per):
        cv2.imwrite(f"{data}/contact_sheet_{k // per}.png", np.vstack(rows[k:k + per]))
    print(f"{len(recs)} cases -> {data}/manifest.csv, contact_sheet*.png")


if __name__ == "__main__":
    main()
