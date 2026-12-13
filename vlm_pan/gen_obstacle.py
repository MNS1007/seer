"""PAN replays for the obstacle cases: prompt builder "rich" (arm R3, raw, 8 s), K = 4 per story, with one added
sentence describing the parked van as seen in the start frame (its pose and colour only; never which variant it
blocks or any rest pose). Reactor concurrency 2.

  PJ_CASES=<repo>/data/cases_obstacle PJ_LAB=<repo>/runs/vlm_pan_obstacle \
    python3 -m vlm_pan.gen_obstacle --pairs P1 P2 ... --strategies R3 --k 4 --workers 2 [--dry]
"""
import math

from pan_judge import gen as G
from pan_prompts import builder as PB
from physics import run_lab as RL

_VAN = {}
_orig_layout = PB.layout_sentence
_orig_build = RL.build_caption
END = " No other vehicles or people are on the road."


def van_sentence(sfm, ob):
    p = ob["pose"]
    reg = PB.region(sfm, p["x"], p["y"])
    near = min(("A", "B"), key=lambda k: math.hypot(sfm["pre"][k]["x"] - p["x"], sfm["pre"][k]["y"] - p["y"]))
    d = math.hypot(sfm["pre"][near]["x"] - p["x"], sfm["pre"][near]["y"] - p["y"])
    cw = PB.car_words(sfm, near)
    return (f" A {ob.get('colour', 'white')} delivery van (about 6 m long, about 2500 kg) is parked in the {reg} of the "
            f"frame, about {round(d)} m from the {cw['short']}; it stays parked where it is for the whole clip. "
            f"No other vehicles or people are on the road.")


def layout_sentence(sfm, rich):
    s = _orig_layout(sfm, rich)
    ob = _VAN.get("cur")
    if ob and s.endswith(END):
        s = s[: -len(END)] + van_sentence(sfm, ob)
    return s


def build_caption(case, strat, letter):
    _VAN["cur"] = case["meta"].get("obstacle")
    return _orig_build(case, strat, letter)


PB.layout_sentence = layout_sentence
RL.build_caption = build_caption

if __name__ == "__main__":
    G.main()
