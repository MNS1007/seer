"""Extra-car check: did PAN add vehicles that are not in the start frame?

A frame-difference detector (|frame - frame0| blobs) was tried first and dropped: PAN re-renders building,
sidewalk and zebra-crossing texture every frame, so car-sized difference blobs appeared in almost every frame of
every clip. Instead a video model watches the clip (gemini-4-carbon, video inline at fps 8, thinking medium; the
anomaly pick in docs/models.md) and answers a fixed JSON schema. Colour-agnostic by construction.

    python3 -m pan_prompts.extras [--force]          # extras.json next to every clip in runs/prompt_lab
    python3 -m pan_prompts.extras --one <clip_dir>
"""
import base64
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

LAB = Path("/Users/mns/developer/pan2-setup/runs/prompt_lab")
MODEL = "gemini-4-carbon"
SCHEMA = {"type": "object", "properties": {
    "extra_vehicles": {"type": "integer", "description": "distinct vehicles other than the blue car and the red car "
                       "that appear or move at any time (0 if none)"},
    "extra_desc": {"type": "string"},
    "blue_same_throughout": {"type": "boolean"}, "red_same_throughout": {"type": "boolean"},
    "max_cars_visible": {"type": "integer"}},
    "required": ["extra_vehicles", "extra_desc", "blue_same_throughout", "red_same_throughout", "max_cars_visible"]}
PROMPT = ("This is a generated overhead traffic-camera clip. The first frame shows a road junction where exactly two "
          "vehicles are on the road: one blue car and one red car. Watch the whole clip. Count every OTHER vehicle "
          "(car, van, truck, bus, motorbike) that appears, enters, or moves at any time, including vehicles that "
          "pop into existence, split off, or are created when a car morphs or changes colour. Do not count vehicles "
          "that are already parked and stay still from the first frame. Also say whether the blue car and the red car "
          "each stay one car of the same colour and shape for the whole clip (false if it vanishes, duplicates or "
          "changes colour). max_cars_visible = the largest number of moving or parked vehicles visible at one time. "
          "Answer in JSON.")


def _key():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from seer import env
    return env.key("GEMINI_API_KEY")


def watch(mp4):
    b64 = base64.b64encode(Path(mp4).read_bytes()).decode()
    body = {"contents": [{"parts": [{"inline_data": {"mime_type": "video/mp4", "data": b64}, "video_metadata": {"fps": 8}},
                                    {"text": PROMPT}]}],
            "generationConfig": {"thinkingConfig": {"thinkingLevel": "medium"}, "responseMimeType": "application/json",
                                 "responseJsonSchema": SCHEMA}}
    for attempt in range(3):
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent",
                          headers={"x-goog-api-key": _key()}, json=body, timeout=300)
        if r.ok:
            parts = r.json()["candidates"][0]["content"]["parts"]
            txt = "".join(p.get("text", "") for p in parts if not p.get("thought"))
            return json.loads(txt)
        if r.status_code not in (429, 500, 503):
            raise RuntimeError(f"gemini {r.status_code}: {r.text[:200]}")
    raise RuntimeError(f"gemini {r.status_code} after retries")


def run_dir(d, force=False):
    d = Path(d)
    out = d / "extras.json"
    if out.exists() and not force:
        return json.loads(out.read_text())
    r = watch(d / "output.mp4")
    r["extra_car"] = r["extra_vehicles"] > 0
    r["model"] = MODEL
    out.write_text(json.dumps(r))
    return r


def _one(d):
    try:
        return str(d), run_dir(d)
    except Exception as e:  # noqa: BLE001
        return str(d), {"error": str(e)[:200]}


def main():
    args = sys.argv[1:]
    if args and args[0] == "--one":
        for d in args[1:]:
            print(d, json.dumps(run_dir(d, force=True)))
        return
    force = "--force" in args
    todo = [p.parent for p in LAB.glob("*/*/*/output.mp4")
            if not p.parts[-4].startswith("_") and (force or not (p.parent / "extras.json").exists())
            and "result" in json.loads((p.parent / "job.json").read_text())]
    with ThreadPoolExecutor(8) as ex:
        for d, r in ex.map(_one, todo):
            print(Path(d).relative_to(LAB), r.get("extra_vehicles"), r.get("extra_desc", r.get("error", ""))[:100], flush=True)


if __name__ == "__main__":
    main()
