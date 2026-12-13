"""Scoring math (PLAYBOOK 3.6-3.8): distance D to the real aftermath, rejection kernel, Jeffreys Beta per
arm, P(p_A > p_B), posterior with prior, can't-tell rules, divergence permutation test.
Plus an optional blind VLM judge (sees one generated last frame and the aftermath, never the stories).

Endings are dicts from observe.py: {"A": {"ground": [x, y], "heading_deg": h} | None, "B": ..., "valid": bool,
"bucket": str, "contact": bool}. Everything here is pure numpy except blind_judge().
"""
import itertools
import math

import numpy as np

PARAMS = {
    "sigma_pos": 3.5,      # m
    "sigma_theta": 45.0,   # deg (axial: headings compared mod 180)
    "lam": 2.0,            # weight of categorical terms
    # rejection threshold: placeholder = chi-square(4 dof) 90th pct, until CARLA calibration freezes it
    "delta": 7.78,
    "prior_A": 0.5,
    "draws": 20000,
    "require_contact": False,  # PLAYBOOK says no_contact -> w=0; FastPAN2 rarely renders contact, so off by default
    "not_at_rest_weight": 0.5,  # down-weight seeds where cars were still moving
    "rng_seed": 0,
}


def _axial_diff(h1, h2):
    d = abs(h1 - h2) % 180.0
    return min(d, 180.0 - d)


def distance(end, ref, p=None):
    """D between an ending and the reference (real aftermath). None if either car is missing in either."""
    p = {**PARAMS, **(p or {})}
    D = 0.0
    for c in ("A", "B"):
        e, r = end.get(c), ref.get(c)
        if not e or not r:
            return None
        dpos = math.dist(e["ground"], r["ground"])
        dth = _axial_diff(e["heading_deg"], r["heading_deg"])
        D += (dpos / p["sigma_pos"]) ** 2 + (dth / p["sigma_theta"]) ** 2
        # categorical contact-side terms, only when both sides know them (from a VLM / truth)
        es, rs = (end.get("contact_side") or {}).get(c), (ref.get("contact_side") or {}).get(c)
        if es and rs and es != rs:
            D += p["lam"]
    if end.get("striking") and ref.get("striking") and end["striking"] != ref["striking"]:
        D += p["lam"]
    if end.get("rel_pos") and ref.get("rel_pos") and end["rel_pos"] != ref["rel_pos"]:
        D += 0.5 * p["lam"]
    return D


def weight(end, ref, p=None):
    """Rejection kernel w = 1[D <= delta] (down-weighted if not at rest). Returns (w, D, soft)."""
    p = {**PARAMS, **(p or {})}
    D = distance(end, ref, p)
    if D is None:
        return 0.0, None, 0.0
    w = 1.0 if D <= p["delta"] else 0.0
    if p["require_contact"] and ref.get("contact", True) and not end.get("contact"):
        w = 0.0
    if end.get("bucket") == "not_at_rest":
        w *= p["not_at_rest_weight"]
    return w, D, math.exp(-D / 2)


def arm_stats(endings, ref, p=None):
    """Per arm: a = sum of w over valid seeds, valid = number of valid seeds (Beta n), n = seeds run."""
    a, valid, Ds, per = 0.0, 0, [], []
    for e in endings:
        if not e or not e.get("valid"):
            per.append({"w": None, "D": None, "bucket": (e or {}).get("bucket", "missing")})
            continue
        w, D, soft = weight(e, ref, p)
        valid += 1
        a += w
        if D is not None:
            Ds.append(D)
        per.append({"w": w, "D": None if D is None else round(D, 3), "soft": round(soft, 4), "bucket": e.get("bucket")})
    n = len(endings)
    return {"a": a, "n": n, "valid": valid, "invalid_rate": round(1 - valid / n, 3) if n else 1.0,
            "rate": (a / valid) if valid else 0.0, "D": Ds, "seeds": per}


def beta_mean(a, n):
    return (a + 0.5) / (n + 1.0)


def compare(aA, nA, aB, nB, prior_A=0.5, draws=20000, rng_seed=0):
    """Jeffreys Beta per story -> P(p_A > p_B), posterior P(A), BF, 90% intervals (by sampling)."""
    rng = np.random.default_rng(rng_seed)
    pa = rng.beta(aA + 0.5, nA - aA + 0.5, draws)
    pb = rng.beta(aB + 0.5, nB - aB + 0.5, draws)
    mA, mB = beta_mean(aA, nA), beta_mean(aB, nB)
    post = prior_A * mA / (prior_A * mA + (1 - prior_A) * mB)
    post_s = prior_A * pa / (prior_A * pa + (1 - prior_A) * pb)
    lbf = np.log10(pa / pb)
    bf = mA / mB
    return {"P_A_gt_B": float(np.mean(pa > pb)), "P_A": float(post),
            "interval": [float(np.quantile(post_s, 0.05)), float(np.quantile(post_s, 0.95))],
            "p_hat": {"A": mA, "B": mB}, "BF": float(bf), "BF_words": bf_words(bf),
            "log10_BF_interval": [float(np.quantile(lbf, 0.05)), float(np.quantile(lbf, 0.95))]}


def bf_words(bf):
    x = abs(math.log10(bf)) if bf > 0 else float("inf")
    side = "A" if bf >= 1 else "B"
    if x < 0.5:
        return "barely worth mentioning"
    if x < 1:
        return f"substantial for {side}"
    return f"strong for {side}" if x < 2 else f"decisive for {side}"


def divergence_test(ends_A, ends_B, p=None, max_splits=5000, rng_seed=0):
    """One-sided permutation test on D_between - D_within with A/B labels shuffled.
    Uses only valid endings with both cars. Returns dict with p (None if < 2 per side)."""
    ok = lambda e: e and e.get("valid") and e.get("A") and e.get("B")
    xs = [e for e in ends_A if ok(e)] + [e for e in ends_B if ok(e)]
    nA = sum(1 for e in ends_A if ok(e))
    N = len(xs)
    if nA < 2 or N - nA < 2:
        return {"p": None, "n_A": nA, "n_B": N - nA, "reason": "fewer than 2 valid endings per story"}
    d = np.zeros((N, N))
    for i in range(N):
        for j in range(i + 1, N):
            d[i, j] = d[j, i] = distance(xs[i], xs[j], p)

    def stat(idx_a):
        sa = set(idx_a)
        ia = list(idx_a)
        ib = [k for k in range(N) if k not in sa]
        between = d[np.ix_(ia, ib)].mean()
        wa = d[np.ix_(ia, ia)][np.triu_indices(len(ia), 1)]
        wb = d[np.ix_(ib, ib)][np.triu_indices(len(ib), 1)]
        within = np.concatenate([wa, wb]).mean()
        return between - within

    obs = stat(range(nA))
    total = math.comb(N, nA)
    if total <= max_splits:
        splits = itertools.combinations(range(N), nA)
    else:
        rng = np.random.default_rng(rng_seed)
        splits = (tuple(rng.choice(N, nA, replace=False)) for _ in range(max_splits))
        total = max_splits
    ge = sum(1 for s in splits if stat(s) >= obs - 1e-12)
    within_mean = float(np.mean([d[i, j] for i in range(N) for j in range(i + 1, N)
                                 if (i < nA) == (j < nA)]))
    return {"p": ge / total, "stat": float(obs), "n_A": nA, "n_B": N - nA, "splits": total,
            "D_between": float(d[:nA, nA:].mean()), "D_within": within_mean}


def verdict(arms_endings, ref, p=None, physics_judge=None, blind_judges=None):
    """arms_endings: {"A": [ending...], "B": [...], "neutral": [...], "wishful": [...]}; ref: aftermath ending.
    Returns the verdict.json dict (data contract keys first, then details)."""
    p = {**PARAMS, **(p or {})}
    stats = {arm: arm_stats(ends, ref, p) for arm, ends in arms_endings.items()}
    sA, sB = stats.get("A"), stats.get("B")
    cmp_ = compare(sA["a"], sA["valid"], sB["a"], sB["valid"], p["prior_A"], p["draws"], p["rng_seed"])
    div = divergence_test(arms_endings.get("A", []), arms_endings.get("B", []), p)
    reasons = []

    # rule 3: model can't render the scene reliably
    for s in ("A", "B"):
        if stats[s]["valid"] < 3 or stats[s]["invalid_rate"] > 0.5:
            reasons.append(f"model can't render this scene reliably: story {s} has {stats[s]['valid']} valid of "
                           f"{stats[s]['n']} seeds")
    # rule 1: probability band
    if 0.1 < cmp_["P_A_gt_B"] < 0.9:
        reasons.append(f"P(p_A > p_B) = {cmp_['P_A_gt_B']:.2f} is inside the 0.1-0.9 grey zone")
    # rule 2: neither story fits (raw rates), or not better than the neutral control
    best = max(sA["rate"], sB["rate"])
    if best < 0.15:
        reasons.append(f"neither account reproduces the aftermath (best raw match rate {best:.2f} < 0.15)")
    neu = stats.get("neutral")
    if neu and neu["valid"] >= 3 and neu["valid"] >= min(sA["valid"], sB["valid"]) and best <= neu["rate"]:
        reasons.append(f"best story fits no better than the neutral control ({best:.2f} <= {neu['rate']:.2f})")
    # rule 4: divergence
    if div["p"] is None:
        reasons.append("divergence test not possible: " + div.get("reason", ""))
    elif div["p"] > 0.1:
        reasons.append(f"model didn't separate the stories (divergence p = {div['p']:.2f} > 0.1)")
    # rule 5: wishful control renders contact in most seeds
    wish = arms_endings.get("wishful") or []
    wv = [e for e in wish if e and e.get("valid")]
    if wv and sum(1 for e in wv if e.get("contact")) > len(wv) / 2:
        reasons.append("the no-collision control still rendered contact in most seeds")
    # physics / blind-judge disagreement
    lean = "A" if cmp_["P_A"] >= 0.5 else "B"
    pj = physics_judge or {}
    if pj.get("supports") in ("A", "B") and pj["supports"] != lean:
        reasons.append(f"physics judge supports {pj['supports']}, world-model judge leans {lean}")
    bj = blind_judges or {}
    picks = {k: v.get("pick") for k, v in bj.items() if isinstance(v, dict) and v.get("pick") in ("A", "B")}
    if len(set(picks.values())) > 1:
        reasons.append(f"blind judges disagree: {picks}")
    elif picks and next(iter(picks.values())) != lean:
        reasons.append(f"blind judges pick {next(iter(picks.values()))}, scoring leans {lean}")

    return {
        "P_A": round(cmp_["P_A"], 4),
        "interval": [round(x, 4) for x in cmp_["interval"]],
        "cant_tell": bool(reasons),
        "reasons": reasons,
        "arms": {arm: {"a": s["a"], "n": s["n"], "valid": s["valid"]} for arm, s in stats.items()},
        "divergence_p": div["p"],
        "physics_judge": pj,
        "blind_judges": bj,
        "pick": None if reasons else lean,
        "P_A_gt_B": round(cmp_["P_A_gt_B"], 4),
        "BF": round(cmp_["BF"], 4), "BF_words": cmp_["BF_words"],
        "log10_BF_interval": [round(x, 3) for x in cmp_["log10_BF_interval"]],
        "divergence": div,
        "per_seed": {arm: s["seeds"] for arm, s in stats.items()},
        "params": p,
    }


def grey_zone(v):
    """True when more seeds could change the call (probe-loop trigger)."""
    return 0.1 < v.get("P_A_gt_B", 0.5) < 0.9 or (v.get("divergence_p") or 1) > 0.1


# ---------- blind VLM judge ----------

BLIND_PROMPT = """You compare two overhead images of the same road junction from the same fixed camera.
Image 1 is a candidate ending. Image 2 is the real scene. There is a blue car and a red car in each.
Answer four yes/no questions, judging only what you see:
1 same_zone: is each car in roughly the same place (within about one lane width) in both images?
2 same_heading: does each car point the same way (within about 45 degrees) in both images?
3 same_contact: do the cars touch (or not) in the same way in both images?
4 same_relative: is the red car on the same side of the blue car in both images?
Return JSON: {"same_zone": bool, "same_heading": bool, "same_contact": bool, "same_relative": bool, "why": str}"""


def blind_judge(last_frame, aftermath, provider="openai"):
    """Score 0-4 of yes answers. Never sees the stories."""
    from . import llm
    out = llm.json_call(BLIND_PROMPT, images=[last_frame, aftermath], provider=provider,
                        stage="blind_judge", max_tokens=2000)
    data = out["data"]
    keys = ("same_zone", "same_heading", "same_contact", "same_relative")
    if not isinstance(data, dict) or not any(k in data for k in keys):
        return {"score": None, "answers": {}, "why": f"no parseable answer ({out.get('error')})",
                "model": out.get("model"), "latency_s": out.get("latency_s"), "cost_usd": out.get("cost_usd")}
    score = sum(1 for k in keys if data.get(k) is True)
    return {"score": score, "answers": {k: data.get(k) for k in keys}, "why": data.get("why"),
            "model": out.get("model"), "latency_s": out.get("latency_s"), "cost_usd": out.get("cost_usd")}


def blind_pick(scores_by_arm, margin=0.5):
    """scores_by_arm: {"A": [0-4...], "B": [...]} -> {"pick": "A"/"B"/None, "mean": {...}}."""
    mean = {k: (sum(v) / len(v) if v else None) for k, v in scores_by_arm.items()}
    a, b = mean.get("A"), mean.get("B")
    pick = None
    if a is not None and b is not None and abs(a - b) >= margin:
        pick = "A" if a > b else "B"
    return {"pick": pick, "mean": mean}
