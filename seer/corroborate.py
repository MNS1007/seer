"""Corroboration: the verdict needs three independent checks to agree: the world-model witness, physics and a VLM.

  physics  ABC rejection likelihood ratio from the planar sim (physics.abc.abc_case, eps 3 m): P_A, log10 LR.
  vlm      gpt-6.3-astra reads the pre-crash still, the aftermath and both statements (baseline.vlm prompt).
  witness  FastPAN2's own replays (frozen pan-judge rule on median end error per story). Must agree.

Rule: witness, physics and VLM all pick the same story -> that story; anything else (any disagreement, a witness
with no call, a weak LR, a VLM cant_tell or failed call) -> "refer to adjuster".
"""
import math
import statistics
import time

EPS = "3.0"
N_PER_STORY = 300          # matches docs/abc runs (runs/pan_judge/abc_all.json)
MIN_ABS_LOG10_LR = 0.5     # below this the physics LR is "barely worth mentioning" -> no physics pick
VLM_NAME = "astra"
REFER = "refer to adjuster"
RULE = (f"final = the story the FastPAN2 witness (frozen rule), physics (ABC, eps {EPS} m, |log10 LR| >= "
        f"{MIN_ABS_LOG10_LR}) and the VLM all pick; if any disagrees or has no pick: '{REFER}'.")


def physics_check(case_id, n=N_PER_STORY, eps=EPS):
    """Returns (summary, event_input, latency_s). Uses the story model from meta.claims and the rest poses in
    truth.rest as the observed aftermath (the same inputs as the 58-case ABC evaluation)."""
    from physics import abc, cases
    t0 = time.time()
    case = cases.load_case(case_id)
    out, _, _ = abc.abc_case(case, n=n)
    r = out["lr"][eps]
    lg = r["log10_LR"]
    pick = None if abs(lg) < MIN_ABS_LOG10_LR else ("A" if lg > 0 else "B")
    summary = {"P_A": round(r["P_A"], 4), "log10_LR": round(lg, 3), "pick": pick, "eps_m": float(eps),
               "accepted": {"A": r["acc_A"], "B": r["acc_B"]}, "n_per_story": n,
               "by_eps": {k: {"P_A": round(v["P_A"], 4), "log10_LR": round(v["log10_LR"], 3)} for k, v in out["lr"].items()},
               "median_rest_dist_m": {k: round(v, 2) for k, v in out["median_rest_dist"].items()},
               "contact_rate": {k: round(float(v), 3) for k, v in out["contact_rate"].items()}}
    inp = {"case_id": case_id, "method": "ABC rejection on the planar sim (physics/abc.py)", "eps_m": float(eps),
           "n_per_story": n, "story_models": (case["meta"].get("claims") or {}),
           "observed": "truth.json rest poses (where the cars stopped)", "observed_rest": case["truth"].get("rest")}
    return summary, inp, round(time.time() - t0, 2)


def vlm_check(case_id, name=VLM_NAME):
    """Returns (summary, event_input, latency_s, cost_usd, cached). Cached per call in runs/vlm_baseline/."""
    from baseline import vlm
    path = vlm.CACHE / f"{name}__{case_id}.json"
    cached = path.exists()
    rec = vlm.one_call(name, case_id)
    prompt, images = vlm.case_inputs(case_id)
    verdict = str(rec.get("verdict") or "cant_tell")
    summary = {"pick": verdict if verdict in ("A", "B") else None, "verdict": verdict,
               "confidence": rec.get("confidence"), "reasoning": rec.get("reasoning"), "model": rec.get("model"),
               "failed": rec.get("failed", False), "cached": cached}
    lat = round(sum(a.get("latency_s") or 0 for a in rec.get("attempts", [])), 2)
    inp = {"prompt": prompt, "images": [str(p) for p in images]}
    return summary, inp, lat, rec.get("cost_usd"), cached


def _pos_err(end, ref):
    if not end or not end.get("valid") or not all(end.get(c) and ref.get(c) for c in "AB"):
        return None
    return sum(math.dist(end[c]["ground"], ref[c]["ground"]) for c in "AB") / 2


def witness(v, arms_endings, ref):
    """FastPAN2 evidence: paired seed votes (lower D to the real aftermath wins), median end error per story."""
    ea, eb = arms_endings.get("A", []), arms_endings.get("B", [])
    votes, pairs = {"A": 0, "B": 0}, []
    for i in range(min(len(ea), len(eb))):
        da, db = (ea[i] or {}).get("D"), (eb[i] or {}).get("D")
        da = da if (ea[i] or {}).get("valid") else None
        db = db if (eb[i] or {}).get("valid") else None
        vote = None
        if da is not None and db is not None and da != db:
            vote = "A" if da < db else "B"
            votes[vote] += 1
        pairs.append({"slot": i, "D_A": da, "D_B": db, "vote": vote})
    med = {}
    for s, ends in (("A", ea), ("B", eb)):
        errs = [e for e in (_pos_err(x, ref) for x in ends) if e is not None]
        med[s] = round(statistics.median(errs), 2) if errs else None
    pick = None if votes["A"] == votes["B"] else ("A" if votes["A"] > votes["B"] else "B")
    per_seed = {arm: [{k: (e or {}).get(k) for k in ("A", "B", "valid", "bucket", "D", "w", "reroll_of", "hygiene")}
                      for e in ends] for arm, ends in arms_endings.items()}
    return {"votes_A": votes["A"], "votes_B": votes["B"], "pick_or_none": pick, "pairs": pairs,
            "median_end_error_m": med, "endings": per_seed,
            "pan_only": {k: v.get(k) for k in ("P_A", "interval", "cant_tell", "reasons", "pick", "P_A_gt_B",
                                                "divergence_p", "BF", "BF_words")}}


def _f(d, k):
    return "-" if not d or d.get(k) is None else f"{d[k]:.1f}"


def decide(phys_pick, vlm_pick, wit_pick):
    if phys_pick in ("A", "B") and phys_pick == vlm_pick == wit_pick:
        return phys_pick
    return REFER


def apply(v, phys, vlm_s, wit):
    """Rewrite the PAN-only verdict dict `v` so its contract keys (pick, P_A, cant_tell, reasons) carry the
    corroborated verdict. The PAN-only values stay under corroboration.witness.pan_only."""
    final = decide(phys["pick"], vlm_s["pick"], wit["pick_or_none"])
    agrees = None if wit["pick_or_none"] is None else wit["pick_or_none"] == final
    wit = {**wit, "agrees_with_final": agrees}
    reasons = [
        f"physics (ABC, eps {phys['eps_m']:g} m): P(A) = {phys['P_A']:.3f}, log10 LR = {phys['log10_LR']:+.2f} -> "
        + (f"story {phys['pick']}" if phys["pick"] else "no pick (weak LR)"),
        f"VLM ({vlm_s['model']}): " + (f"story {vlm_s['pick']}" if vlm_s["pick"] else "can't tell")
        + (f", confidence {vlm_s['confidence']}" if vlm_s.get("confidence") is not None else ""),
        (f"witness (FastPAN2 R3, frozen rule): median D A {_f(wit['median_D'], 'A')} / "
         f"B {_f(wit['median_D'], 'B')} over {wit['n_valid']['A']}/{wit['n_valid']['B']} valid clips"
         if "median_D" in wit else
         f"witness (FastPAN2): paired votes A {wit['votes_A']} / B {wit['votes_B']}")
        + (f" -> story {wit['pick_or_none']}" if wit["pick_or_none"] else " -> no call")
        + ("" if agrees is None else (", agrees" if agrees else ", disagrees")),
    ]
    if final == REFER:
        reasons.insert(0, "witness, physics and VLM do not all agree on one story; refer to an adjuster")
    p_a = phys["P_A"]
    out = dict(v)
    out.update(pick=None if final == REFER else final, P_A=p_a, interval=[p_a, p_a], cant_tell=final == REFER,
               reasons=reasons, final=final,
               corroboration={"physics": phys, "vlm": vlm_s,
                              "witness": {k: x for k, x in wit.items() if k != "endings"},
                              "final": final, "rule": RULE},
               witness=wit)
    return out
