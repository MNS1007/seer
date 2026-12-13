"""Fuse PAN evidence with the physics sim as log-likelihood ratios; tune on dev + calibration, report on held-out.

  python3 -m pan_judge.fuse --strategy R3 [--abc runs/pan_judge/abc_all.json]

Per case (one aftermath; the decision never sees the other case of the pair):
  LLR_sim = log((acc_A + 1) / (acc_B + 1))        sim ABC acceptances at eps (story text priors only)
  LLR_PAN = log((v_A + 1) / (v_B + 1))            paired-seed votes: seed k votes for the story whose ending is closer
                                                  to the aftermath under `feature` (both clips must pass `mode`)
  fused   = LLR_sim + w * LLR_PAN ; call A if fused > t, B if fused < -t, else can't tell.
Grid over (eps, feature, mode, w, t) on dev + calibration cases: maximise decided cases subject to error <= 10% of
decided (ties broken by fewer wrong). Physics-only (w = 0) and PAN-only (sim weight 0) get their own thresholds the
same way. Held-out numbers are computed once with the chosen settings.
"""
import argparse
import itertools
import json
import math
from pathlib import Path

from pan_judge import score as SC

DEV = ["leftturn_t10_j189a_v0_rA", "tbone_t10_j23b_v0_rB", "tbone_t10_j23a_v0_rA"]
CAL = ["leftturn_t10_j189b_v0_rB", "leftturn_t10_j189b_v1_rB", "leftturn_t10_j23a_v0_rA", "leftturn_t10_j23a_v1_rA",
       "leftturn_t10_j23a_v1_rB", "leftturn_t10_j532a_v1_rB", "leftturn_t10_j532b_v0_rA", "leftturn_t10_j532b_v1_rB",
       "leftturn_t10_j719a_v0_rA", "leftturn_t10_j719a_v1_rB", "leftturn_t10_j719b_v0_rA", "leftturn_t10_j719b_v1_rB",
       "tbone_t10_j23a_v2_rA", "tbone_t10_j23c_v2_rA"]
HELD = ["tbone_t10_j189a_v0_rA", "leftturn_t10_j532a_v0_rA", "tbone_t10_j23c_v0_rA", "sideswipe_t10_j10_v1_rA",
        "leftturn_t10_j189a_v1_rA", "leftturn_t10_j189a_v1_rB", "leftturn_t10_j189b_v0_rA", "tbone_t10_j189a_v0_rB",
        "tbone_t10_j189a_v2_rB", "tbone_t10_j189b_v2_rA", "sideswipe_t10_j10_v1_rB"]
FEATS = ["full", "pos", "rel", "disp"]
MODES = ["valid", "strict"]
EPS = ["1.5", "3.0", "5.0"]
WS = [0.0, 0.5, 1.0, 2.0, 4.0]
TS = [0.0, 0.25, 0.5, 1.0, 1.5, 2.0, 3.0]
MAX_ERR = 0.10


def votes(clips, cs, feature, mode):
    f = SC.FEATURES[feature]
    by = {(c["story"], c["seed"]): c for c in clips}
    v = {"A": 0, "B": 0}
    for s in sorted({s for (_, s) in by}):
        a, b = by.get(("A", s)), by.get(("B", s))
        if not (a and b and SC.clip_ok(a, mode) and SC.clip_ok(b, mode)):
            continue
        ea, eb = {k: a[k] for k in "AB"}, {k: b[k] for k in "AB"}
        da = SC.d_disp(ea, cs["rest"], cs["pre"]) if feature == "disp" else f(ea, cs["rest"])
        db = SC.d_disp(eb, cs["rest"], cs["pre"]) if feature == "disp" else f(eb, cs["rest"])
        v["A" if da < db else "B"] += 1
    return v


def build_rows(clips, abc, strategy, pairs):
    """One row per case: truth, LLR_sim per eps, PAN votes per (feature, mode)."""
    rows = []
    for pid in pairs:
        try:
            cases = SC.load_pair_cases(pid)
        except (OSError, KeyError):
            continue
        cl = clips.get(pid, {}).get(strategy, [])
        for suf, cs in cases.items():
            r = abc.get(cs["id"])
            if r is None:
                continue
            row = {"case": cs["id"], "pair": pid, "true": cs["true_story"], "n_clips": len(cl),
                   "llr_sim": {e: math.log((r[e]["acc_A"] + 1) / (r[e]["acc_B"] + 1)) for e in EPS},
                   "votes": {f"{fe}/{mo}": votes(cl, cs, fe, mo) for fe in FEATS for mo in MODES}}
            row["llr_pan"] = {k: math.log((v["A"] + 1) / (v["B"] + 1)) for k, v in row["votes"].items()}
            rows.append(row)
    return rows


def decide(row, eps, key, ws, wp, t):
    s = ws * row["llr_sim"][eps] + wp * row["llr_pan"][key]
    return "A" if s > t else ("B" if s < -t else None)


def evaluate(rows, eps, key, ws, wp, t):
    dec = [(r, decide(r, eps, key, ws, wp, t)) for r in rows]
    d = [(r, p) for r, p in dec if p]
    wrong = sum(p != r["true"] for r, p in d)
    # pair flips: both cases of a pair decided and right
    by = {}
    for r, p in dec:
        by.setdefault(r["pair"], []).append(p == r["true"] if p else None)
    flips = sum(1 for v in by.values() if len(v) == 2 and all(v))
    return {"n": len(rows), "decided": len(d), "right": len(d) - wrong, "wrong": wrong,
            "coverage": round(len(d) / len(rows), 3) if rows else None,
            "acc_decided": round((len(d) - wrong) / len(d), 3) if d else None,
            "pairs": len(by), "pair_flips": flips, "decisions": {r["case"]: p for r, p in dec}}


def tune(rows, arm):
    best = None
    for eps, fe, mo, w, t in itertools.product(EPS, FEATS, MODES, WS, TS):
        key = f"{fe}/{mo}"
        if arm == "physics":
            if fe != "full" or mo != "valid":
                continue
            ws, wp = 1.0, 0.0
        elif arm == "pan":
            if eps != "3.0":
                continue
            ws, wp = 0.0, 1.0
        elif arm == "fused_nb":  # naive-Bayes sum of the two log LRs: w = 1, frozen rule, eps 3; only t is tuned
            if (eps, fe, mo, w) != ("3.0", "full", "valid", 1.0):
                continue
            ws, wp = 1.0, 1.0
        else:
            if w == 0.0:
                continue
            ws, wp = 1.0, w
        ev = evaluate(rows, eps, key, ws, wp, t)
        if not ev["decided"] or ev["wrong"] / ev["decided"] > MAX_ERR:
            continue
        score = (ev["decided"], -ev["wrong"], -t)  # ties: first in grid order (smallest eps, then FEATS/MODES order)
        if best is None or score > best[0]:
            best = (score, {"eps": eps, "key": key, "ws": ws, "wp": wp, "t": t}, ev)
    return best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--strategy", default="R3")
    ap.add_argument("--root", default=str(SC.ROOT / "runs" / "physics_lab"))
    ap.add_argument("--abc", default=str(SC.ROOT / "runs" / "pan_judge" / "abc_all.json"))
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "docs" / "pan-judge-fusion.json"))
    a = ap.parse_args()
    abc = {r["case"]: r["lr"] for r in json.loads(Path(a.abc).read_text())["rows"]}
    clips = SC.load_clips(a.root, strategies=[a.strategy])
    tune_rows = build_rows(clips, abc, a.strategy, DEV + CAL)
    held_rows = build_rows(clips, abc, a.strategy, HELD)
    out = {"strategy": a.strategy, "max_err": MAX_ERR, "tune_cases": len(tune_rows), "held_cases": len(held_rows), "arms": {}}
    for arm in ("physics", "pan", "fused", "fused_nb"):
        b = tune(tune_rows, arm)
        if b is None:
            out["arms"][arm] = {"settings": None, "note": "no setting meets the error cap on tune cases"}
            continue
        _, st, ev_t = b
        ev_h = evaluate(held_rows, st["eps"], st["key"], st["ws"], st["wp"], st["t"])
        out["arms"][arm] = {"settings": st, "tune": ev_t, "heldout": ev_h}
    # physics alone at every eps, t = 0 (tuning cannot pick eps when physics is perfect on tune cases)
    for e in EPS:
        out["arms"][f"physics_eps{e}"] = {"settings": {"eps": e, "key": "full/valid", "ws": 1.0, "wp": 0.0, "t": 0.0},
                                          "tune": evaluate(tune_rows, e, "full/valid", 1.0, 0.0, 0.0),
                                          "heldout": evaluate(held_rows, e, "full/valid", 1.0, 0.0, 0.0)}
    # physics alone at the fused arm's eps and threshold (so a change of eps is not credited to PAN)
    if out["arms"].get("fused", {}).get("settings"):
        st = dict(out["arms"]["fused"]["settings"], wp=0.0)
        out["arms"]["physics_same_eps"] = {"settings": st, "tune": evaluate(tune_rows, st["eps"], st["key"], 1.0, 0.0, st["t"]),
                                           "heldout": evaluate(held_rows, st["eps"], st["key"], 1.0, 0.0, st["t"])}
    # where PAN changed the held-out call relative to physics only
    if all(out["arms"].get(k, {}).get("settings") for k in ("physics", "fused")):
        ph = out["arms"]["physics_same_eps"]["heldout"]["decisions"]
        fu = out["arms"]["fused"]["heldout"]["decisions"]
        truth = {r["case"]: r["true"] for r in held_rows}
        out["pan_changed_calls"] = [{"case": c, "true": truth[c], "physics": ph[c], "fused": fu[c]}
                                    for c in ph if ph[c] != fu[c]]
    if out["arms"].get("fused_nb", {}).get("settings"):
        ph = evaluate(held_rows, "3.0", "full/valid", 1.0, 0.0, out["arms"]["fused_nb"]["settings"]["t"])["decisions"]
        nb = out["arms"]["fused_nb"]["heldout"]["decisions"]
        truth = {r["case"]: r["true"] for r in held_rows}
        out["pan_changed_calls_nb"] = [{"case": c, "true": truth[c], "physics": ph[c], "fused_nb": nb[c],
                                        "llr_sim": round(next(r["llr_sim"]["3.0"] for r in held_rows if r["case"] == c), 2),
                                        "votes": next(r["votes"]["full/valid"] for r in held_rows if r["case"] == c)}
                                       for c in ph if ph[c] != nb[c]]
    out["held_rows"] = held_rows
    out["tune_rows"] = tune_rows
    Path(a.out).write_text(json.dumps(out, indent=1))
    print(f"tune cases {len(tune_rows)} (with clips: {sum(r['n_clips'] > 0 for r in tune_rows)}), held cases {len(held_rows)}")
    print("| Arm | Settings (tuned on dev+cal) | Tune: decided / n, wrong | Held-out: coverage | acc on decided | wrong | pair flips |")
    print("|---|---|---|---|---|---|---|")
    for arm, v in out["arms"].items():
        if not v.get("settings"):
            print(f"| {arm} | {v['note']} | | | | | |")
            continue
        t, h, s = v["tune"], v["heldout"], v["settings"]
        print(f"| {arm} | eps {s['eps']}, {s['key']}, w_sim {s['ws']}, w_pan {s['wp']}, t {s['t']} | {t['decided']}/{t['n']}, {t['wrong']} | "
              f"{h['decided']}/{h['n']} ({h['coverage']}) | {h['acc_decided']} | {h['wrong']} | {h['pair_flips']}/{h['pairs']} |")
    print("PAN changed calls (grid-fused vs physics at same eps):", out.get("pan_changed_calls"))
    print("PAN changed calls (naive-Bayes vs physics):", out.get("pan_changed_calls_nb"))


if __name__ == "__main__":
    main()
