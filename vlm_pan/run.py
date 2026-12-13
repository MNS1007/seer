"""Does showing a VLM FastPAN2's replays of each story help it pick the true one? Protocol: docs/vlm-pan.md.

python3 -m vlm_pan.run calib     # V on calibration at 3 aftermath resolutions (choose the degradation)
python3 -m vlm_pan.run heldout   # V / V+P / shuffled on held-out: full, degraded, after_only
python3 -m vlm_pan.run score     # re-score from cache
Never shows truth.json, false_aftermath.png, clip.mp4 or meta.json truth fields to a model.
"""
import json
import math
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

from seer import env, llm

CASES = env.CASES
CACHE = env.RUNS / "vlm_pan"
BASE_CACHE = env.RUNS / "vlm_baseline"
CLIPS = env.RUNS / "physics_lab"
OBL_CLIPS = env.RUNS / "pan_judge_oblique"  # arm O1 (S1 wording, pole-mounted view), stored under S1/
OBL_CASES = CASES.parent / "cases_oblique"
OBST_CASES = CASES.parent / "cases_obstacle"
OBST_CLIPS = env.RUNS / "vlm_pan_obstacle"  # vlm_pan.gen_obstacle: R3 + van sentence, K = 4, all seeds used
HARD_CASES = CASES.parent / "cases_hard"
HARD_CLIPS = env.RUNS / "pan_hard"  # CARLA agent's clips (R3 + moving-van sentence), arm dir R3van
HARD_PAIRS = ["tbone_t10_j189a_v0_rB_chain", "leftturn_t10_j189b_v1_rB_chain"]
EQ_PAIRS = ["tbone_t10_j189a_v0_rB_eq3p0", "tbone_t10_j189a_v2_rB_eq3p0", "tbone_t10_j189b_v0_rA_eq3p0",
            "tbone_t10_j23a_v0_rA_eq3p0", "tbone_t10_j23a_v2_rA_eq3p0"]  # equal-travel set, reported separately
OBST_PAIRS = ["tbone_t10_j189a_v0_rB", "tbone_t10_j189a_v2_rB", "tbone_t10_j189b_v2_rA"]
OUT_JSON = Path(__file__).resolve().parents[1] / "docs" / "vlm-pan.json"

HELDOUT_PAIRS = ["tbone_t10_j189a_v0_rA", "leftturn_t10_j532a_v0_rA", "tbone_t10_j23c_v0_rA",
                 "sideswipe_t10_j10_v1_rA", "leftturn_t10_j189a_v1_rA", "leftturn_t10_j189a_v1_rB",
                 "leftturn_t10_j189b_v0_rA", "tbone_t10_j189a_v0_rB", "tbone_t10_j189a_v2_rB",
                 "tbone_t10_j189b_v2_rA", "sideswipe_t10_j10_v1_rB"]
CALIB_PAIRS = ["leftturn_t10_j189b_v0_rB", "leftturn_t10_j189b_v1_rB", "leftturn_t10_j23a_v0_rA",
               "leftturn_t10_j23a_v1_rA", "leftturn_t10_j23a_v1_rB", "leftturn_t10_j532a_v1_rB",
               "leftturn_t10_j532b_v0_rA", "leftturn_t10_j532b_v1_rB", "leftturn_t10_j719a_v0_rA",
               "leftturn_t10_j719a_v1_rB", "leftturn_t10_j719b_v0_rA", "leftturn_t10_j719b_v1_rB",
               "tbone_t10_j23a_v2_rA", "tbone_t10_j23c_v2_rA"]
MODELS = {"astra": ("openai", "gpt-6.3-astra"), "carbon": ("gemini", "gemini-4-carbon"),
          "fable": ("claude", "claude-fable-5-2")}
PRICE = {"gpt-6.3-astra": (8.0, 40.0), "claude-fable-5-2": (8.0, 40.0), "gemini-4-carbon": (2.5, 10.0)}
LEVELS = [96, 48, 24]
K = 4

# Byte-identical copy of baseline/vlm.py PROMPT.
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

# baseline/vlm.py after_only edits, reproduced exactly
AFTER_EV = "- Image 1: the aftermath, showing where the cars stopped. (No earlier image is available.)"

PAN_BLOCK = """Additional evidence: replays from a video world model (FastPAN2). Starting from {start}, the world model was
asked to play out each statement. Images {a0}-{a1} are the final frames of 4 independent replays of statement A (where
the world model predicts the cars end up if statement A is true). Images {b0}-{b1} are the final frames of 4
independent replays of statement B. World-model replays can be imperfect (cars may drift, distort or vanish).
Use them as one input when comparing each statement with where the cars actually stopped in image {after}.

"""


def pan_frames(pair, root=None):
    """Frozen rule: the K lowest seeds whose A and B S1 clips are both tracker-valid."""
    seeds = {}
    if root == OBST_CLIPS:  # no tracker validation on obstacle clips: all K seeds, same seeds for both stories
        fr = {L: [last_frame(root / pair / "R3" / f"{L}_s{k}") for k in range(1, K + 1)] for L in "AB"}
        return {"seeds": list(range(1, K + 1)), **fr}
    if root == HARD_CLIPS:  # K lowest seeds with both stories' clips present (no tracker filter)
        dd = root / pair / ("R3van" if (root / pair / "R3van").exists() else "R3")
        ok = sorted(k for k in range(1, 40) if all((dd / f"{L}_s{k}" / "output.mp4").exists() for L in "AB"))[:K]
        assert len(ok) == K, (pair, ok)
        return {"seeds": ok, **{L: [last_frame(dd / f"{L}_s{k}") for k in ok] for L in "AB"}}
    for f in ((root or CLIPS) / pair / "S1").glob("*/ending.json"):
        if "round" in f.parent.name:
            continue
        j = json.loads(f.read_text())
        if j["ending"].get("valid") and (f.parent / "last_frame.png").exists():
            seeds.setdefault(j["seed"], {})[j["story"]] = f.parent / "last_frame.png"
    ok = sorted(s for s, v in seeds.items() if "A" in v and "B" in v)[:K]
    assert len(ok) == K, (pair, ok)
    return {"seeds": ok, "A": [seeds[s]["A"] for s in ok], "B": [seeds[s]["B"] for s in ok]}


def last_frame(d):
    out = d / "last_frame.png"
    if not out.exists():
        import cv2
        cap = cv2.VideoCapture(str(d / "output.mp4"))
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, n - 1))
        ok, fr = cap.read()
        assert ok, d
        cv2.imwrite(str(out), fr)
    return out


def first_frame(d):
    out = d / "first_frame_vlmpan.png"
    if not out.exists():
        import cv2
        ok, fr = cv2.VideoCapture(str(d / "output.mp4")).read()
        assert ok, d
        cv2.imwrite(str(out), fr)
    return out


def degraded(case, w, src=None):
    src = src or CASES / case / "aftermath.png"
    out = CACHE / "degraded" / f"{case}{'' if src.parent.parent == CASES else '_' + src.parent.parent.name}_w{w}.png"
    if not out.exists():
        im = Image.open(src).convert("RGB")
        W, H = im.size
        small = im.resize((w, max(1, round(H * w / W))), Image.BOX)
        out.parent.mkdir(parents=True, exist_ok=True)
        small.resize((W, H), Image.BICUBIC).save(out)
    return out


def strip_speeds(t):
    """Remove speeds, keep the actions ("waiting to turn", "swerved", "barely rolling")."""
    t = re.sub(r"(was|were) doing about \d+ mph and ", "", t)
    t = re.sub(r", (at )?about \d+ mph,", ",", t)
    t = re.sub(r" (at )?about \d+ mph", "", t)
    t = re.sub(r",? ?\d+ mph", "", t)
    assert "mph" not in t and not re.search(r"\d", t), t
    return t


def lowres(path, name, w=160):
    out = CACHE / "degraded" / f"{name}_lo{w}.png"
    if not out.exists():
        im = Image.open(path).convert("RGB")
        W, H = im.size
        out.parent.mkdir(parents=True, exist_ok=True)
        im.resize((w, round(H * w / W)), Image.BOX).save(out)
    return out


def cropped(case, pad=12):
    """Aftermath cropped to the two cars (largest red and largest blue blob found in the image itself; no truth
    file used), so lane lines, kerbs and the junction are mostly cut away. Upscaled so the long side is 768 px."""
    out = CACHE / "degraded" / f"{case}_crop.png"
    if not out.exists():
        import numpy as np
        import cv2
        im = Image.open(CASES / case / "aftermath.png").convert("RGB")
        a = np.asarray(im).astype(int)
        r, g, b = a[..., 0], a[..., 1], a[..., 2]
        boxes = []
        for m in ((r > 130) & (r > g + 60) & (r > b + 50), (b > 120) & (b > r + 50) & (b > g + 30)):
            n, lab, stats, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8), connectivity=8)
            if n > 1:
                k = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
                x, y, bw, bh = stats[k, :4]
                boxes.append((x, y, x + bw, y + bh))
        x0 = max(0, min(bb[0] for bb in boxes) - pad); y0 = max(0, min(bb[1] for bb in boxes) - pad)
        x1 = min(im.size[0], max(bb[2] for bb in boxes) + pad); y1 = min(im.size[1], max(bb[3] for bb in boxes) + pad)
        c = im.crop((x0, y0, x1, y1))
        f = 768 / max(c.size)
        out.parent.mkdir(parents=True, exist_ok=True)
        c.resize((round(c.size[0] * f), round(c.size[1] * f)), Image.BICUBIC).save(out)
    return out


def build(case, mode="both", pan=None, w=None):
    """mode: both | after_only. pan: None | 'P' | 'shuf'. w (degradation): None (full) | 'w24' (aftermath 24 px)
    | 'nospeed' (speeds removed from statements) | 'crop' (aftermath cropped to the cars) | 'lo160' (both stills
    160 px) | 'obl' (oblique-camera stills and oblique PAN replays) | 'ns_crop' (nospeed + crop). Applied identically to V, P and shuf."""
    toks = set({"nospeed": "ns"}.get(t, t) for t in (w or "").split("_") if t)
    d = (OBL_CASES if "obl" in toks else OBST_CASES if "obst" in toks else HARD_CASES if "hard" in toks else CASES) / case
    meta = json.loads((d / "meta.json").read_text())
    cols = {k: meta["cars"][k]["colour"] for k in ("A", "B")}
    stories = {k: (d / f"story_{k}.txt").read_text().strip() for k in ("A", "B")}
    if "ns" in toks:
        stories = {k: strip_speeds(v) for k, v in stories.items()}
    prompt = PROMPT.format(col_a=cols["A"], col_b=cols["B"], story_a=stories["A"], story_b=stories["B"])
    if "obl" in toks:
        prompt = prompt.replace("fixed overhead camera", "fixed pole-mounted camera")
    pre, after = d / "pre_crash.png", d / "aftermath.png"
    wt = [t for t in toks if t.startswith("w") and t[1:].isdigit()]
    if wt:
        after = degraded(case, int(wt[0][1:]), after)
    if "crop" in toks:
        assert d.parent == CASES
        after = cropped(case)
    if "lo160" in toks:
        pre, after = lowres(d / "pre_crash.png", case + "_pre"), lowres(after, case + "_after")
    imgs = [pre, after]
    if mode == "after_only":
        prompt = prompt.replace("- Image 1: the scene 3 s before the crash.\n- Image 2: the aftermath, showing where the "
                                "cars stopped.", AFTER_EV).replace("in image 2", "in the image").replace(
            ", same view in both images", "")
        imgs = [after]
    if pan and pan != "rerun":  # "rerun" = V again (noise estimate), cached separately
        fr = pan_frames(case.rsplit("_", 1)[0], OBL_CLIPS if "obl" in toks else OBST_CLIPS if "obst" in toks
                        else HARD_CLIPS if "hard" in toks else CLIPS)
        sa, sb = ("B", "A") if pan == "shuf" else ("A", "B")
        if pan == "sham":  # post-hoc placebo: same wording, but each replay shown at its FIRST frame (no motion)
            fr = {L: [first_frame(f.parent) for f in fr[L]] for L in "AB"}
        n = len(imgs)
        block = PAN_BLOCK.format(start="image 1" if mode == "both" else "the scene 3 s before the crash (not shown)",
                                 a0=n + 1, a1=n + K, b0=n + K + 1, b1=n + 2 * K, after=n)
        i = prompt.index("Reply with JSON only")
        prompt = prompt[:i] + block + prompt[i:]
        imgs = imgs + fr[sa] + fr[sb]
    return prompt, imgs


def truth(case):
    for root in (CASES, OBST_CASES, HARD_CASES):  # scoring only (obstacle ids repeat main ids; truths checked equal)
        if (root / case).exists():
            return json.loads((root / case / "meta.json").read_text())["true_story"]


def tag(name, case, mode, pan, w):
    return f"{name}__{mode}__{pan or 'V'}__{w or 'full'}__{case}.json"


def base_path(name, case, mode):
    return BASE_CACHE / f"{name}{'' if mode == 'both' else '_' + mode}__{case}.json"


def one_call(name, case, mode="both", pan=None, w=None):
    if pan is None and w is None:  # V on undegraded evidence = the baseline's own cached call
        p = base_path(name, case, mode)
        if p.exists():
            return json.loads(p.read_text())
    path = CACHE / tag(name, case, mode, pan, w)
    if path.exists():
        rec = json.loads(path.read_text())
        if not rec.get("failed"):  # failed calls (API outage, upload timeout) are retried, never scored
            return rec
    prov, model = MODELS[name]
    prompt, images = build(case, mode, pan, w)
    rec = {"model": model, "case": case, "mode": mode, "pan": pan, "w": w, "attempts": [], "cost_usd": 0.0}
    for _ in range(2):
        t0 = time.time()
        try:
            text, tin, tout = llm._FN[prov](model, prompt, None, images, True, 16000)
            pi, po = PRICE[model]
            rec["cost_usd"] += (tin or 0) * pi / 1e6 + (tout or 0) * po / 1e6
            data = llm.parse_json(text)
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
    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rec, indent=1))
    return rec


def cases_of(pairs):
    return [f"{p}_{s}" for p in pairs for s in ("tx", "ty")]


def run_jobs(jobs, workers=int(os.environ.get("VLM_PAN_WORKERS", 10))):
    with ThreadPoolExecutor(workers) as ex:
        for r in ex.map(lambda j: one_call(*j), jobs):
            print(r["model"], r.get("mode"), r.get("pan"), r.get("w"), r["case"], r["verdict"], flush=True)


def wilson(k, n, z=1.96):
    if n == 0:
        return [None, None]
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [round(c - h, 3), round(c + h, 3)]


def metrics(recs, cases):
    v = {c: recs[c]["verdict"] if recs.get(c) else "cant_tell" for c in cases}
    n = len(cases)
    dec = [c for c in cases if v[c] in ("A", "B")]
    right = sum(v[c] == truth(c) for c in dec)
    pairs = sorted({c.rsplit("_", 1)[0] for c in cases})
    flips = sum(all(v[f"{p}_{s}"] == truth(f"{p}_{s}") for s in ("tx", "ty")) for p in pairs)
    wflips = sum(all(v[f"{p}_{s}"] in ("A", "B") and v[f"{p}_{s}"] != truth(f"{p}_{s}") for s in ("tx", "ty"))
                 for p in pairs)
    confs = [recs[c].get("confidence") for c in cases if recs.get(c) and isinstance(recs[c].get("confidence"), (int, float))]
    return {"cases": n, "decided": len(dec), "decided_pct": round(100 * len(dec) / n, 1), "correct": right,
            "wrong": len(dec) - right, "acc_on_decided": round(right / len(dec), 3) if dec else None,
            "acc_on_decided_wilson": wilson(right, len(dec)), "acc_all": round(right / n, 3),
            "wrong_rate": round((len(dec) - right) / n, 3), "wrong_rate_wilson": wilson(len(dec) - right, n),
            "pairs": len(pairs), "pair_flips": flips, "pair_flips_wilson": wilson(flips, len(pairs)),
            "wrong_flips": wflips, "mean_conf": round(sum(confs) / len(confs), 3) if confs else None,
            "verdicts": v}


_PHYS = {}


def physics(case, w):
    """Physics ABC verdict at eps 3.0 m (pan-judge files): A / B / None."""
    key = "abc_oblique" if "obl" in (w or "").split("_") else "abc_all"
    if key not in _PHYS:
        _PHYS[key] = {r["case"]: r for r in json.loads((env.RUNS / "pan_judge" / f"{key}.json").read_text())["rows"]}
    r = _PHYS[key].get(case)
    if not r:
        return None
    a, b = r["lr"]["3.0"]["acc_A"], r["lr"]["3.0"]["acc_B"]
    return "A" if a > b else "B" if b > a else None


def seer_row(verdicts, cases, w):
    """Verdict only when VLM and physics agree, else refer."""
    dec = right = 0
    for c in cases:
        ph = physics(c, w)
        if ph and verdicts[c] == ph:
            dec += 1
            right += ph == truth(c)
    n = len(cases)
    return {"cases": n, "decided": dec, "decided_pct": round(100 * dec / n, 1), "correct": right, "wrong": dec - right,
            "acc_on_decided": round(right / dec, 3) if dec else None, "acc_on_decided_wilson": wilson(right, dec),
            "refer_pct": round(100 * (n - dec) / n, 1)}


def discord(base, arm, cases):
    out = {"right_to_wrong": [], "right_to_abstain": [], "not_right_to_right": [], "changed": 0}
    for c in cases:
        b, a, t = base["verdicts"][c], arm["verdicts"][c], truth(c)
        out["changed"] += a != b
        if b == t and a not in (t, "cant_tell"):
            out["right_to_wrong"].append(c)
        elif b == t and a == "cant_tell":
            out["right_to_abstain"].append(c)
        elif b != t and a == t:
            out["not_right_to_right"].append(c)
    return out


def load_all(name, cases, mode, pan, w):
    out = {}
    for c in cases:
        if pan is None and w is None and base_path(name, c, mode).exists():
            p = base_path(name, c, mode)
        else:
            p = CACHE / tag(name, c, mode, pan, w)
        r = json.loads(p.read_text()) if p.exists() else None
        out[c] = None if (r is None or r.get("failed")) else r  # failed calls count as missing, never as cant_tell
    return out


SCREEN = ["nospeed", "crop", "lo160", "obl", "ns_crop", "ns_w24", "obl_ns"]
SCREEN2 = ["w24", "crop", "ns_crop", "ns_w24", "obl_ns"]  # second model (fable) screened on these only


def cases_for(pairs, w):
    """Oblique: only pairs with oblique stills (and, for held-out, clips); others unchanged."""
    if "obl" not in (w or "").split("_"):
        return cases_of(pairs)
    return [c for c in cases_of(pairs) if (OBL_CASES / c).exists()]


def chosen_level():
    f = CACHE / "chosen_level.json"
    return "w%d" % json.loads(f.read_text())["w"] if f.exists() else None


def calib():
    cs = cases_of(CALIB_PAIRS)
    run_jobs([("astra", c, "both", None, "w%d" % w) for w in LEVELS for c in cs])
    res = {w: metrics(load_all("astra", cs, "both", None, "w%d" % w), cs) for w in LEVELS}
    accs = {w: res[w]["acc_all"] for w in LEVELS}
    if all(a >= 0.9 for a in accs.values()):
        pick = 24
    elif all(a <= 0.5 for a in accs.values()):
        pick = 96
    else:
        pick = min(LEVELS, key=lambda w: (abs(accs[w] - 0.7), -w))
    (CACHE / "chosen_level.json").write_text(json.dumps({"w": pick, "acc_all": accs}))
    print("calibration acc_all", accs, "->", pick)


def screen():
    jobs = [("astra", c, "both", None, w) for w in SCREEN for c in cases_for(CALIB_PAIRS, w)]
    jobs += [("fable", c, "both", None, w) for w in SCREEN2 for c in cases_for(CALIB_PAIRS, w)]
    run_jobs(jobs)


def selected():
    f = CACHE / "selected.json"
    return json.loads(f.read_text()) if f.exists() else []


def conditions():
    conds = [("full", "both", None)]
    w = chosen_level()
    if w:
        conds.append((f"lowres_{w}", "both", w))
    conds.append(("after_only", "after_only", None))
    conds += [(w, "both", w) for w in selected()]
    return conds


def heldout(models=("astra", "fable"), only=None):
    jobs = []
    for cname, mode, w in conditions():
        if only and only not in (cname, mode, w, "lowres" if w and w.startswith("w") else None):
            continue
        for m in models:
            for pan in (None, "P", "shuf"):
                jobs += [(m, c, mode, pan, w) for c in cases_for(HELDOUT_PAIRS, w)]
    run_jobs(jobs)


def score():
    cs = cases_of(HELDOUT_PAIRS)
    out = {"protocol": "docs/vlm-pan.md", "models": {m: v[1] for m, v in MODELS.items()},
           "pan_seeds": {p: pan_frames(p)["seeds"] for p in HELDOUT_PAIRS},
           "pan_seeds_oblique": {p: pan_frames(p, OBL_CLIPS)["seeds"] for p in HELDOUT_PAIRS
                                 if (OBL_CASES / f"{p}_tx").exists() and (OBL_CLIPS / p).exists()}, "calibration": {}, "heldout": {},
           "cost_usd": 0.0}
    calc = cases_of(CALIB_PAIRS)
    for m in ("astra", "carbon", "fable"):
        for w in ["w%d" % x for x in LEVELS] + SCREEN + ["w24"]:
            cc = cases_for(CALIB_PAIRS, w)
            r = load_all(m, cc, "both", None, w)
            if all(r.values()):
                mm = metrics(r, cc)
                out["calibration"][f"{w}/{m}"] = {k: v for k, v in mm.items() if k != "verdicts"}
                print(f"calib {w:8s} {m:7s} correct {mm['correct']}/{mm['cases']} wrong {mm['wrong']} "
                      f"flips {mm['pair_flips']}/{mm['pairs']} conf {mm['mean_conf']}")
    out["chosen_level"] = chosen_level()
    for cname, mode, w in conditions():
        cs = cases_for(HELDOUT_PAIRS, w)
        for m in MODELS:
            arms = {pan or "V": load_all(m, cs, mode, pan, w) for pan in (None, "P", "shuf")}
            if not all(all(r.values()) for r in arms.values()):
                continue
            ms = {k: metrics(r, cs) for k, r in arms.items()}
            row = {k: {kk: vv for kk, vv in v.items() if kk != "verdicts"} for k, v in ms.items()}
            row["discord_P_vs_V"] = discord(ms["V"], ms["P"], cs)
            row["discord_shuf_vs_V"] = discord(ms["V"], ms["shuf"], cs)
            row["discord_shuf_vs_P"] = discord(ms["P"], ms["shuf"], cs)
            sh = load_all(m, cs, mode, "sham", w)
            if all(v for v in sh.values()):
                msh = metrics(sh, cs)
                row["sham_posthoc"] = {k: v for k, v in msh.items() if k != "verdicts"}
                row["discord_sham_vs_V"] = discord(ms["V"], msh, cs)
            rr = load_all(m, cs, mode, "rerun", w)
            if all(v for v in rr.values()):
                mrr = metrics(rr, cs)
                row["V_rerun_posthoc"] = {k: v for k, v in mrr.items() if k != "verdicts"}
                row["discord_rerun_vs_V"] = discord(ms["V"], mrr, cs)

            row["per_case"] = {c: {"truth": truth(c), "physics": physics(c, w), **{k: ms[k]["verdicts"][c] for k in ms}}
                               for c in cs}
            row["physics_alone"] = metrics({c: {"verdict": physics(c, w) or "cant_tell"} for c in cs}, cs)
            row["physics_alone"].pop("verdicts")
            row["seer_without_pan"] = seer_row(ms["V"]["verdicts"], cs, w)
            row["seer_with_pan"] = seer_row(ms["P"]["verdicts"], cs, w)
            row["cost_usd"] = round(sum(r["cost_usd"] for k, a in arms.items() if k != "V" or w for r in a.values()), 3)
            out["cost_usd"] += row["cost_usd"]
            out["heldout"][f"{cname}/{m}"] = row
            print(f"\n[{cname} / {m}]")
            for k in ("V", "P", "shuf"):
                t = row[k]
                print(f"  {k:5s} correct {t['correct']} wrong {t['wrong']} dec {t['decided_pct']}% acc_dec "
                      f"{t['acc_on_decided']} {t['acc_on_decided_wilson']} flips {t['pair_flips']}/{t['pairs']} "
                      f"{t['pair_flips_wilson']} wflips {t['wrong_flips']} conf {t['mean_conf']}")
            if "sham_posthoc" in row:
                t = row["sham_posthoc"]
                print(f"  sham  correct {t['correct']} wrong {t['wrong']} dec {t['decided_pct']}% flips "
                      f"{t['pair_flips']}/{t['pairs']} conf {t['mean_conf']}")
            print("  P vs V", {k: v for k, v in row["discord_P_vs_V"].items()})
            print("  seer w/o PAN", {k: row["seer_without_pan"][k] for k in ("decided", "correct", "wrong", "refer_pct")},
                  "with PAN", {k: row["seer_with_pan"][k] for k in ("decided", "correct", "wrong", "refer_pct")})
            print("  shuf vs P", {k: v for k, v in row["discord_shuf_vs_P"].items()})
    out["hard_sets"] = {}
    for sname, pairs, w in (("obstacle", OBST_PAIRS, "obst"), ("chain", HARD_PAIRS, "hard"), ("equal_travel", EQ_PAIRS, "hard")):
        pairs = [q for q in pairs if (HARD_CLIPS / q).exists() or w == "obst"]
        for m in ("astra", "fable", "carbon"):
            arms = {}
            for pan in (None, "P", "shuf"):
                ok = [q for q in pairs if all((r := load_all(m, cases_of([q]), "both", pan, w)).values())
                      and not any(v.get("failed") for v in r.values())]
                arms[pan or "V"] = ok
            common = [q for q in pairs if all(q in v for v in arms.values())]
            if not common:
                continue
            cs = cases_of(common)
            ms = {k: metrics(load_all(m, cs, "both", None if k == "V" else k, w), cs) for k in arms}
            row = {k: {kk: vv for kk, vv in v.items() if kk != "verdicts"} for k, v in ms.items()}
            row["pairs_used"] = common
            row["discord_P_vs_V"] = discord(ms["V"], ms["P"], cs)
            row["per_case"] = {c: {"truth": truth(c), **{k: ms[k]["verdicts"][c] for k in ms}} for c in cs}
            out["hard_sets"][f"{sname}/{m}"] = row
            print(f"[{sname} / {m}] pairs {len(common)} " + " | ".join(
                f"{k} {row[k]['correct']}c {row[k]['wrong']}w flips {row[k]['pair_flips']}/{row[k]['pairs']}" for k in ms))
    out["cost_usd"] = round(out["cost_usd"], 3)
    OUT_JSON.write_text(json.dumps(out, indent=1))
    print("calibration", out["calibration"].keys(), "chosen", out["chosen_level"], "cost", out["cost_usd"])
    return out


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "score"
    if cmd == "calib":
        calib()
    elif cmd == "heldout":
        heldout(only=sys.argv[2] if len(sys.argv) > 2 else None)
    elif cmd == "obst":
        cs = cases_of(OBST_PAIRS)
        pans = (None,) if len(sys.argv) < 3 else (None, "P", "shuf")
        run_jobs([(m, c, "both", pan, "obst") for m in ("astra", "fable") for pan in pans for c in cs])
        for m in ("astra", "fable"):
            for pan in pans:
                r = load_all(m, cs, "both", pan, "obst")
                if all(r.values()):
                    mm = metrics(r, cs)
                    print("obst", m, pan or "V", {k: mm[k] for k in ("correct", "wrong", "decided", "pair_flips")}, mm["verdicts"])
    elif cmd == "screen":
        screen()
    elif cmd == "all":  # one pool for everything left (keeps upload bandwidth sane)
        jobs = []
        order = ["ns_w24", "ns_crop", "lowres_w24", "full", "after_only"]  # selected degradations first
        conds = sorted(conditions(), key=lambda t: order.index(t[0]) if t[0] in order else 99)
        for ms in (("astra", "fable"), ("carbon",)):
            for cname, mode, w in conds:
                for m in ms:
                    for pan in (None, "P", "shuf"):
                        jobs += [(m, c, mode, pan, w) for c in cases_for(HELDOUT_PAIRS, w)]
            jobs += [(m, c, "both", pan, "obst") for m in ms for pan in (None, "P", "shuf") for c in cases_of(OBST_PAIRS)]
        jobs += [("carbon", c, "both", None, w) for w in SCREEN2 for c in cases_for(CALIB_PAIRS, w)]
        run_jobs(jobs)
    elif cmd in ("hard", "eq"):
        cs = cases_of(HARD_PAIRS if cmd == "hard" else EQ_PAIRS)
        pans = (None,) if len(sys.argv) < 3 else (None, "P", "shuf")
        ms = ("astra", "fable", "carbon")
        run_jobs([(m, c, "both", pan, "hard") for m in ms for pan in pans for c in cs])
        for m in ms:
            for pan in pans:
                r = load_all(m, cs, "both", pan, "hard")
                if all(r.values()):
                    mm = metrics(r, cs)
                    print(cmd, m, pan or "V", {k: mm[k] for k in ("correct", "wrong", "decided", "pair_flips")}, mm["verdicts"])
    elif cmd == "noise":  # post-hoc: Fable V rerun + Fable sham on ns_crop and after_only
        jobs = []
        for mode, w in (("both", "ns_crop"), ("after_only", None)):
            for pan in ("rerun", "sham"):
                jobs += [("fable", c, mode, pan, w) for c in cases_of(HELDOUT_PAIRS)]
        run_jobs(jobs, workers=10)
    elif cmd == "sham":
        run_jobs([(m, c, "both", "sham", w) for w in ("ns_w24", "w24") for m in ("astra",)
                  for c in cases_of(HELDOUT_PAIRS)], workers=8)
    elif cmd == "carbon":  # Gemini back after the 402 outage: calibration screen + held-out + obstacle for carbon
        run_jobs([("carbon", c, "both", None, w) for w in SCREEN2 for c in cases_for(CALIB_PAIRS, w)]
                 + [("carbon", c, "both", pan, "obst") for pan in (None, "P", "shuf") for c in cases_of(OBST_PAIRS)])
        heldout(models=("carbon",))
    elif cmd == "fable":
        heldout(models=("fable",), only=sys.argv[2] if len(sys.argv) > 2 else None)
    score()
