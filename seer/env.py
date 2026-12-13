"""Repo paths and keys. Keys come from the repo .env (gitignored), then the environment, then ~/.<name>_key.

Never print key values.
"""
import os
from pathlib import Path

MAIN_REPO = Path("/Users/mns/developer/pan2-setup")


def _find_root():
    """First parent of this file that holds a .env; else the main repo (worktrees have no .env)."""
    for p in Path(__file__).resolve().parents:
        if (p / ".env").exists():
            return p
    return MAIN_REPO


ROOT = _find_root()
DATA = Path(os.environ.get("SEER_DATA", ROOT / "data"))
CASES = DATA / "cases"
RUNS = Path(os.environ.get("SEER_RUNS", ROOT / "runs"))
CACHE = Path(os.environ.get("SEER_CACHE", RUNS / "_clip_cache"))

_loaded = {}


def _load():
    if _loaded:
        return _loaded
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            _loaded[k.strip()] = v.strip().strip('"').strip("'")
    _loaded.setdefault("__done__", "1")
    return _loaded


def key(name):
    """Return the key for NAME (e.g. 'ANTHROPIC_API_KEY') or '' if missing. Order: .env, env var, ~/.x_key."""
    v = _load().get(name) or os.environ.get(name, "")
    if not v:
        short = name.split("_")[0].lower()  # ANTHROPIC_API_KEY -> ~/.anthropic_key
        p = Path(f"~/.{short}_key").expanduser()
        if p.exists():
            v = p.read_text().strip()
    return v


def has(name):
    return bool(key(name))
