"""Sequential paired-seed top-up: for pairs whose PAN vote is still undecided, add 4 more paired seeds.

  python3 -m pan_judge.topup --strategy R3 --pairs P1 P2 ... [--cap 24] [--dry]

A pair is undecided if either of its cases has a one-sided sign test p >= 0.1 on the scored paired-seed votes
(feature full, tracker-valid) and fewer than `cap` seeds per story exist. Uses only the votes (never the truth label),
so it is an ordinary sequential test; repeated looks inflate the false-call rate a little (reported as a caveat).
A pair is only topped up once all its current clips are scored.
"""
import argparse
from pathlib import Path

from pan_judge import gen as G  # registers the R3 / S1stop builders on run_lab
from pan_judge import score as SC
from physics import run_lab as RL


def state(pid, strategy):
    d = Path(RL.LAB) / pid / strategy
    outs = list(d.glob("*/output.mp4"))
    scored = [o for o in outs if (o.parent / "ending.json").exists()]
    clips = SC.load_clips(RL.LAB, strategies=[strategy]).get(pid, {}).get(strategy, [])
    k = max([c["seed"] for c in clips], default=0)
    cases = SC.load_pair_cases(pid)
    r = SC.vote_decision(clips, cases)
    undecided = any(not c["called"] for c in r["cases"].values())
    return len(outs), len(scored), k, undecided, r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--strategy", default="R3")
    ap.add_argument("--pairs", nargs="+", required=True)
    ap.add_argument("--cap", type=int, default=24)
    ap.add_argument("--budget", type=int, default=1150)
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    from concurrent.futures import ThreadPoolExecutor
    RL.ThreadPoolExecutor = lambda max_workers=3: ThreadPoolExecutor(max_workers=a.workers)
    G.paths.apply()  # PJ_CASES / PJ_LAB / PJ_VIEW (oblique camera wording)
    G.check_start_frames(a.pairs)
    print("lab", RL.LAB, flush=True)
    groups = {}
    for pid in a.pairs:
        n, ns, k, und, r = state(pid, a.strategy)
        votes = {cid: f"{c['votes']['A']}-{c['votes']['B']} p={c['sign_p']}" for cid, c in r["cases"].items()}
        print(pid, f"clips {n} scored {ns} K {k}", "undecided" if und else "decided", votes, flush=True)
        if und and n and ns == n and 8 <= k < a.cap:  # initial K = 8 batch must be complete
            groups.setdefault(min(a.cap, k + 4), []).append(pid)
    for k, pids in sorted(groups.items()):
        print("top up to K =", k, pids, flush=True)
        if not a.dry:
            G.RL.BUDGET = a.budget
            G.requeue(RL.LAB)
            RL.cmd_gen(argparse.Namespace(pairs=pids, strategies=[a.strategy], k=k, dry=False))


if __name__ == "__main__":
    main()
