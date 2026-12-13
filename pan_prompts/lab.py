"""Prompt lab: which FastPAN2 prompt wording gives plausible story roll-outs?

    python3 -m pan_prompts.lab gen --pairs P1 P2 --arms R0 R1 R3 R4 --k 4 [--seconds 8]
    python3 -m pan_prompts.lab gen --pairs P1 P2 --arms R2 --k 4      # needs R1 clips (harvested rewrite captions)
    python3 -m pan_prompts.lab score
    python3 -m pan_prompts.lab report                                  # docs/prompt-lab.json + table on stdout
    python3 -m pan_prompts.lab sheet <clip_dir> [...]                  # contact sheets

Arms (all story arms; same template for both stories of a pair, generated from the _tx start frame):
  R0   rewrite mode, short plain prompt (one sentence per driver)
  R1   rewrite mode, medium plain prompt (layout + speeds + inputs + brake to a stop)
  R2   raw mode, PAN's own rewritten caption from the R1 seed-1 clip, rendered with seeds 1..k
       (R1 seed s == R2 seed s is pixel-identical: rewrite mode is rewrite -> raw render, so R2 fixes the
       caption and varies only the render seed)
  R3   raw, builder variant "rich" (layout in image terms, models/masses, km/h, physics wording)
  R4   raw, builder variant "rich_fine" (1 s slices, image-space trajectories)
  S1   raw, builder variant "base" (physics-lab S1-style reference)
  CC   raw, "rich_cctv" (real traffic-camera wording)       CF  raw, "rich_fine_cctv"
  ZM   raw, "rich" on a cropped + upscaled start frame (cars larger; homography remapped)
  EA/EB/EC/ED  R3 with "only two cars" wording: positive+restated / none / closed test road style / subjects say
       exactly two vehicles (extra-car axis)
  RT   raw, "rich_turn": R3 + nose direction before/after each slice
  RN   raw, "rich_nomeet": R3 without the sentences saying the cars arrive at one spot / meet (ablation)
  any arm can take a length suffix: R3@12 = 12 s clip.
Clips: /Users/mns/developer/pan2-setup/runs/prompt_lab/<pair>/<arm>/<story>_s<seed>/ (gitignored).
Endings come from physics/track.py on every frame; nothing from the aftermath goes into a caption.
"""
import argparse
import json
import math
import os
import sys
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from pan_prompts import builder as B
from pan_prompts import cases as C

ROOT = C.ROOT
LAB = ROOT / "runs" / "prompt_lab"
MY_BUDGET = int(os.environ.get("PROMPT_LAB_BUDGET", 450))
DOCS = Path(__file__).resolve().parent.parent / "docs"
SIGMA_POS, SIGMA_H = 3.5, 45.0
CAR_DIMS = {"vehicle.tesla.model3": (4.79, 2.16, 1850.0), "vehicle.audi.tt": (4.18, 1.99, 1400.0)}
ARMS = {"R0": ("rewrite", "short"), "R1": ("rewrite", "medium"), "R2": ("raw", "harvest"),
        "R3": ("raw", "rich"), "R4": ("raw", "rich_fine"), "S1": ("raw", "base"), "CC": ("raw", "rich_cctv"),
        "CF": ("raw", "rich_fine_cctv"), "ZM": ("raw", "rich"), "RN": ("raw", "rich_nomeet"), "RT": ("raw", "rich_turn"),
        "EA": ("raw", "rich_pos"), "EB": ("raw", "rich_none"), "EC": ("raw", "rich_closed"), "ED": ("raw", "rich_subj")}
_lk = threading.Lock()


def log(m):
    print(time.strftime("%H:%M:%S"), m, flush=True)


def _clean(o):
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if hasattr(o, "item") and not hasattr(o, "__len__"):
        o = o.item()
    if isinstance(o, float) and not math.isfinite(o):
        return None
    return o


def jdump(o, p):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(_clean(o), indent=1, allow_nan=False, default=str))


def _reactor():
    """Import seer.reactor with its global ledger budget lifted; this lab enforces its own MY_BUDGET."""
    from seer import env
    led = env.CACHE / "ledger.jsonl"
    used = sum(1 for _ in led.open()) if led.exists() else 0
    os.environ["SEER_CLIP_BUDGET"] = str(used + MY_BUDGET + 10)
    from seer import reactor
    return reactor


def my_spent():
    f = LAB / "ledger.jsonl"
    return sum(1 for _ in f.open()) if f.exists() else 0


# ---------------------------------------------------------------- zoom (crop + upscale) start frame
def zoom_frame(case, factor=0.7):
    """builder.zoom_start_frame on a dataset case. Returns (png path, pixel_to_ground for the new image)."""
    p = LAB / "_frames" / f"{case['id']}_zoom{int(factor * 100)}.png"
    p.parent.mkdir(parents=True, exist_ok=True)
    out, sfm = B.zoom_start_frame(case["pre_crash"], C.sfm_from_case(case), p, factor)
    return out, sfm["pixel_to_ground"]


# ---------------------------------------------------------------- caption per arm
def arm_parse(arm):
    base, _, sec = arm.partition("@")
    return base, int(sec) if sec else None


def make_job(pid, arm, letter, seed, seconds):
    base, sec = arm_parse(arm)
    seconds = sec or seconds
    case = C.load(pid + "_tx")
    frame, Hm = case["pre_crash"], case["truth"]["pixel_to_ground"]
    sfm = C.sfm_from_case(case)
    story = C.story_from_case(case, letter, seconds)
    mode, kind = ARMS[base]
    if base == "ZM":
        frame, Hm = zoom_frame(case)
        sfm = {**sfm, "pixel_to_ground": Hm}
    if kind in ("short", "medium"):
        cap = B.plain_prompt(story, sfm, kind, seconds)
    elif kind == "harvest":
        src = LAB / pid / (f"R1@{seconds}" if sec else "R1") / f"{letter}_s1" / "result.json"
        r = _reactor()
        cap = r.clip_info(src).get("caption") if src.exists() else None
        if not cap:
            return None
        if not isinstance(cap, str):
            cap = json.dumps(cap, separators=(",", ":"), ensure_ascii=False)
        if B.lint(cap):
            log(f"skip harvested caption with outcome words {B.lint(cap)}: {src}")
            return None
    else:
        cap = B.serialize(B.build_caption(story, sfm, kind, seconds))
    d = LAB / pid / arm / f"{letter}_s{seed}"
    return {"pair": pid, "arm": arm, "story": letter, "seed": seed, "seconds": seconds, "mode": mode,
            "caption": cap, "frame": str(frame), "pixel_to_ground": Hm, "dir": str(d),
            "true_story_tx": case["meta"]["true_story"]}


def run_job(job):
    r = _reactor()
    d = Path(job["dir"])
    if (d / "output.mp4").exists():
        return "have"
    spec = r.make_spec(job["caption"], job["seed"], job["seconds"], job["frame"], job["mode"])
    h = r.spec_hash(spec)
    if not (r.env.CACHE / h / "output.mp4").exists():
        with _lk:
            if my_spent() >= MY_BUDGET:
                return "budget"
            with (LAB / "ledger.jsonl").open("a") as f:
                f.write(json.dumps({"t": time.time(), "spec": h, "dir": job["dir"]}) + "\n")
    jdump({k: v for k, v in job.items()}, d / "job.json")
    res = r.generate(spec, d)
    info = r.clip_info(d / "result.json") if (d / "result.json").exists() else {}
    job2 = {**job, "result": res, "used_caption": info.get("caption"), "rewrite_status": info.get("rewrite_status")}
    jdump(job2, d / "job.json")
    log(f"{job['pair'][:22]} {job['arm']} {job['story']} s{job['seed']}: {res['status']} {res.get('error') or ''}")
    return res["status"]


def cmd_gen(a):
    LAB.mkdir(parents=True, exist_ok=True)
    jobs = []
    for pid in a.pairs:
        for arm in a.arms:
            for L in "AB":
                for s in range(1, a.k + 1):
                    j = make_job(pid, arm, L, s, a.seconds)
                    if j is None:
                        log(f"skip {pid} {arm} {L} s{s}: no source caption")
                        continue
                    jobs.append(j)
    log(f"{len(jobs)} jobs; lab clips spent so far {my_spent()}/{MY_BUDGET}")
    if a.dry:
        for j in jobs[:4]:
            print(j["arm"], j["mode"], j["caption"][:300])
        return
    with ThreadPoolExecutor(a.workers) as ex:
        st = list(ex.map(run_job, jobs))
    log({s: st.count(s) for s in set(st)})


# ---------------------------------------------------------------- scoring
def D(err):
    if not err or any(err[k] is None for k in "AB"):
        return None
    return sum((err[k]["pos_m"] / SIGMA_POS) ** 2 + (err[k]["heading180_deg"] / SIGMA_H) ** 2 for k in "AB")


def score_dir(d, cases_cache):
    from physics import metrics as M
    from physics import track as T
    job = json.loads((d / "job.json").read_text())
    frames, fps = T.read_frames(d / "output.mp4")
    frames, fps = frames[::2], fps / 2  # 12 fps is enough for endings/contact and halves tracking time
    Hm = np.asarray(job["pixel_to_ground"], float)
    if frames:
        fh, fw = frames[0].shape[:2]
        fr = Path(job["frame"])
        if not fr.exists():  # scoring on another machine: remap the laptop path
            fr = ROOT / fr.relative_to("/Users/mns/developer/pan2-setup")
        ref = cv2.imread(str(fr))
        rh, rw = ref.shape[:2]
        if (fh, fw) != (rh, rw):  # video at a different size than the start frame
            Hm = Hm @ np.linalg.inv(np.diag([fw / rw, fh / rh, 1.0]))
    tx = cases_cache(job["pair"] + "_tx")
    tr = T.track_clip(None, Hm.tolist(), start=tx["truth"]["pre"], frames=frames, fps=fps)
    end = T.ending(tr)
    traj = [{k: f[k] for k in "AB"} for f in tr["frames"]]
    dm = [CAR_DIMS.get(tx["meta"]["cars"][k]["model"], (4.6, 2.0, 1600.0)) for k in "AB"]
    phys = M.physics_scores(traj, [x[:2] for x in dm], [x[2] for x in dm], 1 / fps)
    used = job.get("used_caption") or job["caption"]
    used = used if isinstance(used, str) else json.dumps(used)
    out = {"pair": job["pair"], "arm": job["arm"], "story": job["story"], "seed": job["seed"], "seconds": job["seconds"],
           "mode": job["mode"], "rewrite_status": job.get("rewrite_status"), "valid": end["valid"],
           "reasons": end.get("reasons"), "contact": phys["contact"], "Jp": phys["Jp"], "JE": phys["JE"],
           "lint_used": B.lint(used), "used_len": len(used), "per_case": {}}
    # moved at all? (PAN sometimes freezes cars)
    mv = {}
    for k in "AB":
        seen = [f[k] for f in tr["frames"] if f[k]]
        mv[k] = round(math.hypot(seen[-1]["x"] - seen[0]["x"], seen[-1]["y"] - seen[0]["y"]), 2) if len(seen) > 1 else None
    out["moved_m"] = mv
    for suf in ("_tx", "_ty"):
        c = cases_cache(job["pair"] + suf)
        err = M.end_error({k: end.get(k) for k in "AB"}, c["truth"]["rest"]) if end["valid"] else None
        out["per_case"][c["id"]] = {"true_story": c["meta"]["true_story"], "D": D(err),
                                    "pos_m": (np.mean([err[k]["pos_m"] for k in "AB"]) if err and all(err.values()) else None)}
    jdump(out, d / "score.json")
    return out


def all_dirs():
    return sorted(p.parent for p in LAB.glob("*/*/*/output.mp4"))


def _score_one(d):
    cache = {}

    def cc(cid):
        if cid not in cache:
            cache[cid] = C.load(cid)
        return cache[cid]
    try:
        r = score_dir(Path(d), cc)
        return f"scored {Path(d).relative_to(LAB)} valid={r['valid']} contact={r['contact']}"
    except Exception as e:  # noqa: BLE001
        return f"score fail {d}: {e}"


def cmd_score(a):
    from concurrent.futures import ProcessPoolExecutor
    todo = []
    for d in all_dirs():
        if (d / "score.json").exists() and not a.force:
            continue
        if "result" not in json.loads((d / "job.json").read_text()):
            continue  # still being written
        todo.append(str(d))
    with ProcessPoolExecutor(a.workers) as ex:
        for m in ex.map(_score_one, todo):
            log(m)
    log(f"scored {len(todo)} clips")


def rows():
    out = []
    for d in all_dirs():
        if not (d / "score.json").exists():
            continue
        r = json.loads((d / "score.json").read_text())
        j = json.loads((d / "job.json").read_text())
        used = j.get("used_caption") or j["caption"]
        r["lint_used"] = B.lint(used if isinstance(used, str) else json.dumps(used))  # full words, current list
        r["dir"] = str(d)
        ex = d / "extras.json"
        r["extras"] = json.loads(ex.read_text()) if ex.exists() else None
        out.append(r)
    return out


def _md(v):
    v = [float(x) for x in v if x is not None]
    return round(float(np.median(v)), 2) if v else None


def summarize(R, arms=None):
    out = {}
    by = defaultdict(list)
    for r in R:
        by[r["arm"]].append(r)
    for arm, g0 in sorted(by.items()):
        if arms and arm not in arms:
            continue
        tainted = [r for r in g0 if r["lint_used"]]
        g = [r for r in g0 if not r["lint_used"]]  # outcome-word rule: metrics on clean clips only
        if not g:
            out[arm] = {"clips": len(g0), "tainted": len(tainted)}
            continue
        et, ef = [], []
        flips, called = {}, 0
        for r in g:
            for cid, pc in r["per_case"].items():
                (et if pc["true_story"] == r["story"] else ef).append(pc["pos_m"])
        pairs = sorted({r["pair"] for r in g})
        for pid in pairs:
            picks = {}
            for suf in ("_tx", "_ty"):
                cid = pid + suf
                med = {}
                for L in "AB":
                    ds = [r["per_case"][cid]["D"] for r in g if r["pair"] == pid and r["story"] == L
                          and cid in r["per_case"] and r["per_case"][cid]["D"] is not None]
                    med[L] = float(np.median(ds)) if ds else None
                tr = next(r["per_case"][cid]["true_story"] for r in g if r["pair"] == pid and cid in r["per_case"])
                if med["A"] is None or med["B"] is None:
                    picks[cid] = (None, tr)
                else:
                    picks[cid] = ("A" if med["A"] < med["B"] else "B", tr)
            ok = [p == t for p, t in picks.values()]
            flips[pid] = ("no call" if any(p is None for p, _ in picks.values())
                          else "flip correct" if all(ok) else "flip wrong" if not any(ok) else "same pick")
        n = len(g)
        out[arm] = {"clips": len(g0), "clean_clips": n, "tainted": len(tainted),
                    "tainted_words": sorted({w for r in tainted for w in r["lint_used"]}),
                    "tainted_dirs": [r["dir"] for r in tainted], "pairs": pairs, "valid_pct": round(100 * sum(r["valid"] for r in g) / n),
                    "contact_pct": round(100 * sum(r["contact"] for r in g) / n),
                    "contact_valid_pct": round(100 * sum(r["contact"] and r["valid"] for r in g) / n),
                    "end_err_true_m": _md(et), "end_err_false_m": _md(ef), "n_valid": sum(r["valid"] for r in g),
                    "pair_flips": flips,
                    "extra_car_pct": (round(100 * np.mean([r["extras"]["extra_car"] for r in g if r.get("extras")
                                                         and "extra_car" in r["extras"]]))
                                      if any(r.get("extras") and "extra_car" in r["extras"] for r in g) else None),
                    "n_extras_checked": sum(1 for r in g if r.get("extras") and "extra_car" in r["extras"]),
                    "flip_correct": f"{sum(v == 'flip correct' for v in flips.values())}/{len(flips)}",
                    "median_used_len": _md([r["used_len"] for r in g])}
    return out


DEV = ["leftturn_t10_j189a_v0_rA", "tbone_t10_j23b_v0_rB"]


def _table(S):
    print("| arm | clips (clean) | tainted: outcome words in used caption | valid | contact | contact&valid | "
          "extra car (n checked) | end err true (m) | end err false (m) | pair flips correct |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for arm, s in S.items():
        if "valid_pct" not in s:
            print(f"| {arm} | {s['clips']} (0) | {s['tainted']} | - | - | - | - | - | - | - |")
            continue
        print(f"| {arm} | {s['clips']} ({s['clean_clips']}) | {s['tainted']} {s['tainted_words'] or ''} | {s['valid_pct']}% | "
              f"{s['contact_pct']}% | {s['contact_valid_pct']}% | {s['extra_car_pct']}% ({s['n_extras_checked']}) | "
              f"{s['end_err_true_m']} | {s['end_err_false_m']} | {s['flip_correct']} |")


FRESH = ["tbone_t10_j189a_v0_rA", "leftturn_t10_j532a_v0_rA", "tbone_t10_j23c_v0_rA"]  # generated after BEST was set


def usable(r):
    """Valid track and no extra car seen: what the engine would keep after screening seeds."""
    return r["valid"] and not (r.get("extras") or {}).get("extra_car", False)


def screening(R):
    out = {}
    for arm in sorted({r["arm"] for r in R}):
        g = [r for r in R if r["arm"] == arm and not r["lint_used"] and r.get("extras") and "extra_car" in r["extras"]]
        if not g:
            continue
        ex = [r for r in g if r["extras"]["extra_car"]]
        nx = [r for r in g if not r["extras"]["extra_car"]]
        u = [r for r in g if usable(r)]
        S = summarize(u, [arm]).get(arm, {})
        out[arm] = {"n": len(g), "usable_pct": round(100 * len(u) / len(g)),
                    "valid_if_extra_pct": round(100 * np.mean([r["valid"] for r in ex])) if ex else None,
                    "valid_if_no_extra_pct": round(100 * np.mean([r["valid"] for r in nx])) if nx else None,
                    "flips_usable": S.get("flip_correct"), "pair_flips_usable": S.get("pair_flips")}
    return out


def cmd_report(a):
    R = rows()
    dev = summarize([r for r in R if r["pair"] in DEV])
    held = summarize([r for r in R if r["pair"] not in DEV])
    print("## dev pairs")
    _table(dev)
    print("\n## held-out pairs")
    _table(held)
    fresh = summarize([r for r in R if r["pair"] in FRESH])
    print("\n## fresh held-out pairs (generated after the pick)")
    _table(fresh)
    scr = {"dev": screening([r for r in R if r["pair"] in DEV]), "heldout": screening([r for r in R if r["pair"] not in DEV])}
    print("\n## seed screening (usable = valid and no extra car)")
    for split, d in scr.items():
        for arm, v in d.items():
            print(split, arm, {k: v[k] for k in ("n", "usable_pct", "valid_if_extra_pct", "valid_if_no_extra_pct", "flips_usable")})
    if a.out:
        jdump({"generated": time.strftime("%Y-%m-%d %H:%M"), "lab_clips_spent": my_spent(), "dev_pairs": DEV,
               "fresh_heldout_pairs": FRESH, "arms_dev": dev, "arms_heldout": held, "arms_fresh_heldout": fresh,
               "seed_screening": scr, "rows": R}, DOCS / "prompt-lab.json")


# ---------------------------------------------------------------- rewrite mining
MINE_TERMS = ["converge", "clos", "gap", "toward", "directly", "path", "brak", "stop", "momentum", "accelerat",
              "swerv", "turn", "cross", "inch", "creep", "speed", "mph", "km/h", "contact", "touch", "meet", "same spot",
              "yellow", "slow", "sharp", "rapid", "as the clip ends", "collid", "crash", "hit", "impact"]


def cmd_mine(a):
    """PAN's own rewritten captions (rewrite arms): which phrases go with contact / valid clips?"""
    R = []
    for d in all_dirs():
        j = json.loads((d / "job.json").read_text())
        if j["mode"] != "rewrite" or not (d / "score.json").exists() or not j.get("used_caption"):
            continue
        s = json.loads((d / "score.json").read_text())
        try:
            cap = json.loads(j["used_caption"])
            ev = cap.get("events", [])
        except ValueError:
            cap, ev = {}, []
        txt = " ".join(e.get("event_description", "") + " " + " ".join(x.get("action", "") for x in e.get("contained_actions", []))
                       for e in ev).lower()
        R.append({"dir": str(d), "contact": s["contact"], "valid": s["valid"], "n_events": len(ev), "events_text": txt,
                  "len": len(j["used_caption"]), "lint": s["lint_used"]})
    out = {"n": len(R), "terms": {}}
    base_c = np.mean([r["contact"] for r in R]) if R else None
    for t in MINE_TERMS:
        w = [r for r in R if t in r["events_text"]]
        wo = [r for r in R if t not in r["events_text"]]
        if w and wo:
            out["terms"][t] = {"n_with": len(w), "contact_with": round(float(np.mean([r["contact"] for r in w])), 2),
                               "contact_without": round(float(np.mean([r["contact"] for r in wo])), 2),
                               "valid_with": round(float(np.mean([r["valid"] for r in w])), 2),
                               "valid_without": round(float(np.mean([r["valid"] for r in wo])), 2)}
    for ne in sorted({r["n_events"] for r in R}):
        g = [r for r in R if r["n_events"] == ne]
        out.setdefault("by_n_events", {})[ne] = {"n": len(g), "contact": round(float(np.mean([r["contact"] for r in g])), 2),
                                                 "valid": round(float(np.mean([r["valid"] for r in g])), 2)}
    out["base_contact"] = base_c
    out["outcome_words_in_rewrites"] = sum(bool(r["lint"]) for r in R)
    jdump(out, LAB / "mine.json")
    print(json.dumps({k: v for k, v in out.items()}, indent=1, default=str)[:4000])


# ---------------------------------------------------------------- contact sheets
def sheet(d, n=6):
    d = Path(d)
    cap = cv2.VideoCapture(str(d / "output.mp4"))
    tot = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 24
    tiles = []
    for i in np.linspace(0, tot - 1, n).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
        ok, f = cap.read()
        if not ok:
            continue
        f = cv2.resize(f, (416, 235))
        cv2.putText(f, f"{i / fps:.1f}s", (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        tiles.append(f)
    while len(tiles) % 3:
        tiles.append(np.zeros_like(tiles[0]))
    img = np.vstack([np.hstack(tiles[i:i + 3]) for i in range(0, len(tiles), 3)])
    p = d / "sheet.jpg"
    cv2.imwrite(str(p), img)
    return p


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    g = sp.add_parser("gen")
    g.add_argument("--pairs", nargs="+", required=True)
    g.add_argument("--arms", nargs="+", required=True)
    g.add_argument("--k", type=int, default=4)
    g.add_argument("--seconds", type=int, default=8)
    g.add_argument("--workers", type=int, default=8)
    g.add_argument("--dry", action="store_true")
    s = sp.add_parser("score")
    s.add_argument("--force", action="store_true")
    s.add_argument("--workers", type=int, default=5)
    r = sp.add_parser("report")
    r.add_argument("--out", action="store_true")
    sp.add_parser("mine")
    st = sp.add_parser("stale")
    st.add_argument("--all", action="store_true")
    sh = sp.add_parser("sheet")
    sh.add_argument("dirs", nargs="+")
    a = ap.parse_args()
    if a.cmd == "gen":
        cmd_gen(a)
    elif a.cmd == "score":
        cmd_score(a)
    elif a.cmd == "report":
        cmd_report(a)
    elif a.cmd == "mine":
        cmd_mine(a)
    elif a.cmd == "stale":
        cmd_stale(a)
    else:
        for d in a.dirs:
            print(sheet(d))


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    main()
