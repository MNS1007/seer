"""Caption strategies for the physics lab. Every caption is a valid 7-key raw FastPAN2 caption.

S0  plain: the story's driver inputs only (cause-only, gate-1 style), deterministic template.
S1  physics-explicit: S0 + solid-body / momentum / skid-to-standstill wording (no outcome words).
S2  sim-written: the planar sim runs the story's nominal parameters (story text only, never the
    aftermath) and its contact side, rotation and stopping place become caption text.
    Outcome words are intentional here: spec.json carries outcome_caption=true, never pool with arms.
S3  S2 clips re-ranked best-of-K by physics checks only (no new captions; see run_lab.py).
S4  PhyT2V-style loop: S1 caption -> clip -> Gemini critiques the clip against the story ->
    Gemini rewrites the caption (re-linted) -> 2 rounds.
Same template for both stories of a case; numbers come from the story spec (narrated speeds).
"""
import base64
import json
import math
import os
import random
import re
from pathlib import Path

import requests

from physics import abc as story_abc
from physics.cases import to_pixel
from physics.sim import simulate

ROOT = Path("/Users/mns/developer/pan2-setup")
KEYS = ["video_style", "lighting", "perspective_view", "subjects_lifecycle", "init_frame_visual_description", "events", "quality"]
TAGS = {"static", "pan_left", "pan_right", "tilt_up", "tilt_down", "track_left", "track_right", "dolly_forward", "dolly_backward",
        "dolly_up", "dolly_down", "zoom_in", "zoom_out", "roll_clockwise", "roll_counterclockwise", "unstable"}
BANNED = re.compile(r"\b(collid|crash|hit|impact|strike|struck|spin|rest|damage|wreck)", re.I)
MPH = 2.23694
NAME = {"A": "blue sedan", "B": "red coupe"}
SUBJ = {"A": "<|Subject1|>", "B": "<|Subject2|>"}


def load_env(path=ROOT / ".env"):
    """Tiny .env loader: sets missing os.environ keys, never prints values."""
    if Path(path).exists():
        for line in Path(path).read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                if v.strip() and not os.environ.get(k.strip()):
                    os.environ[k.strip()] = v.strip().strip('"').strip("'")
    if not os.environ.get("GEMINI_API_KEY") and Path("~/.gemini_key").expanduser().exists():
        os.environ["GEMINI_API_KEY"] = Path("~/.gemini_key").expanduser().read_text().strip()


def validate(c, seconds, lint=True):
    """Schema check (mirrors the playbook validator). Returns the one-line JSON string or raises."""
    assert list(c) == KEYS, list(c)
    ids = {s["subject_id"] for s in c["subjects_lifecycle"]}
    t = 0.0
    for i, e in enumerate(c["events"]):
        assert e["event_index"] == i
        a, b = map(float, e["time_range_sec"].split(" to "))
        assert abs(a - t) < 1e-6, (a, t)
        t = b
        cm = a
        for m in e["camera_motion"]:
            x, y = map(float, m["time_range_sec"].split(" to "))
            assert abs(x - cm) < 1e-6
            cm = y
            assert set(m["camera_motion"]) <= TAGS and not ("static" in m["camera_motion"] and len(m["camera_motion"]) > 1)
        assert abs(cm - b) < 1e-6
        for act in e["contained_actions"]:
            x, y = map(float, act["time_range_sec"].split(" to "))
            assert a <= x < y <= b
            assert any(act["action"].startswith(s) for s in ids), act["action"]
        txt = e["event_description"] + " " + " ".join(x["action"] for x in e["contained_actions"])
        if lint:
            assert not BANNED.search(txt), f"banned word in: {txt}"
        assert "<|" not in e["event_description"]
    assert abs(t - seconds) < 1e-6, (t, seconds)
    for k in ["video_style", "lighting", "perspective_view", "init_frame_visual_description"]:
        assert "<|" not in c[k]
        if lint:
            assert not BANNED.search(c[k]), f"banned word in {k}"
    assert c["quality"]["artifacts"] is None
    return json.dumps(c, separators=(",", ":"))


def _f(x):
    return f"{x:g}"


def ev(i, a, b, desc, acts):
    r = f"{_f(a)} to {_f(b)}"
    return {"event_index": i, "time_range_sec": r, "event_description": desc,
            "camera_motion": [{"time_range_sec": r, "camera_motion": ["static"]}],
            "contained_actions": [{"time_range_sec": r, "action": x} for x in acts]}


# ---------------------------------------------------------------- screen geometry (start frame only)
def region(Hm, x, y, w=1248, h=704):
    u, v = to_pixel(Hm, x, y)
    col = "left" if u < w / 3 else ("right" if u > 2 * w / 3 else "centre")
    row = "upper" if v < h / 3 else ("lower" if v > 2 * h / 3 else "middle")
    return "centre" if (row, col) == ("middle", "centre") else (f"{row} {col}" if col != "centre" else f"{row} middle")


def screen_dir(Hm, x, y, yaw_deg, dist=3.0):
    u0, v0 = to_pixel(Hm, x, y)
    u1, v1 = to_pixel(Hm, x + dist * math.cos(math.radians(yaw_deg)), y + dist * math.sin(math.radians(yaw_deg)))
    ang = math.degrees(math.atan2(-(v1 - v0), u1 - u0)) % 360  # 0 = right, 90 = up
    names = ["right", "top right", "top", "top left", "left", "bottom left", "bottom", "bottom right"]
    return names[int(((ang + 22.5) % 360) // 45)]


def rotation_words(Hm, x, y, yaw0, yaw1):
    """Rotation as seen on screen (sign via the homography, so camera yaw does not matter)."""
    d = (yaw1 - yaw0 + 180) % 360 - 180
    if abs(d) < 10:
        return "keeps roughly its heading"
    u0, v0 = to_pixel(Hm, x, y)
    a0 = to_pixel(Hm, x + math.cos(math.radians(yaw0)), y + math.sin(math.radians(yaw0)))
    a1 = to_pixel(Hm, x + math.cos(math.radians(yaw1)), y + math.sin(math.radians(yaw1)))
    cr = (a0[0] - u0) * (a1[1] - v0) - (a0[1] - v0) * (a1[0] - u0)  # image y points down: cr > 0 is clockwise
    return f"turns about {int(round(abs(d) / 10) * 10)} degrees {'clockwise' if cr > 0 else 'counterclockwise'}"


# ---------------------------------------------------------------- story text pieces
def story_inputs(case, letter):
    variant, R, O, v_main, v_run, kind = story_abc.story_model(case, letter)
    vm, vr = round(v_main * MPH), round(v_run * MPH)
    rn, on = NAME[R], NAME[O]
    if variant == "X":
        run = {"tbone": f"drives straight out across the junction at about {vr} mph without stopping",
               "leftturn": f"turns left across the oncoming lane at about {vr} mph without waiting",
               "sideswipe": "moves over into the next lane without slowing"}[kind]
        oth = f"keeps driving straight in its own lane at about {vm} mph"
        desc = f"The {rn} {run.split(' at ')[0]}, while the {on} keeps going straight in its lane."
    else:
        run = {"tbone": "stops at the line, then eases forward at walking pace",
               "leftturn": "waits to turn left, barely rolling at walking pace",
               "sideswipe": "stays in its own lane at a steady speed"}[kind]
        oth = (f"drifts over into the {rn}'s lane" if kind == "sideswipe"
               else f"drives at about {vm} mph and steers out of its lane toward the {rn}")
        desc = f"The {rn} {run.split(',')[0]}, while the {on} {oth.split(' and ')[-1]}."
    return {R: run, O: oth}, desc


def base_caption(case, events, physics=False):
    t, Hm = case["truth"], case["truth"]["pixel_to_ground"]
    pre = t["pre"]
    def where(k):
        p = pre[k]
        return (f"a {NAME[k]} in the {region(Hm, p['x'], p['y'])} of the frame, pointing toward the "
                f"{screen_dir(Hm, p['x'], p['y'], p['yaw'])} of the frame and moving at about {round(p.get('speed', 0) * MPH)} mph")
    style = "Realistic simulated traffic footage from a fixed overhead camera, one continuous uninterrupted shot."
    if physics:
        style += (" Vehicles behave like solid objects with real mass and momentum: they never pass through each other, "
                  "and a car that is pushed keeps sliding with skidding tyres until friction slows it to a standstill.")
    return {
        "video_style": style,
        "lighting": "Clear daylight, dry asphalt, soft shadows.",
        "perspective_view": "Static high overhead view looking steeply down at a city road junction; the camera never moves.",
        "subjects_lifecycle": [
            {"subject_id": SUBJ["A"], "display_name": "Blue sedan", "subject_attribute": "Blue four-door sedan, stays blue and the same shape throughout."},
            {"subject_id": SUBJ["B"], "display_name": "Red coupe", "subject_attribute": "Red two-door coupe, stays red and the same shape throughout."}],
        "init_frame_visual_description": (f"A city road junction seen from high above, with lane markings and pavements. There is {where('A')}. "
                                          f"There is {where('B')}. No other moving vehicles are in view."),
        "events": events,
        "quality": {"video_quality": "Sharp, stable footage with consistent vehicle shapes and colours.", "text_logos_overlays": None, "artifacts": None},
    }


def s0(case, letter, seconds=8, physics=False):
    acts, desc = story_inputs(case, letter)
    A, B = SUBJ["A"], SUBJ["B"]
    keep = {k: f"{SUBJ[k]} keeps the same driving input." for k in "AB"}
    last = "Both drivers hold their inputs."
    if physics:
        last += (" If the two cars come together they stay solid, are shoved apart along the direction of the faster car, "
                 "and slide with skidding tyres until both are stationary.")
    ev2 = "Both drivers continue as before."
    if physics:
        ev2 += " Each car carries its momentum; nothing appears or disappears."
    events = [ev(0, 0, 2.5, desc, [f"{A} {acts['A']}.", f"{B} {acts['B']}."]),
              ev(1, 2.5, 5, ev2, [keep["A"], keep["B"]]),
              ev(2, 5, seconds, last, [keep["A"], keep["B"]])]
    c = base_caption(case, events, physics)
    return c, validate(c, seconds)


def s1(case, letter, seconds=8):
    return s0(case, letter, seconds, physics=True)


def nominal_sim(case, letter, n=40):
    """Typical outcome of the story: medoid (by rest poses) of the prior draws that make contact.
    Falls back to the prior midpoints if no draw makes contact. Story params only."""
    rng = random.Random(f"s2-{letter}")
    draws = []
    for _ in range(n):
        A, B, phys = story_abc.sample_story(case, letter, rng)
        r = simulate(A, B, dt=0.01, t_max=10.0, **phys)
        if r["contact"]:
            draws.append((A, B, phys, r))
    if not draws:
        A, B, phys = story_abc.sample_story(case, letter, rng, nominal=True)
        return simulate(A, B, dt=0.005, t_max=12.0, **phys)
    med = min(draws, key=lambda d: sum(story_abc.rest_dist(d[3]["rest"], o[3]["rest"]) for o in draws))
    out = simulate(med[0], med[1], dt=0.005, t_max=12.0, **med[2])
    out["n_contact_draws"] = len(draws)
    return out


def s2(case, letter):
    """Sim-written caption. Uses story params only; the real aftermath is never read."""
    r = nominal_sim(case, letter)
    Hm = case["truth"]["pixel_to_ground"]
    acts, desc = story_inputs(case, letter)
    A, B = SUBJ["A"], SUBJ["B"]
    if not r["contact"]:  # the story does not produce contact in the sim: say so plainly
        seconds = 8
        events = [ev(0, 0, 3, desc, [f"{A} {acts['A']}.", f"{B} {acts['B']}."]),
                  ev(1, 3, seconds, "The two cars pass without touching and drive on.", [f"{A} keeps going.", f"{B} keeps going."])]
        c = base_caption(case, events, physics=True)
        return c, validate(c, seconds, lint=False), r
    tc = max(0.5, round(r["contact"]["t"] * 2) / 2)
    seconds = int(min(12, max(8, math.ceil(r["t_end"] + 1.5))))
    t1 = min(tc + 0.5, seconds - 2)
    t2 = min(max(t1 + 1, math.ceil(r["t_end"])), seconds - 1)
    cp, sd, rest, pre = r["contact"]["point"], r["contact"]["sides"], r["rest"], r["contact"]["pre"]
    side_txt = f"the {sd['A']} of the {NAME['A']} and the {sd['B']} of the {NAME['B']}"
    striker = "A" if sd["A"] == "front" else ("B" if sd["B"] == "front" else None)
    hit = (f"The front of the {NAME[striker]} strikes the {sd['B' if striker == 'A' else 'A']} side of the {NAME['B' if striker == 'A' else 'A']}"
           if striker else f"The cars collide, {side_txt} touching") + f", in the {region(Hm, *cp)} of the frame."
    def slide(k):
        p0, p1 = pre[k], rest[k]
        d = math.hypot(p1["x"] - p0["x"], p1["y"] - p0["y"])
        mv = screen_dir(Hm, p0["x"], p0["y"], math.degrees(math.atan2(p1["y"] - p0["y"], p1["x"] - p0["x"]))) if d > 0.5 else None
        rot = rotation_words(Hm, p0["x"], p0["y"], p0["yaw"], p1["yaw"])
        return (f"{SUBJ[k]} slides about {max(1, round(d))} metre{'s' if round(d) > 1 else ''} toward the {mv} of the frame and {rot}, then stops in the "
                f"{region(Hm, p1['x'], p1['y'])} of the frame." if mv else f"{SUBJ[k]} {rot} and stops almost where it was struck.")
    gap = math.hypot(rest["A"]["x"] - rest["B"]["x"], rest["A"]["y"] - rest["B"]["y"])
    events = [ev(0, 0, tc, desc, [f"{A} {acts['A']}.", f"{B} {acts['B']}."]),
              ev(1, tc, t1, hit, [f"{A} is struck and jolted.", f"{B} is struck and jolted."]),
              ev(2, t1, t2, f"Both cars skid apart with tyres sliding and come to rest about {round(gap)} metres apart.", [slide("A"), slide("B")]),
              ev(3, t2, seconds, "Both cars stay at rest; nothing else moves.", [f"{A} stays still.", f"{B} stays still."])]
    c = base_caption(case, events, physics=True)
    return c, validate(c, seconds, lint=False), r


# ---------------------------------------------------------------- S4: PhyT2V-style critique loop (Gemini)
def gemini(parts, model="gemini-flash-latest", json_out=True, timeout=180):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("no Gemini key")
    cfg = {"responseMimeType": "application/json"} if json_out else {}
    r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                      headers={"x-goog-api-key": key}, json={"contents": [{"parts": parts}], "generationConfig": cfg}, timeout=timeout)
    if not r.ok:
        raise RuntimeError(f"Gemini {r.status_code}: {r.text[:300]}")
    return r.json()["candidates"][0]["content"]["parts"][0]["text"]


def critique_and_rewrite(story_text, caption, video_path, seconds):
    """One PhyT2V round: Gemini watches the clip vs the story, lists mismatches, rewrites the caption."""
    vid = base64.b64encode(Path(video_path).read_bytes()).decode()
    crit = gemini([{"text": ("You check a generated traffic video against a driver's account. List every way the video's "
                             "vehicle motion departs from the account or from real physics (cars passing through each other, "
                             "cars vanishing, changing colour, sliding with no cause, stopping instantly). JSON: "
                             '{"mismatches": [str], "physics_violations": [str]}\n\nAccount: ' + story_text)},
                   {"inline_data": {"mime_type": "video/mp4", "data": vid}}])
    prompt = ("Rewrite this FastPAN2 raw caption so the next video follows the driver's account more closely and obeys "
              "real vehicle physics. Keep exactly the same 7 keys in order, the same subjects, a static camera, events "
              f"covering 0 to {seconds} with no gaps, and do not describe any outcome of the account: never use the words "
              "collide, crash, hit, impact, strike, struck, spin, rest, damage, wreck. Describe only driver inputs and "
              "physical behaviour. Output only the JSON object.\n\nAccount: " + story_text +
              "\n\nCritique of the last video: " + crit + "\n\nCaption: " + json.dumps(caption))
    for _ in range(3):
        try:
            c = json.loads(gemini([{"text": prompt}]))
            return c, validate(c, seconds), crit
        except (AssertionError, ValueError, KeyError) as e:
            prompt += f"\n\nYour last answer failed validation ({str(e)[:200]}). Fix it."
    raise RuntimeError("rewrite failed validation 3 times")
