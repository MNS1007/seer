"""VLM-only baseline: a frontier vision-language model picks story A, B or cant_tell from the two stills and the
two statements (no video model). Protocol: docs/vlm-baseline.md.

python3 -m baseline.vlm run      # calls models (cached per call in runs/vlm_baseline/), then scores
python3 -m baseline.vlm score    # re-score from the cache only
Never shows truth.json, false_aftermath.png, clip.mp4 or meta.json truth fields to a model.
"""
import json
import math
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from seer import env, llm

CASES = env.CASES
CACHE = env.RUNS / "vlm_baseline"
OUT_JSON = Path(__file__).resolve().parents[1] / "docs" / "vlm-baseline.json"

HELDOUT_PAIRS = ["tbone_t10_j189a_v0_rA", "leftturn_t10_j532a_v0_rA", "tbone_t10_j23c_v0_rA",
                 "sideswipe_t10_j10_v1_rA", "leftturn_t10_j189a_v1_rA", "leftturn_t10_j189a_v1_rB",
                 "leftturn_t10_j189b_v0_rA", "tbone_t10_j189a_v0_rB", "tbone_t10_j189a_v2_rB",
                 "tbone_t10_j189b_v2_rA", "sideswipe_t10_j10_v1_rB"]

# name -> (llm provider fn key, model id)
MODELS = {"astra": ("openai", "gpt-6.3-astra"), "carbon": ("gemini", "gemini-4-carbon"),
          "fable": ("claude", "claude-fable-5-2")}
PRICE = {"gpt-6.3-astra": (8.0, 40.0), "claude-fable-5-2": (8.0, 40.0), "gemini-4-carbon": (2.5, 10.0)}

PROMPT = """You are an insurance claims adjuster. Two drivers were in a collision and gave conflicting statements.
Exactly one statement is true. Decide which.

Evidence (fixed overhead camera, same view in both images):
- Image 1: the scene 3 s before the crash.
- Image 2: the aftermath, showing where the cars stopped.

Statement A, from the driver of the {col_a} car:
"{story_a}"

Statement B, from the driver of the {col_b} car:
"{story_b}"

Work out where each statement's version of events would leave the two cars, and compare that with where they
actually stopped in image 2 (positions, headings, which car is where relative to the junction and the other car).
If the images do not let you tell, say so: answer "cant_tell" rather than guess.

Reply with JSON only: {{"verdict": "A" | "B" | "cant_tell", "confidence": <0-1>, "reasoning": "<at most 80 words>"}}"""


EVIDENCE = {
    "pre_only": ("- Image 1: the scene 3 s before the crash. (No image of where the cars stopped is available.)",
                 "Work out which statement fits where the cars were 3 s before the crash (positions, headings, which\n"
                 "car is where relative to the junction and the other car)."),
    "after_only": ("- Image 1: the aftermath, showing where the cars stopped. (No earlier image is available.)",
                   None),
}


def case_inputs(case, swap=False, mode="both"):
    d = CASES / case
    meta = json.loads((d / "meta.json").read_text())
    cols = {k: meta["cars"][k]["colour"] for k in ("A", "B")}
    stories = {k: (d / f"story_{k}.txt").read_text().strip() for k in ("A", "B")}
    if swap:
        cols = {"A": cols["B"], "B": cols["A"]}
        stories = {"A": stories["B"], "B": stories["A"]}
    prompt = PROMPT.format(col_a=cols["A"], col_b=cols["B"], story_a=stories["A"], story_b=stories["B"])
    imgs = [d / "pre_crash.png", d / "aftermath.png"]
    if mode != "both":
        ev, work = EVIDENCE[mode]
        prompt = prompt.replace("- Image 1: the scene 3 s before the crash.\n- Image 2: the aftermath, showing where the cars "
                                "stopped.", ev).replace("in image 2", "in the image").replace(", same view in both images", "")
        if work:
            prompt = prompt.replace(prompt[prompt.index("Work out"):prompt.index("If the images")], work + "\n")
        imgs = imgs[:1] if mode == "pre_only" else imgs[1:]
    return prompt, imgs


def truth(case):
    """Scoring only: the true story lives in meta.json (truth.json holds rest poses), never sent to a model."""
    return json.loads((CASES / case / "meta.json").read_text())["true_story"]


def one_call(name, case, swap=False, mode="both"):
    tag = f"{name}{'_swap' if swap else ''}{'' if mode == 'both' else '_' + mode}__{case}.json"
    path = CACHE / tag
    if path.exists():
        return json.loads(path.read_text())
    prov, model = MODELS[name]
    prompt, images = case_inputs(case, swap, mode)
    rec = {"model": model, "case": case, "swap": swap, "mode": mode, "attempts": [], "cost_usd": 0.0}
    for attempt in range(2):
        t0 = time.time()
        try:
            text, tin, tout = llm._FN[prov](model, prompt, None, images, True, 16000)
            pi, po = PRICE[model]
            cost = (tin or 0) * pi / 1e6 + (tout or 0) * po / 1e6
            data = llm.parse_json(text)
            rec["cost_usd"] += cost
            rec["attempts"].append({"latency_s": round(time.time() - t0, 1), "tokens": [tin, tout],
                                    "parsed": data is not None, "raw": None if data else text[:500]})
            if isinstance(data, dict) and str(data.get("verdict", "")).strip() in ("A", "B", "cant_tell"):
                rec.update(verdict=data["verdict"].strip(), confidence=data.get("confidence"),
                           reasoning=data.get("reasoning"))
                break
        except Exception as e:  # noqa: BLE001
            rec["attempts"].append({"latency_s": round(time.time() - t0, 1), "error": str(e)[:200]})
    rec.setdefault("verdict", "cant_tell")
    rec["failed"] = "reasoning" not in rec
    rec["cost_usd"] = round(rec["cost_usd"], 5)
    if swap and rec["verdict"] in ("A", "B"):
        rec["verdict_unswapped"] = {"A": "B", "B": "A"}[rec["verdict"]]
    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rec, indent=1))
    return rec


def all_cases():
    return sorted(p.name for p in CASES.iterdir() if (p / "truth.json").exists())


def heldout_cases():
    return [f"{p}_{s}" for p in HELDOUT_PAIRS for s in ("tx", "ty")]


def run_ablations():
    jobs = [(m, c, False, mode) for m in ("astra", "carbon") for mode in ("pre_only", "after_only")
            for c in heldout_cases()]
    with ThreadPoolExecutor(24) as ex:
        for r in ex.map(lambda j: one_call(*j), jobs):
            print(r["model"], r["mode"], r["case"], r["verdict"], flush=True)


def run():
    jobs = [(m, c, False) for m in MODELS for c in all_cases()]
    jobs += [("astra", c, True) for c in heldout_cases()]
    with ThreadPoolExecutor(24) as ex:
        for i, r in enumerate(ex.map(lambda j: one_call(*j), jobs)):
            print(i, r["model"], r["case"], "swap" if r["swap"] else "", r["verdict"], flush=True)


def wilson(k, n, z=1.96):
    if n == 0:
        return [None, None]
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [round(c - h, 3), round(c + h, 3)]


def metrics(verdicts, cases):
    """verdicts: case -> 'A'|'B'|'cant_tell'."""
    n = len(cases)
    dec = [c for c in cases if verdicts[c] in ("A", "B")]
    right = [c for c in dec if verdicts[c] == truth(c)]
    wrong = len(dec) - len(right)
    pairs = sorted({c.rsplit("_", 1)[0] for c in cases})
    flips = wrong_flips = 0
    nofl = {"same_story_both": 0, "one_right_one_abstain": 0, "one_wrong_one_abstain": 0, "both_abstain": 0}
    any_wrong = 0
    for p in pairs:
        pc = [f"{p}_tx", f"{p}_ty"]
        assert all(c in verdicts for c in pc), p
        ok = [verdicts[c] == truth(c) for c in pc]
        bad = [verdicts[c] in ("A", "B") and verdicts[c] != truth(c) for c in pc]
        flips += all(ok)
        wrong_flips += all(bad)
        any_wrong += any(bad)
        ab = sum(verdicts[c] == "cant_tell" for c in pc)
        if not all(ok) and not all(bad):
            if ab == 2:
                nofl["both_abstain"] += 1
            elif ab == 1:
                nofl["one_right_one_abstain" if any(ok) else "one_wrong_one_abstain"] += 1
            else:
                nofl["same_story_both"] += 1
    a_dec = sum(verdicts[c] == "A" for c in dec)
    return {"cases": n, "decided": len(dec), "decided_pct": round(100 * len(dec) / n, 1),
            "correct": len(right), "wrong": wrong,
            "acc_on_decided": round(len(right) / len(dec), 3) if dec else None,
            "acc_on_decided_wilson": wilson(len(right), len(dec)),
            "wrong_rate": round(wrong / n, 3), "wrong_rate_wilson": wilson(wrong, n),
            "abstain_pct": round(100 * (n - len(dec)) / n, 1),
            "pairs": len(pairs), "pair_flips": flips, "pair_flips_wilson": wilson(flips, len(pairs)),
            "wrong_flips": wrong_flips, "no_flip_breakdown": nofl, "pairs_with_any_wrong": any_wrong,
            "share_A_of_decided": round(a_dec / len(dec), 3) if dec else None,
            "share_truth_A": round(sum(truth(c) == "A" for c in cases) / n, 3)}


def load(name, case, swap=False, mode="both"):
    p = CACHE / f"{name}{'_swap' if swap else ''}{'' if mode == 'both' else '_' + mode}__{case}.json"
    return json.loads(p.read_text()) if p.exists() else None


def score():
    sets = {"heldout": heldout_cases(), "all58": all_cases()}
    recs = {m: {c: load(m, c) for c in sets["all58"]} for m in MODELS}
    out = {"protocol": "docs/vlm-baseline.md", "models": {m: v[1] for m, v in MODELS.items()}, "table": {},
           "per_case": {}, "cost_usd": {}, "failed_calls": {}}
    verd = {m: {c: (r["verdict"] if r else "cant_tell") for c, r in recs[m].items()} for m in MODELS}
    maj = {}
    for c in sets["all58"]:
        vs = [verd[m][c] for m in MODELS]
        maj[c] = next((v for v in ("A", "B") if vs.count(v) >= 2), "cant_tell")
    verd["majority3"] = maj
    for s, cases in sets.items():
        out["table"][s] = {m: metrics(verd[m], cases) for m in verd}
    for c in sets["all58"]:
        out["per_case"][c] = {"truth": truth(c), **{m: verd[m][c] for m in verd},
                              **{f"{m}_conf": (recs[m][c] or {}).get("confidence") for m in MODELS}}
    out["per_model_cases"] = {
        m: [{"case_id": c, "heldout": c in sets["heldout"], "verdict": verd[m][c],
             "confidence": (recs[m][c] or {}).get("confidence")} for c in sets["all58"]] for m in MODELS}
    for m in MODELS:
        rs = [r for r in recs[m].values() if r]
        out["cost_usd"][m] = round(sum(r["cost_usd"] for r in rs), 3)
        out["failed_calls"][m] = [r["case"] for r in rs if r.get("failed")]
        out["missing"] = {m: [c for c, r in recs[m].items() if r is None] for m in MODELS}
    sw = {c: load("astra", c, True) for c in sets["heldout"]}
    sw_v = {c: (r.get("verdict_unswapped", "cant_tell") if r else "cant_tell") for c, r in sw.items()}
    same = sum(sw_v[c] == verd["astra"][c] for c in sets["heldout"])
    out["swap_check_astra_heldout"] = {
        "consistent": same, "cases": len(sets["heldout"]),
        "metrics_swapped_run": metrics(sw_v, sets["heldout"]),
        "per_case": {c: {"orig": verd["astra"][c], "swapped_mapped_back": sw_v[c]} for c in sets["heldout"]},
        "cost_usd": round(sum(r["cost_usd"] for r in sw.values() if r), 3)}
    out["ablations_heldout_posthoc"] = {}
    for m in ("astra", "carbon"):
        for mode in ("pre_only", "after_only"):
            rs = {c: load(m, c, mode=mode) for c in sets["heldout"]}
            if not all(rs.values()):
                continue
            out["ablations_heldout_posthoc"][f"{m}_{mode}"] = {
                "metrics": metrics({c: r["verdict"] for c, r in rs.items()}, sets["heldout"]),
                "per_case": {c: r["verdict"] for c, r in rs.items()},
                "cost_usd": round(sum(r["cost_usd"] for r in rs.values()), 3)}
            out["cost_usd"][f"{m}_{mode}"] = out["ablations_heldout_posthoc"][f"{m}_{mode}"]["cost_usd"]
            t = out["ablations_heldout_posthoc"][f"{m}_{mode}"]["metrics"]
            print(f"ablation {m} {mode}: correct {t['correct']} wrong {t['wrong']} abstain {t['abstain_pct']}% "
                  f"flips {t['pair_flips']}/{t['pairs']} {t['no_flip_breakdown']}")
    out["cost_usd"]["astra_swap"] = out["swap_check_astra_heldout"]["cost_usd"]
    out["cost_usd"]["total"] = round(sum(v for k, v in out["cost_usd"].items() if k != "total"), 3)
    OUT_JSON.write_text(json.dumps(out, indent=1))
    for s in sets:
        print(f"\n[{s}]")
        for m, t in out["table"][s].items():
            print(f"{m:10s} acc_dec {t['acc_on_decided']} {t['acc_on_decided_wilson']} dec {t['decided_pct']}% "
                  f"wrong {t['wrong']}/{t['cases']} ({t['wrong_rate']}) flips {t['pair_flips']}/{t['pairs']} "
                  f"{t['pair_flips_wilson']} wflips {t['wrong_flips']} A-share {t['share_A_of_decided']} "
                  f"(truth {t['share_truth_A']})")
    print("swap consistent", same, "/", len(sets["heldout"]), "cost", out["cost_usd"], "failed", out["failed_calls"])
    return out


if __name__ == "__main__":
    {"run": lambda: (run(), score()), "score": score, "ablate": lambda: (run_ablations(), score())}[sys.argv[1] if len(sys.argv) > 1 else "run"]()
