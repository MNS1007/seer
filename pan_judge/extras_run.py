"""Extra-car screen for judge clips with the prompt lab's video-model check (pan_prompts.extras.watch).

  python3 -m pan_judge.extras_run --root <runs dir> [--strategies O1 S1 R3] [--workers 6]
Writes extras.json next to each clip. Clip mode "screen" (pan_judge.score) = tracker-valid and the video model saw no
extra vehicle and both cars stayed one car of the same colour. Aftermath-blind; applied identically to both stories.
"""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pan_prompts import extras as X


def one(d):
    f = d / "extras.json"
    if f.exists():
        return d, "cached"
    try:
        r = X.watch(d / "output.mp4")
        f.write_text(json.dumps(r, indent=1))
        return d, r.get("extra_vehicles")
    except Exception as e:
        return d, f"error {str(e)[:120]}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--strategies", nargs="+", default=["S1", "R3"])
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    dirs = sorted(p.parent for s in a.strategies for p in Path(a.root).glob(f"*/{s}/*/output.mp4")
                  if "rewrite_status" in json.loads((p.parent / "spec.json").read_text()))  # download finished
    with ThreadPoolExecutor(a.workers) as ex:
        for d, r in ex.map(one, dirs):
            if r != "cached":
                print(d.relative_to(a.root), r, flush=True)


if __name__ == "__main__":
    main()
