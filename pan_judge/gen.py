"""Generate PAN clips for the judge experiments with physics.run_lab's cached clip runner and layout.

  python3 -m pan_judge.gen --pairs P1 P2 ... --strategies S1 --k 6 [--budget 680] [--workers 3]

Clips land in runs/physics_lab/<pair>/<strategy>/<story>_s<seed>/ so seeds already generated are reused.
"""
import argparse

from physics import run_lab as RL


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", nargs="+", required=True)
    ap.add_argument("--strategies", nargs="+", default=["S1"])
    ap.add_argument("--k", type=int, default=6)
    ap.add_argument("--budget", type=int, default=680, help="cap on total submitted clips under runs/physics_lab")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    RL.BUDGET = a.budget
    RL.cmd_gen(a)


if __name__ == "__main__":
    main()
