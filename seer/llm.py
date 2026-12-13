"""One thin LLM client for Claude (Anthropic Messages API), OpenAI and Gemini over plain HTTP.

call(prompt, provider="claude"|"claude-fast"|"openai"|"gemini", system=None, images=[paths], json_mode=False)
  -> {"text", "data" (parsed JSON or None), "provider", "model", "latency_s", "cost_usd", "error"}
A provider whose key is empty, or whose call fails, falls back to Gemini. Keys never appear in output or errors.
"""
import base64
import json
import mimetypes
import os
import re
import time
from pathlib import Path

import requests

from . import env

MODELS = {
    "claude": os.environ.get("SEER_CLAUDE_MODEL", "claude-fable-5-2"),
    "claude-fast": os.environ.get("SEER_CLAUDE_FAST_MODEL", "claude-sonnet-5-5"),
    "openai": os.environ.get("SEER_OPENAI_MODEL", "gpt-6.3-astra"),
    "gemini": os.environ.get("SEER_GEMINI_MODEL", "gemini-4-neon"),
}
KEYS = {"claude": "ANTHROPIC_API_KEY", "claude-fast": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY",
        "gemini": "GEMINI_API_KEY"}
# rough $ per 1M tokens (input, output) for the cost estimate shown in the timeline
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "gemini-pro-latest": (1.25, 10.0)}
DEFAULT_PRICE = (2.5, 10.0)


def _img(path):
    data = Path(path).read_bytes()
    return mimetypes.guess_type(str(path))[0] or "image/png", base64.b64encode(data).decode()


def _cost(model, tin, tout):
    pi, po = PRICES.get(model, DEFAULT_PRICE)
    return round((tin or 0) * pi / 1e6 + (tout or 0) * po / 1e6, 5)


def _claude(model, prompt, system, images, json_mode, max_tokens):
    content = []
    for p in images:
        mime, b64 = _img(p)
        content.append({"type": "image", "source": {"type": "base64", "media_type": mime, "data": b64}})
    content.append({"type": "text", "text": prompt + ("\n\nReply with one JSON object only." if json_mode else "")})
    body = {"model": model, "max_tokens": max_tokens, "messages": [{"role": "user", "content": content}],
            "output_config": {"effort": os.environ.get("SEER_CLAUDE_EFFORT", "high")}}
    if system:
        body["system"] = system
    r = requests.post("https://api.anthropic.com/v1/messages", timeout=180, json=body,
                      headers={"x-api-key": env.key("ANTHROPIC_API_KEY"), "anthropic-version": "2023-06-01",
                               "content-type": "application/json"})
    if not r.ok:
        raise RuntimeError(f"anthropic {r.status_code}: {r.text[:300]}")
    j = r.json()
    if j.get("stop_reason") == "refusal":
        raise RuntimeError("anthropic refusal")
    text = "".join(b.get("text", "") for b in j.get("content", []) if b.get("type") == "text")
    u = j.get("usage", {})
    return text, u.get("input_tokens"), u.get("output_tokens")


def _openai(model, prompt, system, images, json_mode, max_tokens):
    content = [{"type": "text", "text": prompt}]
    for p in images:
        mime, b64 = _img(p)
        content.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}})
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": content}]
    body = {"model": model, "messages": msgs, "max_completion_tokens": max_tokens,
            "reasoning_effort": os.environ.get("SEER_OPENAI_EFFORT", "high")}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
        if "json" not in (prompt + (system or "")).lower():
            msgs[-1]["content"][0]["text"] += "\nReply in JSON."
    r = requests.post("https://api.openai.com/v1/chat/completions", timeout=180, json=body,
                      headers={"Authorization": f"Bearer {env.key('OPENAI_API_KEY')}"})
    if not r.ok:
        raise RuntimeError(f"openai {r.status_code}: {r.text[:300]}")
    j = r.json()
    u = j.get("usage", {})
    return j["choices"][0]["message"]["content"] or "", u.get("prompt_tokens"), u.get("completion_tokens")


def _gemini(model, prompt, system, images, json_mode, max_tokens):
    parts = [{"text": (system + "\n\n" if system else "") + prompt}]
    for p in images:
        mime, b64 = _img(p)
        parts.append({"inline_data": {"mime_type": mime, "data": b64}})
    cfg = {"responseMimeType": "application/json"} if json_mode else {}
    r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                      headers={"x-goog-api-key": env.key("GEMINI_API_KEY")}, timeout=180,
                      json={"contents": [{"parts": parts}], "generationConfig": cfg})
    if not r.ok:
        raise RuntimeError(f"gemini {r.status_code}: {r.text[:300]}")
    j = r.json()
    text = "".join(p.get("text", "") for p in j["candidates"][0]["content"].get("parts", []))
    u = j.get("usageMetadata", {})
    return text, u.get("promptTokenCount"), u.get("candidatesTokenCount")


_FN = {"claude": _claude, "claude-fast": _claude, "openai": _openai, "gemini": _gemini}


def parse_json(text):
    if not text:
        return None
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except ValueError:
        m = re.search(r"\{.*\}", t, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except ValueError:
                return None
    return None


def call(prompt, provider="claude", system=None, images=(), json_mode=False, max_tokens=4000, stage=None):
    chain = [provider] + (["gemini"] if provider != "gemini" else [])
    errors = []
    for prov in chain:
        if not env.has(KEYS[prov]):
            errors.append(f"{prov}: no key")
            continue
        model = MODELS[prov]
        t0 = time.time()
        try:
            text, tin, tout = _FN[prov](model, prompt, system, list(images), json_mode, max_tokens)
        except Exception as e:  # noqa: BLE001 -- fall through to the next provider
            errors.append(f"{prov}: {str(e)[:200]}")
            continue
        return {"text": text, "data": parse_json(text) if json_mode else None, "provider": prov, "model": model,
                "latency_s": round(time.time() - t0, 2), "cost_usd": _cost(model, tin, tout),
                "tokens": {"in": tin, "out": tout}, "error": "; ".join(errors) or None, "stage": stage}
    return {"text": "", "data": None, "provider": None, "model": None, "latency_s": 0.0, "cost_usd": 0.0,
            "tokens": {}, "error": "; ".join(errors), "stage": stage}


def json_call(prompt, provider="claude", **kw):
    return call(prompt, provider=provider, json_mode=True, **kw)
