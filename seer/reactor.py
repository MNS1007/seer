"""Reactor FastPAN2 client: upload / submit / poll / download, 429 backoff, a process-wide burst-3 limiter,
a content-addressed clip cache (same spec -> same cached clip, zero requests), and a persistent clip budget.

Spec = {"model", "frame_sha256", "caption" (str), "seed", "seconds", "prompt_mode"}. The Reactor file_id is
not part of the hash (it changes per upload). Results expire after 48 h, so every file is cached on arrival.
Failures (moderation, timeouts, budget) come back as a status, never as an exception.
"""
import hashlib
import json
import mimetypes
import os
import shutil
import threading
import time
from pathlib import Path

import requests

from . import env

BASE = "https://api.reactor.inc"
MODEL = "reactor/fast-pan2"
BUDGET = int(os.environ.get("SEER_CLIP_BUDGET", 40))
POLL_TIMEOUT_S = 600

_lock = threading.Lock()


def _headers():
    k = env.key("REACTOR_API_KEY")
    if not k:
        raise RuntimeError("REACTOR_API_KEY missing")
    return {"Authorization": f"Bearer {k}"}


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def spec_hash(spec):
    keep = {k: spec[k] for k in ("model", "frame_sha256", "caption", "seed", "seconds", "prompt_mode")}
    return hashlib.sha256(json.dumps(keep, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:20]


def make_spec(caption, seed, seconds, frame_path, mode="raw"):
    cap = caption if isinstance(caption, str) else json.dumps(caption, separators=(",", ":"), ensure_ascii=False)
    return {"model": MODEL, "frame_sha256": sha256_file(frame_path), "frame_path": str(frame_path),
            "caption": cap, "seed": int(seed), "seconds": int(seconds), "prompt_mode": mode}


# ---------- rate limiting (burst 3, ~1 slot / 6 s) ----------

class Bucket:
    def __init__(self, capacity=3, refill_s=6.0):
        self.cap, self.refill, self.tokens, self.t = capacity, refill_s, float(capacity), time.monotonic()
        self.lock = threading.Lock()

    def take(self):
        while True:
            with self.lock:
                now = time.monotonic()
                self.tokens = min(self.cap, self.tokens + (now - self.t) / self.refill)
                self.t = now
                if self.tokens >= 1:
                    self.tokens -= 1
                    return
                wait = (1 - self.tokens) * self.refill
            time.sleep(wait)


BUCKET = Bucket()


# ---------- budget ledger ----------

def _ledger():
    return env.CACHE / "ledger.jsonl"


def spent():
    f = _ledger()
    return sum(1 for _ in f.open()) if f.exists() else 0


def _charge(h, gen_id):
    env.CACHE.mkdir(parents=True, exist_ok=True)
    with _lock, _ledger().open("a") as f:
        f.write(json.dumps({"t": time.time(), "spec": h, "gen": gen_id}) + "\n")


# ---------- raw API ----------

def upload(path):
    """Upload a start frame once per content hash; file_id cached in CACHE/uploads.json."""
    path = Path(path)
    sha = sha256_file(path)
    env.CACHE.mkdir(parents=True, exist_ok=True)
    idx_f = env.CACHE / "uploads.json"
    with _lock:
        idx = json.loads(idx_f.read_text()) if idx_f.exists() else {}
    ent = idx.get(sha)
    if ent and time.time() - ent["t"] < 24 * 3600:
        return ent["file_id"]
    data = path.read_bytes()
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    r = requests.post(f"{BASE}/files", headers=_headers(),
                      json={"name": path.name, "size": len(data), "mime_type": mime}, timeout=30)
    r.raise_for_status()
    f = r.json()
    requests.put(f["presigned_url"], headers={"Content-Type": mime}, data=data, timeout=120).raise_for_status()
    with _lock:
        idx = json.loads(idx_f.read_text()) if idx_f.exists() else {}
        idx[sha] = {"file_id": f["file_id"], "t": time.time(), "name": path.name}
        idx_f.write_text(json.dumps(idx, indent=1))
    return f["file_id"]


def submit(spec, file_id):
    """POST /generations. Retries only on rate-limit 429 (request was not accepted). Returns (gen | None, error)."""
    inp = {"prompt": spec["caption"], "seconds": spec["seconds"], "seed": spec["seed"], "starting_frame": file_id}
    if spec.get("prompt_mode") == "raw":
        inp["prompt_mode"] = "raw"
    for attempt in range(10):
        BUCKET.take()
        try:
            r = requests.post(f"{BASE}/generations", headers=_headers(),
                              json={"model": spec["model"], "input": inp}, timeout=60)
        except requests.RequestException as e:
            # may or may not have been accepted: never blind-resubmit (PLAYBOOK 3.4)
            return None, f"network error on submit: {type(e).__name__}"
        if r.status_code == 429:
            try:
                body = r.json()
            except ValueError:
                body = {}
            if "capacity" in json.dumps(body).lower():
                return None, "429 no_capacity (not resubmitted)"
            time.sleep(float(body.get("retry_after_seconds", 3)) + attempt)
            continue
        if not r.ok:
            return None, f"create {r.status_code}: {r.text[:300]}"
        return r.json(), None
    return None, "429 rate limited after retries"


def poll(gen):
    t0 = time.time()
    delay = 5.0
    while gen.get("status") in ("queued", "running", "pending", None):
        if time.time() - t0 > POLL_TIMEOUT_S:
            return gen, "poll timeout"
        time.sleep(delay)
        try:
            r = requests.get(f"{BASE}/generations/{gen['id']}", headers=_headers(), timeout=30)
        except requests.RequestException:
            continue
        delay = min(10.0, max(5.0, float(r.headers.get("Retry-After", 5))))
        if r.status_code in (429, 500, 502, 503, 504):
            continue
        if not r.ok:
            return gen, f"poll {r.status_code}: {r.text[:300]}"
        gen = r.json()
    if gen.get("status") != "succeeded":
        return gen, f"generation {gen.get('status')}: {gen.get('error')}"
    return gen, None


def download(gen, folder):
    folder.mkdir(parents=True, exist_ok=True)
    for f in gen.get("files", []):
        r = requests.get(f["url"], timeout=180)
        r.raise_for_status()
        (folder / f["name"]).write_bytes(r.content)


def clip_info(result_json_path):
    """The clip_generated message data from result.json (caption, rewrite_status, ...)."""
    try:
        res = json.loads(Path(result_json_path).read_text())
        for m in res.get("messages", []):
            if m.get("type") == "clip_generated":
                return m["data"].get("clip", {})
    except (OSError, ValueError, KeyError):
        pass
    return {}


# ---------- high level ----------

def _copy_out(src, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    for f in src.iterdir():
        if f.is_file() and f.name != "spec.json":
            dst = out_dir / f.name
            if not dst.exists():
                try:
                    os.link(f, dst)
                except OSError:
                    shutil.copy2(f, dst)


def generate(spec, out_dir, force=False, on_event=None):
    """Produce a clip for `spec` into out_dir (output.mp4, last_frame.png, result.json, spec.json).
    Returns {"status": ok|cached|failed|budget|blocked|error, "spec_hash", "gen_id", "latency_s", "error",
    "rewrite_status", "cached": bool}."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    h = spec_hash(spec)
    (out_dir / "spec.json").write_text(json.dumps({**spec, "spec_hash": h}, indent=1))
    cdir = env.CACHE / h
    t0 = time.time()
    if not force and (cdir / "output.mp4").exists() and (cdir / "result.json").exists():
        _copy_out(cdir, out_dir)
        info = clip_info(out_dir / "result.json")
        meta = json.loads((cdir / "gen.json").read_text()) if (cdir / "gen.json").exists() else {}
        return {"status": "cached", "cached": True, "spec_hash": h, "gen_id": meta.get("gen_id"),
                "file_id": meta.get("file_id"),
                "latency_s": 0.0, "error": None, "rewrite_status": info.get("rewrite_status")}
    if spent() >= BUDGET:
        return {"status": "budget", "cached": False, "spec_hash": h, "gen_id": None, "latency_s": 0.0,
                "error": f"clip budget {BUDGET} spent", "rewrite_status": None}
    try:
        file_id = upload(spec["frame_path"])
    except Exception as e:  # noqa: BLE001 -- report, never crash the run
        return {"status": "error", "cached": False, "spec_hash": h, "gen_id": None, "latency_s": 0.0,
                "error": f"upload failed: {type(e).__name__}: {str(e)[:200]}", "rewrite_status": None}
    gen, err = submit(spec, file_id)
    if gen is None:
        return {"status": "error", "cached": False, "spec_hash": h, "gen_id": None,
                "latency_s": round(time.time() - t0, 2), "error": err, "rewrite_status": None}
    _charge(h, gen.get("id"))
    if on_event:
        on_event({"gen_id": gen.get("id"), "file_id": file_id})
    gen, err = poll(gen)
    if err:
        status = "blocked" if any(w in str(err).lower() for w in ("moderat", "guardrail", "safety", "policy")) else "failed"
        return {"status": status, "cached": False, "spec_hash": h, "gen_id": gen.get("id"),
                "latency_s": round(time.time() - t0, 2), "error": err, "rewrite_status": None}
    tmp = env.CACHE / (h + ".part")
    try:
        download(gen, tmp)
    except Exception as e:  # noqa: BLE001
        return {"status": "failed", "cached": False, "spec_hash": h, "gen_id": gen.get("id"),
                "latency_s": round(time.time() - t0, 2), "error": f"download: {type(e).__name__}", "rewrite_status": None}
    (tmp / "gen.json").write_text(json.dumps({"gen_id": gen.get("id"), "file_id": file_id, "t": time.time()}))
    if cdir.exists():
        shutil.rmtree(cdir)
    tmp.rename(cdir)
    _copy_out(cdir, out_dir)
    info = clip_info(out_dir / "result.json")
    rs = info.get("rewrite_status")
    return {"status": "ok", "cached": False, "spec_hash": h, "gen_id": gen.get("id"), "file_id": file_id,
            "latency_s": round(time.time() - t0, 2), "error": None if rs in ("raw", None) or spec["prompt_mode"] != "raw"
            else f"rewrite_status={rs}", "rewrite_status": rs}


def recreate(spec_or_dir, out_dir):
    """Resubmit an identical spec, bypassing the cache (determinism check). Costs one clip."""
    spec = spec_or_dir
    if not isinstance(spec_or_dir, dict):
        spec = json.loads((Path(spec_or_dir) / "spec.json").read_text())
    spec = {k: v for k, v in spec.items() if k != "spec_hash"}
    out_dir = Path(out_dir)
    res = generate(spec, out_dir, force=True)
    return res


def continue_from(clip_dir, caption, seed, seconds, out_dir, mode="raw"):
    """Chain a new clip from clip_dir/last_frame.png."""
    lf = Path(clip_dir) / "last_frame.png"
    spec = make_spec(caption, seed, seconds, lf, mode)
    spec["parent"] = str(clip_dir)
    return generate(spec, out_dir)
