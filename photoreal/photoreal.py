"""Restyle a CARLA start frame to photoreal with Nano Banana 3, keeping cars and road geometry pixel-aligned.

  python3 -m photoreal.photoreal --pairs P1 P2 ... [--variants cctv drone plain] [--aftermath]

Per pair, the _tx case's pre_crash.png is restyled once per prompt variant; each output is validated:
  - tracker (physics.track.track_image, HSV colour masks + homography) finds the blue and red car within
    MAX_CAR_M of where it finds them in the original frame (same camera, so same homography);
  - background structure: Canny edge F1 (edges matched within EDGE_TOL px) outside the car boxes >= MIN_EDGE_F1.
Failed outputs are retried (max 2 retries per variant). The passing variant with the largest mean abs diff (most restyled) is copied
to data/cases_photoreal/<case_id>/pre_crash.png for both cases of the pair, with truth/meta/stories copied.
aftermath.png restyles (--aftermath) are for display only: never scored.
"""
import argparse
import base64
import json
import shutil
import time
from pathlib import Path

import cv2
import numpy as np
import requests

from physics import track as T
from physics.strategies import load_env

ROOT = Path("/Users/mns/developer/pan2-setup")
CASES = ROOT / "data" / "cases"
OUT = ROOT / "data" / "cases_photoreal"
WORK = ROOT / "runs" / "photoreal" / "frames"
MODEL = "gemini-nano-banana-3"
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
MAX_CAR_M, EDGE_TOL, MIN_EDGE_F1 = 0.5, 3, 0.35
CALLS = {"n": 0}

KEEP = ("Keep the exact same camera position, angle and framing. Keep both cars exactly where they are, with the same "
        "colour (one blue car, one red car), the same size and the same heading. Keep every lane marking, kerb, pavement, "
        "building and tree in the same place. Do not add, remove or move any vehicle or object. Same image size.")
VARIANTS = {
    "cctv": "Make this look like real CCTV traffic-camera footage of a real city street in daylight: real asphalt texture "
            "with wear and patches, real painted road markings, real buildings and real cars, natural colour grading. " + KEEP,
    "drone": "Make this look like a real photograph taken by a drone above a real city street junction on a clear day: "
             "photographic asphalt, real paint, real roofs and trees, real cars with reflections and soft shadows. " + KEEP,
    "plain": "Restyle this video-game render so it looks like a real photograph of a real street, not computer graphics. " + KEEP,
}


def edit(png_path, prompt, out_path):
    """One Nano Banana 3 call: input flattened to RGB PNG, prompt only. Returns (ok, note)."""
    load_env()
    import os
    img = cv2.imread(str(png_path), cv2.IMREAD_COLOR)  # drops alpha
    ok, buf = cv2.imencode(".png", img)
    body = {"contents": [{"parts": [{"inline_data": {"mime_type": "image/png", "data": base64.b64encode(buf.tobytes()).decode()}},
                                    {"text": prompt}]}],
            "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]}}
    CALLS["n"] += 1
    r = requests.post(URL, params={"key": os.environ["GEMINI_API_KEY"]}, json=body, timeout=180)
    if not r.ok:
        return False, f"http {r.status_code}: {r.text[:200]}"
    for c in r.json().get("candidates", []):
        for p in c.get("content", {}).get("parts", []):
            d = p.get("inline_data") or p.get("inlineData")
            if d:
                arr = cv2.imdecode(np.frombuffer(base64.b64decode(d["data"]), np.uint8), cv2.IMREAD_COLOR)
                note = ""
                if arr.shape[:2] != img.shape[:2]:
                    note = f"resized from {arr.shape[1]}x{arr.shape[0]}"
                    arr = cv2.resize(arr, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_AREA)
                Path(out_path).parent.mkdir(parents=True, exist_ok=True)
                cv2.imwrite(str(out_path), arr)
                return True, note
    return False, "no image in response"


def car_boxes_mask(shape, poses, pad=25):
    m = np.zeros(shape[:2], np.uint8)
    for p in poses:
        if p:
            u, v = int(p["u"]), int(p["v"])
            m[max(0, v - 60 - pad):v + 60 + pad, max(0, u - 60 - pad):u + 60 + pad] = 1
    return m


def edge_f1(a, b, ignore):
    ea = cv2.Canny(cv2.GaussianBlur(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY), (5, 5), 0), 60, 160) > 0
    eb = cv2.Canny(cv2.GaussianBlur(cv2.cvtColor(b, cv2.COLOR_BGR2GRAY), (5, 5), 0), 60, 160) > 0
    ea &= ignore == 0
    eb &= ignore == 0
    k = np.ones((2 * EDGE_TOL + 1, 2 * EDGE_TOL + 1), np.uint8)
    da, db = cv2.dilate(ea.astype(np.uint8), k) > 0, cv2.dilate(eb.astype(np.uint8), k) > 0
    prec = (eb & da).sum() / max(1, eb.sum())
    rec = (ea & db).sum() / max(1, ea.sum())
    return float(2 * prec * rec / max(1e-9, prec + rec)), float(prec), float(rec)


def orb_inliers(a, b):
    orb = cv2.ORB_create(3000)
    ka, da = orb.detectAndCompute(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY), None)
    kb, db = orb.detectAndCompute(cv2.cvtColor(b, cv2.COLOR_BGR2GRAY), None)
    if da is None or db is None:
        return 0, None
    ms = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(da, db)
    if len(ms) < 8:
        return 0, None
    pa = np.float32([ka[m.queryIdx].pt for m in ms]); pb = np.float32([kb[m.trainIdx].pt for m in ms])
    Hh, inl = cv2.findHomography(pa, pb, cv2.RANSAC, 4.0)
    if Hh is None:
        return 0, None
    shift = float(np.linalg.norm(cv2.perspectiveTransform(np.float32([[[624, 352]]]), Hh)[0, 0] - [624, 352]))
    return int(inl.sum()), round(shift, 2)


def validate(orig_path, new_path, truth):
    Hm = truth["pixel_to_ground"]
    a, b = cv2.imread(str(orig_path)), cv2.imread(str(new_path))
    ro = T.track_image(a, Hm, start=truth["pre"])
    rn = T.track_image(b, Hm, start=truth["pre"])
    car = {}
    for k in "AB":
        if ro.get(k) and rn.get(k):
            car[k] = round(float(np.hypot(ro[k]["x"] - rn[k]["x"], ro[k]["y"] - rn[k]["y"])), 3)
        else:
            car[k] = None
    f1, prec, rec = edge_f1(a, b, car_boxes_mask(a.shape, [ro.get("A"), ro.get("B")]))
    inl, shift = orb_inliers(a, b)
    mad = float(np.abs(a.astype(float) - b.astype(float)).mean())
    ok = all(car[k] is not None and car[k] <= MAX_CAR_M for k in "AB") and f1 >= MIN_EDGE_F1
    return {"ok": ok, "car_shift_m": car, "edge_f1": round(f1, 3), "edge_prec": round(prec, 3), "edge_rec": round(rec, 3),
            "orb_inliers": inl, "orb_centre_shift_px": shift, "mean_abs_diff": round(mad, 1)}


def restyle_pair(pid, variants, retries=2, aftermath=False):
    tx = CASES / f"{pid}_tx"
    truth = json.loads((tx / "truth.json").read_text())
    log = []
    for v in variants:
        for attempt in range(retries + 1):
            out = WORK / pid / f"{v}_a{attempt}.png"
            if not out.exists():
                ok, note = edit(tx / "pre_crash.png", VARIANTS[v], out)
                if not ok:
                    log.append({"variant": v, "attempt": attempt, "ok": False, "error": note})
                    continue
            else:
                note = "cached"
            val = validate(tx / "pre_crash.png", out, truth)
            log.append({"variant": v, "attempt": attempt, "path": str(out), "note": note, **val})
            print(pid, v, attempt, json.dumps(val), flush=True)
            if val["ok"]:
                break
        if any(r.get("ok") and r["variant"] == "cctv" for r in log):
            break  # the CCTV look is the target; other variants are fallbacks
    good = [r for r in log if r.get("ok")]
    best = max(good, key=lambda r: r["mean_abs_diff"]) if good else None  # most restyled of the passing outputs
    if best:
        for suf in ("tx", "ty"):
            src, dst = CASES / f"{pid}_{suf}", OUT / f"{pid}_{suf}"
            dst.mkdir(parents=True, exist_ok=True)
            for f in src.iterdir():
                if f.is_file() and f.name not in ("pre_crash.png", "clip.mp4"):
                    shutil.copy2(f, dst / f.name)
            shutil.copy2(best["path"], dst / "pre_crash.png")
            shutil.copy2(src / "pre_crash.png", dst / "pre_crash_carla.png")
            if aftermath:
                am = WORK / pid / f"aftermath_{suf}_{best['variant']}.png"
                if not am.exists():
                    edit(src / "aftermath.png", VARIANTS[best["variant"]], am)
                if am.exists():
                    shutil.copy2(am, dst / "aftermath_photoreal_display.png")
            (dst / "photoreal.json").write_text(json.dumps({"model": MODEL, "variant": best["variant"],
                                                           "prompt": VARIANTS[best["variant"]], "validation": best,
                                                           "note": "same camera: truth.json pixel_to_ground unchanged"}, indent=1))
    rec = {"pair_id": pid, "chosen": best and best["variant"], "attempts": log, "t": time.time()}
    (WORK / pid).mkdir(parents=True, exist_ok=True)
    (WORK / pid / "log.json").write_text(json.dumps(rec, indent=1))
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", nargs="+", required=True)
    ap.add_argument("--variants", nargs="+", default=["cctv", "drone", "plain"])
    ap.add_argument("--retries", type=int, default=2)
    ap.add_argument("--aftermath", action="store_true")
    a = ap.parse_args()
    for pid in a.pairs:
        r = restyle_pair(pid, a.variants, a.retries, a.aftermath)
        print(pid, "chosen:", r["chosen"], "| nano banana calls so far:", CALLS["n"], flush=True)


if __name__ == "__main__":
    main()
