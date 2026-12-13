"""The PAN witness, scored exactly like the validated pan-judge R3 result (6/11 held-out pair flips).

  clips    R3 captions (pan_prompts.builder "rich", story_from_case, the pair's _tx start frame, 8 s, raw, seeds 1-8).
           Clips pan-judge already made under runs/physics_lab/<pair>/R3/ are copied into the run when the request
           matches byte for byte, so the witness sees the very videos pan-judge scored.
  endings  physics/track.py on every frame from the _tx start poses (physics.run_lab.score_clip's tracker); the
           pan-judge ending is reused for its own clips, otherwise computed here and cached by spec hash.
  rule     pan_judge.score.pair_decision, frozen rule: feature "full", aggregate "median", valid clips only,
           at least 2 per story. The witness never decides the verdict (seer/corroborate.py does).
"""
import json
import math
import shutil
import statistics
from pathlib import Path

from . import env

LAB = env.ROOT / "runs" / "physics_lab"
RULE = {"feature": "full", "agg": "median", "mode": "valid", "min_n": 2}
RULE_TEXT = "pan-judge frozen rule: full D, median per story, valid clips only, >= 2 per story (R3 6/11 held-out)"


def pair_id(meta):
    return meta.get("pair_id")


def r3_clip_dir(pid, story, seed):
    return LAB / pid / "R3" / f"{story}_s{seed}"


def _r3_prompt(d):
    import ast
    s = json.loads((d / "spec.json").read_text())
    req = s.get("request")
    req = ast.literal_eval(req) if isinstance(req, str) else req
    return req["input"]["prompt"], int(req["input"]["seed"]), int(req["input"]["seconds"]), s.get("start_case")


def r3_source(spec, pid, story):
    """pan-judge's R3 clip dir for this exact request (caption bytes, seed, seconds), else None."""
    d = r3_clip_dir(pid, story, spec["seed"])
    if not all((d / f).exists() for f in ("output.mp4", "result.json", "spec.json")):
        return None
    prompt, seed, seconds, _ = _r3_prompt(d)
    return d if (prompt, seed, seconds) == (spec["caption"], spec["seed"], spec["seconds"]) else None


def copy_r3(src, out_dir, spec, spec_hash):
    """Use pan-judge's own R3 clip (the video it scored) in the run dir, with its physics/track ending. The seer
    clip cache is not used for these: a same-spec clip made by another experiment can be a different render."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for f in ("output.mp4", "result.json", "last_frame.png"):
        if (src / f).exists() and not (out_dir / f).exists():
            shutil.copy2(src / f, out_dir / f)
    gen = json.loads((src / "spec.json").read_text()).get("gen_id")
    (out_dir / "spec.json").write_text(json.dumps({**spec, "spec_hash": spec_hash, "source": str(src)}, indent=1))
    if (src / "ending.json").exists():
        (out_dir / "pj_ending.json").write_text(json.dumps(
            {"ending": json.loads((src / "ending.json").read_text())["ending"], "source": f"pan-judge {src}"}))
    return {"status": "cached", "cached": True, "spec_hash": spec_hash, "gen_id": gen, "file_id": None,
            "latency_s": 0.0, "error": None, "rewrite_status": "raw", "source": str(src)}


def track_ending(cdir, spec_hash, case0):
    """physics/track ending of a clip from the _tx start poses (same call as physics.run_lab.score_clip)."""
    cache_f = env.CACHE / spec_hash / "pj_ending.json"
    if (Path(cdir) / "pj_ending.json").exists():
        rec = json.loads((Path(cdir) / "pj_ending.json").read_text())
        return rec["ending"], rec["source"]
    if cache_f.exists():
        rec = json.loads(cache_f.read_text())
    else:
        from physics import track as T
        frames, fps = T.read_frames(Path(cdir) / "output.mp4")
        tr = T.track_clip(None, case0["truth"]["pixel_to_ground"], start=case0["truth"]["pre"], frames=frames, fps=fps)
        rec = {"ending": T.ending(tr), "source": "seer (physics/track)"}
        if cache_f.parent.exists():
            cache_f.write_text(json.dumps(rec, default=float))
    (Path(cdir) / "pj_ending.json").write_text(json.dumps(rec, default=float))
    return rec["ending"], rec["source"]


def _row(story, seed, e):
    e = e or {}
    return {"story": story, "seed": seed, "valid": bool(e.get("valid")), "A": e.get("A"), "B": e.get("B")}


def decide(rows, pid, case_id, label):
    """rows: [{"story", "seed", "valid", "A", "B"}] -> witness summary for case_id under the frozen rule."""
    from pan_judge import score as PS
    cases = PS.load_pair_cases(pid)
    res = PS.pair_decision(rows, cases, **RULE)
    out = {"seed_set": label, "n_valid": res["n"], "pair_outcome": res["outcome"], "pick_or_none": None,
           "median_D": None, "perm_p": None, "rule": RULE_TEXT,
           "seeds": {s: sorted(r["seed"] for r in rows if r["story"] == s) for s in "AB"}}
    c = res["cases"].get(case_id)
    if c:
        out.update(pick_or_none=c["pick"], median_D={k: round(v, 3) for k, v in c["score"].items()},
                   perm_p=round(c["perm_p"], 4))
    # paired seed votes on the same D (for display): lower D to this case's real rest wins
    t = cases["tx" if case_id.endswith("_tx") else "ty"]["rest"]
    D = {(r["story"], r["seed"]): PS.d_full({k: r[k] for k in "AB"}, t) for r in rows
         if r["valid"] and r["A"] and r["B"]}
    votes = {"A": 0, "B": 0}
    for seed in sorted({r["seed"] for r in rows}):
        a, b = D.get(("A", seed)), D.get(("B", seed))
        if a is not None and b is not None and a != b:
            votes["A" if a < b else "B"] += 1
    err = {}
    for s in "AB":
        e = [sum(math.hypot(r[k]["x"] - t[k]["x"], r[k]["y"] - t[k]["y"]) for k in "AB") / 2
             for r in rows if r["story"] == s and r["valid"] and r["A"] and r["B"]]
        err[s] = round(statistics.median(e), 2) if e else None
    out.update(votes_A=votes["A"], votes_B=votes["B"], median_end_error_m=err)
    return out


def summarize(first, final, pid, case_id):
    """first / final: {arm: {seed: pj_ending}} for the first rolls (R3 seed set) and after the validity re-roll."""
    def rows(src):
        return [_row(s, seed, e) for s in "AB" for seed, e in sorted((src.get(s) or {}).items())]
    return {"r3_seed_set": decide(rows(first), pid, case_id, "R3 seeds, first rolls (as scored for 6/11)"),
            "with_hygiene": decide(rows(final), pid, case_id, "after the validity re-roll (seed+1000)")}
