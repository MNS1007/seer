"""Write a PAN2 7-key raw caption from a plain prompt (+ optional start image) with Gemini.

Usage:
  python3 caption.py "A hand pushes the mug off the left edge of the desk." --image desk.jpg --seconds 5 > runs/cap.json

Reads the Gemini key from ~/.gemini_key. Never describe the ending unless the prompt does.
"""
import argparse
import base64
import json
import mimetypes
import os
import sys
from pathlib import Path

import requests

SPEC = """You write captions for the PAN 2 world model. Output ONE line of JSON with exactly these seven keys, in order:
video_style (one sentence; say it is one continuous shot), lighting, perspective_view,
subjects_lifecycle (array of {subject_id: "<|Subject1|>", display_name, subject_attribute}; may be empty),
init_frame_visual_description (one paragraph describing the first frame as a still; no future action or camera movement),
events (array of {event_index from 0, time_range_sec like "0 to 2.5", event_description, camera_motion: [{time_range_sec, camera_motion: [tags]}], contained_actions: [{time_range_sec, action}]}),
quality ({video_quality, text_logos_overlays: null, artifacts: null}).
Rules: event time ranges cover 0 to {seconds} with no gaps. camera_motion entries cover each event with no gaps; tags from
static, pan_left, pan_right, tilt_up, tilt_down, track_left, track_right, dolly_forward, dolly_backward, dolly_up, dolly_down,
zoom_in, zoom_out, roll_clockwise, roll_counterclockwise, unstable; never combine static with a movement. Each action starts
with the subject ID of whoever performs it; subject IDs appear only in contained_actions and subjects_lifecycle.
If a start image is given, init_frame_visual_description must describe that image faithfully.
Describe only what the user's prompt says happens. Do not invent an outcome the prompt does not state.
Output only the JSON line, no code fences."""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("prompt")
    ap.add_argument("--image")
    ap.add_argument("--seconds", type=int, default=5)
    ap.add_argument("--model", default="gemini-pro-latest")
    a = ap.parse_args()

    key = os.environ.get("GEMINI_API_KEY") or Path("~/.gemini_key").expanduser().read_text().strip()
    parts = [{"text": SPEC.replace("{seconds}", str(a.seconds)) + f"\n\nClip length: {a.seconds} s.\nUser prompt: {a.prompt}"}]
    if a.image:
        mime = mimetypes.guess_type(a.image)[0] or "image/jpeg"
        parts.append({"inline_data": {"mime_type": mime, "data": base64.b64encode(Path(a.image).read_bytes()).decode()}})
    r = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{a.model}:generateContent",
        headers={"x-goog-api-key": key},
        json={"contents": [{"parts": parts}], "generationConfig": {"responseMimeType": "application/json"}},
        timeout=120,
    )
    if not r.ok:
        sys.exit(f"Gemini {r.status_code}: {r.text[:500]}")
    text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    cap = json.loads(text)
    assert list(cap) == ["video_style", "lighting", "perspective_view", "subjects_lifecycle",
                         "init_frame_visual_description", "events", "quality"], list(cap)
    print(json.dumps(cap, separators=(",", ":")))


if __name__ == "__main__":
    main()
