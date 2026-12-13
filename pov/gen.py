"""Through the driver's eyes: FastPAN2 replays of each statement from inside each car.

python3 pov/gen.py [--pair leftturn_t10_j189a_v1_rA] [--views blue,red] [--stories A,B] [--seeds 1,2,3] [--seconds 8] [--rev 1] [--print]

Start frames are the CARLA driver-seat views at the pre-crash moment (data/pov/<pair>/{blue,red}_pre.png).
Captions are raw 7-key FastPAN2 captions in the "rich" pattern of pan_prompts/builder.py: both paths reach
one spot at the same moment and the cars meet, no outcome words. Same template for both stories; only the
motions differ. Clips land in runs/pov/clips/[<prefix>_]<view>_<story>_r<rev>_s<seed>/ (main repo runs/, gitignored);
the left-turn pair has no prefix, other pairs use PREFIX (e.g. tbone_red_A_r1_s1).
"""
import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ.setdefault("SEER_CLIP_BUDGET", "3000")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pan_prompts.builder import KEYS, lint, rough_tokens, serialize  # noqa: E402
from seer import env, reactor  # noqa: E402

PAIR = "leftturn_t10_j189a_v1_rA"
PREFIX = {PAIR: "", "tbone_t10_j189a_v0_rA": "tbone_"}
OUT = env.RUNS / "pov"
S1, S2 = "<|Subject1|>", "<|Subject2|>"   # S1 = the other car (seen), S2 = the camera car (ego)

CARS = {
    "blue": {"name": "blue sedan", "model": "blue Tesla Model 3 four-door sedan", "mass": 1850},
    "red": {"name": "red coupe", "model": "red Audi TT two-door coupe", "mass": 1400},
}
OTHER = {"blue": "red", "red": "blue"}

# What the driver sees in the start frame.
SCENE = {
    "blue": ("Through the windscreen of the blue sedan: the blue bonnet edge and the steering wheel fill the bottom of "
             "the frame. Ahead is a wide city junction with yellow criss-cross box markings on grey asphalt, a zebra "
             "crossing beyond it, a brick corner building with shopfronts and traffic lights on poles on the left, "
             "trees and pale buildings on the right. The red coupe is about 30 m ahead, small, just left of the centre "
             "of the frame, in the oncoming lane, driving straight toward the camera. No other vehicles or people are "
             "on the road."),
    "red": ("Through the windscreen of the red coupe: the dark bonnet fills the bottom of the frame. Ahead is a zebra "
            "crossing, then a wide city junction with yellow lane lines on grey asphalt, tall stone buildings on both "
            "sides, a tree and traffic lights on poles on the right. The blue sedan is about 30 m ahead, small, just "
            "left of the centre of the frame, in the oncoming lane, facing the camera. No other vehicles or people are "
            "on the road."),
}

# Per view and story: (meet time s, [approach-1 (ego, other, camera)], [approach-2 ...], contact sentence).
# Story A (blue driver): blue barely rolling ~6 km/h waiting to turn left; red at ~29 km/h swerves out of its lane
# toward blue. Story B (red driver): red straight at ~29 km/h; blue turns left across red's lane at ~18 km/h.
MOTION = {
    ("blue", "A"): dict(
        tm=3.0, cam1=["dolly_forward"], cam2=["dolly_forward"],
        lead="The blue sedan barely rolls forward at walking pace, about 6 km/h, waiting for a gap to turn left, "
             "while the red coupe comes the other way at about 29 km/h.",
        ego1="creeps forward very slowly, about 6 km/h, wheels straight, waiting to turn left; the view barely moves.",
        oth1="drives toward the camera at a steady 29 km/h, then swerves out of its own lane toward the camera; it "
             "grows larger and slides from just left of centre toward the centre of the frame.",
        ego2="keeps creeping at about 6 km/h, almost stopped.",
        oth2="keeps coming at 29 km/h, angled across the centre line, its nose aimed straight at the camera; it fills the "
             "centre of the windscreen.",
        where="straight ahead of the camera, in front of the blue bonnet"),
    ("blue", "B"): dict(
        tm=2.5, cam1=["dolly_forward", "pan_left"], cam2=["dolly_forward", "pan_left"],
        lead="The blue sedan turns left across the junction at about 18 km/h without waiting, while the red coupe "
             "comes straight the other way at about 29 km/h in its own lane.",
        ego1="pulls forward at about 18 km/h and steers left; the view swings left across the junction.",
        oth1="drives straight at a steady 29 km/h in its own lane; as the view swings left it moves from just left of "
             "centre to the right half of the frame and grows larger.",
        ego2="keeps turning left at about 18 km/h, crossing in front of the red coupe's lane.",
        oth2="keeps coming straight at 29 km/h; it fills the right side of the windscreen, its nose aimed at the "
             "passenger side of the camera car.",
        where="at the right side of the windscreen, beside the passenger door"),
    ("red", "A"): dict(
        tm=3.0, cam1=["dolly_forward", "pan_left"], cam2=["dolly_forward"],
        lead="The red coupe drives toward the junction at about 29 km/h and swerves out of its lane toward the blue "
             "sedan, which barely rolls forward at walking pace, about 6 km/h, waiting to turn left.",
        ego1="drives at 29 km/h, then swerves left out of its own lane; the view drifts left toward the blue sedan.",
        oth1="creeps forward very slowly, about 6 km/h, wheels straight, waiting to turn left; it stays just left of "
             "centre and moves to the centre of the frame as the view swings toward it, growing larger.",
        ego2="keeps going at 29 km/h, angled across the centre line, aimed at the blue sedan.",
        oth2="stays almost still at about 6 km/h, facing the camera; it fills the centre of the windscreen.",
        where="straight ahead of the camera, in front of the red bonnet"),
    ("red", "B"): dict(
        tm=2.5, cam1=["dolly_forward"], cam2=["dolly_forward"],
        lead="The red coupe drives straight through the junction at about 29 km/h in its own lane, while the blue "
             "sedan coming the other way turns left across its lane at about 18 km/h.",
        ego1="drives straight ahead at a steady 29 km/h in its own lane; the view moves straight forward.",
        oth1="pulls forward at about 18 km/h and turns to its left, swinging from just left of centre toward the "
             "centre of the frame and showing its right side; it grows larger.",
        ego2="keeps driving straight at 29 km/h, wheels straight.",
        oth2="keeps turning across the camera car's lane at about 18 km/h; its right side fills the centre of the "
             "windscreen, broadside to the camera.",
        where="straight ahead of the camera, in front of the red bonnet"),
}

# T-bone pair (tbone_t10_j189a_v0_rA): the red coupe drives along the main road; the blue sedan waits in a side
# street on the red car's right. Only the red seat is set up. Story A (blue driver): blue stopped, then creeps at
# ~6 km/h; red at ~32 km/h steers right toward it. Story B (red driver): red straight at ~32 km/h; blue pulls out
# of the side street at ~26 km/h without stopping, right to left across red's lane.
SCENE_TBONE = {
    "red": ("Through the windscreen of the red coupe: the dark bonnet fills the bottom of the frame. Ahead is a wide "
            "city junction with yellow criss-cross box markings on grey asphalt, tall pale buildings on the left, a "
            "tall white tower block straight ahead, and a stone corner building with arches, a tree and traffic "
            "lights on the right. The blue sedan is about 20 m ahead at the far right edge of the frame, small and "
            "side-on, at the mouth of a side street on the right behind a row of bollards, facing left toward the "
            "main road. No other vehicles or people are on the road."),
}
MOTION_TBONE = {
    ("red", "A"): dict(
        tm=3.0, cam1=["dolly_forward", "pan_right"], cam2=["dolly_forward", "pan_right"],
        lead="The red coupe drives along the main road at about 32 km/h and steers right out of its lane toward the "
             "side street, where the blue sedan has stopped at the line and eases forward at walking pace, about "
             "6 km/h.",
        ego1="drives at 32 km/h, then steers right out of its own lane; the view swings right toward the side street.",
        oth1="has stopped at the line of the side street and eases forward very slowly, about 6 km/h; it stays at "
             "the right of the frame, nose toward the main road, and grows larger as the view swings toward it.",
        ego2="keeps going at 32 km/h, angled right across its lane, aimed at the blue sedan.",
        oth2="stays almost still at the mouth of the side street, about 6 km/h, its nose toward the camera car; it "
             "fills the right side of the windscreen.",
        where="at the right side of the windscreen, at the mouth of the side street"),
    ("red", "B"): dict(
        tm=2.5, cam1=["dolly_forward"], cam2=["dolly_forward"],
        lead="The red coupe drives straight along the main road at about 32 km/h in its own lane, while the blue "
             "sedan pulls out of the side street on the right at about 26 km/h without stopping, across its lane.",
        ego1="drives straight ahead at a steady 32 km/h in its own lane; the view moves straight forward.",
        oth1="pulls out of the side street at about 26 km/h without stopping, driving from the right edge of the "
             "frame toward the centre, side-on, showing its left side; it grows larger.",
        ego2="keeps driving straight at 32 km/h, wheels straight.",
        oth2="keeps crossing the camera car's lane from right to left at about 26 km/h; its left side fills the "
             "centre of the windscreen, broadside to the camera.",
        where="straight ahead of the camera, in front of the red bonnet"),
}
TABLES = {PAIR: (SCENE, MOTION), "tbone_t10_j189a_v0_rA": (SCENE_TBONE, MOTION_TBONE)}


def _r(a, b):
    f = lambda x: str(int(x)) if float(x) == int(x) else str(x)  # noqa: E731
    return f"{f(a)} to {f(b)}"


def _ev(i, a, b, desc, cam, acts):
    r = _r(a, b)
    return {"event_index": i, "time_range_sec": r, "event_description": desc,
            "camera_motion": [{"time_range_sec": r, "camera_motion": cam}],
            "contained_actions": [{"time_range_sec": r, "action": f"{s} {x}"} for s, x in acts]}


def caption(view, story, seconds=8, rev=1, pair=PAIR):
    scene, motion = TABLES[pair]
    m = motion[(view, story)]
    ego, oth = CARS[view], CARS[OTHER[view]]
    tm = m["tm"]
    t1 = tm / 2
    t3 = min(tm + 2.0, seconds - 1.0)
    heavy, light = ("sedan", "coupe")
    events = [
        _ev(0, 0, t1, m["lead"], m["cam1"], [(S2, m["ego1"]), (S1, m["oth1"])]),
        _ev(1, t1, tm, f"Both paths reach one spot {m['where']}, at the same moment; neither driver has time to brake. "
                       f"The {oth['name']} looms large in the windscreen.",
            m["cam2"], [(S2, m["ego2"]), (S1, m["oth2"])]),
        _ev(2, tm, t3, f"The two solid cars meet {m['where']}; momentum is conserved, the heavier {heavy} shoves the "
                       f"lighter {light} sideways. The view jolts hard and swings as the camera car is pushed.",
            ["unstable"], [(S2, "is jolted and shoved sideways; the view shakes and swings."),
                           (S1, "is pushed along by the other car's momentum, tyres skidding, filling the windscreen.")]),
        _ev(3, t3, seconds, "Friction brings both cars to a stop; the view settles and stays still, the "
                            f"{oth['name']} close in front of the windscreen.",
            ["static"], [(S2, "comes to a stop and stays still."), (S1, "comes to a stop and stays still.")]),
    ]
    style = ("Realistic 3D-rendered driving footage from a camera inside the car at the driver's eye height, one "
             "continuous uninterrupted shot. Vehicles behave like solid objects with real mass and momentum and never "
             "pass through each other.")
    if rev >= 2:
        style += " The camera stays inside the car for the whole clip; the dashboard and bonnet stay at the bottom of the frame."
    cap = {
        "video_style": style,
        "lighting": "Bright overcast daylight, soft shadows on dry asphalt.",
        "perspective_view": (f"First-person view from the driver's seat of the {ego['name']}, looking forward through "
                             "the windscreen; the camera moves with the car."),
        "subjects_lifecycle": [
            {"subject_id": S1, "display_name": oth["name"].capitalize(),
             "subject_attribute": f"{oth['model']}, about {oth['mass']} kg; keeps the same colour and shape throughout"},
            {"subject_id": S2, "display_name": f"Camera car ({ego['name']})",
             "subject_attribute": f"{ego['model']}, about {ego['mass']} kg; the camera is inside it at the driver's seat"},
        ],
        "init_frame_visual_description": scene[view],
        "events": events,
        "quality": {"video_quality": "Sharp, stable footage with consistent vehicle shapes and colours.",
                    "text_logos_overlays": None, "artifacts": None},
    }
    assert list(cap) == KEYS
    text = serialize(cap)
    bad = lint(text)
    assert not bad, bad
    assert rough_tokens(text) < 1536, rough_tokens(text)
    return cap


def run_one(job):
    pair, view, story, seed, seconds, rev = job
    cap = caption(view, story, seconds, rev, pair)
    spec = reactor.make_spec(cap, seed, seconds, env.DATA / "pov" / pair / f"{view}_pre.png", mode="raw")
    out = OUT / "clips" / f"{PREFIX[pair]}{view}_{story}_r{rev}_s{seed}"
    res = reactor.generate(spec, out)
    print(f"{pair} {view} {story} s{seed} r{rev}: {res['status']} {res.get('error') or ''} {res.get('latency_s')}s", flush=True)
    return job, res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pair", default=PAIR, choices=sorted(TABLES))
    ap.add_argument("--views", default="blue,red")
    ap.add_argument("--stories", default="A,B")
    ap.add_argument("--seeds", default="1,2,3")
    ap.add_argument("--seconds", type=int, default=8)
    ap.add_argument("--rev", type=int, default=1)
    ap.add_argument("--print", action="store_true", help="print captions and exit, no requests")
    a = ap.parse_args()
    jobs = [(a.pair, v, s, int(sd), a.seconds, a.rev) for v in a.views.split(",") for s in a.stories.split(",")
            for sd in a.seeds.split(",")]
    if a.print:
        for v in a.views.split(","):
            for s in a.stories.split(","):
                t = serialize(caption(v, s, a.seconds, a.rev, a.pair))
                print(f"--- {v} {s} (~{rough_tokens(t)} tokens)\n{json.dumps(json.loads(t), indent=1)}")
        return
    with ThreadPoolExecutor(2) as ex:  # Reactor session limit is shared with other agents
        results = list(ex.map(run_one, jobs))
    OUT.mkdir(parents=True, exist_ok=True)
    log = OUT / "gen_log.jsonl"
    with log.open("a") as f:
        for job, res in results:
            f.write(json.dumps({"job": job, **res}) + "\n")


if __name__ == "__main__":
    main()
