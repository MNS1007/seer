"""Intake: a driver's statement -> story JSON (fixed schema, action enum from captions.ACTIONS) via llm.py,
then a deterministic physics pre-filter (decel <= mu*g, speed/time/distance arithmetic closes).

Story JSON:
{"teller": "A"|"B", "crash_type": str, "signal_claims": [str] (logged, never simulated),
 "cars": {"A": {"speed_mph": float|null, "actions": [{"t0", "t1", "action", "value"}],
                "distance_to_conflict_m": float|null}, "B": {...}},
 "claimed_impact_side": {"A": str|null, "B": str|null}, "contradictions": [str]}
Times are seconds from the start frame (clip t=0), within 0..seconds.
"""
import json

from . import captions, llm

MU = 0.75
G = 9.81
MPH = 0.44704

SCHEMA_HINT = {
    "teller": "A",
    "crash_type": "tbone|left_turn|rear_end|sideswipe|head_on|other",
    "signal_claims": ["..."],
    "cars": {
        "A": {"speed_mph": 25, "distance_to_conflict_m": None,
              "actions": [{"t0": 0, "t1": 2, "action": "cruise", "value": 25}]},
        "B": {"speed_mph": 30, "distance_to_conflict_m": None,
              "actions": [{"t0": 0, "t1": 6, "action": "cruise", "value": 30}]},
    },
    "claimed_impact_side": {"A": "front|rear|left|right|null", "B": "..."},
    "contradictions": ["..."],
}

INTAKE_PROMPT = """You turn one driver's account of a two-car incident into a structured story for a simulator.
Car A is the {col_a} car, car B is the {col_b} car. This account is from the driver of car {teller}.
The simulation starts at a still frame about {pre_s} seconds before the cars' paths meet and lasts {seconds} s.
Express what EACH driver did according to THIS account only, as timed actions in seconds from the start frame
(0 to {seconds}, no gaps per car). Allowed actions: {actions}.
"value" is a speed in mph for cruise/accelerate/pull_out/turn_*, otherwise null.
Use speed_mph as the speed the account implies at the start frame (null if not stated or implied).
Put traffic-light / sign claims in signal_claims only (they are not simulated).
List internal contradictions in the account (e.g. a speed that cannot match the timing).
Return JSON with exactly this shape: {schema}

Account:
\"\"\"{text}\"\"\""""


def intake(text, teller, seconds=6, pre_s=2.5, colours=("blue", "red"), provider="claude"):
    """Returns (story, llm_result). Story is normalised and actions coerced to the enum."""
    prompt = INTAKE_PROMPT.format(col_a=colours[0], col_b=colours[1], teller=teller, pre_s=pre_s, seconds=seconds,
                                  actions=", ".join(captions.ACTIONS), schema=json.dumps(SCHEMA_HINT), text=text.strip())
    out = llm.json_call(prompt, provider=provider, stage="intake", max_tokens=3000)
    story = normalise(out["data"] or {}, teller, seconds, colours)
    return story, {**out, "prompt": prompt}


def normalise(d, teller, seconds, colours=("blue", "red")):
    cars = {}
    for c in ("A", "B"):
        src = (d.get("cars") or {}).get(c) or {}
        acts = []
        for a in src.get("actions") or []:
            try:
                t0, t1 = max(0.0, float(a.get("t0", 0))), min(float(seconds), float(a.get("t1", seconds)))
            except (TypeError, ValueError):
                continue
            if t1 <= t0:
                continue
            act = str(a.get("action", "hold")).strip().lower().replace(" ", "_").replace("-", "_")
            if act not in captions.ACTIONS:
                act = "hold"
            v = a.get("value")
            acts.append({"t0": round(t0, 1), "t1": round(t1, 1), "action": act,
                         "value": v if isinstance(v, (int, float)) else None})
        acts.sort(key=lambda a: a["t0"])
        if not acts:
            acts = [{"t0": 0.0, "t1": float(seconds), "action": "hold", "value": None}]
        sp = src.get("speed_mph")
        dist = src.get("distance_to_conflict_m")
        cars[c] = {"speed_mph": sp if isinstance(sp, (int, float)) else None, "actions": acts,
                   "distance_to_conflict_m": dist if isinstance(dist, (int, float)) else None}
    return {"teller": teller, "crash_type": d.get("crash_type", "other"),
            "signal_claims": list(d.get("signal_claims") or []), "cars": cars,
            "claimed_impact_side": d.get("claimed_impact_side") or {"A": None, "B": None},
            "contradictions": list(d.get("contradictions") or []),
            "colours": {"A": colours[0], "B": colours[1]}}


def prefilter(story, mu=MU):
    """Deterministic checks. Returns {"ok": bool, "checks": [{"name","ok","detail"}]}."""
    checks = []
    for c in ("A", "B"):
        car = story["cars"][c]
        v = car.get("speed_mph")
        for a in car["actions"]:
            dt = a["t1"] - a["t0"]
            if a["action"] in ("cruise", "accelerate", "pull_out", "turn_left", "turn_right") and a["value"]:
                v_next = a["value"]
            elif a["action"] in ("stop", "brake_hard"):
                v_next = 0.0 if a["action"] == "stop" else (v or 0) * 0.3
            else:
                v_next = v
            if v is not None and v_next is not None and dt > 0 and v_next < v:
                decel = (v - v_next) * MPH / dt
                ok = decel <= mu * G + 1e-9
                checks.append({"name": f"decel_{c}_{a['action']}@{a['t0']}", "ok": ok,
                               "detail": f"{v:.0f}->{v_next:.0f} mph in {dt:.1f} s = {decel:.1f} m/s^2 "
                                         f"(limit {mu * G:.1f})"})
            if v is not None and v_next is not None and dt > 0 and v_next > v:
                acc = (v_next - v) * MPH / dt
                ok = acc <= 0.6 * G  # ordinary car acceleration bound
                checks.append({"name": f"accel_{c}@{a['t0']}", "ok": ok,
                               "detail": f"{v:.0f}->{v_next:.0f} mph in {dt:.1f} s = {acc:.1f} m/s^2"})
            if v_next is not None:
                v = v_next
        d, sp = car.get("distance_to_conflict_m"), car.get("speed_mph")
        if d and sp:
            t = d / (sp * MPH)
            checks.append({"name": f"arith_{c}", "ok": t <= 12, "detail": f"{d:.0f} m at {sp:.0f} mph = {t:.1f} s"})
    return {"ok": all(ch["ok"] for ch in checks), "checks": checks}
