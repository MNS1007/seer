"""Seer Studio: one FastAPI app that reads the shared data contract and serves the dashboard.

Run from the repo root (after `npm run build` in studio/web):
    python3 -m studio.server            # port $STUDIO_PORT, default 8765
    python3 -m uvicorn studio.server:app --port 8765

The React dashboard (studio/web/dist) is served at / with an SPA fallback; the old
vanilla page stays at /legacy.

Data root (cases + runs) defaults to the main repo; override with SEER_ROOT.

    GET  /api/health                       root, key presence (never values), reactor client source
    GET  /api/cases                        data/cases/*/meta.json
    GET  /api/cases/{case}                 meta, truth, stories, asset urls
    GET  /api/runs                         every contract run (dirs with run.json)
    GET  /api/runs/{case}/{run}            run.json, verdict, events, clips (normalised)
    GET  /api/runs/{case}/{run}/stream     SSE: event / clip / verdict / run messages as files land
    GET  /api/clips                        every clip of every run (library, failure atlas)
    GET  /api/eval                         accuracy table from verdict.json + case meta
    GET  /api/physics                      docs/physics-lab.json if present
    GET  /api/inspect?path=...             sha256, size, Reactor crop box of any image under the root
    POST /api/lint                         caption lint (banned outcome words, 7 keys, token estimate)
    POST /api/generate                     FastPAN2 clip(s) via the Reactor client (dry_run supported)
    POST /api/clip/recreate|fork|continue  resubmit / edit / chain an existing clip
    POST /api/replay                       start studio/replay.py on a finished run
    GET  /api/sim/status                   is the CARLA MJPEG reachable on localhost:8080
    POST /api/sim/scenario                 shells out to $SEER_SIM_CMD (pluggable)
    GET  /files/<path under root>          raw files (range requests work, so videos seek)
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

HERE = Path(__file__).resolve().parent
CODE_ROOT = HERE.parent
ROOT = Path(os.environ.get("SEER_ROOT", "/Users/mns/developer/pan2-setup")).resolve()
CASES = ROOT / "data" / "cases"
RUNS = ROOT / "runs"
STATIC = HERE / "static"          # legacy vanilla page, served at /legacy
WEB_DIST = HERE / "web" / "dist"  # React build (npm run build in studio/web)
ARMS = ("A", "B", "neutral", "wishful")
CAPTION_KEYS = ("video_style", "lighting", "perspective_view", "subjects_lifecycle",
                "init_frame_visual_description", "events", "quality")
BANNED = re.compile(r"\b(collid\w*|crash\w*|hit|hits|hitting|impact\w*|strike\w*|striking|struck|"
                    r"spin\w*|rest|resting|rests|damage\w*|wreck\w*)\b", re.I)
REACTOR_W, REACTOR_H = 1248, 704
CLIP_BUDGET = int(os.environ.get("STUDIO_CLIP_BUDGET", "24"))  # real Reactor clips per server process
_spent = {"clips": 0}
_lock = threading.Lock()


# ----------------------------------------------------------------------------- env + reactor

def load_env(path: Path = ROOT / ".env") -> None:
    """Tiny .env loader: KEY=VALUE lines into os.environ (never overrides, never prints)."""
    try:
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip().removeprefix("export ").strip()
            v = v.strip().strip('"').strip("'")
            if k and v and k not in os.environ:
                os.environ[k] = v
    except OSError:
        pass


load_env()


def reactor_client():
    """seer.reactor if the engine stream has landed it, else pan2.py. Imported lazily because
    pan2.py reads REACTOR_API_KEY at import time."""
    if not os.environ.get("REACTOR_API_KEY"):
        raise HTTPException(503, "REACTOR_API_KEY is not set (add it to .env)")
    for p in (str(CODE_ROOT), str(ROOT)):
        if p not in sys.path:
            sys.path.insert(0, p)
    try:
        from seer import reactor as client  # type: ignore
        return client, "seer.reactor"
    except Exception:
        pass
    try:
        import pan2 as client  # type: ignore
        return client, "pan2"
    except Exception as e:
        raise HTTPException(503, f"no Reactor client importable: {e}")


# ----------------------------------------------------------------------------- helpers

def rel(p: Path) -> str:
    return p.resolve().relative_to(ROOT).as_posix()


def url(p: Optional[Path]) -> Optional[str]:
    if p is None or not p.exists():
        return None
    try:
        return "/files/" + rel(p)
    except ValueError:
        return None


def read_json(p: Path, default=None):
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


def read_text(p: Path) -> Optional[str]:
    try:
        return p.read_text()
    except Exception:
        return None


def safe_path(path: str) -> Path:
    p = (ROOT / path.lstrip("/")).resolve()
    if p != ROOT and ROOT not in p.parents:
        raise HTTPException(403, "outside the data root")
    if p.name == ".env" or ".git" in p.parts:
        raise HTTPException(403, "not served")
    return p


def sha256(p: Path) -> Optional[str]:
    try:
        return hashlib.sha256(p.read_bytes()).hexdigest()
    except OSError:
        return None


def crop_box(w: int, h: int) -> dict:
    """Reactor scales to cover 1248x704, then centre-crops. Box in source pixels."""
    target = REACTOR_W / REACTOR_H
    if w / h > target:
        cw, ch = h * target, h
    else:
        cw, ch = w, w / target
    return {"x": (w - cw) / 2, "y": (h - ch) / 2, "w": cw, "h": ch, "src_w": w, "src_h": h,
            "exact": (w, h) == (REACTOR_W, REACTOR_H)}


def image_size(p: Path) -> Optional[tuple[int, int]]:
    try:
        from PIL import Image
        with Image.open(p) as im:
            return im.size
    except Exception:
        return None


def lint_caption(caption: Any, story_arm: bool = True) -> dict:
    text = caption if isinstance(caption, str) else json.dumps(caption)
    parsed, keys_ok, missing, err = None, False, list(CAPTION_KEYS), None
    try:
        parsed = json.loads(text) if isinstance(caption, str) else caption
        if isinstance(parsed, dict):
            missing = [k for k in CAPTION_KEYS if k not in parsed]
            keys_ok = not missing
    except Exception as e:
        err = str(e)
    words = sorted({m.group(0).lower() for m in BANNED.finditer(text)})
    return {"json_ok": parsed is not None and err is None, "json_error": err, "keys_ok": keys_ok,
            "missing_keys": missing, "banned_words": words, "banned_ok": not words,
            "tokens_est": max(1, len(text) // 4), "story_arm": story_arm,
            "pass": (not story_arm or not words)}


# ----------------------------------------------------------------------------- run reading

def is_run(d: Path) -> bool:
    return d.is_dir() and (d / "run.json").exists()


def iter_runs():
    if not RUNS.is_dir():
        return
    for case_dir in sorted(RUNS.iterdir()):
        if not case_dir.is_dir():
            continue
        for run_dir in sorted(case_dir.iterdir()):
            if is_run(run_dir):
                yield case_dir.name, run_dir.name, run_dir


def run_dir(case: str, run: str) -> Path:
    d = safe_path(f"runs/{case}/{run}")
    if not is_run(d):
        raise HTTPException(404, "run not found")
    return d


def arm_of(name: str) -> tuple[str, Optional[int]]:
    m = re.match(r"^(.*?)_s(-?\d+)$", name)
    if m:
        return m.group(1), int(m.group(2))
    return name, None


def norm_ending(e: Optional[dict]) -> dict:
    """One place for tolerance: whatever the engine writes into ending.json, the UI gets
    {valid, flag, rest:{A,B}, match, D, raw}."""
    e = e or {}
    flag = e.get("flag") or e.get("validity") or e.get("bucket") or e.get("status")
    valid = e.get("valid")
    if isinstance(flag, dict):
        flag = flag.get("flag") or flag.get("bucket")
    if valid is None:
        valid = None if flag is None else flag in ("valid", "scorable", "ok", "no_contact")
    if flag is None and valid is not None:
        flag = "valid" if valid else "invalid"
    rest = e.get("rest") or e.get("poses") or e.get("cars") or e
    out_rest = {}
    for car in ("A", "B"):
        r = rest.get(car) if isinstance(rest, dict) else None
        if isinstance(r, dict) and r.get("x") is not None and r.get("y") is not None:
            out_rest[car] = {"x": r.get("x"), "y": r.get("y"), "yaw": r.get("yaw")}
        elif isinstance(r, dict) and isinstance(r.get("ground"), (list, tuple)) and len(r["ground"]) >= 2:
            out_rest[car] = {"x": r["ground"][0], "y": r["ground"][1], "yaw": r.get("heading_deg")}
    match = e.get("match")
    if match is None:
        match = e.get("w")
    return {"valid": valid, "flag": flag or "unknown", "rest": out_rest, "match": match,
            "D": e.get("D", e.get("distance")), "raw": e}


def norm_spec(raw: Optional[dict], cdir: Optional[Path] = None) -> dict:
    """spec.json in either shape (engine: caption/frame_path/frame_sha256/prompt_mode; older studio:
    prompt/start_frame/mode) -> {prompt, mode, seed, seconds, start_frame:{path,sha256,file_id}, ...}."""
    raw = dict(raw or {})
    if not raw:
        return {}
    sf = dict(raw.get("start_frame") or {})
    if raw.get("frame_path"):
        sf.setdefault("path", raw["frame_path"])
    if raw.get("frame_sha256"):
        sf.setdefault("sha256", raw["frame_sha256"])
    if cdir is not None and not sf.get("file_id"):
        gen = read_json(cdir / "gen.json") or {}
        sf["file_id"] = gen.get("file_id") or raw.get("file_id")
    p = sf.get("path")
    if p and Path(p).is_absolute():
        try:
            sf["path"] = rel(Path(p))
        except ValueError:
            pass
    out = dict(raw)
    out.update(prompt=raw.get("prompt", raw.get("caption")), mode=raw.get("mode", raw.get("prompt_mode")),
               start_frame=sf)
    for k in ("seed", "seconds"):
        try:
            out[k] = int(raw[k])
        except (KeyError, TypeError, ValueError):
            pass
    return out


def clip_info(cdir: Path, case: str, run: str) -> dict:
    arm, seed = arm_of(cdir.name)
    spec = norm_spec(read_json(cdir / "spec.json", {}), cdir)
    result = read_json(cdir / "result.json")
    clip = {}
    if result:
        for m in result.get("messages", []):
            if m.get("type") == "clip_generated":
                clip = m.get("data", {}).get("clip", {})
    ending_raw = read_json(cdir / "ending.json")
    return {
        "id": f"{case}/{run}/{cdir.name}", "case_id": case, "run_id": run, "name": cdir.name,
        "arm": spec.get("arm", arm), "seed": spec.get("seed", seed if seed is not None else clip.get("seed")),
        "video": url(cdir / "output.mp4"), "last_frame": url(cdir / "last_frame.png"),
        "ready": (cdir / "last_frame.png").exists(),
        "spec": spec, "has_ending": ending_raw is not None, "ending": norm_ending(ending_raw),
        "result": {"rewrite_status": clip.get("rewrite_status"), "rewrite_reason": clip.get("rewrite_reason"),
                   "clip_id": clip.get("clip_id"), "seconds": clip.get("seconds"), "seed": clip.get("seed"),
                   "prompt_mode": clip.get("prompt_mode"), "caption": clip.get("caption"),
                   "error": (result or {}).get("error"), "timings": (result or {}).get("timings")} if result else None,
        "result_url": url(cdir / "result.json"),
        "mtime": max((f.stat().st_mtime for f in cdir.iterdir()), default=0),
    }


def list_clips(d: Path, case: str, run: str) -> list[dict]:
    cd = d / "clips"
    if not cd.is_dir():
        return []
    return [clip_info(c, case, run) for c in sorted(cd.iterdir()) if c.is_dir() and not c.name.startswith(".")]


def read_events(d: Path) -> list[dict]:
    out = []
    try:
        for line in (d / "events.jsonl").read_text().splitlines():
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    except OSError:
        pass
    return out


def start_frame_info(run_json: dict, d: Path) -> dict:
    sf = run_json.get("start_frame") or run_json.get("inputs", {}).get("start_frame") or {}
    if isinstance(sf, str):
        sf = {"path": sf}
    p = sf.get("path")
    path = None
    if p:
        path = Path(p) if Path(p).is_absolute() else (ROOT / p)
        if not path.exists() and (d / p).exists():
            path = d / p
    size = image_size(path) if path and path.exists() else None
    actual = sha256(path) if path and path.exists() else None
    return {"path": p, "url": url(path) if path else None, "sha256": sf.get("sha256"),
            "sha256_now": actual, "sha_ok": (sf.get("sha256") == actual) if sf.get("sha256") and actual else None,
            "file_id": sf.get("file_id") or sf.get("reactor_file_id"),
            "made_by": sf.get("made_by") or sf.get("source"),
            "crop": crop_box(*size) if size else None}


def run_summary(case: str, run: str, d: Path) -> dict:
    rj = read_json(d / "run.json", {}) or {}
    v = read_json(d / "verdict.json")
    clips_dir = d / "clips"
    n = sum(1 for c in clips_dir.iterdir() if c.is_dir() and not c.name.startswith(".")) if clips_dir.is_dir() else 0
    return {"case_id": case, "run_id": run, "fixture": bool(rj.get("fixture") or (v or {}).get("fixture")),
            "label": rj.get("label"), "replay_of": rj.get("replay_of"), "clips": n,
            "has_verdict": v is not None, "P_A": (v or {}).get("P_A"), "cant_tell": (v or {}).get("cant_tell"),
            "mtime": (d / "run.json").stat().st_mtime}


def case_payload(case: str, run_json: Optional[dict] = None) -> Optional[dict]:
    cdir = CASES / case
    if cdir.is_dir():
        meta = read_json(cdir / "meta.json", {}) or {}
        return {
            "case_id": case, "source": "data/cases", "meta": meta, "truth": read_json(cdir / "truth.json"),
            "story_A": read_text(cdir / "story_A.txt"), "story_B": read_text(cdir / "story_B.txt"),
            "pre_crash": url(cdir / "pre_crash.png"), "aftermath": url(cdir / "aftermath.png"),
            "false_aftermath": url(cdir / "false_aftermath.png"), "clip": url(cdir / "clip.mp4"),
        }
    # Fallback: a run that carries its own case info (fixtures, ad-hoc runs).
    rc = (run_json or {}).get("case")
    if isinstance(rc, dict):
        def u(k):
            v = rc.get(k)
            return url(ROOT / v) if v else None
        return {"case_id": case, "source": "run.json", "meta": rc.get("meta", {}), "truth": rc.get("truth"),
                "story_A": rc.get("story_A"), "story_B": rc.get("story_B"), "pre_crash": u("pre_crash"),
                "aftermath": u("aftermath"), "false_aftermath": u("false_aftermath"), "clip": u("clip"),
                "note": rc.get("note")}
    return None


def full_run(case: str, run: str) -> dict:
    d = run_dir(case, run)
    rj = read_json(d / "run.json", {}) or {}
    stories = rj.get("stories") or {}
    case_p = case_payload(case, rj)
    return {
        "summary": run_summary(case, run, d), "run": rj, "verdict": read_json(d / "verdict.json"),
        "events": read_events(d), "clips": list_clips(d, case, run), "case": case_p,
        "stories": {k: (stories.get(k) if isinstance(stories.get(k), str) else None)
                    or (case_p or {}).get(f"story_{k}") or (json.dumps(stories[k]) if stories.get(k) else None)
                    for k in ("A", "B")},
        "story_json": {k: v for k, v in stories.items() if isinstance(v, dict)},
        "captions": rj.get("captions") or {}, "start_frame": start_frame_info(rj, d),
    }


# ----------------------------------------------------------------------------- app

app = FastAPI(title="Seer Studio")
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/legacy")
def legacy():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/files/{path:path}")
def files(path: str):
    p = safe_path(path)
    if not p.is_file():
        raise HTTPException(404, "no such file")
    return FileResponse(p)


@app.get("/api/health")
def health():
    import importlib.util
    for p in (str(CODE_ROOT), str(ROOT)):
        if p not in sys.path:
            sys.path.append(p)
    try:
        src = "seer.reactor" if importlib.util.find_spec("seer.reactor") else None
    except Exception:
        src = None
    return {"ok": True, "root": str(ROOT), "cases": CASES.is_dir(), "runs": RUNS.is_dir(),
            "reactor_client": src or "pan2", "keys": {k: bool(os.environ.get(k)) for k in
            ("REACTOR_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY")},
            "clip_budget": CLIP_BUDGET, "clips_spent": _spent["clips"],
            "sim_cmd": bool(os.environ.get("SEER_SIM_CMD"))}


@app.get("/api/cases")
def cases():
    out = []
    if CASES.is_dir():
        for c in sorted(CASES.iterdir()):
            if c.is_dir():
                meta = read_json(c / "meta.json", {}) or {}
                out.append({"case_id": c.name, "meta": meta, "pre_crash": url(c / "pre_crash.png"),
                            "aftermath": url(c / "aftermath.png")})
    return out


@app.get("/api/cases/{case}")
def case(case: str):
    p = case_payload(case)
    if p is None:
        raise HTTPException(404, "case not found")
    return p


@app.get("/api/runs")
def runs():
    out = [run_summary(c, r, d) for c, r, d in iter_runs()]
    out.sort(key=lambda s: s["mtime"], reverse=True)
    return out


@app.get("/api/runs/{case}/{run}")
def run(case: str, run: str):
    return full_run(case, run)


def sse(kind: str, data: Any) -> str:
    return f"event: {kind}\ndata: {json.dumps(data, default=str)}\n\n"


@app.get("/api/runs/{case}/{run}/stream")
async def stream(case: str, run: str, request: Request, skip: int = 0):
    """Tails events.jsonl (complete lines only) and announces clips once last_frame.png exists,
    re-announcing when ending.json lands; verdict.json changes are pushed too."""
    d = run_dir(case, run)

    async def gen():
        offset, buf, to_skip = 0, b"", max(0, skip)
        clip_state: dict[str, tuple] = {}
        verdict_m = None
        yield sse("run", full_run(case, run)["summary"])
        idle = 0.0
        while True:
            if await request.is_disconnected():
                return
            sent = False
            ev = d / "events.jsonl"
            if ev.exists():
                size = ev.stat().st_size
                if size < offset:  # truncated / rewritten
                    offset, buf = 0, b""
                if size > offset:
                    with ev.open("rb") as f:
                        f.seek(offset)
                        chunk = f.read(size - offset)
                    offset = size
                    buf += chunk
                    *lines, buf = buf.split(b"\n")
                    for line in lines:
                        line = line.strip()
                        if line and to_skip > 0:
                            to_skip -= 1
                        elif line:
                            try:
                                yield sse("event", json.loads(line))
                                sent = True
                            except json.JSONDecodeError:
                                pass
            cd = d / "clips"
            if cd.is_dir():
                for c in sorted(cd.iterdir()):
                    if not c.is_dir() or c.name.startswith(".") or not (c / "last_frame.png").exists():
                        continue
                    key = tuple((c / n).exists() and (c / n).stat().st_mtime for n in
                                ("last_frame.png", "output.mp4", "ending.json", "spec.json", "result.json"))
                    if clip_state.get(c.name) != key:
                        clip_state[c.name] = key
                        yield sse("clip", clip_info(c, case, run))
                        sent = True
            vp = d / "verdict.json"
            if vp.exists() and vp.stat().st_mtime != verdict_m:
                v = read_json(vp)
                if v is not None:
                    verdict_m = vp.stat().st_mtime
                    yield sse("verdict", v)
                    sent = True
            idle = 0 if sent else idle + 0.4
            if idle >= 15:
                yield ": ping\n\n"
                idle = 0
            await asyncio.sleep(0.4)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.get("/api/clips")
def clips():
    out = []
    for c, r, d in iter_runs():
        fixture = run_summary(c, r, d)["fixture"]
        for ci in list_clips(d, c, r):
            ci["fixture"] = fixture
            out.append(ci)
    out.sort(key=lambda x: x["mtime"], reverse=True)
    return out


@app.get("/api/eval")
def eval_table(include_fixtures: bool = False):
    rows = []
    for c, r, d in iter_runs():
        v = read_json(d / "verdict.json")
        if not v:
            continue
        rj = read_json(d / "run.json", {}) or {}
        fixture = bool(rj.get("fixture") or v.get("fixture"))
        if fixture and not include_fixtures:
            continue
        if rj.get("replay_of"):
            continue
        meta = read_json(CASES / c / "meta.json", {}) or {}
        truth = meta.get("true_story")
        pa = v.get("P_A")
        cant = bool(v.get("cant_tell"))
        pick = None if cant or pa is None else ("A" if pa >= 0.5 else "B")
        outcome = ("abstain" if cant else "no truth" if truth is None else
                   "correct" if pick == truth else "wrong")
        rows.append({"mtime": (d / "verdict.json").stat().st_mtime, "case_id": c, "run_id": r, "crash_type": meta.get("crash_type"),
                     "separable": meta.get("separable"), "true_story": truth, "P_A": pa,
                     "interval": v.get("interval"), "cant_tell": cant, "pick": pick, "outcome": outcome,
                     "reasons": v.get("reasons", []), "divergence_p": v.get("divergence_p"), "fixture": fixture})
    # latest run per case only
    latest: dict[str, dict] = {}
    for row in rows:
        latest[row["case_id"]] = row if row["case_id"] not in latest or row["mtime"] > latest[row["case_id"]]["mtime"] else latest[row["case_id"]]
    rows_l = list(latest.values())
    sep = [x for x in rows_l if x["separable"] is not False and x["true_story"]]
    insep = [x for x in rows_l if x["separable"] is False]
    decided = [x for x in sep if x["outcome"] in ("correct", "wrong")]
    correct = sum(1 for x in decided if x["outcome"] == "correct")
    return {"rows": rows, "latest": rows_l, "summary": {
        "cases": len(rows_l), "separable": len(sep), "decided": len(decided), "correct": correct,
        "wrong": len(decided) - correct, "accuracy_decided": (correct / len(decided)) if decided else None,
        "wilson95": wilson(correct, len(decided)),
        "abstain_separable": sum(1 for x in sep if x["outcome"] == "abstain"),
        "inseparable": len(insep), "correct_abstain": sum(1 for x in insep if x["cant_tell"])}}


def wilson(k: int, n: int, z: float = 1.96):
    if n == 0:
        return None
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / den
    return [max(0.0, c - h), min(1.0, c + h)]


@app.get("/api/physics")
def physics():
    for p in (ROOT / "docs" / "physics-lab.json", CODE_ROOT / "docs" / "physics-lab.json"):
        data = read_json(p)
        if data is not None:
            return {"found": True, "path": str(p), "data": data}
    return {"found": False}


@app.get("/api/inspect")
def inspect(path: str):
    p = safe_path(path)
    if not p.is_file():
        raise HTTPException(404, "no such file")
    size = image_size(p)
    return {"path": rel(p), "url": url(p), "sha256": sha256(p), "bytes": p.stat().st_size,
            "size": size, "crop": crop_box(*size) if size else None}


@app.post("/api/lint")
async def lint(req: Request):
    body = await req.json()
    return lint_caption(body.get("caption", ""), story_arm=body.get("arm") in ("A", "B", None))


# ----------------------------------------------------------------------------- generation

def _event(d: Path, **kw) -> None:
    kw.setdefault("t", time.time())
    with _lock, (d / "events.jsonl").open("a") as f:
        f.write(json.dumps(kw) + "\n")


def _resolve_frame(path: Optional[str]) -> Optional[Path]:
    if not path:
        return None
    if path.startswith("/files/"):
        path = path[len("/files/"):]
    p = Path(path)
    p = p if p.is_absolute() else ROOT / p
    p = p.resolve()
    if ROOT not in p.parents or not p.is_file():
        raise HTTPException(400, f"start frame not found under the data root: {path}")
    return p


def _studio_run(label: str) -> Path:
    rid = time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}"
    d = RUNS / "studio" / rid
    (d / "clips").mkdir(parents=True, exist_ok=True)
    return d


WIRE_KEYS = ("model", "frame_sha256", "frame_path", "caption", "seed", "seconds", "prompt_mode")


def to_wire(n: dict) -> dict:
    """Studio's normalised spec -> the engine's spec shape (seer.reactor.make_spec)."""
    sf = n.get("start_frame") or {}
    fp = _resolve_frame(sf.get("path")) if sf.get("path") else None
    if fp is None:
        raise HTTPException(400, "a start frame is required")
    return {"model": "reactor/fast-pan2", "frame_sha256": sha256(fp), "frame_path": str(fp),
            "caption": n["prompt"], "seed": int(n["seed"]), "seconds": int(n["seconds"]),
            "prompt_mode": n.get("mode") or "raw"}


def _gen_worker(d: Path, specs: list[dict]) -> None:
    try:
        client, src = reactor_client()
    except HTTPException as e:
        _event(d, stage="simulate", model="reactor/fast-pan2", summary=f"failed: {e.detail}", input=None,
               output={"error": e.detail}, latency_s=0, cost_usd=0)
        return
    for spec in specs:
        t0 = time.time()
        cdir = d / "clips" / f"{spec['arm']}_s{spec['seed']}"
        cdir.mkdir(parents=True, exist_ok=True)
        wire = to_wire(spec)
        extras = {k: spec.get(k) for k in ("arm", "lint_arm", "parent", "op", "created", "lint") if spec.get(k) is not None}
        status, err, rs = "ok", None, None
        try:
            if src == "seer.reactor":
                res = client.generate(wire, cdir, force=spec.get("op") == "recreate")
                status, err, rs = res.get("status"), res.get("error"), res.get("rewrite_status")
                if res.get("file_id") and not (cdir / "gen.json").exists():
                    (cdir / "gen.json").write_text(json.dumps({"gen_id": res.get("gen_id"), "file_id": res.get("file_id"), "t": time.time()}))
            else:
                fid = client.upload(wire["frame_path"])
                gen = client.wait_for(client.submit(wire["caption"], wire["seconds"], wire["seed"], fid, wire["prompt_mode"] == "raw"))
                rs = client.download(gen, cdir).get("rewrite_status")
                (cdir / "gen.json").write_text(json.dumps({"gen_id": gen.get("id"), "file_id": fid, "t": time.time()}))
        except Exception as e:  # moderation / quota / network: a clip status, not a crash
            status, err = "error", str(e)[:500]
        on_disk = read_json(cdir / "spec.json") or {}
        (cdir / "spec.json").write_text(json.dumps({**wire, **on_disk, **extras}, indent=1))
        if status not in ("ok", "cached"):
            (cdir / "ending.json").write_text(json.dumps({"valid": False, "bucket": f"generation_{status}", "error": err}))
        _event(d, stage="simulate", model="reactor/fast-pan2",
               summary=f"{cdir.name} {'done' if status in ('ok', 'cached') else 'failed'} ({status}), rewrite_status={rs}",
               input={"seed": wire["seed"], "seconds": wire["seconds"], "mode": wire["prompt_mode"], "client": src},
               output={"clip": cdir.name, "status": status, "rewrite_status": rs, "error": err},
               latency_s=round(time.time() - t0, 2), cost_usd=None)


def _launch(specs: list[dict], label: str, dry_run: bool, parent: Optional[str] = None) -> dict:
    for s in specs:
        story = s.get("lint_arm", s["arm"])  # forks/continues of a story arm keep its rule
        lint_res = lint_caption(s["prompt"], story_arm=story in ("A", "B"))
        if story in ("A", "B") and not lint_res["banned_ok"]:
            raise HTTPException(400, f"caption for story arm {story} has outcome words: {lint_res['banned_words']}")
        s["lint"] = lint_res
    wires = [to_wire(s) for s in specs]
    if dry_run:
        return {"dry_run": True, "specs": specs, "wire": wires}
    with _lock:
        if _spent["clips"] + len(specs) > CLIP_BUDGET:
            raise HTTPException(429, f"studio clip budget reached ({_spent['clips']}/{CLIP_BUDGET}); "
                                     "raise STUDIO_CLIP_BUDGET to allow more")
        _spent["clips"] += len(specs)
    d = _studio_run(label)
    rj = {"label": label, "parent": parent, "created": time.time(), "source": "studio",
          "start_frame": specs[0].get("start_frame"), "params": {"specs": specs}}
    (d / "run.json").write_text(json.dumps(rj, indent=2))
    _event(d, stage="studio", model=None, summary=f"{label}: {len(specs)} clip(s) queued", input=specs,
           output=None, latency_s=0, cost_usd=0)
    threading.Thread(target=_gen_worker, args=(d, specs), daemon=True).start()
    return {"dry_run": False, "case_id": "studio", "run_id": d.name, "specs": specs}


def _frame_meta(path: Optional[str]) -> dict:
    p = _resolve_frame(path)
    if not p:
        return {}
    return {"path": rel(p), "sha256": sha256(p), "file_id": None}  # file_id is set at upload time


def _caption_from_plain(prompt: str, seconds: int, image: Optional[str] = None) -> str:
    """Plain prompt -> 7-key raw caption by running caption.py (Gemini) as a subprocess."""
    script = next((p for p in (CODE_ROOT / "caption.py", ROOT / "caption.py") if p.exists()), None)
    if script is None:
        raise RuntimeError("caption.py not found")
    cmd = [sys.executable, str(script), prompt, "--seconds", str(seconds)]
    if image:
        cmd += ["--image", str(_resolve_frame(image))]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=180, env=dict(os.environ))
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout)[-400:])
    return p.stdout.strip().splitlines()[-1]


@app.post("/api/generate")
async def generate(req: Request):
    """{start_frame, prompt | caption, mode: raw|rewrite, seconds, seeds:[...], arm, dry_run,
        write_caption: bool (plain prompt → Gemini caption first)}"""
    b = await req.json()
    seconds = int(b.get("seconds", 5))
    if not 5 <= seconds <= 20:
        raise HTTPException(400, "seconds must be 5-20")
    seeds = [int(s) for s in (b.get("seeds") or [1])][:8]
    prompt = b.get("caption") or b.get("prompt") or ""
    mode = b.get("mode") or ("raw" if b.get("caption") else "rewrite")
    if b.get("write_caption") and not b.get("caption"):
        try:
            prompt = await asyncio.to_thread(_caption_from_plain, prompt, seconds, b.get("start_frame"))
            mode = "raw"
        except Exception as e:
            raise HTTPException(502, f"caption writer failed: {e}")
    if not prompt.strip():
        raise HTTPException(400, "empty prompt")
    arm = b.get("arm") or "studio"
    frame = _frame_meta(b.get("start_frame"))
    specs = [{"model": "reactor/fast-pan2", "arm": arm, "seed": s, "seconds": seconds, "mode": mode,
              "prompt": prompt, "start_frame": dict(frame), "created": time.time()} for s in seeds]
    return _launch(specs, b.get("label") or "sim lab", bool(b.get("dry_run")))


def _clip_dir_from_id(clip_id: str) -> Path:
    parts = clip_id.split("/")
    if len(parts) != 3:
        raise HTTPException(400, "clip id is case/run/clip")
    d = safe_path(f"runs/{parts[0]}/{parts[1]}/clips/{parts[2]}")
    if not d.is_dir():
        raise HTTPException(404, "clip not found")
    return d


def _spec_of(cdir: Path) -> dict:
    spec = read_json(cdir / "spec.json")
    if spec:
        spec = norm_spec(spec, cdir)
        spec.pop("spec_hash", None)
        spec.setdefault("arm", arm_of(cdir.name)[0])
        return spec
    # older clips (gate 1): rebuild from result.json
    info = clip_info(cdir, "", "")
    r = info["result"] or {}
    if not r.get("caption"):
        raise HTTPException(400, "clip has no spec.json and no caption in result.json")
    return {"model": "reactor/fast-pan2", "arm": info["arm"], "seed": r.get("seed"),
            "seconds": int(r.get("seconds") or 5), "mode": r.get("prompt_mode") or "raw",
            "prompt": r["caption"], "start_frame": {}}


@app.post("/api/clip/recreate")
async def recreate(req: Request):
    b = await req.json()
    cdir = _clip_dir_from_id(b["clip"])
    spec = _spec_of(cdir)
    if b.get("start_frame"):
        spec["start_frame"] = _frame_meta(b["start_frame"])
    spec.update(created=time.time(), parent=b["clip"], op="recreate")
    if not spec.get("start_frame", {}).get("path"):
        raise HTTPException(400, "parent spec has no start frame path; pass start_frame")
    return _launch([spec], f"recreate {b['clip']}", bool(b.get("dry_run")), parent=b["clip"])


@app.post("/api/clip/fork")
async def fork(req: Request):
    """{clip, edits: {prompt?, seed?, seconds?, mode?}, start_frame?}"""
    b = await req.json()
    cdir = _clip_dir_from_id(b["clip"])
    spec = _spec_of(cdir)
    for k, v in (b.get("edits") or {}).items():
        if k in ("prompt", "seed", "seconds", "mode", "arm"):
            spec[k] = int(v) if k in ("seed", "seconds") else v
    if b.get("start_frame"):
        spec["start_frame"] = _frame_meta(b["start_frame"])
    spec.update(created=time.time(), parent=b["clip"], op="fork")
    spec["lint_arm"] = spec.get("arm")
    if spec.get("arm") in ("A", "B"):
        spec["arm"] = f"fork{spec['arm']}"  # forks are experiments, not story arms of a case
    return _launch([spec], f"fork {b['clip']}", bool(b.get("dry_run")), parent=b["clip"])


@app.post("/api/clip/continue")
async def cont(req: Request):
    """{clip, prompt, seconds?, seed?, mode?}: next clip starts from the parent's last_frame.png."""
    b = await req.json()
    cdir = _clip_dir_from_id(b["clip"])
    lf = cdir / "last_frame.png"
    if not lf.exists():
        raise HTTPException(400, "parent clip has no last_frame.png")
    parent = _spec_of(cdir)
    spec = {"model": "reactor/fast-pan2", "arm": "continue", "seed": int(b.get("seed", parent.get("seed") or 1)),
            "seconds": int(b.get("seconds", 5)), "mode": b.get("mode", parent.get("mode", "raw")),
            "prompt": b.get("prompt") or parent.get("prompt"), "start_frame": _frame_meta(rel(lf)),
            "created": time.time(), "parent": b["clip"], "op": "continue", "lint_arm": parent.get("arm")}
    return _launch([spec], f"continue {b['clip']}", bool(b.get("dry_run")), parent=b["clip"])


# ----------------------------------------------------------------------------- replay + sim

@app.post("/api/replay")
async def replay(req: Request):
    b = await req.json()
    case, run_id = b["case_id"], b["run_id"]
    run_dir(case, run_id)
    speed = float(b.get("speed", 1.0))
    cmd = [sys.executable, str(HERE / "replay.py"), case, run_id, "--speed", str(speed), "--root", str(ROOT)]
    out = subprocess.run(cmd + ["--plan"], capture_output=True, text=True, timeout=30)
    if out.returncode != 0:
        raise HTTPException(500, out.stderr[-500:])
    new_run = out.stdout.strip().splitlines()[-1]
    subprocess.Popen(cmd + ["--run-id", new_run], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"case_id": case, "run_id": new_run, "speed": speed}


SIM_VIEW = os.environ.get("SEER_SIM_VIEW", "http://localhost:8080")


@app.get("/api/sim/status")
def sim_status():
    try:
        with urllib.request.urlopen(SIM_VIEW, timeout=5.0) as r:
            return {"up": True, "url": SIM_VIEW, "stream": SIM_VIEW.rstrip("/") + "/stream", "status": r.status}
    except Exception as e:
        return {"up": False, "url": SIM_VIEW, "error": type(e).__name__,
                "hint": "ssh -L 8080:localhost:8080 <vm> then run carla/live_view.py on the VM"}


@app.post("/api/sim/scenario")
async def sim_scenario(req: Request):
    """Pluggable: SEER_SIM_CMD is a command line; the prompt goes in on stdin and as $SEER_PROMPT.
    Its stdout (JSON if it parses) is returned. Unset → 501 with what would have run."""
    b = await req.json()
    prompt = (b.get("prompt") or "").strip()
    action = b.get("action", "truth")
    cmd = os.environ.get("SEER_SIM_CMD")
    if not cmd:
        return JSONResponse({"ran": False, "prompt": prompt, "action": action,
                             "detail": "SEER_SIM_CMD is not set; e.g. SEER_SIM_CMD='ssh vm python carla/scenario_from_text.py'"},
                            status_code=501)
    env = dict(os.environ, SEER_PROMPT=prompt, SEER_ACTION=action)
    t0 = time.time()
    p = await asyncio.to_thread(subprocess.run, shlex.split(cmd), input=prompt, capture_output=True,
                                text=True, env=env, timeout=int(os.environ.get("SEER_SIM_TIMEOUT", "600")))
    out = p.stdout.strip()
    try:
        parsed = json.loads(out)
    except Exception:
        parsed = None
    return {"ran": True, "returncode": p.returncode, "stdout": out[-4000:], "json": parsed,
            "stderr": p.stderr[-2000:], "seconds": round(time.time() - t0, 1)}


# ----------------------------------------------------------------------------- React SPA
# Registered last so /api, /files, /static and /legacy always win.

@app.get("/{path:path}")
def spa(path: str):
    if path.startswith(("api/", "files/")):
        raise HTTPException(404, "not found")
    index_html = WEB_DIST / "index.html"
    if not index_html.is_file():
        return JSONResponse({"detail": "React build missing: run `npm install && npm run build` in studio/web, "
                                       "or open /legacy"}, status_code=503)
    f = (WEB_DIST / path).resolve()
    if path and f.is_file() and WEB_DIST.resolve() in f.parents:
        # hashed assets can be cached; everything else stays fresh
        cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
        return FileResponse(f, headers={"Cache-Control": cache})
    return FileResponse(index_html, headers={"Cache-Control": "no-store"})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=os.environ.get("STUDIO_HOST", "127.0.0.1"), port=int(os.environ.get("STUDIO_PORT", "8765")))
