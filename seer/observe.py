"""Overhead ending extraction: where did car A (blue) and car B (red) end up, and is the clip usable?

Colour masks -> connected blobs -> cv2.minAreaRect -> pixel centre + long-axis heading ->
ground metres through the case homography (truth.json "pixel_to_ground", image px -> ground m).
Validity: car missing / duplicated, still moving over the last 12 frames, camera drift (ORB on background).

Headings from minAreaRect are axial (ambiguous by 180 deg); compare them mod 180 (judge.py does).
"""
import math
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np

W, H_IMG = 1248, 704

# HSV ranges (OpenCV H in 0..180). CARLA cars in our cases are painted pure blue (A) and red (B).
COLOURS = {
    "A": [((100, 70, 40), (130, 255, 255))],                       # blue
    "B": [((0, 120, 60), (8, 255, 255)), ((170, 120, 60), (180, 255, 255))],  # red wraps around 0
}
# "loose" is for the legacy tbone_4 frames, where car A is a desaturated navy car with a grey roof.
PROFILES = {
    "default": {"A": COLOURS["A"], "B": COLOURS["B"], "close": 15},
    "loose": {"A": [((105, 25, 40), (128, 255, 255))], "B": COLOURS["B"], "close": 9},
}
_profile = PROFILES["default"]


def set_profile(name):
    global _profile
    _profile = PROFILES[name]


CAR_AREA_M2 = (2.5, 22.0)   # plausible ground footprint of one car blob (roof + some side view)
CAR_ASPECT = (1.15, 4.5)    # long/short side of the min-area rect
MOVING_M = 0.6              # ground displacement over the last 12 frames that counts as "still moving"
DRIFT_PX = 10.0             # median background reprojection error that counts as camera drift


# ---------- video / image io ----------

def read_frames(path, every=1):
    """All frames of an mp4 as BGR arrays. The pip opencv FFMPEG backend returns 0 frames on some macOS
    builds, so fall back to AVFoundation, then to the ffmpeg CLI."""
    path = str(path)
    for backend in (cv2.CAP_ANY, getattr(cv2, "CAP_AVFOUNDATION", None)):
        if backend is None:
            continue
        cap = cv2.VideoCapture(path, backend)
        frames, i = [], 0
        while cap.isOpened():
            ok, f = cap.read()
            if not ok:
                break
            if i % every == 0:
                frames.append(f)
            i += 1
        cap.release()
        if frames:
            return frames
    if shutil.which("ffmpeg"):
        out = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                             capture_output=True, check=True).stdout
        probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                "stream=width,height", "-of", "csv=p=0", path], capture_output=True, text=True).stdout
        w, h = map(int, probe.strip().split(",")[:2])
        arr = np.frombuffer(out, np.uint8).reshape(-1, h, w, 3)
        return [f.copy() for f in arr[::every]]
    raise RuntimeError(f"cannot decode {path}")


def load_image(path):
    img = cv2.imread(str(path))
    if img is None:
        raise FileNotFoundError(path)
    return img


# ---------- geometry ----------

def homography_from_camera(cam, width=W, height=H_IMG, ground_z=0.0):
    """Pixel -> ground (x, y) homography from a CARLA camera pose (x, y, z, pitch, yaw deg, fov deg).
    CARLA: x forward, y right, z up; pitch negative looks down. Used for cases without pixel_to_ground."""
    t, p = math.radians(cam["pitch"]), math.radians(cam.get("yaw", 0))
    f = np.array([math.cos(t) * math.cos(p), math.cos(t) * math.sin(p), math.sin(t)])
    r = np.array([-math.sin(p), math.cos(p), 0.0])
    u = np.array([-math.sin(t) * math.cos(p), -math.sin(t) * math.sin(p), math.cos(t)])
    F = width / (2 * math.tan(math.radians(cam.get("fov", 90)) / 2))
    C = np.array([cam["x"], cam["y"], cam["z"]])

    def proj(x, y):
        d = np.array([x, y, ground_z]) - C
        return width / 2 + F * (d @ r) / (d @ f), height / 2 - F * (d @ u) / (d @ f)

    # four ground points in front of the camera
    fwd = np.array([math.cos(p), math.sin(p)])
    side = np.array([-math.sin(p), math.cos(p)])
    h = cam["z"] - ground_z
    base = C[:2] + fwd * h * 0.4
    g = [base + fwd * a + side * b for a in (0, h) for b in (-h / 2, h / 2)]
    px = np.array([proj(*q) for q in g], np.float32)
    Hm, _ = cv2.findHomography(px, np.array(g, np.float32))
    return Hm


def px_to_ground(Hm, u, v):
    q = np.asarray(Hm, float) @ np.array([u, v, 1.0])
    return float(q[0] / q[2]), float(q[1] / q[2])


def case_homography(case_dir):
    """pixel_to_ground from truth.json, else from meta.json camera, else from legacy ground_truth.json camera."""
    import json
    case_dir = Path(case_dir)
    t = case_dir / "truth.json"
    if t.exists():
        tj = json.loads(t.read_text())
        if tj.get("pixel_to_ground"):
            return np.array(tj["pixel_to_ground"], float)
    m = case_dir / "meta.json"
    if m.exists():
        cam = json.loads(m.read_text()).get("camera")
        if cam:
            return homography_from_camera(cam, cam.get("width", W), cam.get("height", H_IMG))
    g = case_dir / "ground_truth.json"
    if g.exists():
        return homography_from_camera(json.loads(g.read_text())["gt"]["camera"])
    raise FileNotFoundError(f"no homography source in {case_dir}")


# ---------- detection ----------

def colour_mask(img, car):
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    m = np.zeros(hsv.shape[:2], np.uint8)
    for lo, hi in _profile[car]:
        m |= cv2.inRange(hsv, np.array(lo, np.uint8), np.array(hi, np.uint8))
    k = _profile["close"]
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    return m


def _poly_area(pts):
    x, y = pts[:, 0], pts[:, 1]
    return 0.5 * abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1)))


def detect(img, car, Hm, exclude=None):
    """Candidate blobs for one car colour, filtered by ground footprint and aspect. Each candidate:
    {px, ground, heading_deg (axial, 0..180, ground frame), area_px, area_m2, box_px}."""
    m = colour_mask(img, car)
    if exclude is not None:
        m[exclude > 0] = 0
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m)
    out = []
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] < 60:
            continue
        ys, xs = np.nonzero(lab == i)
        pts = np.stack([xs, ys], 1).astype(np.float32)
        (cx, cy), (w, h), ang = cv2.minAreaRect(pts)
        box = cv2.boxPoints(((cx, cy), (w, h), ang))
        g = np.array([px_to_ground(Hm, *b) for b in box])
        area_m2 = _poly_area(g)
        e1, e2 = np.linalg.norm(g[1] - g[0]), np.linalg.norm(g[2] - g[1])
        long_v = (g[1] - g[0]) if e1 >= e2 else (g[2] - g[1])
        aspect = max(e1, e2) / max(min(e1, e2), 1e-6)
        if not (CAR_AREA_M2[0] <= area_m2 <= CAR_AREA_M2[1] and CAR_ASPECT[0] <= aspect <= CAR_ASPECT[1]):
            continue
        heading = math.degrees(math.atan2(long_v[1], long_v[0])) % 180.0
        gx, gy = px_to_ground(Hm, cx, cy)
        out.append({"px": [round(float(cx), 1), round(float(cy), 1)], "ground": [round(gx, 3), round(gy, 3)],
                    "heading_deg": round(heading, 1), "area_px": int(stats[i, cv2.CC_STAT_AREA]),
                    "area_m2": round(float(area_m2), 2), "box_px": box.round(1).tolist()})
    out.sort(key=lambda c: -c["area_px"])
    return out


def poses(img, Hm, exclude=None):
    """{"A": best candidate or None, "B": ..., "counts": {"A": n, "B": n}}."""
    res = {"counts": {}}
    for car in ("A", "B"):
        c = detect(img, car, Hm, exclude)
        # a second car-sized blob (>= half the biggest) means a duplicated car; smaller ones are shadows/glints
        res["counts"][car] = sum(1 for x in c if x["area_m2"] >= 0.5 * c[0]["area_m2"]) if c else 0
        res[car] = c[0] if c else None
    return res


def distractor_mask(start_img, Hm, pre=None, aftermath_img=None, near_m=4.0):
    """Mask of same-colour blobs in the start frame that are not the cars (awnings, doors, signs).
    With `pre` ({"A": {"x","y"}, ...} ground metres, e.g. truth.json "pre"), any blob farther than
    near_m from its car's known start position is a distractor. Without it, a blob that sits at the same
    pixel spot with the same size in both the start frame and the aftermath is treated as static scenery."""
    m = np.zeros(start_img.shape[:2], np.uint8)
    for car in ("A", "B"):
        cands = detect(start_img, car, Hm)
        if pre and pre.get(car):
            # every same-colour component (car-shaped or not) away from the car's known start position
            ref = (pre[car]["x"], pre[car]["y"])
            n, lab, _, cents = cv2.connectedComponentsWithStats(colour_mask(start_img, car))
            for i in range(1, n):
                if math.dist(px_to_ground(Hm, *cents[i]), ref) > near_m:
                    m[lab == i] = 255
            bad = []
        elif aftermath_img is not None:
            after = detect(aftermath_img, car, Hm)
            bad = [c for c in cands if any(math.dist(c["px"], a["px"]) < 3 and
                                           abs(c["area_px"] - a["area_px"]) < 0.1 * c["area_px"] for a in after)]
        else:
            bad = []
        for c in bad:
            cv2.fillPoly(m, [np.array(c["box_px"], np.int32)], 255)
    return cv2.dilate(m, np.ones((9, 9), np.uint8))


def _car_mask(img, Hm, exclude=None):
    m = np.zeros(img.shape[:2], np.uint8)
    for car in ("A", "B"):
        for c in detect(img, car, Hm, exclude):
            cv2.fillPoly(m, [np.array(c["box_px"], np.int32)], 255)
    return cv2.dilate(m, np.ones((25, 25), np.uint8))


def camera_drift(f0, f1, mask0=None, mask1=None):
    """Median ORB reprojection error (px) of a background homography between two frames; None if too few matches."""
    orb = cv2.ORB_create(1500)
    g0, g1 = cv2.cvtColor(f0, cv2.COLOR_BGR2GRAY), cv2.cvtColor(f1, cv2.COLOR_BGR2GRAY)
    k0, d0 = orb.detectAndCompute(g0, None if mask0 is None else cv2.bitwise_not(mask0))
    k1, d1 = orb.detectAndCompute(g1, None if mask1 is None else cv2.bitwise_not(mask1))
    if d0 is None or d1 is None or len(k0) < 10 or len(k1) < 10:
        return None
    ms = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(d0, d1)
    if len(ms) < 10:
        return None
    p0 = np.float32([k0[m.queryIdx].pt for m in ms])
    p1 = np.float32([k1[m.trainIdx].pt for m in ms])
    # Identity is the "no drift" model: median displacement of matched background points.
    # (A fitted homography would absorb a real camera move and hide the drift.)
    d = np.linalg.norm(p1 - p0, axis=1)
    good = d < 80  # drop gross mismatches
    return float(np.median(d[good])) if good.sum() >= 10 else None


def bg_homography(f_ref, f, mask_ref=None, mask=None):
    """Background homography mapping frame f -> f_ref (ORB + RANSAC, cars masked out).
    Returns (M or None, inliers, median identity displacement px or None)."""
    orb = cv2.ORB_create(3000)
    g0, g1 = cv2.cvtColor(f_ref, cv2.COLOR_BGR2GRAY), cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
    k0, d0 = orb.detectAndCompute(g0, None if mask_ref is None else cv2.bitwise_not(mask_ref))
    k1, d1 = orb.detectAndCompute(g1, None if mask is None else cv2.bitwise_not(mask))
    if d0 is None or d1 is None or len(k0) < 20 or len(k1) < 20:
        return None, 0, None
    ms = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(d0, d1)
    if len(ms) < 20:
        return None, 0, None
    p0 = np.float32([k0[m.queryIdx].pt for m in ms])
    p1 = np.float32([k1[m.trainIdx].pt for m in ms])
    M, inl = cv2.findHomography(p1, p0, cv2.RANSAC, 4.0)
    if M is None:
        return None, 0, None
    inl = inl.ravel().astype(bool)
    drift = float(np.median(np.linalg.norm(p1[inl] - p0[inl], axis=1))) if inl.sum() else None
    # reject wild warps: frame corners must stay within 250 px
    h, w = f.shape[:2]
    c = np.float32([[0, 0], [w, 0], [w, h], [0, h]]).reshape(-1, 1, 2)
    if np.abs(cv2.perspectiveTransform(c, M) - c).max() > 250 or inl.sum() < 30:
        return None, int(inl.sum()), drift
    return M, int(inl.sum()), drift


def stabilise(f_ref, f, Hm, exclude=None):
    """Warp f into f_ref's pixel frame if the camera drifted. Returns (frame, info)."""
    M, inl, drift = bg_homography(f_ref, f, _car_mask(f_ref, Hm, exclude), _car_mask(f, Hm, exclude))
    if drift is None:
        return f, {"drift_px": None, "inliers": inl, "compensated": False, "ok": False}
    if drift <= DRIFT_PX:
        return f, {"drift_px": round(drift, 2), "inliers": inl, "compensated": False, "ok": True}
    if M is None:
        return f, {"drift_px": round(drift, 2), "inliers": inl, "compensated": False, "ok": False}
    h, w = f_ref.shape[:2]
    return cv2.warpPerspective(f, M, (w, h)), {"drift_px": round(drift, 2), "inliers": inl,
                                               "compensated": True, "ok": True}


def observe_image(img, Hm, exclude=None):
    """Ending of a single still (e.g. aftermath.png): poses + counts, no motion checks."""
    p = poses(img, Hm, exclude)
    flags = {f"missing_{c}": p[c] is None for c in "AB"}
    flags.update({f"duplicated_{c}": p["counts"][c] > 1 for c in "AB"})
    return {"A": p["A"], "B": p["B"], "counts": p["counts"], "flags": flags,
            "valid": not any(flags.values()), "bucket": "scorable" if not any(flags.values()) else "invalid"}


def observe_clip(clip, Hm, start_img=None, tail=12, contact_m=None, exclude=None):
    """Ending of a generated clip. `clip` is a clip dir (output.mp4 [+ last_frame.png]) or an mp4 path.
    Returns the ending.json dict."""
    clip = Path(clip)
    mp4 = clip / "output.mp4" if clip.is_dir() else clip
    frames = read_frames(mp4)
    last = frames[-1]
    lf = mp4.parent / "last_frame.png"
    if lf.exists():
        img = cv2.imread(str(lf))
        if img is not None and img.shape == last.shape:
            last = img
    # camera drift: map the last frame back onto frame 0 through a background homography when the
    # camera moved (FastPAN2 often pans/zooms despite "static"); unscorable only if that fails
    last, stab = stabilise(frames[0], last, Hm, exclude)
    drift = stab["drift_px"]
    end = observe_image(last, Hm, exclude)
    flags = end["flags"]
    flags["drift_compensated"] = stab["compensated"]

    # still moving: ground displacement of each car across the last `tail` frames
    moved = {}
    early, _ = stabilise(frames[0], frames[max(0, len(frames) - tail)], Hm, exclude)
    pe = poses(early, Hm, exclude)
    for c in "AB":
        if pe[c] and end[c]:
            moved[c] = round(math.dist(pe[c]["ground"], end[c]["ground"]), 3)
    flags["moving"] = any(v > MOVING_M for v in moved.values())

    flags["camera_drift"] = not stab["ok"]

    # first-frame pop: frame 0 vs the start image
    pop = None
    if start_img is not None:
        s = start_img if isinstance(start_img, np.ndarray) else load_image(start_img)
        if s.shape == frames[0].shape:
            pop = float(np.mean(cv2.absdiff(s, frames[0])))

    # contact (CrashTwin-style, coarse): car centres closer than contact_m for 3 consecutive sampled frames
    contact_m = contact_m or 1.2 * (2.4 + 2.4)
    run, contact = 0, False
    for f in frames[::3]:
        p = poses(f, Hm, exclude)
        if p["A"] and p["B"] and math.dist(p["A"]["ground"], p["B"]["ground"]) < contact_m:
            run += 1
            if run >= 3:
                contact = True
                break
        else:
            run = 0

    invalid = flags["missing_A"] or flags["missing_B"] or flags["duplicated_A"] or flags["duplicated_B"]
    if flags["camera_drift"]:
        bucket = "unscorable"
    elif invalid:
        bucket = "invalid"
    elif flags["moving"]:
        bucket = "not_at_rest"
    else:
        bucket = "scorable"
    end.update({"moved_last_frames_m": moved, "camera_drift_px": None if drift is None else round(drift, 2),
                "first_frame_diff": None if pop is None else round(pop, 2), "contact": contact,
                "n_frames": len(frames), "bucket": bucket,
                # not_at_rest is down-weighted, not excluded (PLAYBOOK 3.5)
                "valid": bucket in ("scorable", "not_at_rest")})
    return end


def draw(img, ending, path):
    """Debug overlay: boxes and centres of the detected cars."""
    out = img.copy()
    for c, col in (("A", (255, 120, 0)), ("B", (0, 140, 255))):
        p = ending.get(c)
        if p:
            cv2.polylines(out, [np.array(p["box_px"], np.int32)], True, col, 2)
            cv2.putText(out, f"{c} {p['ground'][0]:.1f},{p['ground'][1]:.1f}", tuple(int(v) for v in p["px"]),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, col, 2)
    cv2.imwrite(str(path), out)
