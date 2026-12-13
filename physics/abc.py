"""ABC rejection likelihood ratio between two stories, using the planar sim (no video).

Idea from Monte-Carlo crash reconstruction (Kimbrough SAE 2004-01-1222; NFI / Kager et al. use
MC-Crash): sample each story's unknowns from story-specific priors, keep samples whose simulated
rest poses land within eps of the observed rest poses, LR = (acc_A+1)/(acc_B+1) (same N each).

Story model (story text only, never the aftermath): the stage-1 dataset gives each case a runner R
and the other car O, with two accounts (carla/scenarios.py):
  X  runner moves into the conflict at v_run; O holds its course at v_main.
  Y  runner creeps at ~1.8 m/s; O veers toward the runner (sideswipe: O drifts into R's lane).
Story A is driver A's account: meta.claims[A] in {"X","Y"}.
"""
import math
import random

import numpy as np

from physics.cases import car_spec
from physics.sim import simulate

CREEP = 1.8
PHYS_PRIOR = {"mu": (0.7, 1.1), "e": (0.1, 0.3), "mu_c": (0.3, 0.8)}


def story_model(case, letter):
    """Return (variant, runner, other, v_main, v_run) for story `letter` of a contract case."""
    m, t = case["meta"], case["truth"]
    spec = t.get("spec") or m.get("spec") or {}
    R = spec.get("runner") or m.get("runner")
    O = "B" if R == "A" else "A"
    variant = (m.get("claims") or {}).get(letter)
    return variant, R, O, spec.get("v_main"), spec.get("v_run"), m.get("crash_type", spec.get("kind"))


def sample_story(case, letter, rng, nominal=False):
    """One draw from story `letter`'s prior; nominal=True gives the prior midpoints (no jitter)."""
    variant, R, O, v_main, v_run, kind = story_model(case, letter)
    cars = {k: car_spec(case, k) for k in "AB"}
    j = (lambda lo, hi: (lo + hi) / 2) if nominal else (lambda lo, hi: rng.uniform(lo, hi))
    for k in "AB":  # small pose jitter: the start frame is shared, but read to ~0.5 m / 5 deg
        cars[k]["x"] += j(-0.5, 0.5); cars[k]["y"] += j(-0.5, 0.5); cars[k]["yaw"] += j(-5, 5)
    vm = v_main * j(0.85, 1.15)
    if variant == "X":
        vr = v_run * j(0.8, 1.2)
        cars[O]["actions"] = [{"t0": 0, "t1": 99, "type": "speed", "value": vm}]
        if kind == "sideswipe":
            cars[R]["actions"] = [{"t0": 0, "t1": 99, "type": "speed", "value": vr},
                                  {"t0": j(0.2, 0.8), "t1": 99, "type": "steer_to", "value": j(6, 20), "within": 1e9}]
        else:
            yr = j(-50, -10) if kind == "leftturn" else j(-8, 8)  # CARLA yaw grows clockwise: left = negative
            cars[R]["actions"] = [{"t0": 0, "t1": 99, "type": "speed", "value": vr},
                                  {"t0": 0, "t1": 99, "type": "yaw_rate", "value": yr}]
    else:
        cars[R]["actions"] = [{"t0": 0, "t1": 0.5, "type": "brake", "value": 6.0},
                              {"t0": 0.5, "t1": 99, "type": "speed", "value": CREEP * j(0.5, 1.5)}]
        cars[O]["actions"] = [{"t0": 0, "t1": 99, "type": "speed", "value": vm},
                              {"t0": 0, "t1": 99, "type": "steer_to", "value": j(20, 80), "within": j(12, 30)}]
    phys = {k: j(*v) for k, v in PHYS_PRIOR.items()}
    return cars["A"], cars["B"], phys


def run_story(case, letter, n=200, seed=0, t_max=9.0):
    rng = random.Random(f"{case['id']}-{letter}-{seed}")
    out = []
    for i in range(n):
        A, B, phys = sample_story(case, letter, rng)
        r = simulate(A, B, dt=0.01, t_max=t_max, **phys)
        out.append({"rest": r["rest"], "contact": r["contact"] is not None,
                    "sides": r["contact"]["sides"] if r["contact"] else None,
                    "yaw_change": r["yaw_change_deg"], "phys": phys})
    return out


def rest_dist(a, b):
    return max(math.hypot(a[k]["x"] - b[k]["x"], a[k]["y"] - b[k]["y"]) for k in "AB")


def lr(samples_A, samples_B, observed, eps_list=(1.5, 3.0, 5.0)):
    """Accept a sample if it made contact and both rest positions are within eps of observed."""
    res = {}
    for eps in eps_list:
        acc = {}
        for L, S in (("A", samples_A), ("B", samples_B)):
            acc[L] = sum(1 for s in S if s["contact"] and rest_dist(s["rest"], observed) <= eps)
        nA, nB = len(samples_A), len(samples_B)
        ratio = ((acc["A"] + 1) / (nA + 2)) / ((acc["B"] + 1) / (nB + 2))
        res[str(eps)] = {"acc_A": acc["A"], "acc_B": acc["B"], "n_A": nA, "n_B": nB, "LR_A_over_B": ratio,
                         "log10_LR": math.log10(ratio), "P_A": ratio / (1 + ratio)}
    return res


def abc_case(case, observed=None, n=200, eps_list=(1.5, 3.0, 5.0)):
    obs = observed or case["truth"]["rest"]
    SA, SB = run_story(case, "A", n), run_story(case, "B", n)
    out = {"lr": lr(SA, SB, obs, eps_list),
           "contact_rate": {"A": np.mean([s["contact"] for s in SA]), "B": np.mean([s["contact"] for s in SB])},
           "median_rest_dist": {"A": float(np.median([rest_dist(s["rest"], obs) for s in SA])),
                                "B": float(np.median([rest_dist(s["rest"], obs) for s in SB]))}}
    if "false_rest" in case["truth"]:
        fr = case["truth"]["false_rest"]
        out["lr_vs_false_rest"] = lr(SA, SB, fr, eps_list)  # sanity: should flip sign
    return out, SA, SB
