"""Score new clips in parallel (tracker + physics checks, no motion IoU) and add the E2 physics filter.

  python3 -m pan_judge.score_clips [--root runs/physics_lab] [--workers 6] [--watch]

Writes track.json / ending.json per clip (same format as physics.run_lab score, minus motion IoU) and
adds "filters" + "pick" to ending.json. The E2 picker never reads the aftermath: a clip is kept if it is
tracker-valid, the cars meet (contact rule), and no car jumps more than JUMP_M between frames (teleport).
"""
import argparse
import json
import math
import os
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

JUMP_M = 3.0      # per frame at 24 fps (= 72 m/s): frozen on dev before held-out scoring


def max_jump(track):
    fr = track["frames"]
    m = 0.0
    for k in "AB":
        prev = None
        for f in fr:
            p = f.get(k)
            if p is None:
                prev = None
                continue
            if prev is not None:
                m = max(m, math.hypot(p["x"] - prev["x"], p["y"] - prev["y"]))
            prev = p
    return m


def add_filters(d):
    d = Path(d)
    e = json.loads((d / "ending.json").read_text())
    tr = json.loads((d / "track.json").read_text())
    mj = max_jump(tr)
    f = {"valid": bool(e["ending"]["valid"]), "contact": bool((e.get("physics") or {}).get("contact")),
         "max_jump_m": round(mj, 2), "no_teleport": mj <= JUMP_M}
    e["filters"] = f
    e["pick"] = f["valid"] and f["contact"] and f["no_teleport"]
    (d / "ending.json").write_text(json.dumps(e, indent=1))
    return e["pick"]


class LazyFrames:
    """Decode a clip frame by frame instead of holding all ~200 full-size frames in memory (identical frames,
    identical tracking; the laptop was swapping with several workers each holding ~500 MB)."""

    def __init__(self, video):
        import cv2
        self.video, self.cv2 = str(video), cv2
        cap = cv2.VideoCapture(self.video)
        self.fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
        ok, self.first = cap.read()
        self.n = 0
        while ok:
            self.n += 1
            ok = cap.grab()
        cap.release()

    def __len__(self):
        return self.n

    def __bool__(self):
        return self.n > 0

    def __getitem__(self, i):
        if i != 0:
            raise IndexError("LazyFrames only gives frame 0 by index")
        return self.first

    def __iter__(self):
        cap = self.cv2.VideoCapture(self.video)
        while True:
            ok, f = cap.read()
            if not ok:
                break
            yield f
        cap.release()


def lazy_read_frames(video):
    lf = LazyFrames(video)
    return lf, lf.fps


def score_one(d):
    import cv2
    cv2.setNumThreads(1)  # one thread per worker: OpenCV's own pool oversubscribes a shared machine
    from pan_judge import paths
    from physics import run_lab as RL
    paths.apply()
    RL.T.read_frames = lazy_read_frames
    d = Path(d)
    try:
        if not (d / "ending.json").exists():
            P = RL.pairs()
            if (d / "chain.json").exists():  # E5: clip 2 starts mid-clip, so track from the chain poses
                poses = json.loads((d / "chain.json").read_text())["poses"]
                base = RL.load_case

                def load_case(cid, base=base, poses=poses):
                    c = base(cid)
                    c["truth"] = {**c["truth"], "pre": poses}
                    c["pre_crash"] = d / "chain_start.png"
                    return c
                RL.load_case = load_case
                try:
                    RL.score_clip(d, P[d.parts[-3]], {})
                finally:
                    RL.load_case = base
            else:
                RL.score_clip(d, P[d.parts[-3]], {})
        return str(d), add_filters(d), None
    except Exception as ex:  # one bad clip must not stop the batch
        return str(d), None, repr(ex)[:200]


def todo(root):
    out = []
    for mp4 in Path(root).glob("*/*/*/output.mp4"):
        d = mp4.parent
        if "round" in d.name or "rewrite_status" not in json.loads((d / "spec.json").read_text()):
            continue  # download not finished yet (run_clip writes rewrite_status after it)
        if (d / "ending.json").exists():
            j = json.loads((d / "ending.json").read_text())
            if "filters" in j:
                continue
        out.append(str(d))
    return sorted(out, key=lambda d: (Path(d).parts[-2] != "S1", d))  # vote arm (S1) first


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.environ.get("PJ_LAB", "/Users/mns/developer/pan2-setup/runs/physics_lab"))
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--watch", type=float, default=0, help="keep polling for new clips for this many minutes")
    a = ap.parse_args()
    t_end = time.time() + 60 * a.watch
    with ProcessPoolExecutor(a.workers) as ex:
        while True:
            jobs = todo(a.root)
            for d, pick, err in ex.map(score_one, jobs):
                print(time.strftime("%H:%M:%S"), Path(d).relative_to(a.root), "pick" if pick else "-", err or "", flush=True)
            if time.time() > t_end:
                break
            if not jobs:
                time.sleep(20)


if __name__ == "__main__":
    main()
