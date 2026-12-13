"""Overhead tracker: blue car A / red car B colour masks -> minAreaRect -> metres via homography.

track_clip(video, H, start=None) -> {"frames": [{"t", "A": pose|None, "B": pose|None, "dupes": {...}}], "fps", ...}
track_image(png, H) -> one frame. Pose = {"x","y","yaw","u","v","len_m","wid_m"} in ground metres/degrees.
Distractor handling: static coloured pixels (present in the start frame away from the cars) are masked;
blobs must be car-sized in metres; each car follows the nearest blob to its previous position; heading
flip (minAreaRect is 180-degree ambiguous) resolved from the previous heading or the motion direction.
"""
import math

import cv2
import numpy as np

HSV = {  # OpenCV hue 0-180
    "A": [((105, 42, 50), (130, 255, 255))],                      # blue
    "B": [((0, 110, 60), (8, 255, 255)), ((170, 110, 60), (180, 255, 255))],  # red
}
CLOSE_PX = 21  # bridges windows/roof gaps that split a car into pieces
SIZE = {"len": (1.8, 9.0), "wid": (1.0, 4.5), "area": (2.0, 30.0)}  # loose: ground homography stretches car tops


def _raw(hsv, k):
    return sum(cv2.inRange(hsv, np.array(lo), np.array(hi)) for lo, hi in HSV[k]).clip(0, 255).astype(np.uint8)


def colour_mask(bgr, k):
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    m = _raw(hsv, k)
    if k == "A":  # the red car's dark windows read as blue: drop blue pixels next to red ones
        m[cv2.dilate(_raw(hsv, "B"), np.ones((11, 11), np.uint8)) > 0] = 0
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    return cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (CLOSE_PX, CLOSE_PX)))


def _g(Hm, pts):
    p = np.c_[pts, np.ones(len(pts))] @ np.asarray(Hm).T
    return p[:, :2] / p[:, 2:3]


def blobs(mask, Hm, min_px=60, merge_m=3.0):
    """Car candidates: contours -> pieces merged if their ground centres are within merge_m
    (a car often splits into hood / roof / boot pieces) -> minAreaRect -> metres."""
    cs = [c for c in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0] if cv2.contourArea(c) >= min_px / 3]
    if not cs:
        return []
    cen = _g(Hm, np.array([c.reshape(-1, 2).mean(0) for c in cs]))
    group = list(range(len(cs)))
    def root(i):
        while group[i] != i:
            i = group[i]
        return i
    for i in range(len(cs)):
        for j in range(i + 1, len(cs)):
            if np.linalg.norm(cen[i] - cen[j]) < merge_m:
                group[root(j)] = root(i)
    out = []
    for g in {root(i) for i in range(len(cs))}:
        members = [cs[i] for i in range(len(cs)) if root(i) == g]
        px = sum(cv2.contourArea(c) for c in members)
        if px < min_px:
            continue
        pts = np.vstack([c.reshape(-1, 2) for c in members]).astype(np.float32)
        rect = cv2.minAreaRect(pts)
        box = _g(Hm, cv2.boxPoints(rect))
        e1, e2 = box[1] - box[0], box[2] - box[1]
        l1, l2 = np.linalg.norm(e1), np.linalg.norm(e2)
        long_ax = e1 if l1 >= l2 else e2
        L, Wd = max(l1, l2), min(l1, l2)
        c = box.mean(0)
        out.append({"x": float(c[0]), "y": float(c[1]), "yaw": math.degrees(math.atan2(long_ax[1], long_ax[0])),
                    "u": float(rect[0][0]), "v": float(rect[0][1]), "len_m": float(L), "wid_m": float(Wd),
                    "area_m2": float(L * Wd), "px": int(px)})
    return out


def car_sized(b):
    return SIZE["len"][0] <= b["len_m"] <= SIZE["len"][1] and SIZE["wid"][0] <= b["wid_m"] <= SIZE["wid"][1] \
        and SIZE["area"][0] <= b["area_m2"] <= SIZE["area"][1]


def _wrap(a):
    return (a + 180) % 360 - 180


def _fix_heading(b, ref_yaw):
    if ref_yaw is not None and abs(_wrap(b["yaw"] - ref_yaw)) > 90:
        b["yaw"] = _wrap(b["yaw"] + 180)
    return b


def static_mask(bgr0, Hm, start):
    """Coloured pixels in the start frame that are not the cars (awnings, doors) -> ignore everywhere."""
    sm = {}
    for k in "AB":
        m = colour_mask(bgr0, k)
        if start and start.get(k):
            bs = [b for b in blobs(m, Hm) if car_sized(b)]
            if bs:
                car = min(bs, key=lambda b: math.hypot(b["x"] - start[k]["x"], b["y"] - start[k]["y"]))
                if math.hypot(car["x"] - start[k]["x"], car["y"] - start[k]["y"]) < 6:
                    cv2.circle(m, (int(car["u"]), int(car["v"])), int(2 * math.sqrt(car["px"])), 0, -1)
        sm[k] = cv2.dilate(m, np.ones((9, 9), np.uint8))
    return sm


def detect(bgr, Hm, k, ignore=None, prev=None, gate_m=6.0):
    m = colour_mask(bgr, k)
    if ignore is not None:
        m[ignore > 0] = 0
    cands = [b for b in blobs(m, Hm) if car_sized(b)]
    if not cands:
        return None, 0
    if prev is not None:
        cands.sort(key=lambda b: math.hypot(b["x"] - prev["x"], b["y"] - prev["y"]))
        if math.hypot(cands[0]["x"] - prev["x"], cands[0]["y"] - prev["y"]) > gate_m:
            return None, 0
    else:
        cands.sort(key=lambda b: -b["px"])
    c0 = cands[0]  # duplicates: same-colour car-sized blobs within 10 m of the tracked car
    return c0, sum(1 for b in cands if math.hypot(b["x"] - c0["x"], b["y"] - c0["y"]) < 10)


def track_image(path_or_bgr, Hm, start=None, ignore=None):
    bgr = cv2.imread(str(path_or_bgr)) if not isinstance(path_or_bgr, np.ndarray) else path_or_bgr
    out = {}
    for k in "AB":
        b, n = detect(bgr, Hm, k, ignore[k] if ignore else None, start.get(k) if start else None, gate_m=1e9)
        out[k] = _fix_heading(b, start[k]["yaw"]) if b and start and start.get(k) else b
        out[f"n_{k}"] = n
    return out


def read_frames(video):
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    frames = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        frames.append(f)
    return frames, fps


def track_clip(video, Hm, start=None, frames=None, fps=24.0):
    """start: {"A": {"x","y","yaw"}, "B": ...} known poses at frame 0 (optional but recommended)."""
    if frames is None:
        frames, fps = read_frames(video)
    if not frames:
        return {"frames": [], "fps": fps, "n": 0}
    ignore = static_mask(frames[0], Hm, start)
    prev = {k: (start or {}).get(k) for k in "AB"}
    out = []
    for i, f in enumerate(frames):
        row = {"t": round(i / fps, 4), "dupes": {}}
        for k in "AB":
            b, n = detect(f, Hm, k, ignore[k], prev[k])
            row["dupes"][k] = n
            if b:
                ref = prev[k]["yaw"] if prev[k] else None
                if prev[k] and math.hypot(b["x"] - prev[k]["x"], b["y"] - prev[k]["y"]) > 0.3 and i > 0:
                    mv = math.degrees(math.atan2(b["y"] - prev[k]["y"], b["x"] - prev[k]["x"]))
                    ref = ref if ref is not None else mv
                b = _fix_heading(b, ref)
                prev[k] = b
            row[k] = b
        out.append(row)
    return {"frames": out, "fps": fps, "n": len(out)}


def ending(tr, tail=0.15, max_missing=0.3, still_m=0.5):
    """Ending pose + validity from a track: both cars seen in the tail, not too many gaps, no duplicates."""
    fr = tr["frames"]
    if not fr:
        return {"valid": False, "reasons": ["no frames"]}
    reasons, res = [], {"valid": True}
    tail_n = max(3, int(len(fr) * tail))
    for k in "AB":
        seen = [r[k] for r in fr if r[k]]
        miss = 1 - len(seen) / len(fr)
        tail_seen = [r[k] for r in fr[-tail_n:] if r[k]]
        res[f"missing_{k}"] = round(miss, 3)
        if miss > max_missing:
            reasons.append(f"car {k} missing in {miss:.0%} of frames")
        if not tail_seen:
            reasons.append(f"car {k} not visible at the end (vanished or recoloured)")
            res[k] = None
            continue
        last = tail_seen[-1]
        res[k] = {kk: last[kk] for kk in ("x", "y", "yaw")}
        moved = math.hypot(tail_seen[0]["x"] - last["x"], tail_seen[0]["y"] - last["y"])
        res[f"tail_move_m_{k}"] = round(moved, 3)
        if moved > still_m:
            res.setdefault("notes", []).append(f"car {k} still moving at the end ({moved:.1f} m in tail)")
        if max(r["dupes"][k] for r in fr[-tail_n:]) > 1:
            res.setdefault("notes", []).append(f"more than one {('blue', 'red')[k == 'B']} car-sized blob near the end")
    res["valid"] = not reasons
    res["reasons"] = reasons
    return res
