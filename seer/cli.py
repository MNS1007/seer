"""Seer CLI.

  python3 -m seer.cli run <case_dir> --k 4 --seconds 6 [--arms A B neutral wishful] [--control-k 1] [--no-probe] [--blind]
  python3 -m seer.cli judge <run_dir> [--reobserve]   # recompute verdict.json from clips on disk, no network
  python3 -m seer.cli observe <clip_dir> --case <case_dir>
  python3 -m seer.cli budget                   # Reactor clips spent / budget
"""
import argparse
import json
import sys

from . import engine, observe, reactor


def main(argv=None):
    ap = argparse.ArgumentParser(prog="seer")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("case_dir")
    r.add_argument("--k", type=int, default=4)
    r.add_argument("--seconds", type=int, default=6)
    r.add_argument("--arms", nargs="+", default=list(engine.ARMS))
    r.add_argument("--control-k", type=int, default=1)
    r.add_argument("--provider", default="openai")
    r.add_argument("--no-probe", action="store_true")
    r.add_argument("--blind", action="store_true")
    r.add_argument("--run-id")
    j = sub.add_parser("judge")
    j.add_argument("run_dir")
    j.add_argument("--delta", type=float)
    j.add_argument("--reobserve", action="store_true", help="re-run observe on cached clips first")
    o = sub.add_parser("observe")
    o.add_argument("clip_dir")
    o.add_argument("--case", required=True)
    sub.add_parser("budget")
    a = ap.parse_args(argv)

    if a.cmd == "run":
        run_dir, v = engine.run_case(a.case_dir, K=a.k, seconds=a.seconds, arms=a.arms, control_k=a.control_k,
                                     provider=a.provider, probe=not a.no_probe, blind=a.blind, run_id=a.run_id)
        print(json.dumps({"run_dir": str(run_dir), "P_A": v["P_A"], "cant_tell": v["cant_tell"], "pick": v["pick"],
                          "reasons": v["reasons"], "arms": v["arms"]}, indent=1))
    elif a.cmd == "judge":
        p = {"delta": a.delta} if a.delta else None
        v = engine.reobserve(a.run_dir, p) if a.reobserve else engine.rejudge(a.run_dir, p)
        print(json.dumps({k: v[k] for k in ("P_A", "interval", "cant_tell", "reasons", "arms", "divergence_p")}, indent=1))
    elif a.cmd == "observe":
        case = engine.load_case(a.case)
        start = observe.load_image(case["start"])
        ex = observe.distractor_mask(start, case["H"], pre=case["truth"].get("pre"))
        print(json.dumps(observe.observe_clip(a.clip_dir, case["H"], start_img=start, exclude=ex), indent=1))
    elif a.cmd == "budget":
        print(json.dumps({"spent": reactor.spent(), "budget": reactor.BUDGET}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
