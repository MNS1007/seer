"""Physics metrics for one rollout (sim, CARLA log, or tracked video).

- end_error: rest position error (m) and heading error (deg, both 360 and 180-ambiguous).
- contact: centres within factor*(r1+r2) for n consecutive frames (CrashTwin-style test; r = equal-area
  radius sqrt(L*W/pi) -- our choice, the paper's exact radius definition is not verified here).
- momentum residual Jp = |sum m (v+ - v-)| / sum m |v-| and energy gain JE = max(0, (E+ - E-)/E-),
  velocities averaged over w frames each side of contact (CrashTwin-style, re-implemented).
- Physics-IQ-style motion masks: frame-difference masks; spatial IoU (union over time) and
  spatiotemporal IoU (per time bin, averaged), re-implemented, not the official code.
"""
import math

import cv2
import numpy as np


def _wrap(a):
    return (a + 180) % 360 - 180


def end_error(pred, true):
    out = {}
    for k in "AB":
        if not pred or not pred.get(k) or not true.get(k):
            out[k] = None
            continue
        p, t = pred[k], true[k]
        h = abs(_wrap(p["yaw"] - t["yaw"]))
        out[k] = {"pos_m": math.hypot(p["x"] - t["x"], p["y"] - t["y"]), "heading_deg": h, "heading180_deg": min(h, 180 - h)}
    return out


def _xy(traj, k):
    return np.array([[r[k]["x"], r[k]["y"]] if r.get(k) else [np.nan, np.nan] for r in traj], float)


def contact(traj, dims=((4.6, 2.0), (4.6, 2.0)), factor=1.2, n=3):
    """First frame index where the centres stay within factor*(r1+r2) for n frames, else None."""
    r = sum(math.sqrt(L * W / math.pi) for L, W in dims)
    d = np.linalg.norm(_xy(traj, "A") - _xy(traj, "B"), axis=1)
    close = np.nan_to_num(d, nan=1e9) < factor * r
    for i in range(len(close) - n + 1):
        if close[i:i + n].all():
            return i
    return None


def momentum_energy(traj, ci, masses=(1600.0, 1600.0), dt=0.05, w=5):
    """Jp, JE around contact index ci from positions sampled every dt seconds."""
    if ci is None:
        return {"Jp": None, "JE": None}
    vel = {k: np.gradient(_xy(traj, k), dt, axis=0) for k in "AB"}
    lo, hi = max(0, ci - w), min(len(traj), ci + w + 1)
    if ci - lo < 2 or hi - ci < 3:
        return {"Jp": None, "JE": None}
    # skip the two frames straddling contact: finite differences smear the jump
    vm = {k: np.nanmean(vel[k][lo:max(lo + 1, ci - 1)], 0) for k in "AB"}
    vp = {k: np.nanmean(vel[k][min(hi - 1, ci + 2):hi], 0) for k in "AB"}
    if not all(np.all(np.isfinite(v)) for v in (*vm.values(), *vp.values())):
        return {"Jp": None, "JE": None}
    m = dict(zip("AB", masses))
    dp = sum(m[k] * (vp[k] - vm[k]) for k in "AB")
    den = sum(m[k] * np.linalg.norm(vm[k]) for k in "AB")
    Em = sum(0.5 * m[k] * vm[k] @ vm[k] for k in "AB")
    Ep = sum(0.5 * m[k] * vp[k] @ vp[k] for k in "AB")
    if not np.isfinite(den) or den < 1e-6:
        return {"Jp": None, "JE": None}
    return {"Jp": float(np.linalg.norm(dp) / den), "JE": float(max(0.0, (Ep - Em) / Em)) if Em > 0 else None}


def physics_scores(traj, dims, masses, dt):
    ci = contact(traj, dims)
    return {"contact_index": ci, "contact": ci is not None, **momentum_energy(traj, ci, masses, dt)}


def motion_masks(frames, size=(312, 176), thresh=18):
    g = [cv2.GaussianBlur(cv2.cvtColor(cv2.resize(f, size), cv2.COLOR_BGR2GRAY), (5, 5), 0) for f in frames]
    return np.array([cv2.absdiff(a, b) > thresh for a, b in zip(g, g[1:])])


def _iou(a, b):
    u = np.logical_or(a, b).sum()
    return float(np.logical_and(a, b).sum() / u) if u else 1.0


def motion_iou(frames_gen, frames_ref, fps_gen=24.0, fps_ref=20.0, seconds=None, bins=10):
    """Spatial IoU (where anything moved) and spatiotemporal IoU (where and when), over a common window."""
    T = seconds or min(len(frames_gen) / fps_gen, len(frames_ref) / fps_ref)
    def take(fr, fps):
        idx = np.linspace(0, min(len(fr) - 1, int(T * fps)), int(T * 10) + 1).astype(int)  # resample to 10 Hz
        return motion_masks([fr[i] for i in idx])
    mg, mr = take(frames_gen, fps_gen), take(frames_ref, fps_ref)
    n = min(len(mg), len(mr))
    mg, mr = mg[:n], mr[:n]
    spatial = _iou(mg.any(0), mr.any(0))
    st = [_iou(a.any(0), b.any(0)) for a, b in zip(np.array_split(mg, bins), np.array_split(mr, bins)) if len(a)]
    return {"spatial_iou": spatial, "spatiotemporal_iou": float(np.mean(st)), "window_s": T}
