"""Generate PAN clips for the judge experiments with physics.run_lab's cached clip runner and layout.

  python3 -m pan_judge.gen --pairs P1 P2 ... --strategies S1 --k 6 [--budget 680] [--workers 3]

Clips land in runs/physics_lab/<pair>/<strategy>/<story>_s<seed>/ so seeds already generated are reused.
"""
import argparse
import json
from pathlib import Path

from pan_judge import captions as PC
from pan_judge import paths
from physics import run_lab as RL

_orig_build = RL.build_caption


def build_caption(case, strat, letter):
    if strat in PC.BUILDERS:
        c, s = PC.BUILDERS[strat](case, letter)
        return c, s, {"lint": True, "outcome_caption": False}
    return _orig_build(case, strat, letter)


RL.build_caption = build_caption


def check_start_frames(pairs):
    """Refuse to reuse clips made from a different start frame (a re-rendered case keeps its pair id)."""
    import hashlib
    P = RL.pairs()
    for pid in pairs:
        f = Path(RL.LAB) / pid / "start.json"
        if not f.exists():
            continue
        cur = hashlib.sha256(Path(RL.load_case(sorted(P[pid])[0])["pre_crash"]).read_bytes()).hexdigest()
        if json.loads(f.read_text())["sha256"] != cur:
            raise SystemExit(f"{pid}: start frame changed since its clips were made; move {f.parent} aside first")


def requeue(lab):
    """Drop spec.json of clips refused at create time with quota_exceeded (429, never started, not charged),
    so the next run submits them again. Any other error stays (it may already count)."""
    n = 0
    for f in Path(lab).glob("*/*/*/spec.json"):
        j = json.loads(f.read_text())
        if "quota_exceeded" in (j.get("error") or "") and not j.get("gen_id"):
            f.unlink(); n += 1
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", nargs="+", required=True)
    ap.add_argument("--strategies", nargs="+", default=["S1"])
    ap.add_argument("--k", type=int, default=6)
    ap.add_argument("--budget", type=int, default=680, help="cap on total submitted clips under runs/physics_lab")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--workers", type=int, default=3, help="parallel Reactor sessions (account limit is 5 in total)")
    a = ap.parse_args()
    from concurrent.futures import ThreadPoolExecutor
    RL.ThreadPoolExecutor = lambda max_workers=3: ThreadPoolExecutor(max_workers=a.workers)
    paths.apply()
    RL.log(f"requeued {requeue(RL.LAB)} quota-refused clips")
    RL.BUDGET = a.budget
    check_start_frames(a.pairs)
    RL.cmd_gen(a)


if __name__ == "__main__":
    main()
