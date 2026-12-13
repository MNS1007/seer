"""Replay a finished run into a fresh run dir with its original timing, so Studio's live SSE view
shows it exactly as it looked live. Zero Reactor calls; this is the demo fallback.

    python3 studio/replay.py <case_id> <run_id> [--speed 2] [--max-gap 20]
    # then open Studio on runs/<case_id>/replay-<time>/ (the Studio "Replay" button does both)

How: run.json is copied first (with "replay_of"), then events.jsonl lines are appended one by one
with the original gaps between their "t" values (divided by --speed, capped at --max-gap). A clip
dir is copied when the event that names it appears (output.clip / input.clip, or the spec's
landed_t), ending.json arrives with its observe event, verdict.json is written last.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path


def clip_named(ev: dict, names: set[str]) -> str | None:
    for part in (ev.get("output"), ev.get("input")):
        if isinstance(part, dict):
            c = part.get("clip")
            if isinstance(c, str) and c in names:
                return c
    s = ev.get("summary") or ""
    for n in sorted(names, key=len, reverse=True):
        if n in s:
            return n
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("case_id")
    ap.add_argument("run_id")
    ap.add_argument("--root", default="/Users/mns/developer/pan2-setup")
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--max-gap", type=float, default=20.0, help="cap on any one wait, seconds (after speed)")
    ap.add_argument("--plan", action="store_true", help="create the target dir + run.json, print its id, exit")
    ap.add_argument("--run-id", dest="into", help="replay into this already-planned run id")
    a = ap.parse_args()

    root = Path(a.root)
    src = root / "runs" / a.case_id / a.run_id
    if not (src / "run.json").exists():
        print(f"no run at {src}", file=sys.stderr)
        return 2
    new_id = a.into or f"replay-{time.strftime('%H%M%S')}-{a.run_id}"[:80]
    dst = root / "runs" / a.case_id / new_id
    if dst.resolve() == src.resolve():
        print("refusing to replay a run into itself", file=sys.stderr)
        return 2
    if a.plan or not (dst / "run.json").exists():
        dst.mkdir(parents=True, exist_ok=True)
        (dst / "clips").mkdir(exist_ok=True)
        rj = json.loads((src / "run.json").read_text())
        rj.update(replay_of=f"{a.case_id}/{a.run_id}", replay_speed=a.speed, replay_started=time.time(),
                  label=f"REPLAY ×{a.speed:g} of {a.run_id}" + (" · FIXTURE" if rj.get("fixture") else ""))
        (dst / "run.json").write_text(json.dumps(rj, indent=2))
        (dst / "events.jsonl").write_text("")
    if a.plan:
        print(new_id)
        return 0

    events = [json.loads(l) for l in (src / "events.jsonl").read_text().splitlines() if l.strip()] \
        if (src / "events.jsonl").exists() else []
    clip_dirs = {c.name: c for c in sorted((src / "clips").iterdir()) if c.is_dir()} if (src / "clips").is_dir() else {}
    names = set(clip_dirs)
    copied: set[str] = set()
    endings: set[str] = set()

    def copy_clip(name: str, with_ending: bool) -> None:
        s, d = clip_dirs[name], dst / "clips" / name
        if name not in copied:
            # media first, last_frame.png last: the watcher announces a clip once last_frame.png exists
            d.mkdir(exist_ok=True)
            for f in sorted(s.iterdir(), key=lambda f: f.name == "last_frame.png"):
                if f.is_file() and f.name != "ending.json":
                    tmpf = d / f".{f.name}.tmp"
                    shutil.copy2(f, tmpf)
                    tmpf.rename(d / f.name)
            copied.add(name)
        if with_ending and name not in endings and (s / "ending.json").exists():
            shutil.copy2(s / "ending.json", d / "ending.json")
            endings.add(name)

    prev_t = None
    with (dst / "events.jsonl").open("a") as out:
        for ev in events:
            t = ev.get("t")
            if isinstance(t, (int, float)) and prev_t is not None:
                time.sleep(max(0.0, min((t - prev_t) / max(a.speed, 1e-6), a.max_gap)))
            if isinstance(t, (int, float)):
                prev_t = t
            name = clip_named(ev, names)
            stage = (ev.get("stage") or "").lower()
            if name and "submit" in stage and name not in copied:  # the engine writes spec.json at submit
                (dst / "clips" / name).mkdir(exist_ok=True)
                if (clip_dirs[name] / "spec.json").exists():
                    shutil.copy2(clip_dirs[name] / "spec.json", dst / "clips" / name / "spec.json")
            elif name:  # the clip lands when it is done
                copy_clip(name, with_ending=not stage.startswith(("simulate", "generate")))
            ev = dict(ev, replayed=True)
            out.write(json.dumps(ev) + "\n")
            out.flush()
    for name in clip_dirs:  # anything no event named
        copy_clip(name, with_ending=True)
    time.sleep(min(1.0 / max(a.speed, 1e-6), a.max_gap))
    if (src / "verdict.json").exists():
        v = json.loads((src / "verdict.json").read_text())
        v["replay_of"] = f"{a.case_id}/{a.run_id}"
        tmp = dst / ".verdict.tmp"
        tmp.write_text(json.dumps(v, indent=2))
        tmp.rename(dst / "verdict.json")
    print(dst)
    return 0


if __name__ == "__main__":
    sys.exit(main())
