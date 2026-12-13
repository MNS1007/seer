"""Closed-loop steering for FastPAN2 story rollouts (Seer).

One chain = one story (A or B) of one pair, one seed. Arms:
  V0  single shot, 8 s, builder caption (pan_prompts rich_pos: the "only these two cars" wording).
  V1  short steps: 5 s clip, keep the first `cut_s` seconds (exact frame index), observe, rewrite, restart from the
      cut frame. V1 uses the planned cut unless PAN's own track shows the cars' outlines within GATE_M earlier,
      in which case it cuts there and the loop stops steering.
  V2  full steps: keep the whole 5 s clip and restart from its last_frame.
After the gate (or the step cap) one final unsteered 5-8 s clip (total close to V0's 8 s) runs from the last kept frame. Its caption is the same
neutral template for both stories: scene and subjects only, no motion instructions.

Honesty rule (enforced here, not just in prompts):
  * steering inputs = the teller's own story, the story-only sim pose at the step time (only while the sim has not made
    contact), the tracker's poses on PAN's own clip and the observer's anomaly list. Never the aftermath, truth rest,
    true story, sim rest/contact/post-contact data.
  * the contact gate uses tracker geometry (outline gap), never an LLM verdict.
  * every caption passes the builder's validate() (outcome-word lint, 7 keys, timing); a failing LLM rewrite falls back
    to the deterministic template.
"""
import json
import math
import os
import random
import subprocess
import threading
import time
from pathlib import Path

os.environ.setdefault("SEER_CLIP_BUDGET", "100000")  # the shared ledger is not ours; we cap via OUR ledger below

import cv2
import numpy as np
import requests

from pan_prompts import builder as B
from pan_prompts import cases as C
from physics import abc as story_abc
from physics import metrics as M
from physics import track as T
from physics.sim import corners, simulate
from seer import env, reactor

ROOT = Path("/Users/mns/developer/pan2-setup")
OUT = ROOT / "runs" / "steering"
VARIANT = "rich_pos"
STEP_S = 5
FINAL_S = 5
V0_S = 8
GATE_M = 4.0            # outline gap (m) at which steering stops
MAX_PRE_S = 7.5         # never steer past this much story time
MY_BUDGET = int(os.environ.get("STEER_CLIP_BUDGET", 450))
LLM_BUDGET = int(os.environ.get("STEER_LLM_BUDGET", 200))
OBS_MODEL, RW_MODEL = "gemini-4-carbon", "gpt-6.3-astra"

_lk = threading.Lock()


# ---------------------------------------------------------------- small utils
def jdump(o, p):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(o, indent=1, default=lambda x: x.item() if hasattr(x, "item") else str(x)))


def ledger_count(name):
    f = OUT / name
    return sum(1 for _ in f.open()) if f.exists() else 0


def ledger_add(name, rec):
    with _lk:
        OUT.mkdir(parents=True, exist_ok=True)
        with (OUT / name).open("a") as f:
            f.write(json.dumps({"t": time.time(), **rec}) + "\n")


class Log:
    """events.jsonl in the run dir, same keys as seer.engine.Run."""
    def __init__(self, d):
        self.d = Path(d)
        self.d.mkdir(parents=True, exist_ok=True)
        self.f = (self.d / "events.jsonl").open("w")  # a chain is replayed from cache on resume: log it afresh

    def event(self, stage, summary, input=None, output=None, model=None, latency_s=None):
        rec = {"t": round(time.time(), 3), "stage": stage, "model": model, "summary": summary,
               "input": input, "output": output, "latency_s": latency_s, "cost_usd": None}
        self.f.write(json.dumps(rec, default=str) + "\n")
        self.f.flush()
        print(f"[{self.d.name}] [{stage}] {summary}", flush=True)


# ---------------------------------------------------------------- geometry
def dims(case):
    return {k: B.MODELS.get(case["meta"]["cars"][k].get("model", ""), ("car", 4.5, 2.0, 1600))[1:3] for k in "AB"}


def outline_gap(pa, pb, da, db):
    """Gap between the two car rectangles in metres (0 if they overlap)."""
    ca = corners(np.array([pa["x"], pa["y"]]), math.radians(pa["yaw"]), *da)
    cb = corners(np.array([pb["x"], pb["y"]]), math.radians(pb["yaw"]), *db)
    def inside(poly, pts):
        pc = poly.astype(np.float32).reshape(-1, 1, 2)
        return any(cv2.pointPolygonTest(pc, (float(x), float(y)), False) >= 0 for x, y in pts)
    if inside(ca, cb) or inside(cb, ca):
        return 0.0

    def seg_pts(c):
        return np.vstack([c[i] + (c[(i + 1) % 4] - c[i]) * s for i in range(4) for s in np.linspace(0, 1, 12)])
    pa_, pb_ = seg_pts(ca), seg_pts(cb)
    return float(np.min(np.linalg.norm(pa_[:, None, :] - pb_[None, :, :], axis=2)))


def gaps(track, dm):
    out = []
    for f in track["frames"]:
        out.append(outline_gap(f["A"], f["B"], dm["A"], dm["B"]) if f.get("A") and f.get("B") else None)
    return out


def speed_at(track, i, k, win_s=0.25):
    fr, fps = track["frames"], track.get("fps", 24.0)
    j = max(0, i - int(round(win_s * fps)))
    while j < i and not fr[j].get(k):
        j += 1
    if not fr[i].get(k) or not fr[j].get(k) or i == j:
        return None
    return math.hypot(fr[i][k]["x"] - fr[j][k]["x"], fr[i][k]["y"] - fr[j][k]["y"]) / ((i - j) / fps)


def last_pose(track, i, k):
    for r in range(i, -1, -1):
        if track["frames"][r].get(k):
            return {f: track["frames"][r][k][f] for f in ("x", "y", "yaw")}
    return None


# ---------------------------------------------------------------- story-only sim (pre-contact positions only)
class StorySim:
    """Nominal story parameters through physics/sim.py. Exposes poses only before the sim's own contact time."""
    def __init__(self, case, letter):
        A, Bc, phys = story_abc.sample_story(case, letter, random.Random(0), nominal=True)
        r = simulate(A, Bc, dt=0.005, t_max=10.0, **phys)
        self.t_contact = r["contact"]["t"] if r["contact"] else None
        self._traj = [f for f in r["traj"] if self.t_contact is None or f["t"] < self.t_contact]
        # drop everything else (rest, contact sides, post) on purpose

    def pose(self, t):
        if self.t_contact is not None and t >= self.t_contact - 1e-6:
            return None
        if not self._traj or t > self._traj[-1]["t"] + 0.051:
            return None
        f = min(self._traj, key=lambda x: abs(x["t"] - t))
        return {k: {kk: f[k][kk] for kk in ("x", "y", "yaw", "speed")} for k in "AB"}


# ---------------------------------------------------------------- captions
def shift_story(story, t_off, seconds):
    out = json.loads(json.dumps(story))
    for k, car in out["cars"].items():
        acts = []
        for a in car.get("actions", []):
            t0, t1 = a.get("t0", 0) - t_off, a.get("t1", seconds + t_off) - t_off
            if t1 <= 0.05:
                continue
            acts.append({**a, "t0": max(0.0, round(t0, 2)), "t1": round(min(t1, seconds), 2)})
        if acts:
            acts[-1]["t1"] = seconds
        car["actions"] = acts or [{"t0": 0, "t1": seconds, "action": "hold", "value": None}]
    return out


def sfm_with(case, poses):
    sfm = C.sfm_from_case(case)
    sfm["pre"] = {k: {f: poses[k][f] for f in ("x", "y", "yaw")} for k in "AB"}
    return sfm


def template_caption(case, letter, poses, t_off, seconds):
    story = shift_story(C.story_from_case(case, letter, seconds + t_off), t_off, seconds)
    return B.build_caption(story, sfm_with(case, poses), VARIANT, seconds)


def v0_caption(case, letter, seconds=V0_S):
    return B.build_caption(C.story_from_case(case, letter, seconds), C.sfm_from_case(case), VARIANT, seconds)


def neutral_caption(case, poses, seconds=FINAL_S):
    """Post-gate clip: identical template for both stories. Scene + subjects + where the cars are; no motion words."""
    cap = B.build_caption(shift_story(C.story_from_case(case, "A", seconds), 99, seconds), sfm_with(case, poses),
                          VARIANT, seconds)
    ev = B._ev(0, 0, seconds, "The same junction, seen from the same fixed camera. Only these two cars are on the road.",
               [(k, "is one of the two cars in the scene.") for k in "AB"])
    cap["events"] = [ev]
    errs = B.validate(cap, seconds)
    assert not errs, errs
    return cap


def apply_notes(cap, notes, seconds):
    """Insert rewriter notes into a template caption. Returns (caption, errors)."""
    c = json.loads(json.dumps(cap))
    if notes.get("init_note"):
        c["init_frame_visual_description"] += " " + notes["init_note"].strip()
    if notes.get("event_note"):
        c["events"][0]["event_description"] = notes["event_note"].strip() + " " + c["events"][0]["event_description"]
    for k in "AB":
        n = (notes.get("car_notes") or {}).get(k)
        if n:
            r = c["events"][0]["time_range_sec"]
            c["events"][0]["contained_actions"].append({"time_range_sec": r, "action": f"{B.SUBJ[k]} {n.strip()}"})
    return c, B.validate(c, seconds)


# ---------------------------------------------------------------- frames / video
def read_frames(p):
    return T.read_frames(p)


def write_png(frame, p):
    assert frame.shape[1] == 1248 and frame.shape[0] == 704, frame.shape
    cv2.imwrite(str(p), frame)


def trim(src, n_frames, dst):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-frames:v", str(n_frames), "-an",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "24", str(dst)], check=True)


def concat(parts, dst):
    lst = Path(dst).with_suffix(".txt")
    lst.write_text("".join(f"file '{Path(p).resolve()}'\n" for p in parts))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "24", str(dst)], check=True)
    lst.unlink()


# ---------------------------------------------------------------- clips
def gen_clip(caption, seed, seconds, frame_path, out_dir):
    spec = reactor.make_spec(B.serialize(caption) if not isinstance(caption, str) else caption, seed, seconds, frame_path)
    h = reactor.spec_hash(spec)
    if not (env.CACHE / h / "output.mp4").exists():
        with _lk:
            if ledger_count("ledger.jsonl") >= MY_BUDGET:
                return {"status": "budget", "spec_hash": h}
        ledger_add("ledger.jsonl", {"spec": h, "dir": str(out_dir)})
    for attempt in range(4):
        res = reactor.generate(spec, out_dir)
        if res["status"] == "error" and ("quota" in str(res.get("error")) or "429" in str(res.get("error"))):
            time.sleep(20 + 10 * attempt)
            continue
        return res
    return res


# ---------------------------------------------------------------- LLMs
OBS_SCHEMA = {"type": "object", "properties": {
    "extra_vehicles": {"type": "boolean"}, "extra_vehicle_note": {"type": "string"},
    "blue_car_visible_throughout": {"type": "boolean"}, "red_car_visible_throughout": {"type": "boolean"},
    "colour_or_shape_change": {"type": "boolean"}, "camera_moved": {"type": "boolean"},
    "blue_motion": {"type": "string"}, "red_motion": {"type": "string"}, "notes": {"type": "string"}},
    "required": ["extra_vehicles", "extra_vehicle_note", "blue_car_visible_throughout", "red_car_visible_throughout",
                 "colour_or_shape_change", "camera_moved", "blue_motion", "red_motion", "notes"]}


def llm_ok():
    return ledger_count("llm_ledger.jsonl") < LLM_BUDGET


def observe(seg_mp4):
    """gemini-4-carbon watches the kept segment: rendering anomalies and plain motion description only."""
    ledger_add("llm_ledger.jsonl", {"model": OBS_MODEL, "clip": str(seg_mp4)})
    prompt = ("This short clip is from a fixed overhead camera over a road junction. At the first frame exactly two cars "
              "are on the road: a blue sedan and a red coupe. Report rendering problems only: did any other vehicle "
              "appear or drive through (parked or static background objects do not count)? Did either car disappear, "
              "change colour or change shape? Did the camera move? Then describe in a few words how each of the two cars "
              "moves (direction on screen, roughly how fast: stopped / walking pace / slow / moderate / fast). JSON only.")
    b64 = __import__("base64").b64encode(Path(seg_mp4).read_bytes()).decode()
    body = {"contents": [{"parts": [{"inline_data": {"mime_type": "video/mp4", "data": b64}, "video_metadata": {"fps": 8}},
                                    {"text": prompt}]}],
            "generationConfig": {"thinkingConfig": {"thinkingLevel": "medium"}, "responseMimeType": "application/json",
                                 "responseJsonSchema": OBS_SCHEMA}}
    t0 = time.time()
    r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{OBS_MODEL}:generateContent",
                      headers={"x-goog-api-key": env.key("GEMINI_API_KEY")}, json=body, timeout=240)
    r.raise_for_status()
    parts = r.json()["candidates"][0]["content"]["parts"]
    txt = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    return json.loads(txt), round(time.time() - t0, 1)


RW_SCHEMA = {"type": "object", "additionalProperties": False, "properties": {
    "init_note": {"type": "string"}, "event_note": {"type": "string"},
    "car_notes": {"type": "object", "additionalProperties": False,
                  "properties": {"A": {"type": "string"}, "B": {"type": "string"}}, "required": ["A", "B"]},
    "reason": {"type": "string"}},
    "required": ["init_note", "event_note", "car_notes", "reason"]}

RW_SYSTEM = (
    "You steer a video world model so that it keeps rendering ONE driver's account of the moments before two cars meet. "
    "You may only (1) restate each car's current speed and heading and the remaining actions THIS account claims, "
    "(2) nudge a car back toward the speed/lane/path the account claims when the tracker shows it drifting, and "
    "(3) fix rendering drift: extra vehicles, a car that vanished or changed colour, camera motion. "
    "You must never describe, hint at or plan what happens when or after the cars meet; never mention damage or the "
    "final positions. Never use these word stems: collid, crash, hit, impact, strike, struck, spin, rest, damage, wreck. "
    "Write short plain sentences. Do not use subject tags like <|Subject1|>. car_notes are short verb phrases that "
    "follow the car's name, e.g. 'holds about 30 km/h in its own lane, heading toward the top of the frame'. "
    "Leave a field empty if nothing is needed.")


def rewrite(story_text, story_json, obs, now, target, sfm_now):
    """gpt-6.3-astra writes short correction notes. Inputs are story-side only (see module doc)."""
    ledger_add("llm_ledger.jsonl", {"model": RW_MODEL})

    def img(k, p):
        if not p:
            return None
        d = {"region": B.region(sfm_now, p["x"], p["y"]), "nose_toward": B.screen_dir(sfm_now, p["x"], p["y"], p["yaw"])}
        if p.get("speed") is not None:
            d["speed_kmh"] = round(p["speed"] * 3.6)
        return d
    payload = {
        "teller_account_text": story_text,
        "claimed_remaining_actions": story_json["cars"],
        "tracker_now": {k: img(k, now.get(k)) for k in "AB"},
        "where_this_account_puts_each_car_now": ({k: img(k, target[k]) for k in "AB"} if target else
                                                 "not available (the account's own timeline has the cars together already)"),
        "observer_anomalies": obs,
        "names": {"A": "blue sedan", "B": "red coupe"}}
    body = {"model": RW_MODEL, "reasoning": {"effort": "high"},
            "input": [{"role": "system", "content": RW_SYSTEM},
                      {"role": "user", "content": json.dumps(payload, default=str)}],
            "text": {"format": {"type": "json_schema", "name": "steer", "strict": True, "schema": RW_SCHEMA}}}
    t0 = time.time()
    r = requests.post("https://api.openai.com/v1/responses", json=body, timeout=240,
                      headers={"Authorization": f"Bearer {env.key('OPENAI_API_KEY')}"})
    r.raise_for_status()
    j = r.json()
    txt = j.get("output_text") or "".join(c.get("text", "") for o in j.get("output", []) if o.get("type") == "message"
                                           for c in o.get("content", []))
    return json.loads(txt), payload, round(time.time() - t0, 1)


# ---------------------------------------------------------------- one chain
def run_v0(pair, letter, seed, retry=False):
    """V0 single shot. retry=True (V0r): re-roll with seed+1000r if the tracker finds a lost or duplicate car
    (the same validity-only rule the kr arm uses; no position criterion)."""
    case = C.load(pair + "_tx")
    tag = "V0r" if retry else "V0"
    d = OUT / pair / tag / f"{letter}_s{seed}"
    if (d / "stitched.mp4").exists():
        return d
    log = Log(d)
    cap = v0_caption(case, letter)
    log.event("caption", "V0 single-shot builder caption", output=cap)
    retries = 0
    for r in range(3 if retry else 1):
        cd = d / ("clip" if r == 0 else f"clip_r{r}")
        res = gen_clip(cap, seed + 1000 * r, V0_S, case["pre_crash"], cd)
        log.event("simulate_done", f"V0 clip {res['status']} (roll {r})", output=res)
        if res["status"] not in ("ok", "cached"):
            return None
        if not retry:
            break
        fr, fps = read_frames(cd / "output.mp4")
        trf = T.track_clip(None, case["truth"]["pixel_to_ground"], start=case["truth"]["pre"], frames=fr[::2], fps=fps / 2)
        end = T.ending(trf)
        bad = end.get("reasons", []) + [n for n in end.get("notes", []) if "more than one" in n]
        if not bad or r == 2:
            break
        log.event("observe", f"rendering broke ({'; '.join(bad)}); re-rolling (validity only)", model="tracker")
        retries += 1
    if not (d / "stitched.mp4").exists():
        os.link(cd / "output.mp4", d / "stitched.mp4")
    jdump({"variant": tag, "pair": pair, "story": letter, "seed": seed, "segments": [{"dir": str(cd),
           "kept_frames": None, "kind": "single"}], "steered_steps": 0, "retries": retries}, d / "chain.json")
    return d


def rendering_problems(tr, upto=None, max_missing=0.3):
    """Tracker-only rendering checks on frames before `upto` (the gate): a car lost or a duplicate same-colour car."""
    fr = tr["frames"][: (upto + 1) if upto is not None else None] or tr["frames"]
    out = []
    for k in "AB":
        miss = 1 - sum(1 for f in fr if f.get(k)) / max(1, len(fr))
        if miss > max_missing:
            out.append(f"car {k} lost in {miss:.0%} of frames")
        if sum(1 for f in fr if f["dupes"][k] > 1) > 0.1 * len(fr):
            out.append(f"extra {('blue', 'red')[k == 'B']} car")
    return out


def run_chain(pair, letter, seed, variant, cut_s=2.5, retry=False, keep_last=False, use_llm=True):
    """keep_last (V1 only): once the gate is reached, keep the rest of that step's clip (PAN's own rollout under the
    story-arm caption, as in V0) instead of cutting and starting a neutral final clip."""
    case = C.load(pair + "_tx")
    tag = variant if variant != "V1" else f"V1c{str(cut_s).replace('.', 'p')}"
    tag += ("k" if keep_last else "") + ("r" if retry else "") + ("" if use_llm else "t")
    d = OUT / pair / tag / f"{letter}_s{seed}"
    if (d / "stitched.mp4").exists():
        return d
    log = Log(d)
    dm = dims(case)
    sim = StorySim(case, letter)
    story_text = case[f"story_{letter}"]
    pre = case["truth"]["pre"]
    s0 = sim.pose(0.0) or {k: {**pre[k], "speed": 0.0} for k in "AB"}
    poses = {k: {"x": pre[k]["x"], "y": pre[k]["y"], "yaw": pre[k]["yaw"], "speed": s0[k]["speed"]} for k in "AB"}
    frame_path, t_story, segs, steered = Path(case["pre_crash"]), 0.0, [], 0
    log.event("load", f"{tag} story {letter} seed {seed}; sim contact at {sim.t_contact}",
              input={"pair": pair, "story": letter, "seed": seed, "cut_s": cut_s if variant == "V1" else None})
    cap = template_caption(case, letter, poses, 0.0, STEP_S)
    gated, step, retries = False, 0, 0
    while True:
        for r in range(3 if retry else 1):  # retry = re-roll a step whose rendering broke (same rule both stories)
            sd = d / (f"step{step}" if r == 0 else f"step{step}_r{r}")
            log.event("simulate_submit", f"step {step}{' retry ' + str(r) if r else ''}: t_story={t_story:.2f}s from "
                      f"{frame_path.name}", input={"frame": str(frame_path), "caption": cap, "seed": seed + 1000 * r})
            res = gen_clip(cap, seed + 1000 * r, STEP_S, frame_path, sd)
            if res["status"] not in ("ok", "cached"):
                log.event("error", f"step {step} clip {res['status']}: {res.get('error')}", output=res)
                return None
            frames, fps = read_frames(sd / "output.mp4")
            n_cut = len(frames) if variant == "V2" else int(round(cut_s * fps))
            tr = T.track_clip(None, case["truth"]["pixel_to_ground"], start=poses, frames=frames[:n_cut + 1], fps=fps)
            g = gaps(tr, dm)
            gate_i = next((i for i, x in enumerate(g) if x is not None and x <= GATE_M), None)
            bad = rendering_problems(tr, gate_i)
            if keep_last and gate_i is not None and not bad:  # this clip is also the ending: check all of it
                trf = T.track_clip(None, case["truth"]["pixel_to_ground"], start=poses, frames=frames[::2], fps=fps / 2)
                end = T.ending(trf)
                bad = end.get("reasons", []) + [n for n in end.get("notes", []) if "more than one" in n]
            if not bad or not retry or r == 2:
                break
            log.event("observe", f"step {step}: rendering broke ({'; '.join(bad)}); re-rolling this step", model="tracker")
            retries += 1
        keep = n_cut
        if gate_i is not None:
            gated = True
            if variant == "V1":
                keep = len(frames) if keep_last else max(1, gate_i)
        keep = min(keep, len(frames) - 1) if variant == "V1" and not (keep_last and gated) else min(keep, len(frames))
        trim(sd / "output.mp4", keep, sd / "kept.mp4")
        segs.append({"dir": str(sd), "kept_frames": keep, "t_story0": t_story, "kind": "steered" if step else "step0",
                     "min_gap_m": min([x for x in g[:keep + 1] if x is not None], default=None), "gate_frame": gate_i})
        log.event("observe", f"step {step}: kept {keep} frames; min outline gap "
                  f"{segs[-1]['min_gap_m'] if segs[-1]['min_gap_m'] is None else round(segs[-1]['min_gap_m'], 2)} m; "
                  f"gate {'reached at frame ' + str(gate_i) if gated else 'not reached'}",
                  output={"gaps": [None if x is None else round(x, 2) for x in g[:keep + 1:6]]}, model="tracker")
        # next start frame
        if keep_last and gated:
            t_story += keep / fps
            break
        if variant == "V1":
            nxt = sd / "cut.png"
            write_png(frames[keep], nxt)
            i_now = keep
        else:
            nxt = sd / "last_frame.png"
            if not nxt.exists():
                write_png(frames[-1], nxt)
            i_now = min(len(tr["frames"]) - 1, len(frames) - 1)
        t_story += keep / fps
        now = {}
        for k in "AB":
            p = last_pose(tr, min(i_now, len(tr["frames"]) - 1), k)
            if p:
                p["speed"] = speed_at(tr, min(i_now, len(tr["frames"]) - 1), k)
            now[k] = p
        frame_path = nxt
        step += 1
        if gated or t_story >= MAX_PRE_S or step >= 6:
            break
        if not all(now.values()):
            log.event("observe", "tracker lost a car at the cut; restarting from last known poses", model="tracker")
        poses = {k: (now[k] if now[k] else poses[k]) for k in "AB"}
        poses = {k: {**poses[k], "speed": poses[k].get("speed") or 0.0} for k in "AB"}
        target = sim.pose(t_story)
        base = template_caption(case, letter, poses, t_story, STEP_S)
        obs, notes = None, None
        memo = sd / "steer.json"  # LLM outputs are memoised per step so a resumed chain replays the same captions
        if memo.exists():
            m = json.loads(memo.read_text())
            cap, steered = m["caption"], steered + m["steered"]
            log.event("director", f"(memo) {m['summary']}", output=m, model=RW_MODEL)
            continue
        if use_llm and not llm_ok():  # never fall back silently inside a steered arm
            log.event("error", "LLM budget spent; chain stopped (not mixed into the steered arm)")
            return None
        if use_llm:
            try:
                obs, lat = observe(sd / "kept.mp4")
                log.event("observe", f"observer: extra={obs['extra_vehicles']} morph={obs['colour_or_shape_change']} "
                          f"cam={obs['camera_moved']}; blue: {obs['blue_motion']}; red: {obs['red_motion']}",
                          input={"clip": str(sd / "kept.mp4")}, output=obs, model=OBS_MODEL, latency_s=lat)
            except Exception as e:  # noqa: BLE001
                log.event("error", f"observer failed: {type(e).__name__}: {str(e)[:200]}")
        if use_llm:
            try:
                story_now = shift_story(C.story_from_case(case, letter, STEP_S + t_story), t_story, STEP_S)
                notes, payload, lat = rewrite(story_text, story_now, obs, now, target, sfm_with(case, poses))
                cap2, errs = apply_notes(base, notes, STEP_S)
                log.event("director", f"rewrite: {notes.get('reason', '')[:160]}" + (f" | REJECTED {errs}" if errs else ""),
                          input=payload, output={"notes": notes, "caption": cap2, "errors": errs}, model=RW_MODEL,
                          latency_s=lat)
                cap = base if errs else cap2
                steered += 0 if errs else 1
            except Exception as e:  # noqa: BLE001
                log.event("error", f"rewrite failed: {type(e).__name__}: {str(e)[:200]}")
                cap = base
        else:
            cap = base
            log.event("director", "template-only arm: deterministic re-timed caption from tracked poses, no LLM")
        jdump({"caption": cap, "steered": int(cap is not base), "obs": obs, "notes": notes,
               "summary": (notes or {}).get("reason", "template")}, memo)
    if keep_last and gated:
        parts = [Path(x["dir"]) / "kept.mp4" for x in segs]
        concat(parts, d / "stitched.mp4")
        jdump({"variant": tag, "pair": pair, "story": letter, "seed": seed, "cut_s": cut_s, "segments": segs,
               "steered_steps": steered, "retries": retries, "gated": gated, "t_story_at_final": t_story,
               "sim_contact_t": sim.t_contact, "keep_last": True}, d / "chain.json")
        log.event("report", f"stitched {len(parts)} segments (last step kept whole), {steered} steered steps, "
                  f"{retries} re-rolls", output={"video": str(d / 'stitched.mp4')})
        return d
    # final unsteered clip
    fin = d / "final"
    last = {k: (now.get(k) or poses[k]) for k in "AB"}
    fin_s = int(min(8, max(FINAL_S, math.ceil(V0_S - t_story))))  # total length close to V0's 8 s
    ncap = neutral_caption(case, last, fin_s)
    log.event("simulate_submit", f"final unsteered clip from {frame_path.name} (t_story={t_story:.2f}s, gate={'yes' if gated else 'no'})",
              input={"frame": str(frame_path), "caption": ncap})
    for r in range(3 if retry else 1):
        fin = d / ("final" if r == 0 else f"final_r{r}")
        res = gen_clip(ncap, seed + 1000 * r, fin_s, frame_path, fin)
        if res["status"] not in ("ok", "cached"):
            log.event("error", f"final clip {res['status']}: {res.get('error')}", output=res)
            return None
        if not retry:
            break
        fr, fps = read_frames(fin / "output.mp4")
        trf = T.track_clip(None, case["truth"]["pixel_to_ground"], start=last, frames=fr[::2], fps=fps / 2)
        end = T.ending(trf)
        bad = end.get("reasons", []) + [n for n in end.get("notes", []) if "more than one" in n]
        if not bad or r == 2:
            break
        log.event("observe", f"final clip rendering broke ({'; '.join(bad)}); re-rolling (validity only, no position "
                  "criterion)", model="tracker")
        retries += 1
    segs.append({"dir": str(fin), "kept_frames": None, "kind": "final_unsteered"})
    parts = [Path(s["dir"]) / "kept.mp4" for s in segs[:-1]] + [fin / "output.mp4"]
    concat(parts, d / "stitched.mp4")
    jdump({"variant": tag, "pair": pair, "story": letter, "seed": seed, "cut_s": cut_s if variant == "V1" else None,
           "segments": segs, "steered_steps": steered, "retries": retries, "gated": gated, "t_story_at_final": t_story,
           "sim_contact_t": sim.t_contact}, d / "chain.json")
    log.event("report", f"stitched {len(parts)} segments, {steered} steered steps", output={"video": str(d / 'stitched.mp4')})
    return d
