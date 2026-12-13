"""Point the physics-lab code at another case set / clip root / camera wording (E3 oblique view).

  PJ_CASES=/Users/mns/developer/pan2-setup/data/cases_oblique PJ_LAB=/Users/mns/developer/pan2-setup/runs/pan_judge_oblique \
  PJ_VIEW=oblique python3 -m pan_judge.gen ...

Same caption template for both stories; only the camera sentences change with the view.
"""
import json
import os
from collections import defaultdict
from pathlib import Path

OBLIQUE = {
    "from a fixed overhead camera": "from a fixed pole-mounted traffic camera",
    "Static high overhead view looking steeply down at a city road junction; the camera never moves.":
        "Static CCTV view from a pole about 9 metres high, looking down at an angle across a city road junction; the camera never moves.",
    "A city road junction seen from high above": "A city road junction seen at an angle from a pole-mounted camera",
}


def apply():
    from physics import cases as C
    from physics import run_lab as RL
    from physics import strategies as S
    if os.environ.get("PJ_CASES"):
        C.CASES = Path(os.environ["PJ_CASES"])

        def pairs():
            by = defaultdict(list)
            for cid in C.list_cases():
                m = json.loads((C.CASES / cid / "meta.json").read_text())
                by[m.get("pair_id", cid)].append(cid)
            return dict(sorted(by.items()))
        RL.pairs = pairs
        RL.list_cases = C.list_cases
        if "oblique" in os.environ["PJ_CASES"]:
            # oblique view: car bodies (1.4 m tall) project much wider onto the ground plane than from overhead
            from physics import track as T
            T.SIZE = {"len": (1.8, 11.0), "wid": (1.0, 7.5), "area": (2.0, 60.0)}
    if os.environ.get("PJ_LAB"):
        RL.LAB = Path(os.environ["PJ_LAB"])
    if os.environ.get("PJ_VIEW") == "oblique" and not getattr(S, "_pj_oblique", False):
        base = S.base_caption

        def base_caption(case, events, physics=False):
            c = base(case, events, physics)
            for k in ("video_style", "perspective_view", "init_frame_visual_description"):
                for a, b in OBLIQUE.items():
                    c[k] = c[k].replace(a, b)
            return c
        S.base_caption = base_caption
        S._pj_oblique = True
