"""Track-by-association ending extraction that ignores extra cars PAN adds. REJECTED, kept for the record.

Result (12:30): it turned 10 of 12 invalid seeds on the first dev pair valid, but on visual check of the rescued
endings the blue car had really vanished and the growing gate latched onto background blobs (a shop awning, a
crosswalk). Invalidations in these clips come from vanished/recoloured cars, not from extra cars stealing the match.

  python3 -m pan_judge.robust_track [--root runs/physics_lab] [--workers 4] [--only-invalid]

physics.track already picks, per frame, the same-colour car-sized blob nearest the car's previous pose and ignores
others, but with a fixed 6 m gate: once our car is lost (merged blob at contact, brief occlusion, an extra car of the
same colour nearby), it can never be re-acquired if it moved more than 6 m meanwhile, and the seed is invalidated as
"not visible at the end". Here the gate grows with the time the car has been missing (6 m + 15 m/s x gap); the two
cars never compete for a blob because they are matched by colour (blue / red). Extra blobs are still ignored. Writes track_robust.json + ending_robust.json next to the clip (same format).
"""
import argparse
import json
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

GATE_M, GROW_MPS = 6.0, 15.0


def track_robust(frames, Hm, start, fps):
    from physics import track as T
    ignore = T.static_mask(frames[0], Hm, start)
    prev = {k: (start or {}).get(k) for k in "AB"}
    miss = {k: 0 for k in "AB"}
    out = []
    for i, f in enumerate(frames):
        row = {"t": round(i / fps, 4), "dupes": {}}
        for k in "AB":
            gate = GATE_M + GROW_MPS * miss[k] / fps
            b, n = T.detect(f, Hm, k, ignore[k], prev[k], gate_m=gate)
            row["dupes"][k] = n
            if b:
                ref = prev[k]["yaw"] if prev[k] else None
                if prev[k] and math.hypot(b["x"] - prev[k]["x"], b["y"] - prev[k]["y"]) > 0.3 and i > 0:
                    mv = math.degrees(math.atan2(b["y"] - prev[k]["y"], b["x"] - prev[k]["x"]))
                    ref = ref if ref is not None else mv
                b = T._fix_heading(b, ref)
                prev[k] = b
                miss[k] = 0
            else:
                miss[k] += 1
            row[k] = b
        out.append(row)
    return {"frames": out, "fps": fps, "n": len(out)}


def one(d):
    import cv2
    cv2.setNumThreads(1)
    from pan_judge import paths
    from pan_judge.score_clips import LazyFrames
    from physics import run_lab as RL
    from physics import track as T
    paths.apply()
    d = Path(d)
    try:
        spec = json.loads((d / "spec.json").read_text())
        case = RL.load_case(spec.get("start_case") or sorted(RL.pairs()[d.parts[-3]])[0])
        start = case["truth"]["pre"]
        if (d / "chain.json").exists():
            start = json.loads((d / "chain.json").read_text())["poses"]
        fr = LazyFrames(d / "output.mp4")
        tr = track_robust(fr, case["truth"]["pixel_to_ground"], start, fr.fps)
        end = T.ending(tr)
        old = json.loads((d / "ending.json").read_text())
        new = dict(old, ending=end)
        (d / "track_robust.json").write_text(json.dumps(tr))
        (d / "ending_robust.json").write_text(json.dumps(new, indent=1))
        return str(d), old["ending"]["valid"], end["valid"], None
    except Exception as ex:
        return str(d), None, None, repr(ex)[:200]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="/Users/mns/developer/pan2-setup/runs/physics_lab")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--only-invalid", action="store_true")
    a = ap.parse_args()
    jobs = []
    for f in sorted(Path(a.root).glob("*/*/*/ending.json")):
        if "round" in f.parent.name or (f.parent / "ending_robust.json").exists():
            continue
        if a.only_invalid and json.loads(f.read_text())["ending"]["valid"]:
            continue
        jobs.append(str(f.parent))
    with ProcessPoolExecutor(a.workers) as ex:
        for d, v0, v1, err in ex.map(one, jobs):
            print(Path(d).relative_to(a.root), v0, "->", v1, err or "", flush=True)


if __name__ == "__main__":
    main()
