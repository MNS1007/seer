"""FastPAN2 probe: one prompt, N seeds, optional start image. Times each clip.

Usage:
  export REACTOR_API_KEY=rk_...
  python pan2.py "A person walks to the table and picks up the cup." --image room.jpg --seeds 1 2 3
  python pan2.py caption.json --raw --image room.jpg --seeds 1 2 3   # raw 7-key caption from a file

Based on the Reactor FastPAN2 tutorial (docs.reactor.inc/preview/fast-pan2-8q4x2m/tutorial).
"""
import argparse
import json
import mimetypes
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

BASE = "https://api.reactor.inc"
MODEL = "reactor/fast-pan2"
HEADERS = {"Authorization": f"Bearer {os.environ['REACTOR_API_KEY']}"}


def upload(path):
    path = Path(path)
    data = path.read_bytes()
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    r = requests.post(f"{BASE}/files", headers=HEADERS,
                      json={"name": path.name, "size": len(data), "mime_type": mime}, timeout=30)
    r.raise_for_status()
    f = r.json()
    requests.put(f["presigned_url"], headers={"Content-Type": mime}, data=data, timeout=120).raise_for_status()
    return f["file_id"]


def submit(prompt, seconds, seed, frame, raw):
    inp = {"prompt": prompt, "seconds": seconds, "seed": seed}
    if frame:
        inp["starting_frame"] = frame
    if raw:
        inp["prompt_mode"] = "raw"
    for attempt in range(8):  # burst limit is 3 back-to-back: back off on 429
        r = requests.post(f"{BASE}/generations", headers=HEADERS, json={"model": MODEL, "input": inp}, timeout=60)
        if r.status_code != 429:
            break
        time.sleep(float(r.json().get("retry_after_seconds", 2)) + attempt)
    if not r.ok:
        raise RuntimeError(f"create {r.status_code}: {r.text}")
    return r.json()


def wait_for(gen):
    delay = 5
    while gen["status"] in ("queued", "running"):
        time.sleep(delay)
        r = requests.get(f"{BASE}/generations/{gen['id']}", headers=HEADERS, timeout=30)
        delay = float(r.headers.get("Retry-After", 5))
        if r.status_code in (429, 503):
            continue
        r.raise_for_status()
        gen = r.json()
    if gen["status"] != "succeeded":
        raise RuntimeError(f"{gen['id']} failed: {gen['error']}")
    return gen


def download(gen, folder):
    folder.mkdir(parents=True, exist_ok=True)
    for f in gen["files"]:
        r = requests.get(f["url"], timeout=120)
        r.raise_for_status()
        (folder / f["name"]).write_bytes(r.content)
    result = json.loads((folder / "result.json").read_text())
    return next(m for m in result["messages"] if m["type"] == "clip_generated")["data"]["clip"]


def run_one(prompt, seconds, seed, frame, raw, out):
    t0 = time.time()
    gen = submit(prompt, seconds, seed, frame, raw)
    print(f"seed {seed}: submitted {gen['id']}")
    gen = wait_for(gen)
    clip = download(gen, out / f"seed-{seed}")
    dt = time.time() - t0
    print(f"seed {seed}: done in {dt:.1f}s, rewrite_status={clip['rewrite_status']}")
    (out / f"seed-{seed}" / "caption.json").write_text(clip["caption"] if isinstance(clip["caption"], str) else json.dumps(clip["caption"]))
    return seed, dt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("prompt", help="plain prompt, or a path to a raw caption JSON file with --raw")
    ap.add_argument("--image")
    ap.add_argument("--seconds", type=int, default=5)
    ap.add_argument("--seeds", type=int, nargs="+", default=[1000])
    ap.add_argument("--raw", action="store_true")
    ap.add_argument("--out", default="runs")
    a = ap.parse_args()

    prompt = Path(a.prompt).read_text().strip() if a.raw and Path(a.prompt).exists() else a.prompt
    out = Path(a.out) / time.strftime("%H%M%S")
    frame = upload(a.image) if a.image else None
    # Default rate limit is a burst of 3, so at most 3 at once.
    with ThreadPoolExecutor(max_workers=3) as ex:
        results = list(ex.map(lambda s: run_one(prompt, a.seconds, s, frame, a.raw, out), a.seeds))
    print("\nwall-clock per clip:", {s: round(t, 1) for s, t in results})
    print("clips in", out)


if __name__ == "__main__":
    main()
