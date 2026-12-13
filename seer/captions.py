"""Story JSON -> PAN2 7-key raw caption through a fixed template (PLAYBOOK 3.2), plus neutral and wishful controls.

Everything except `events` is byte-identical across arms of a case, so the only thing that differs between
story A's and story B's request is what the drivers do. Captions carry driver inputs only, never outcomes.
"""
import json
import re

KEYS = ["video_style", "lighting", "perspective_view", "subjects_lifecycle",
        "init_frame_visual_description", "events", "quality"]
BANNED = re.compile(r"\b(collid|crash|hit|impact|strike|struck|spin|rest|damage|wreck)", re.I)
MAX_TOKENS = 1536
S1, S2 = "<|Subject1|>", "<|Subject2|>"
SUBJ = {"A": S1, "B": S2}

# action enum -> driver-input phrase (present tense, no outcome). {v} = value (speed mph, text)
ACTIONS = {
    "cruise": "keeps driving straight at a steady speed",
    "accelerate": "speeds up",
    "brake": "brakes",
    "brake_hard": "brakes hard",
    "stop": "comes to a full stop",
    "wait": "waits without moving",
    "creep": "creeps forward slowly",
    "pull_out": "pulls out into the junction",
    "turn_left": "turns left",
    "turn_right": "turns right",
    "swerve_left": "swerves left",
    "swerve_right": "swerves right",
    "change_lane_left": "moves into the lane to its left",
    "change_lane_right": "moves into the lane to its right",
    "reverse": "reverses slowly",
    "hold": "keeps the same speed and direction",
}


def fmt_t(t):
    t = round(float(t), 1)
    return str(int(t)) if t == int(t) else str(t)


def tr(a, b):
    return f"{fmt_t(a)} to {fmt_t(b)}"


def action_text(car, act):
    phrase = ACTIONS.get(act.get("action"), None)
    if phrase is None:  # free text from the story compiler; lint still applies
        phrase = str(act.get("action", "keeps the same speed and direction")).replace("_", " ")
    v = act.get("value")
    if act.get("action") in ("cruise", "accelerate", "pull_out", "turn_left", "turn_right") and isinstance(v, (int, float)):
        phrase += f" at about {round(v)} mph"
    elif isinstance(v, str) and v:
        phrase += f" {v}"
    return f"{SUBJ[car]} {phrase}."


def shared_parts(scene):
    """The arm-independent parts. scene: {"description": str, "cars": {"A": {"colour","model"}, "B": ...},
    "directions": {"A": "toward the top of the frame", ...}} (directions optional)."""
    cars = scene.get("cars") or {"A": {"colour": "blue"}, "B": {"colour": "red"}}
    subj = []
    for c in ("A", "B"):
        col = cars.get(c, {}).get("colour", "blue" if c == "A" else "red")
        kind = cars.get(c, {}).get("class", "car")
        d = (scene.get("directions") or {}).get(c)
        attr = f"{col} {kind}" + (f", travelling {d}" if d else "")
        subj.append({"subject_id": SUBJ[c], "display_name": f"{col} car", "subject_attribute": attr})
    return {
        "video_style": "This is a 3D rendered traffic scene captured in one continuous shot from a fixed camera.",
        "lighting": scene.get("lighting", "Bright daylight with sharp shadows."),
        "perspective_view": scene.get("perspective_view", "High overhead view looking steeply down at a road junction."),
        "subjects_lifecycle": subj,
        "init_frame_visual_description": scene["description"],
        "quality": {"video_quality": "high", "text_logos_overlays": None, "artifacts": None},
    }


def _cuts(actions, seconds):
    """Up to 2 cut times inside (0, seconds) from action boundaries; else thirds."""
    ts = sorted({round(float(t), 1) for a in actions for t in (a.get("t0", 0), a.get("t1", seconds))
                 if 0.5 <= float(t) <= seconds - 0.5})
    if len(ts) >= 2:
        return [ts[0], ts[-1]] if ts[-1] - ts[0] >= 0.5 else [ts[0], max(ts[0] + 0.5, seconds * 2 / 3)]
    if len(ts) == 1:
        t = ts[0]
        return sorted([t, (t + seconds) / 2]) if t < seconds / 2 else sorted([t / 2, t])
    return [round(seconds / 3, 1), round(2 * seconds / 3, 1)]


def _active(acts, a, b):
    mid = (a + b) / 2
    for act in acts:
        if float(act.get("t0", 0)) <= mid < float(act.get("t1", 1e9)):
            return act
    return None


def story_events(story, seconds):
    """3 events covering 0..seconds; each car's active action per window; last window holds inputs."""
    cars = story["cars"]
    allacts = [a for c in ("A", "B") for a in cars.get(c, {}).get("actions", [])]
    c1, c2 = _cuts(allacts, seconds)
    windows = [(0, c1), (c1, c2), (c2, seconds)]
    events = []
    for i, (a, b) in enumerate(windows):
        contained, desc = [], []
        for c in ("A", "B"):
            act = _active(cars.get(c, {}).get("actions", []), a, b)
            if act is None or i == 2 and float(act.get("t1", seconds)) < seconds and act.get("action") != "hold":
                act = {"action": "hold"}
            text = action_text(c, act)
            contained.append({"time_range_sec": tr(a, b), "action": text})
            col = (story.get("colours") or {}).get(c, "blue" if c == "A" else "red")
            desc.append(text.replace(SUBJ[c], f"the {col} car").rstrip("."))
        events.append({"event_index": i, "time_range_sec": tr(a, b),
                       "event_description": desc[0][0].upper() + desc[0][1:] + ", while " + desc[1]
                       + ("; both drivers hold their inputs." if i == 2 else "."),
                       "camera_motion": [{"time_range_sec": tr(a, b), "camera_motion": ["static"]}],
                       "contained_actions": contained})
    return events


def _simple_events(seconds, a_text, b_text, desc):
    w = [(0, round(seconds / 3, 1)), (round(seconds / 3, 1), round(2 * seconds / 3, 1)), (round(2 * seconds / 3, 1), seconds)]
    return [{"event_index": i, "time_range_sec": tr(a, b), "event_description": desc[i],
             "camera_motion": [{"time_range_sec": tr(a, b), "camera_motion": ["static"]}],
             "contained_actions": [{"time_range_sec": tr(a, b), "action": f"{S1} {a_text[i]}."},
                                   {"time_range_sec": tr(a, b), "action": f"{S2} {b_text[i]}."}]}
            for i, (a, b) in enumerate(w)]


def neutral_events(seconds):
    """Undisputed facts only: both cars carry on as they are moving in the first frame."""
    t = ["keeps moving as it is in the first frame", "continues on its current path", "keeps the same speed and direction"]
    d = ["Both cars keep moving as they are in the first frame.", "Both cars continue on their current paths.",
         "Both drivers hold their inputs."]
    return _simple_events(seconds, t, t, d)


def wishful_events(seconds):
    """Nobody makes contact: both drivers brake early and stop well apart (a control for 'contact anyway')."""
    a = ["brakes early and firmly", "slows to a full stop", "stays stopped with clear space ahead"]
    b = ["brakes early and firmly", "slows to a full stop", "stays stopped with clear space ahead"]
    d = ["Both drivers brake early and firmly.", "Both cars slow to a full stop with clear space between them.",
         "Both cars stay stopped, well apart."]
    return _simple_events(seconds, a, b, d)


def build(scene, events):
    parts = shared_parts(scene)
    cap = {k: (events if k == "events" else parts[k]) for k in KEYS}
    return cap


def caption_for(arm, scene, seconds, story=None):
    if arm in ("A", "B"):
        return build(scene, story_events(story, seconds))
    if arm == "neutral":
        return build(scene, neutral_events(seconds))
    if arm == "wishful":
        return build(scene, wishful_events(seconds))
    raise ValueError(arm)


def serialize(cap):
    return json.dumps(cap, separators=(",", ":"), ensure_ascii=False)


def lint(text):
    """Banned outcome words found in the serialized caption (empty list = clean)."""
    return sorted({m.group(0).lower() for m in BANNED.finditer(text)})


def rough_tokens(text):
    return int(len(text) / 3.2) + 1


def _parse_range(s):
    a, b = s.split(" to ")
    return float(a), float(b)


def validate(cap, seconds, story_arm=True):
    """List of problems (empty = valid). Never send a caption with problems."""
    errs = []
    if list(cap) != KEYS:
        errs.append(f"key order {list(cap)}")
        return errs
    text = serialize(cap)
    bad = lint(text)
    if bad and story_arm:
        errs.append(f"banned words {bad}")
    if rough_tokens(text) >= MAX_TOKENS:
        errs.append(f"too long (~{rough_tokens(text)} tokens)")
    ev = cap["events"]
    if not ev:
        errs.append("no events")
        return errs
    t = 0.0
    for i, e in enumerate(ev):
        if e.get("event_index") != i:
            errs.append(f"event_index {e.get('event_index')} at {i}")
        a, b = _parse_range(e["time_range_sec"])
        if abs(a - t) > 1e-6 or b <= a:
            errs.append(f"gap/overlap at event {i}: {e['time_range_sec']}")
        t = b
        cms = e.get("camera_motion", [])
        if [c["camera_motion"] for c in cms] != [["static"]] * len(cms) or not cms:
            errs.append(f"camera motion not static at event {i}")
        for ca in e.get("contained_actions", []):
            if not (ca["action"].startswith(S1) or ca["action"].startswith(S2)):
                errs.append(f"action without subject id: {ca['action'][:40]}")
            if (S1 in ca["action"][len(S1):]) or (S2 in ca["action"][len(S2):]):
                errs.append("subject id inside action text")
        if S1 in e.get("event_description", "") or S2 in e.get("event_description", ""):
            errs.append(f"subject id in event_description {i}")
    if abs(t - seconds) > 1e-6:
        errs.append(f"events end at {t}, not {seconds}")
    if S1 in cap["init_frame_visual_description"] or S2 in cap["init_frame_visual_description"]:
        errs.append("subject id in init description")
    return errs


def scene_from_case(meta, truth=None, Hm=None, description=None):
    """Arm-independent scene block from meta.json (+ truth.json pre poses for travel directions in frame terms)."""
    import math
    cars = {c: {"colour": (meta.get("cars", {}).get(c, {}) or {}).get("colour", "blue" if c == "A" else "red"),
                "class": "car"} for c in ("A", "B")}
    directions = {}
    pre = (truth or {}).get("pre") or {}
    if Hm is not None and pre:
        import numpy as np
        Hinv = np.linalg.inv(np.asarray(Hm, float))

        def g2p(x, y):
            q = Hinv @ np.array([x, y, 1.0])
            return q[0] / q[2], q[1] / q[2]
        for c in ("A", "B"):
            if c in pre:
                x, y, yaw = pre[c]["x"], pre[c]["y"], math.radians(pre[c]["yaw"])
                u0, v0 = g2p(x, y)
                u1, v1 = g2p(x + 3 * math.cos(yaw), y + 3 * math.sin(yaw))
                du, dv = u1 - u0, v1 - v0
                if abs(du) > abs(dv):
                    directions[c] = "toward the right of the frame" if du > 0 else "toward the left of the frame"
                else:
                    directions[c] = "toward the bottom of the frame" if dv > 0 else "toward the top of the frame"
    if description is None:
        parts = ["An overhead view of a city road junction with lane markings, kerbs and sidewalks."]
        for c in ("A", "B"):
            d = directions.get(c)
            parts.append(f"A {cars[c]['colour']} car is on the road" + (f", heading {d}." if d else "."))
        parts.append("No other vehicles are moving.")
        description = " ".join(parts)
    return {"description": description, "cars": cars, "directions": directions}
