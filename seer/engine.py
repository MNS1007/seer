"""Orchestrates one case: intake -> pre-filter -> scene -> director -> simulate -> observe -> judge -> probe -> report.
Writes runs/<case_id>/<run_id>/ per the shared data contract and appends one events.jsonl line per step
(keys: t, stage, model, summary, input, output, latency_s, cost_usd) so the dashboard can stream it.

Stage names: load, observe_aftermath, intake, prefilter, scene, director, simulate_submit, simulate_done,
observe, hygiene, reroll, judge, probe, blind_judge, corroborate_physics, corroborate_vlm, verdict, report, error.

The decision is corroborated (seer/corroborate.py): physics (ABC) and a VLM must agree, else "refer to adjuster".
PAN's own replays stay in verdict.json as the witness (corroboration.witness) and never decide.

Hygiene (validity re-roll, same rule for every arm): a clip that is tracker-invalid or where gpt-6.3-astra (three stills) sees an
extra vehicle is re-rolled once with seed + 1000; its ending.json gets "replaced_by" and the re-roll's "reroll_of".
"""
import hashlib
import json
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from pan_prompts import builder
from pan_prompts import cases as pan_cases

from . import captions, corroborate, env, judge, llm, observe, reactor, stories, witness

SEED_BASE = 1000
ARMS = ("A", "B", "neutral", "wishful")
CAPTION_VARIANT = "rich"
REROLL_OFFSET = 1000


EXTRA_CAR_MODEL = "gpt-6.3-astra"
EXTRA_CAR_PROMPT = ("These are three frames (at 1/3, 2/3 and the end) of one generated clip from a fixed overhead "
                    "traffic camera. The first frame of the clip showed a road junction where exactly two vehicles are on "
                    "the road: one blue car and one red car. Is there any OTHER vehicle (car, van, truck, bus, motorbike) "
                    "on the road in any of these frames, including one that appeared, split off, or was created when a "
                    "car morphed or changed colour? Ignore vehicles that are parked off the road. Answer in JSON.")
EXTRA_CAR_SCHEMA = {"type": "object", "additionalProperties": False,
                    "properties": {"extra_vehicle": {"type": "boolean"}, "note": {"type": "string"}},
                    "required": ["extra_vehicle", "note"]}


def _frames_b64(mp4, fracs=(1 / 3, 2 / 3, 1.0)):
    import base64
    import cv2
    cap = cv2.VideoCapture(str(mp4))
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    out = []
    for f in fracs:
        cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, min(n - 1, int(round(f * (n - 1))))))
        ok, img = cap.read()
        if ok:
            out.append(base64.b64encode(cv2.imencode(".png", img)[1].tobytes()).decode())
    cap.release()
    return out


def astra_extra_car(mp4):
    """gpt-6.3-astra on three stills of the clip (Responses API, strict json_schema)."""
    import requests
    imgs = _frames_b64(mp4)
    content = [{"type": "input_text", "text": EXTRA_CAR_PROMPT}] + [
        {"type": "input_image", "image_url": f"data:image/png;base64,{b}", "detail": "high"} for b in imgs]
    body = {"model": EXTRA_CAR_MODEL, "input": [{"role": "user", "content": content}],
            "text": {"format": {"type": "json_schema", "name": "extra_car", "strict": True, "schema": EXTRA_CAR_SCHEMA}}}
    r = requests.post("https://api.openai.com/v1/responses", json=body, timeout=240,
                      headers={"Authorization": f"Bearer {env.key('OPENAI_API_KEY')}"})
    r.raise_for_status()
    j = r.json()
    txt = j.get("output_text") or "".join(c.get("text", "") for o in j.get("output", []) if o.get("type") == "message"
                                           for c in o.get("content", []))
    d = json.loads(txt)
    u = j.get("usage") or {}
    cost = (u.get("input_tokens") or 0) * 8.0 / 1e6 + (u.get("output_tokens") or 0) * 40.0 / 1e6
    return {"extra_car": bool(d["extra_vehicle"]), "extra_vehicles": int(bool(d["extra_vehicle"])),
            "extra_desc": d.get("note", ""), "model": EXTRA_CAR_MODEL, "frames": "1/3, 2/3, last",
            "cost_usd": round(cost, 5)}


def extra_car_check(cdir):
    """Extra-vehicle check, cached by the clip's video hash so reruns are free.
    gemini-4-carbon (pan_prompts.extras) was the pick but its credits ran out; gpt-6.3-astra on three stills is used
    for every clip of a run (same rule for both stories). Returns (result | None, cached, error)."""
    sha = hashlib.sha256((Path(cdir) / "output.mp4").read_bytes()).hexdigest()[:24]
    cache_f = env.CACHE / "_extras_astra" / f"{sha}.json"  # keyed by the video bytes, not the spec
    if cache_f.exists():
        r = json.loads(cache_f.read_text())
        (Path(cdir) / "extras.json").write_text(json.dumps(r))
        return r, True, None
    try:
        r = astra_extra_car(Path(cdir) / "output.mp4")
    except Exception as e:  # noqa: BLE001 -- unchecked, never an extra car by default
        return None, False, f"{type(e).__name__}: {str(e)[:160]}"
    (Path(cdir) / "extras.json").write_text(json.dumps(r))
    cache_f.parent.mkdir(parents=True, exist_ok=True)
    cache_f.write_text(json.dumps(r))
    return r, False, None


def director_caption(arm, sfm, seconds, story=None):
    """7-key raw caption. Story arms: builder.build_caption(story, sfm, "rich", seconds). Controls: the builder's
    shared blocks with the neutral / wishful events from captions.py."""
    if arm in ("A", "B"):
        return builder.build_caption(story, sfm, CAPTION_VARIANT, seconds)
    shared = builder._shared(sfm, "rich", "render")
    events = {"neutral": captions.neutral_events, "wishful": captions.wishful_events}[arm](seconds)
    return {k: (events if k == "events" else shared[k]) for k in builder.KEYS}


class Run:
    def __init__(self, run_dir):
        self.dir = Path(run_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.f = (self.dir / "events.jsonl").open("a")

    def event(self, stage, summary, input=None, output=None, model=None, latency_s=None, cost_usd=None):
        rec = {"t": round(time.time(), 3), "stage": stage, "model": model, "summary": summary,
               "input": input, "output": output, "latency_s": latency_s, "cost_usd": cost_usd}
        with self.lock:
            self.f.write(json.dumps(rec, default=str) + "\n")
            self.f.flush()
        print(f"[{stage}] {summary}", flush=True)
        return rec

    def write(self, name, obj):
        p = self.dir / name
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(json.dumps(obj, indent=1, default=_np))
        tmp.replace(p)


def _np(o):
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, np.ndarray):
        return o.tolist()
    return str(o)


def _read(p, default=None):
    p = Path(p)
    if not p.exists():
        return default
    return json.loads(p.read_text()) if p.suffix == ".json" else p.read_text()


def load_case(case_dir):
    """Reads a case per the data contract (falls back to legacy carla_out names: at_rest.png, ground_truth.json)."""
    d = Path(case_dir)
    meta = _read(d / "meta.json", {}) or {}
    truth = _read(d / "truth.json", {}) or {}
    after = d / "aftermath.png" if (d / "aftermath.png").exists() else d / "at_rest.png"
    return {"dir": d, "case_id": meta.get("case_id", d.name), "meta": meta, "truth": truth,
            "start": d / "pre_crash.png", "aftermath": after,
            "story_A": (_read(d / "story_A.txt", "") or "").strip(), "story_B": (_read(d / "story_B.txt", "") or "").strip(),
            "H": observe.case_homography(d)}


def cached_intake(text, teller, seconds, colours, provider):
    """Story JSON is cached by (text, teller, seconds, model) so reruns produce identical captions -> cached clips."""
    h = hashlib.sha256(json.dumps([text, teller, seconds, list(colours), llm.MODELS.get(provider)]).encode()).hexdigest()[:16]
    p = env.CACHE / "stories" / f"{h}.json"
    if p.exists():
        rec = json.loads(p.read_text())
        return rec["story"], {**rec["llm"], "cached": True}
    story, out = stories.intake(text, teller, seconds=seconds, colours=colours, provider=provider)
    if out.get("data"):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"story": story, "llm": {k: out[k] for k in ("provider", "model", "latency_s",
                                                                            "cost_usd", "text", "prompt")}}))
    return story, out


def run_case(case_dir, K=4, seconds=8, arms=ARMS, control_k=1, provider="openai", probe=True,
             probe_extra=2, max_probe_rounds=1, blind=False, run_id=None, params=None, stories_json=None,
             hygiene=True, corroborate_verdict=True):
    case = load_case(case_dir)
    # eval cases (dataset claims + a pair id) use the validated pan-judge R3 pipeline: story_from_case, the pair's
    # _tx start frame and seeds 1..K, so pan-judge's cached R3 clips are reused and the witness scores like 6/11.
    pid = case["meta"].get("pair_id")
    r3 = None
    if pid and case["meta"].get("claims") and (env.CASES / f"{pid}_tx").exists() and not stories_json:
        r3 = pan_cases.load(f"{pid}_tx")
        case["start"] = r3["pre_crash"]
    seed_base = 1 if r3 else SEED_BASE
    run_id = run_id or time.strftime("%Y%m%d-%H%M%S")
    run = Run(env.RUNS / case["case_id"] / run_id)
    H = case["H"]
    colours = tuple((case["meta"].get("cars", {}).get(c, {}) or {}).get("colour", d) for c, d in (("A", "blue"), ("B", "red")))
    run.event("load", f"case {case['case_id']}: K={K}, {seconds}s, arms={list(arms)}",
              input={"case_dir": str(case["dir"]), "K": K, "seconds": seconds, "arms": list(arms),
                     "pipeline": "pan-judge R3 (story_from_case, _tx start frame, seeds 1..K)" if r3 else "free text (LLM intake)"},
              output={"start": str(case["start"]), "aftermath": str(case["aftermath"]),
                      "reactor_spent": reactor.spent(), "reactor_budget": reactor.BUDGET})

    # distractor mask from the start frame (known start poses if the case has them)
    start_img = observe.load_image(case["start"])
    exclude = observe.distractor_mask(start_img, H, pre=case["truth"].get("pre"),
                                      aftermath_img=observe.load_image(case["aftermath"]))

    st = observe.observe_image(start_img, H, exclude)
    if not st["valid"]:
        run.event("error", f"start frame does not show exactly one car of each colour (counts {st['counts']}); "
                  "the case breaks the both-cars-visible contract", output=st["flags"])

    # reference ending: the real aftermath through the same extractor (bias cancels)
    t0 = time.time()
    ref = observe.observe_image(observe.load_image(case["aftermath"]), H, exclude)
    check = {}
    for c in "AB":
        r = (case["truth"].get("rest") or {}).get(c)
        if r and ref.get(c):
            check[c] = round(math.dist(ref[c]["ground"], (r["x"], r["y"])), 2)
    warn = [c for c, v in check.items() if v > 2.0]
    run.event("observe_aftermath", f"aftermath poses found: A={'yes' if ref['A'] else 'no'}, B={'yes' if ref['B'] else 'no'}"
              + (f"; truth cross-check err m {check}" if check else "") + (f"; WARNING >2 m for {warn}" if warn else ""),
              input={"image": str(case["aftermath"])}, output={"ref": ref, "truth_err_m": check},
              latency_s=round(time.time() - t0, 2))
    if not ref["valid"]:
        run.event("error", "aftermath does not show exactly one blue and one red car; scoring will be unreliable",
                  output=ref["flags"])

    # 1 intake + 2 pre-filter
    story = {}
    prefilters = {}
    for s in ("A", "B"):
        if s not in arms:
            continue
        if stories_json and s in stories_json:
            story[s] = stories_json[s]
            out = {"provider": None, "model": None, "latency_s": 0, "cost_usd": 0, "cached": True, "path": "given"}
        elif r3:
            story[s] = pan_cases.story_from_case(r3, s, seconds)
            out = {"provider": None, "model": "story_from_case", "latency_s": 0, "cost_usd": 0, "cached": False,
                   "path": "story_from_case", "prompt": None}
        else:
            story[s], out = cached_intake(case[f"story_{s}"], s, seconds, colours, provider)
            out["path"] = "llm_intake"
        run.event("intake", f"story {s} via {out['path']} ({out.get('model') or 'given'}{', cached' if out.get('cached') else ''}); "
                  f"{len(story[s]['contradictions'])} contradiction(s)",
                  input={"statement": case[f"story_{s}"], "prompt": out.get("prompt"), "path": out["path"],
                         "claims": case["meta"].get("claims") if out["path"] == "story_from_case" else None}, output=story[s],
                  model=out.get("model"), latency_s=out.get("latency_s"), cost_usd=0 if out.get("cached") else out.get("cost_usd"))
        prefilters[s] = stories.prefilter(story[s])
        bad = [c["detail"] for c in prefilters[s]["checks"] if not c["ok"]]
        run.event("prefilter", f"story {s}: " + ("passes" if prefilters[s]["ok"] else "IMPOSSIBLE as told: " + "; ".join(bad)),
                  input={"story": s}, output=prefilters[s])

    # 3 scene (shared across arms)
    scene = captions.scene_from_case(case["meta"], case["truth"], H)
    run.event("scene", "shared start frame and scene text", input={"start": str(case["start"])},
              output={**scene, "start_sha256": reactor.sha256_file(case["start"])})

    # 4 director: story arms use the prompt-lab pick (builder "rich", raw mode, full start frame); controls reuse
    # the same shared blocks with the neutral / no-collision events, so only `events` differs between arms.
    sfm = builder.start_frame_meta_from_case((r3 or case)["meta"], (r3 or case)["truth"])
    caps, specs_by_arm = {}, {}
    for arm in arms:
        if arm in ("A", "B") and not prefilters[arm]["ok"]:
            continue
        try:
            cap = director_caption(arm, sfm, seconds, story.get(arm))
            errs = builder.validate(cap, seconds, story_arm=arm in ("A", "B"))
        except ValueError as e:
            cap, errs = None, [str(e)]
        text = builder.serialize(cap) if cap else ""
        run.event("director", f"arm {arm}: {CAPTION_VARIANT if arm in ('A', 'B') else arm} caption "
                  + ("valid" if not errs else f"INVALID {errs}") + f", ~{builder.rough_tokens(text)} tokens",
                  input={"arm": arm, "story": story.get(arm), "variant": CAPTION_VARIANT if arm in ("A", "B") else arm},
                  output={"caption": cap, "lint": builder.lint(text), "errors": errs,
                          "tokens": builder.rough_tokens(text)})
        if errs:
            continue
        caps[arm] = text

    run_json = {"case_id": case["case_id"], "run_id": run_id, "created": time.time(),
                "inputs": {"case_dir": str(case["dir"]), "aftermath": str(case["aftermath"]),
                           "statements": {s: case[f"story_{s}"] for s in ("A", "B")}},
                "stories": story, "prefilter": prefilters, "scene": scene, "captions": caps,
                "start_frame": {"path": str(case["start"]), "sha256": reactor.sha256_file(case["start"]), "file_id": None},
                "params": {"K": K, "seconds": seconds, "arms": list(arms), "control_k": control_k,
                           "provider": provider, "model": reactor.MODEL, "prompt_mode": "raw", "seed_base": SEED_BASE,
                           "caption_variant": CAPTION_VARIANT, "pipeline": "r3" if r3 else "free_text",
                           "seed_base": seed_base, "witness_rule": witness.RULE_TEXT if r3 else None,
                           "judge": {**judge.PARAMS, **(params or {})}, "probe": probe, "blind": blind,
                           "hygiene": {"on": hygiene, "reroll_offset": REROLL_OFFSET, "extra_car_model": EXTRA_CAR_MODEL}},
                "reference_ending": ref, "truth_check_m": check}
    run.write("run.json", run_json)

    endings = {arm: {} for arm in caps}
    first = {arm: {} for arm in caps}  # first-roll witness endings (the R3 seed set)

    def make_clip(arm, seed):
        name = f"{arm}_s{seed}"
        cdir = run.dir / "clips" / name
        spec = reactor.make_spec(caps[arm], seed, seconds, case["start"])
        h = reactor.spec_hash(spec)
        src = witness.r3_source(spec, pid, arm) if r3 and arm in ("A", "B") else None
        run.event("simulate_submit", f"{name}: submitting" + (f" (pan-judge R3 clip reused: {src})" if src else ""),
                  input={"arm": arm, "seed": seed, "spec_hash": h, "r3_source": str(src) if src else None},
                  model=reactor.MODEL)
        res = witness.copy_r3(src, cdir, spec, h) if src else reactor.generate(spec, cdir)
        if res.get("file_id") and not run_json["start_frame"]["file_id"]:
            run_json["start_frame"]["file_id"] = res["file_id"]
        run.event("simulate_done", f"{name}: {res['status']}" + (f" ({res['error']})" if res.get("error") else "")
                  + f" in {res['latency_s']}s", input={"arm": arm, "seed": seed}, output=res, model=reactor.MODEL,
                  latency_s=res["latency_s"])
        if res["status"] not in ("ok", "cached"):
            end = {"A": None, "B": None, "valid": False, "bucket": res["status"], "error": res.get("error")}
        else:
            t1 = time.time()
            try:
                end = observe.observe_clip(cdir, H, start_img=start_img, exclude=exclude)
            except Exception as e:  # noqa: BLE001
                end = {"A": None, "B": None, "valid": False, "bucket": "unscorable", "error": f"observe: {e}"}
            if res.get("rewrite_status") not in (None, "raw"):
                end["flags"] = {**end.get("flags", {}), "rewritten": True}
            used = reactor.clip_info(cdir / "result.json").get("caption")
            used = used if isinstance(used, str) or used is None else builder.serialize(used)
            bad = builder.lint(used or caps[arm])
            end["used_caption_lint"] = bad
            if bad and arm in ("A", "B"):
                end.update(valid=False, bucket="outcome_words",
                           error=f"caption PAN used has outcome words {bad}; not scored")
            w, D, _ = judge.weight(end, ref, params) if end.get("valid") else (0.0, None, 0.0)
            end["D"] = None if D is None else round(D, 3)
            end["w"] = w
            if r3:
                try:
                    end["witness_ending"], end["witness_source"] = witness.track_ending(cdir, h, r3)
                except Exception as e:  # noqa: BLE001
                    end["witness_ending"], end["witness_source"] = {"valid": False, "reasons": [f"track: {e}"]}, "error"
            run.event("observe", f"{name}: {end['bucket']}" + (f", D={D:.2f}, match={'yes' if w else 'no'}" if D is not None else ""),
                      input={"clip": str(cdir)}, output={k: end.get(k) for k in ("A", "B", "bucket", "valid", "flags", "D", "w",
                                                                                "contact", "camera_drift_px",
                                                                                "witness_ending", "witness_source")},
                      latency_s=round(time.time() - t1, 2))
        (cdir).mkdir(parents=True, exist_ok=True)
        (cdir / "ending.json").write_text(json.dumps(end, indent=1, default=_np))
        return end, cdir

    def hygiene_check(arm, seed, end, cdir):
        """Validity problems of one clip: tracker-invalid (physics/track for R3 cases, the witness scorer; else
        seer/observe), or gpt-6.3-astra sees an extra vehicle."""
        we = end.get("witness_ending")
        if we is not None and not we.get("valid"):
            return ["tracker (physics/track): " + "; ".join(we.get("reasons") or ["invalid"])]
        if we is None and not end.get("valid"):
            return [f"tracker: {end.get('bucket')}" + (f" ({end['error']})" if end.get("error") else "")]
        t1 = time.time()
        ex, cached, err = extra_car_check(cdir)
        end["extras"] = ex
        if err:
            run.event("hygiene", f"{arm}_s{seed}: extra-car check failed ({err}); clip kept unchecked",
                      input={"clip": str(cdir)}, output={"error": err}, model=EXTRA_CAR_MODEL,
                      latency_s=round(time.time() - t1, 2))
            return []
        run.event("hygiene", f"{arm}_s{seed}: {ex['extra_vehicles']} extra vehicle(s)" + (", cached" if cached else ""),
                  input={"clip": str(cdir), "prompt": EXTRA_CAR_PROMPT, "frames": "1/3, 2/3, last"}, output=ex,
                  model=ex.get("model", EXTRA_CAR_MODEL), latency_s=0 if cached else round(time.time() - t1, 2),
                  cost_usd=0 if cached else ex.get("cost_usd"))
        return [f"extra vehicle: {ex.get('extra_desc') or ex['extra_vehicles']}"] if ex.get("extra_car") else []

    def do_clip(arm, seed):
        """One seed with the validity re-roll: if the clip is tracker-invalid or has an extra car, re-roll once with
        seed + REROLL_OFFSET (same rule for every arm). The re-roll keeps the original seed's slot for pairing."""
        end, cdir = make_clip(arm, seed)
        bad = hygiene_check(arm, seed, end, cdir)
        first[arm][seed] = end.get("witness_ending")
        if bad and hygiene:
            seed2 = seed + REROLL_OFFSET
            run.event("reroll", f"{arm}_s{seed}: {'; '.join(bad)}; re-rolling as {arm}_s{seed2}",
                      input={"arm": arm, "seed": seed, "problems": bad}, output={"seed": seed2})
            end["replaced_by"] = f"{arm}_s{seed2}"
            end["hygiene"] = bad
            (cdir / "ending.json").write_text(json.dumps(end, indent=1, default=_np))
            end, cdir = make_clip(arm, seed2)
            bad2 = hygiene_check(arm, seed2, end, cdir)
            end["reroll_of"] = f"{arm}_s{seed}"
            if bad2:
                end["hygiene"] = bad2
                if end.get("valid"):  # still an extra car after the one re-roll: drop it from scoring
                    end.update(valid=False, bucket="extra_car", w=0.0)
                if end.get("witness_ending") and end["witness_ending"].get("valid") and "extra vehicle" in bad2[0]:
                    end["witness_ending"] = {**end["witness_ending"], "valid": False, "dropped": "extra vehicle"}
                run.event("reroll", f"{arm}_s{seed2}: still {'; '.join(bad2)}; seed counted as invalid",
                          input={"arm": arm, "seed": seed2}, output={"problems": bad2})
        (cdir / "ending.json").write_text(json.dumps(end, indent=1, default=_np))
        endings[arm][seed] = end
        return end

    def simulate(jobs):
        with ThreadPoolExecutor(max_workers=3) as ex:
            list(ex.map(lambda j: do_clip(*j), jobs))

    def score():
        arms_endings = {arm: [endings[arm][s] for s in sorted(endings[arm])] for arm in endings}
        for s in ("A", "B"):
            arms_endings.setdefault(s, [])
        v = judge.verdict(arms_endings, ref, params, physics_judge=physics, blind_judges=blind_res)
        v["impossible_as_told"] = [s for s in ("A", "B") if s in prefilters and not prefilters[s]["ok"]]
        return v

    physics = {"prefilter": {s: prefilters[s]["ok"] for s in prefilters}}
    blind_res = {}
    jobs = [(arm, seed_base + i) for i in range(K) for arm in caps if arm in ("A", "B")]
    jobs += [(arm, seed_base + i) for i in range(control_k) for arm in caps if arm not in ("A", "B")]
    simulate(jobs)
    run.write("run.json", run_json)
    v = score()
    run.write("verdict.json", v)
    run.event("judge", _summary(v), output={k: v[k] for k in ("P_A", "interval", "cant_tell", "reasons", "arms",
                                                              "divergence_p", "P_A_gt_B")})

    # 8 probe loop: grey zone + budget left -> more seeds of both stories
    rounds = 0
    while probe and rounds < max_probe_rounds and judge.grey_zone(v) and all(a in caps for a in ("A", "B")):
        need = 2 * probe_extra
        left = reactor.BUDGET - reactor.spent()
        if left < need:
            run.event("probe", f"grey zone but only {left} clips of budget left; stopping", output={"left": left})
            break
        rounds += 1
        start = K + (rounds - 1) * probe_extra
        run.event("probe", f"grey zone (P(p_A>p_B)={v['P_A_gt_B']:.2f}, divergence p={v['divergence_p']}): "
                  f"adding {probe_extra} seeds per story", input={"round": rounds}, output={"left": left})
        simulate([(arm, seed_base + start + i) for i in range(probe_extra) for arm in ("A", "B")])
        v = score()
        run.write("verdict.json", v)
        run.event("judge", f"after probe {rounds}: " + _summary(v),
                  output={k: v[k] for k in ("P_A", "interval", "cant_tell", "reasons", "arms", "divergence_p", "P_A_gt_B")})

    if blind:
        blind_res.update(run_blind(run, endings, case["aftermath"]))
        v = score()
        run.write("verdict.json", v)
        run.event("judge", "with blind judges: " + _summary(v), output={k: v[k] for k in ("P_A", "cant_tell", "reasons",
                                                                                           "blind_judges")})

    if corroborate_verdict:
        r3_wit = None
        if r3:
            fin = {a: {sd: e.get("witness_ending") for sd, e in endings[a].items()} for a in ("A", "B") if a in endings}
            r3_wit = witness.summarize(first, fin, pid, case["case_id"])
        v = run_corroboration(run, case, v, endings, ref, r3_wit)
    run.event("report", report_text(v, case), output={"verdict": v.get("final") or
                                                      ("can't tell" if v["cant_tell"] else v["pick"])})
    return run.dir, v


def arms_lists(endings):
    out = {arm: [endings[arm][s] for s in sorted(endings[arm])] for arm in endings}
    for s in ("A", "B"):
        out.setdefault(s, [])
    return out


def run_corroboration(run, case, v, endings, ref, r3_wit=None):
    """Physics (ABC) + VLM decide; PAN's replays are kept as the witness. Writes verdict.json."""
    cid = case["case_id"]
    try:
        phys, inp, lat = corroborate.physics_check(cid)
    except Exception as e:  # noqa: BLE001
        phys, inp, lat = {"P_A": 0.5, "log10_LR": 0.0, "pick": None, "eps_m": float(corroborate.EPS),
                          "error": f"{type(e).__name__}: {str(e)[:200]}"}, {"case_id": cid}, None
    run.event("corroborate_physics", f"physics (ABC, eps {phys['eps_m']:g} m): P(A)={phys['P_A']:.3f}, "
              f"log10 LR={phys['log10_LR']:+.2f} -> " + (f"story {phys['pick']}" if phys["pick"] else "no pick")
              + (f" [error {phys['error']}]" if phys.get("error") else ""),
              input=inp, output=phys, model="planar sim (ABC)", latency_s=lat, cost_usd=0)
    try:
        vs, inp, lat, cost, cached = corroborate.vlm_check(cid)
    except Exception as e:  # noqa: BLE001
        vs, inp, lat, cost, cached = {"pick": None, "verdict": "cant_tell", "confidence": None, "reasoning": None,
                                      "model": None, "failed": True, "error": str(e)[:200]}, {}, None, None, False
    run.event("corroborate_vlm", f"VLM {vs.get('model')}: {vs['verdict']}"
              + (f" ({vs['confidence']})" if vs.get("confidence") is not None else "") + (", cached" if cached else ""),
              input=inp, output=vs, model=vs.get("model"), latency_s=lat, cost_usd=0 if cached else cost)
    wit = corroborate.witness(v, arms_lists(endings), ref)
    if r3_wit:  # the witness numbers come from the pan-judge scorer (R3 seed set first), not seer/observe
        r = r3_wit["r3_seed_set"]
        wit = {**r, "with_hygiene": r3_wit["with_hygiene"], "pairs": [], "pan_only": wit["pan_only"],
               "seer_observe": {k: wit[k] for k in ("votes_A", "votes_B", "pick_or_none", "median_end_error_m")}}
    v = corroborate.apply(v, phys, vs, wit)
    run.write("verdict.json", v)
    c = v["corroboration"]
    run.event("verdict", f"{'story ' + v['final'] if v['final'] in ('A', 'B') else v['final']}: physics "
              f"{phys['pick'] or '-'}, VLM {vs['pick'] or '-'}; witness (does not decide) "
              f"{c['witness']['votes_A']}:{c['witness']['votes_B']} -> {c['witness']['pick_or_none'] or 'no lean'}",
              input={"physics": phys["pick"], "vlm": vs["pick"], "witness": c["witness"]["pick_or_none"]},
              output={k: c[k] for k in ("final", "rule")} | {"witness_agrees": c["witness"]["agrees_with_final"]},
              latency_s=0, cost_usd=0)
    return v


def run_blind(run, endings, aftermath, providers=("openai", "gemini")):
    out = {}
    for prov in providers:
        scores = {"A": [], "B": []}
        for arm in ("A", "B"):
            for seed, end in sorted(endings.get(arm, {}).items()):
                lf = run.dir / "clips" / f"{arm}_s{seed}" / "last_frame.png"
                if not end.get("valid") or not lf.exists():
                    continue
                r = judge.blind_judge(lf, aftermath, provider=prov)
                if r["score"] is not None:
                    scores[arm].append(r["score"])
                run.event("blind_judge", f"{prov} on {arm}_s{seed}: {r['score']}/4" if r["score"] is not None
                          else f"{prov} on {arm}_s{seed}: no answer", input={"clip": str(lf)},
                          output=r, model=r.get("model"), latency_s=r.get("latency_s"), cost_usd=r.get("cost_usd"))
        out[prov] = {**judge.blind_pick(scores), "scores": scores}
    return out


def _summary(v):
    a = v["arms"]
    counts = ", ".join(f"{k} {a[k]['a']:g}/{a[k]['valid']}" for k in a)
    head = "CAN'T TELL" if v["cant_tell"] else f"supports story {v['pick']}"
    return f"{head}: P(A)={v['P_A']:.2f} [{v['interval'][0]:.2f}-{v['interval'][1]:.2f}], matches {counts}, " \
           f"divergence p={v['divergence_p']}"


def report_text(v, case):
    a = v["arms"]
    if v.get("corroboration"):
        c = v["corroboration"]
        w = c["witness"]
        wit = (f"The world-model witness replayed each statement ({w['votes_A']}:{w['votes_B']} paired votes for A:B"
               + (f", leaning {w['pick_or_none']}" if w["pick_or_none"] else ", no lean")
               + ("" if w["agrees_with_final"] is None else (", agreeing" if w["agrees_with_final"] else ", disagreeing"))
               + "); it does not decide.")
        if v["final"] in ("A", "B"):
            return (f"The wreck supports driver {v['final']}'s account: physics (P(A) = {c['physics']['P_A']:.2f}) and "
                    f"{c['vlm']['model']} agree. " + wit)
        return (f"Refer to an adjuster: physics picks {c['physics']['pick'] or 'neither'}, {c['vlm']['model']} picks "
                f"{c['vlm']['pick'] or 'neither'}. " + wit)
    parts = []
    for s in ("A", "B"):
        if s in a:
            parts.append(f"driver {s}'s account reproduced the wreck in {a[s]['a']:g} of {a[s]['valid']} valid replays "
                         f"({a[s]['n']} run)")
    for s in v.get("impossible_as_told", []):
        parts.append(f"driver {s}'s account is physically impossible as told")
    if v["cant_tell"]:
        return "Can't tell. " + "; ".join(parts) + ". Why: " + "; ".join(v["reasons"]) + "."
    return f"The wreck supports driver {v['pick']}'s account (P = {v['P_A'] if v['pick'] == 'A' else 1 - v['P_A']:.2f}). " \
           + "; ".join(parts) + "."


def reobserve(run_dir, params=None):
    """Re-run observe on every cached clip of a run (after an observe.py change) and rewrite ending.json."""
    run_dir = Path(run_dir)
    rj = json.loads((run_dir / "run.json").read_text())
    case = load_case(rj["inputs"]["case_dir"])
    start = observe.load_image(case["start"])
    ex = observe.distractor_mask(start, case["H"], pre=case["truth"].get("pre"),
                                 aftermath_img=observe.load_image(case["aftermath"]))
    ref = observe.observe_image(observe.load_image(case["aftermath"]), case["H"], ex)
    rj["reference_ending"] = ref
    (run_dir / "run.json").write_text(json.dumps(rj, indent=1, default=_np))
    for d in sorted((run_dir / "clips").iterdir()):
        if not (d / "output.mp4").exists():
            continue
        end = observe.observe_clip(d, case["H"], start_img=start, exclude=ex)
        w, D, _ = judge.weight(end, ref, params) if end.get("valid") else (0.0, None, 0.0)
        end["D"], end["w"] = (None if D is None else round(D, 3)), w
        (d / "ending.json").write_text(json.dumps(end, indent=1, default=_np))
    return rejudge(run_dir, params)


def rejudge(run_dir, params=None):
    """Recompute verdict.json from the clips' ending.json files (no network)."""
    run_dir = Path(run_dir)
    rj = json.loads((run_dir / "run.json").read_text())
    ref = rj["reference_ending"]
    arms_endings = {}
    for d in sorted((run_dir / "clips").iterdir()):
        e = d / "ending.json"
        if not e.exists():
            continue
        arm, seed = d.name.rsplit("_s", 1)
        end = json.loads(e.read_text())
        if end.get("replaced_by"):  # superseded by its validity re-roll
            continue
        if end.get("reroll_of"):  # keeps the original seed's slot
            seed = end["reroll_of"].rsplit("_s", 1)[1]
        arms_endings.setdefault(arm, []).append((int(seed), end))
    arms_endings = {k: [e for _, e in sorted(v)] for k, v in arms_endings.items()}
    for s in ("A", "B"):
        arms_endings.setdefault(s, [])
    old = _read(run_dir / "verdict.json", {}) or {}
    v = judge.verdict(arms_endings, ref, {**rj["params"].get("judge", {}), **(params or {})},
                      physics_judge=old.get("physics_judge"), blind_judges=old.get("blind_judges"))
    v["impossible_as_told"] = old.get("impossible_as_told", [])
    if old.get("corroboration"):
        c = old["corroboration"]
        v = corroborate.apply(v, c["physics"], c["vlm"], corroborate.witness(v, arms_endings, ref))
    (run_dir / "verdict.json").write_text(json.dumps(v, indent=1, default=_np))
    return v
