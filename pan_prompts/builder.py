"""FastPAN2 caption builder for Seer story arms.

    build_caption(story_json, start_frame_meta, variant, seconds=8) -> dict   (7-key raw caption)
    plain_prompt(story_json, start_frame_meta, level, seconds=8) -> str        (rewrite-mode prompt)

story_json: the seer/stories.py schema ({"teller", "crash_type", "cars": {"A": {"speed_mph", "actions":
[{"t0", "t1", "action", "value"}]}, "B": ...}}). Actions use the seer/captions.ACTIONS enum.
start_frame_meta: only what a still frame (plus camera calibration) shows. Build it with
start_frame_meta_from_case(meta, truth); it copies pre poses, pixel_to_ground, car models/colours and nothing
else (never rest / impact / true story). Optional "scene_text" overrides the template layout sentence
(e.g. a cached vision-LLM description of the start frame).

Prompt-lab pick (docs/prompt-lab.md): BEST = variant "rich" in raw mode on the full start frame, 8 s, K >= 4 seeds,
seeds with an extra car (pan_prompts.extras) dropped. What matters in "rich" is the sentence that the two paths reach
one spot at one time (ablation "rich_nomeet" falls back to plain-prompt levels). zoom_start_frame() is optional: it
looked better on dev but not on fresh held-out pairs, and cars travelling fast in parallel (sideswipe) leave the crop.

Everything except `events` is byte-identical between story A and story B of one start frame.
Story arms are linted for outcome words; variant "outcome" is the only one allowed to describe contact and
is tagged as such by caption_tags().
"""
import json
import math
import re

import numpy as np

KEYS = ["video_style", "lighting", "perspective_view", "subjects_lifecycle",
        "init_frame_visual_description", "events", "quality"]
BANNED = re.compile(r"\b(collid|crash|hit|impact|strike|struck|spin|rest|damage|wreck)", re.I)
MAX_TOKENS = 1536
SUBJ = {"A": "<|Subject1|>", "B": "<|Subject2|>"}
W, H = 1248, 704
KMH = 1.609344

# blueprint -> (description, length m, width m, mass kg). Masses are typical kerb weights.
MODELS = {"vehicle.tesla.model3": ("Tesla Model 3 four-door sedan", 4.7, 2.1, 1850),
          "vehicle.audi.tt": ("Audi TT two-door coupe", 4.2, 2.0, 1400)}

VARIANTS = {
    # name: (layout, events, style)
    "base": ("plain", "coarse", "render"),        # seer/physics S1-style reference
    "rich_init": ("rich", "coarse", "render"),    # P1
    "rich_events": ("plain", "physics", "render"),  # P2
    "rich": ("rich", "physics", "render"),         # P1+P2 (ladder R3)
    "rich_fine": ("rich", "fine", "render"),       # P1+P2 with 1 s slices (ladder R4)
    "rich_cctv": ("rich", "physics", "cctv"),      # P3: real traffic-camera footage
    "rich_fine_cctv": ("rich", "fine", "cctv"),
    "rich_nomeet": ("rich", "physics_nomeet", "render"),
    "rich_turn": ("rich", "physics_turn", "render"),  # R3 + nose direction before/after each slice (turns)  # ablation: rich, but never says the cars meet
    # extra-car axis (PAN adds city traffic): R3 with different "only two cars" wording, see SCENE
    "rich_pos": ("rich", "physics", "render"),     # E-a positive only, restated in every event
    "rich_none": ("rich", "physics", "render"),    # E-b never mention other vehicles
    "rich_closed": ("rich", "physics", "render"),  # E-c closed test road / empty early-morning street framing
    "rich_subj": ("rich", "physics", "render"),    # E-d subjects say "one of exactly two vehicles"
    "outcome": ("rich", "outcome", "render"),      # NOT a story arm: describes contact, never pool
}


# ---------------------------------------------------------------- start frame
def start_frame_meta_from_case(meta, truth, scene_text=None):
    """Whitelist of start-frame facts. Never copies rest poses, impact data, tracks or the true story."""
    pre = {k: {f: truth["pre"][k][f] for f in ("x", "y", "yaw")} for k in "AB"}
    return {"pre": pre, "pixel_to_ground": truth["pixel_to_ground"],
            "cars": {k: {f: meta["cars"][k].get(f) for f in ("model", "colour")} for k in "AB"},
            "width": meta.get("camera", {}).get("width", W), "height": meta.get("camera", {}).get("height", H),
            "scene_text": scene_text}


def _to_px(Hm, x, y):
    q = np.linalg.inv(np.asarray(Hm, float)) @ np.array([x, y, 1.0])
    return q[0] / q[2], q[1] / q[2]


def region(sfm, x, y):
    u, v = _to_px(sfm["pixel_to_ground"], x, y)
    w, h = sfm.get("width", W), sfm.get("height", H)
    if u < 0 or u > w or v < 0 or v > h:
        side = "left" if u < 0 else "right" if u > w else "top" if v < 0 else "bottom"
        return f"just beyond the {side} edge"
    col = "left" if u < w / 3 else ("right" if u > 2 * w / 3 else "middle")
    row = "top" if v < h / 3 else ("bottom" if v > 2 * h / 3 else "middle")
    if (row, col) == ("middle", "middle"):
        return "centre"
    return f"{row}-{col}" if row != "middle" and col != "middle" else (f"{row} centre" if col == "middle" else f"middle {col}")


def screen_dir(sfm, x, y, yaw_deg, dist=3.0):
    Hm = sfm["pixel_to_ground"]
    u0, v0 = _to_px(Hm, x, y)
    u1, v1 = _to_px(Hm, x + dist * math.cos(math.radians(yaw_deg)), y + dist * math.sin(math.radians(yaw_deg)))
    ang = math.degrees(math.atan2(-(v1 - v0), u1 - u0)) % 360
    names = ["right", "top-right", "top", "top-left", "left", "bottom-left", "bottom", "bottom-right"]
    return names[int(((ang + 22.5) % 360) // 45)]


def car_words(sfm, k):
    c = sfm["cars"][k]
    desc, L, Wd, m = MODELS.get(c.get("model") or "", ("car", 4.5, 2.0, 1600))
    return {"colour": c.get("colour") or ("blue" if k == "A" else "red"), "model": desc, "len": L, "mass": m,
            "short": f"{c.get('colour') or ('blue' if k == 'A' else 'red')} {desc.split()[-1]}"}


def _ray_cross(p, q):
    """Ground point where the two cars' heading lines cross (None if near parallel or behind a car)."""
    a = np.array([p["x"], p["y"]]); da = np.array([math.cos(math.radians(p["yaw"])), math.sin(math.radians(p["yaw"]))])
    b = np.array([q["x"], q["y"]]); db = np.array([math.cos(math.radians(q["yaw"])), math.sin(math.radians(q["yaw"]))])
    M = np.array([da, -db]).T
    if abs(np.linalg.det(M)) < 0.15:
        return None
    s, t = np.linalg.solve(M, b - a)
    if s < 0 or t < 0:
        return None
    return a + s * da


def geometry(sfm):
    pre = sfm["pre"]
    gap = math.hypot(pre["A"]["x"] - pre["B"]["x"], pre["A"]["y"] - pre["B"]["y"])
    X = _ray_cross(pre["A"], pre["B"])
    out = {"gap_m": gap, "cross": None}
    if X is not None:
        out["cross"] = {"x": float(X[0]), "y": float(X[1]), "region": region(sfm, *X),
                        "dist": {k: math.hypot(X[0] - pre[k]["x"], X[1] - pre[k]["y"]) for k in "AB"}}
    for k in "AB":
        p = pre[k]
        out[k] = {"region": region(sfm, p["x"], p["y"]), "dir": screen_dir(sfm, p["x"], p["y"], p["yaw"])}
    return out


# ---------------------------------------------------------------- story kinematics (story + start frame only)
def _num(v, default):
    """Null-safe float (LLM story JSON may carry explicit nulls)."""
    try:
        return float(v) if v is not None else float(default)
    except (TypeError, ValueError):
        return float(default)


def _side_of(p, q):
    """'left'/'right': where q lies relative to p's heading (CARLA ground frame is left-handed, yaw clockwise)."""
    h = math.radians(p["yaw"])
    rel = (q["x"] - p["x"], q["y"] - p["y"])
    return "right" if rel[0] * -math.sin(h) + rel[1] * math.cos(h) > 0 else "left"


def _speed_at(car, t):
    v = _num(car.get("speed_mph"), 0.0)
    for a in car.get("actions", []):
        if _num(a.get("t0"), 0.0) <= t < _num(a.get("t1"), 1e9):
            act, val = a.get("action"), a.get("value")
            if act in ("stop", "wait"):
                return 0.0
            if act == "creep":
                return float(val) if isinstance(val, (int, float)) else 4.0
            if isinstance(val, (int, float)):
                return float(val)
            return v
    return v


def _act_at(car, t):
    for a in car.get("actions", []):
        if _num(a.get("t0"), 0.0) <= t < _num(a.get("t1"), 1e9):
            return a.get("action")
    return "hold"


def kinematics(story, sfm, seconds, dt=0.1):
    """Rough story-implied paths (constant speed per action; turns/swerves bend the heading).
    Used only to phrase where each car goes in image terms and when the paths meet. Not an outcome."""
    pre = sfm["pre"]
    st = {k: dict(pre[k]) for k in "AB"}
    path = {k: [] for k in "AB"}
    meet, closest = None, None
    for i in range(int(seconds / dt) + 1):
        t = i * dt
        for k in "AB":
            path[k].append((t, st[k]["x"], st[k]["y"], st[k]["yaw"]))
        d = math.hypot(st["A"]["x"] - st["B"]["x"], st["A"]["y"] - st["B"]["y"])
        if meet is None and d < 3.5:
            meet = {"t": t, "x": (st["A"]["x"] + st["B"]["x"]) / 2, "y": (st["A"]["y"] + st["B"]["y"]) / 2}
        if closest is None or d < closest[0]:
            closest = (d, {"t": t, "x": (st["A"]["x"] + st["B"]["x"]) / 2, "y": (st["A"]["y"] + st["B"]["y"]) / 2})
        for k in "AB":
            car = story["cars"].get(k) or {}
            v = _speed_at(car, t) / 2.23694
            act = _act_at(car, t)
            o = st["B" if k == "A" else "A"]
            turned = (st[k]["yaw"] - pre[k]["yaw"] + 180) % 360 - 180
            if act == "turn_left" and turned > -90:  # a junction turn is about 90 deg, then straight
                st[k]["yaw"] -= 30 * dt
            elif act == "turn_right" and turned < 90:
                st[k]["yaw"] += 30 * dt
            elif act in ("swerve_left", "swerve_right", "change_lane_left", "change_lane_right") or act == "steer_toward":
                want = math.degrees(math.atan2(o["y"] - st[k]["y"], o["x"] - st[k]["x"]))
                err = (want - st[k]["yaw"] + 180) % 360 - 180
                rate = 25 if act.startswith("change_lane") else 40
                st[k]["yaw"] += max(-rate * dt, min(rate * dt, err))
            st[k]["x"] += v * dt * math.cos(math.radians(st[k]["yaw"]))
            st[k]["y"] += v * dt * math.sin(math.radians(st[k]["yaw"]))
    if meet is None and closest and closest[0] < 10.0:
        meet = closest[1]  # both accounts say the cars meet; constant-speed paths only come close
    return path, meet


def _pos(path, t):
    i = min(len(path) - 1, max(0, int(round(t / (path[1][0] - path[0][0])))))
    return path[i]


# ---------------------------------------------------------------- phrasing
ACT_PLAIN = {
    "cruise": "keeps driving straight", "hold": "keeps the same speed and direction", "accelerate": "speeds up",
    "brake": "brakes", "brake_hard": "brakes hard", "stop": "comes to a full stop", "wait": "waits without moving",
    "creep": "creeps forward slowly", "pull_out": "pulls out into the junction without stopping",
    "turn_left": "turns left across the junction", "turn_right": "turns right",
    "swerve_left": "swerves left out of its lane toward the other car",
    "swerve_right": "swerves right out of its lane toward the other car",
    "change_lane_left": "moves over into the lane to its left", "change_lane_right": "moves over into the lane to its right",
    "reverse": "reverses slowly",
}


def _mph_kmh(v):
    return f"about {round(v * KMH)} km/h ({round(v)} mph)"


def act_phrase(car, a, units="kmh"):
    act = a.get("action", "hold")
    s = ACT_PLAIN.get(act, str(act).replace("_", " "))
    v = a.get("value")
    if isinstance(v, (int, float)) and act in ("cruise", "accelerate", "pull_out", "turn_left", "turn_right", "creep",
                                                "swerve_left", "swerve_right", "change_lane_left", "change_lane_right"):
        s += " at " + (_mph_kmh(v) if units == "kmh" else f"about {round(v)} mph")
    return s


def layout_sentence(sfm, rich):
    g = geometry(sfm)
    if sfm.get("scene_text"):
        return sfm["scene_text"]
    parts = []
    for k in "AB":
        cw = car_words(sfm, k)
        if rich:
            parts.append(f"The {cw['colour']} {cw['model']} (about {cw['len']:.1f} m long, about {cw['mass']} kg) is in the "
                         f"{g[k]['region']} of the frame, nose pointing toward the {g[k]['dir']} of the frame.")
        else:
            parts.append(f"A {cw['colour']} car is in the {g[k]['region']} of the frame, heading toward the {g[k]['dir']}.")
    if rich:
        lead = ("A wide city road junction seen from a high fixed camera: dark asphalt, white lane lines and zebra "
                "crossings, kerbs and paved sidewalks, traffic lights on poles, trees and their shadows.")
        tail = f" The two cars are about {round(g['gap_m'])} m apart."
        if g["cross"]:
            tail += (f" Their current headings meet in the {g['cross']['region']} of the frame, about "
                     f"{round(g['cross']['dist']['A'])} m ahead of the {car_words(sfm, 'A')['short']} and "
                     f"{round(g['cross']['dist']['B'])} m ahead of the {car_words(sfm, 'B')['short']}.")
        return lead + " " + " ".join(parts) + tail + " No other vehicles or people are on the road."
    return "An overhead view of a city road junction with lane markings, kerbs and sidewalks. " + " ".join(parts) + \
        " No other vehicles are moving."


STYLE = {
    "render": ("Realistic 3D-rendered traffic scene from a fixed overhead camera, one continuous uninterrupted shot. "
               "Vehicles behave like solid objects with real mass and momentum and never pass through each other."),
    "cctv": ("Real traffic-camera CCTV footage from a fixed pole-mounted camera high above a junction, one continuous "
             "uninterrupted shot, natural real-world vehicle motion governed by mass, momentum and tyre friction."),
}


def _shared(sfm, layout, style):
    subj = []
    for k in "AB":
        cw = car_words(sfm, k)
        subj.append({"subject_id": SUBJ[k], "display_name": f"{cw['colour'].capitalize()} {cw['model'].split()[-1]}",
                     "subject_attribute": (f"{cw['colour']} {cw['model']}, about {cw['mass']} kg; keeps the same colour "
                                           "and shape throughout" if layout == "rich" else f"{cw['colour']} car")})
    return {
        "video_style": STYLE[style],
        "lighting": ("Bright clear daylight, sun high, crisp dark shadows of trees and poles on dry asphalt."
                     if layout == "rich" else "Bright daylight with sharp shadows."),
        "perspective_view": ("Static high oblique overhead view looking steeply down at the junction; the camera never moves, "
                             "zooms or shakes." if layout == "rich" else "High overhead view looking steeply down at a road junction."),
        "subjects_lifecycle": subj,
        "init_frame_visual_description": layout_sentence(sfm, layout == "rich"),
        "quality": {"video_quality": "Sharp, stable footage with consistent vehicle shapes and colours.",
                    "text_logos_overlays": None, "artifacts": None},
    }


def _f(x):
    x = round(float(x), 1)
    return str(int(x)) if x == int(x) else str(x)


def _ev(i, a, b, desc, acts):
    r = f"{_f(a)} to {_f(b)}"
    return {"event_index": i, "time_range_sec": r, "event_description": desc,
            "camera_motion": [{"time_range_sec": r, "camera_motion": ["static"]}],
            "contained_actions": [{"time_range_sec": r, "action": f"{SUBJ[k]} {x}"} for k, x in acts]}


def _first_action(car):
    acts = car.get("actions") or [{"action": "hold"}]
    return acts[0]


def _main_action(car):
    """The action that defines the story for this car (the longest non-stop one)."""
    acts = [a for a in car.get("actions") or [] if a.get("action") not in ("stop", "wait")]
    if not acts:
        return _first_action(car)
    return max(acts, key=lambda a: _num(a.get("t1"), 1e3) - _num(a.get("t0"), 0.0))


def events_coarse(story, sfm, seconds):
    cars = {k: (story.get("cars") or {}).get(k) or {} for k in "AB"}
    nm = {k: f"the {car_words(sfm, k)['colour']} car" for k in "AB"}
    a1, a2 = round(seconds * 0.3, 1), round(seconds * 0.6, 1)
    pa = {k: act_phrase(cars.get(k, {}), _main_action(cars.get(k, {})), units="mph") for k in "AB"}
    return [
        _ev(0, 0, a1, f"{nm['A'].capitalize()} {pa['A']}, while {nm['B']} {pa['B']}.", [(k, pa[k] + ".") for k in "AB"]),
        _ev(1, a1, a2, "Both drivers continue as before; each car carries its momentum.",
            [(k, "keeps the same driving input.") for k in "AB"]),
        _ev(2, a2, seconds, "Both drivers hold their inputs; cars stay solid and skid with sliding tyres until stationary.",
            [(k, "keeps the same driving input.") for k in "AB"]),
    ]


def _traj(sfm, path, t0, t1, compact=False, turn=False):
    _, x0, y0, h0 = _pos(path, t0)
    _, x1, y1, h1 = _pos(path, t1)
    nose = ""
    if turn and abs((h1 - h0 + 180) % 360 - 180) >= 20:
        d0, d1 = screen_dir(sfm, x0, y0, h0), screen_dir(sfm, x1, y1, h1)
        if d0 != d1:
            nose = f"; its nose swings from pointing {d0} to pointing {d1} in the frame"
    r0, r1 = region(sfm, x0, y0), region(sfm, x1, y1)
    d = math.hypot(x1 - x0, y1 - y0)
    if d < 1.0:
        return f"stays almost still in the {r0} of the frame" + nose
    head = math.degrees(math.atan2(y1 - y0, x1 - x0))
    mv = f"moves about {round(d)} m toward the {screen_dir(sfm, x0, y0, head)} of the frame"
    if compact:
        return mv + f", to the {r1}" + nose
    return mv + (f", from the {r0} to the {r1}" if r0 != r1 else f", staying in the {r0}") + nose


def events_physics(story, sfm, seconds, fine=False, outcome=False, compact=False, nomeet=False, turn=False):
    """Speeds in km/h, trajectories in image terms, mass/momentum language. Lint-clean unless outcome=True."""
    cars = {k: (story.get("cars") or {}).get(k) or {} for k in "AB"}
    path, meet = kinematics(story, sfm, seconds)
    if nomeet:
        meet = None
    cw = {k: car_words(sfm, k) for k in "AB"}
    nm = {k: f"the {cw[k]['colour']} {cw[k]['model'].split()[-1]}" for k in "AB"}
    tm = meet["t"] if meet else seconds * 0.5
    tm = min(max(1.0, round(tm * 2) / 2), seconds - 2.0)
    heavy = "A" if cw["A"]["mass"] >= cw["B"]["mass"] else "B"
    light = "B" if heavy == "A" else "A"
    where = region(sfm, meet["x"], meet["y"]) if meet else (geometry(sfm)["cross"] or {}).get("region", "centre")
    if fine:
        step = max(1.0, math.ceil(tm / 4 * 2) / 2)
        cuts = [float(t) for t in np.arange(0, tm, step)] + [tm]
        cuts = sorted(set(round(c, 1) for c in cuts if c <= tm))
        if cuts[-1] - cuts[-2] < 0.5 and len(cuts) > 2:
            cuts.pop(-2)
        tail = [tm + 1.0, tm + 2.0] if tm + 2.0 < seconds - 0.5 else [tm + 1.0]
        cuts = cuts + [t for t in tail if t < seconds - 0.4] + [float(seconds)]
    else:
        cuts = [0.0, round(tm * 0.5 * 2) / 2 or 0.5, tm, min(tm + 2.0, seconds - 1.0), float(seconds)]
        cuts = sorted(set(cuts))
    events, prev = [], {}
    for i in range(len(cuts) - 1):
        a, b = cuts[i], cuts[i + 1]
        if b <= tm + 1e-6:  # approach: driver inputs from the story + image-space path
            acts = []
            for k in "AB":
                act = None
                for x in cars.get(k, {}).get("actions", []):
                    if _num(x.get("t0"), 0.0) <= (a + b) / 2 < _num(x.get("t1"), 1e9):
                        act = x
                act = act or {"action": "hold"}
                same = i > 0 and act is prev.get(k)
                prev[k] = act
                acts.append((k, (f"keeps the same input; {_traj(sfm, path[k], a, b, compact, turn)}." if same else
                                 f"{act_phrase(cars.get(k, {}), act)}; {_traj(sfm, path[k], a, b, compact, turn)}.")))
            if i == 0:
                desc = (f"{nm['A'].capitalize()} {act_phrase(cars.get('A', {}), _main_action(cars.get('A', {})))}, while "
                        f"{nm['B']} {act_phrase(cars.get('B', {}), _main_action(cars.get('B', {})))}.")
            elif abs(b - tm) < 1e-6 and meet:
                desc = (f"Both cars arrive at the same spot in the {where} of the frame at the same moment; neither driver "
                        "has time to brake.")
            else:
                desc = "Both drivers keep their inputs; the gap between the two cars closes."
            events.append(_ev(len(events), a, b, desc, acts))
        elif not meet:
            if b < seconds:
                desc = "Both drivers keep their inputs."
                acts = [(k, "keeps the same driving input.") for k in "AB"]
            else:
                desc = "Both drivers brake and the cars slow to a stop; nothing else moves."
                acts = [(k, "brakes to a stop and stays still.") for k in "AB"]
            events.append(_ev(len(events), a, b, desc, acts))
        elif not outcome:
            if a < tm + 0.5 and b < seconds:
                desc = (f"In the {where} of the frame the two solid cars meet; momentum is conserved, the heavier "
                        f"{nm[heavy].split(' ', 1)[1]} keeps most of its momentum and shoves the lighter "
                        f"{nm[light].split(' ', 1)[1]} sideways along its direction of travel.")
                acts = [(k, "is jolted and pushed along by the other car's momentum, tyres skidding.") for k in "AB"]
            elif b < seconds:
                desc = "Both drivers brake hard; the cars slide apart on skidding tyres as friction slows them."
                acts = [(k, "slides with locked wheels, slowing down.") for k in "AB"]
            else:
                desc = "Friction brings both cars to a stop and they stay stationary; nothing else moves."
                acts = [(k, "comes to a stop and stays still.") for k in "AB"]
            events.append(_ev(len(events), a, b, desc, acts))
        else:
            if a < tm + 0.5 and b < seconds:
                desc = (f"The front of one car collides with the side of the other in the {where} of the frame; the heavier "
                        f"{nm[heavy].split(' ', 1)[1]} pushes the lighter one sideways and both rotate.")
                acts = [(k, "is struck, jolts and starts to rotate.") for k in "AB"]
            elif b < seconds:
                desc = "Both damaged cars skid apart and spin, slowing on the asphalt."
                acts = [(k, "skids and rotates, slowing down.") for k in "AB"]
            else:
                desc = "Both cars come to rest a few metres apart, damaged, and stay still."
                acts = [(k, "comes to rest and stays still.") for k in "AB"]
            events.append(_ev(len(events), a, b, desc, acts))
    return events


BEST = {"variant": "rich", "prompt_mode": "raw", "zoom": None, "seconds": 8, "screen_extra_cars": True}

SCENE = {"rich_pos": "pos", "rich_none": "none", "rich_closed": "closed", "rich_subj": "subj"}
NEG = " No other vehicles or people are on the road."
POS_INIT = " The road is closed and empty; only these two cars are present."
POS_EVENT = " Only these two cars are on the road."
CLOSED_STYLE = ("Aerial footage of a closed test road: an empty early-morning city junction seen from a fixed overhead "
                "camera, one continuous uninterrupted shot. Vehicles behave like solid objects with real mass and momentum "
                "and never pass through each other.")


def _scene(cap, mode):
    """Rewrite the 'no other vehicles' sentence for the extra-car axis. Only touches shared text + descriptions."""
    init = cap["init_frame_visual_description"].replace(NEG, POS_INIT if mode == "pos" else "")
    cap["init_frame_visual_description"] = init
    if mode == "pos":
        for e in cap["events"]:
            e["event_description"] += POS_EVENT
    if mode == "closed":
        cap["video_style"] = CLOSED_STYLE
    if mode == "subj":
        for sbj in cap["subjects_lifecycle"]:
            sbj["subject_attribute"] += "; one of exactly two vehicles in the scene, present from the first frame to the last"
    return cap


# ---------------------------------------------------------------- start-frame zoom (fewer extra cars)
def zoom_start_frame(png, sfm, out_png, factor=0.7):
    """Crop the start frame around both cars (start-frame poses only), keep the aspect, upscale to the original size.
    Cars come out about 1/factor larger and most side roads (where PAN spawns traffic) leave the frame.
    Returns (out_png, sfm with pixel_to_ground remapped). Send out_png to Reactor and track with the new sfm."""
    import cv2
    img = cv2.imread(str(png))
    h, w = img.shape[:2]
    Hm = np.asarray(sfm["pixel_to_ground"], float)
    pts = [_to_px(Hm, sfm["pre"][k]["x"], sfm["pre"][k]["y"]) for k in "AB"]
    cx, cy = np.mean([p[0] for p in pts]), np.mean([p[1] for p in pts])
    cw, ch = w * factor, h * factor
    x0 = float(np.clip(cx - cw / 2, 0, w - cw))
    y0 = float(np.clip(cy - ch / 2, 0, h - ch))
    crop = img[int(round(y0)):int(round(y0 + ch)), int(round(x0)):int(round(x0 + cw))]
    out = cv2.resize(crop, (w, h), interpolation=cv2.INTER_LANCZOS4)
    sx, sy = w / crop.shape[1], h / crop.shape[0]
    A = np.array([[sx, 0, -sx * round(x0)], [0, sy, -sy * round(y0)], [0, 0, 1]])
    cv2.imwrite(str(out_png), out)
    return out_png, {**sfm, "pixel_to_ground": (Hm @ np.linalg.inv(A)).tolist()}


# ---------------------------------------------------------------- public API
def build_caption(story_json, start_frame_meta, variant="rich", seconds=8):
    layout, evk, style = VARIANTS[variant]
    cap = _shared(start_frame_meta, layout, style)
    if evk == "coarse":
        events = events_coarse(story_json, start_frame_meta, seconds)
    else:
        events = events_physics(story_json, start_frame_meta, seconds, fine=evk == "fine", outcome=evk == "outcome",
                                nomeet=evk == "physics_nomeet", turn=evk == "physics_turn")
    out = {k: (events if k == "events" else cap[k]) for k in KEYS}
    if variant in SCENE:
        out = _scene(out, SCENE[variant])
    errs = validate(out, seconds, story_arm=variant != "outcome")
    if errs and evk != "coarse" and all(e.startswith("too long") for e in errs):
        events = events_physics(story_json, start_frame_meta, seconds, fine=evk == "fine", outcome=evk == "outcome",
                                compact=True, nomeet=evk == "physics_nomeet", turn=evk == "physics_turn")
        out = {k: (events if k == "events" else cap[k]) for k in KEYS}
        if variant in SCENE:
            out = _scene(out, SCENE[variant])
        errs = validate(out, seconds, story_arm=variant != "outcome")
    if errs:
        raise ValueError(f"caption for variant {variant} invalid: {errs}")
    return out


def caption_tags(variant):
    return {"variant": variant, "outcome_caption": variant == "outcome", "story_arm": variant != "outcome"}


def plain_prompt(story_json, sfm, level="medium", seconds=8):
    """Plain English for rewrite mode. short = one sentence per driver; medium = layout + speeds + inputs."""
    cars = {k: (story_json.get("cars") or {}).get(k) or {} for k in "AB"}
    cw = {k: car_words(sfm, k) for k in "AB"}
    g = geometry(sfm)
    if level == "short":
        s = [f"The {cw[k]['colour']} car {act_phrase(cars.get(k, {}), _main_action(cars.get(k, {})), 'mph')}." for k in "AB"]
        return "Overhead traffic camera at a city junction. " + " ".join(s)
    s = [f"Fixed overhead traffic camera looking down at a city road junction in bright daylight, {seconds} seconds."]
    for k in "AB":
        acts = cars.get(k, {}).get("actions") or [{"action": "hold"}]
        seq = "; then ".join(act_phrase(cars.get(k, {}), a, "mph") + f" (from {_f(a.get('t0', 0))} s)" for a in acts)
        s.append(f"The {cw[k]['colour']} {cw[k]['model']} starts in the {g[k]['region']} of the frame heading toward the "
                 f"{g[k]['dir']}; its driver {seq}.")
    s.append("The cars are solid with real mass and momentum; drivers brake and the cars slow to a stop on skidding tyres. "
             "The camera never moves.")
    return " ".join(s)


def serialize(cap):
    return json.dumps(cap, separators=(",", ":"), ensure_ascii=False)


LINT_OK = {"restaurant", "restaurants"}


def lint(text):
    """Full matched words (not stems) for the outcome-word rule; LINT_OK are known false hits."""
    words = {m.group(0).lower() for m in re.finditer(BANNED.pattern + r"\w*", text, re.I)}
    return sorted(words - LINT_OK)


def rough_tokens(text):
    """Conservative token estimate for English-in-JSON (about 3.6 chars per token)."""
    return int(len(text) / 3.6) + 1


def validate(cap, seconds, story_arm=True):
    errs = []
    if list(cap) != KEYS:
        return [f"key order {list(cap)}"]
    text = serialize(cap)
    if story_arm and lint(text):
        errs.append(f"banned words {lint(text)}")
    if rough_tokens(text) >= MAX_TOKENS:
        errs.append(f"too long (~{rough_tokens(text)} tokens)")
    t = 0.0
    ids = set(SUBJ.values())
    for i, e in enumerate(cap["events"]):
        if e["event_index"] != i:
            errs.append(f"event_index {i}")
        a, b = map(float, e["time_range_sec"].split(" to "))
        if abs(a - t) > 1e-6 or b <= a:
            errs.append(f"gap at event {i}")
        t = b
        for ca in e["contained_actions"]:
            if not any(ca["action"].startswith(s) for s in ids):
                errs.append("action without subject id")
        if "<|" in e["event_description"]:
            errs.append("subject id in event_description")
    if abs(t - seconds) > 1e-6:
        errs.append(f"events end at {t}, not {seconds}")
    for k in ("video_style", "lighting", "perspective_view", "init_frame_visual_description"):
        if "<|" in cap[k]:
            errs.append(f"subject id in {k}")
    return errs
