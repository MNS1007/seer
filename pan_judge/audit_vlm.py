"""Head-to-head: physics + PAN auditor vs physics + VLM auditor (protocol: docs/pan-judge.md, 13:39 note).

  python3 -m pan_judge.audit_vlm [--vlm <vlm-baseline.json>]
Reads docs/pan-judge-audit.json (run pan_judge.audit first) and the VLM agent's per-case verdicts (read only).
"""
import argparse
import hashlib
import json
from pathlib import Path

from pan_judge.audit import audit, physics_only

DOCS = Path(__file__).resolve().parent.parent / "docs"
VLM = "/Users/mns/developer/pan2-setup/.claude/worktrees/agent-a8da6293b7b902e8d/docs/vlm-baseline.json"
MODELS = {"astra": "gpt-6.3-astra", "carbon": "gemini-4-carbon", "fable": "claude-fable-5-2", "majority3": "3-model majority"}


def flips(rows, rule):
    by = {}
    for r in rows:
        by.setdefault(r["case"].rsplit("_", 1)[0], []).append(r["pan"].get(rule, {}).get("call") == r["true"])
    return sum(len(v) == 2 and all(v) for v in by.values()), len(by)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vlm", default=VLM)
    a = ap.parse_args()
    raw = Path(a.vlm).read_bytes()
    vlm = json.loads(raw)["per_case"]
    aud = json.loads((DOCS / "pan-judge-audit.json").read_text())
    V = aud["views"]["overhead"]
    pan_rule = V["chosen_on_tune"].split(" / ")[0]
    held = [r for r in V["rows"] if r["split"] == "heldout"]
    for r in held:
        v = vlm.get(r["case"], {})
        for m in MODELS:
            c = v.get(m)
            r["pan"][f"VLM {m}"] = {"call": c if c in ("A", "B") else None}
    auditors = [pan_rule, "S1 median-D", "R3 median-D"] + [f"VLM {m}" for m in MODELS]
    out = {"vlm_file": a.vlm, "vlm_sha256": hashlib.sha256(raw).hexdigest(), "pan_rule_chosen_on_tune": pan_rule,
           "physics_only": physics_only(held), "auditors": {}}
    print(f"held-out overhead: {len(held)} cases, physics errors {out['physics_only']['wrong']}; PAN rule chosen on tune: {pan_rule}")
    print("| Auditor | No-call policy | Decided | Acc. on decided | Wrong verdicts (rate over 22) | Physics errors caught | Correct calls flagged | Auditor-alone pair flips |")
    print("|---|---|---|---|---|---|---|---|")
    p = out["physics_only"]
    print(f"| none (physics only) | - | {p['decided']}/{p['n']} | {p['acc_decided']} | {p['wrong']} ({p['wrong_rate_all']}) | - | - | - |")
    for au in auditors:
        k, n = flips(held, au)
        for nc in ("accept", "flag"):
            x = audit(held, au, nc)
            out["auditors"][f"{au} / no-call {nc}"] = dict(x, alone_pair_flips=[k, n])
            tag = " (chosen on tune)" if au == pan_rule else " (post-hoc)" if au.startswith(("S1", "R3")) else ""
            name = au if au.startswith("VLM") else f"PAN {au}"
            print(f"| {name}{tag} | {nc} | {x['decided']}/{x['n']} ({x['decided_pct']}%) | {x['acc_decided']} | {x['wrong']} ({x['wrong_rate_all']}) | "
                  f"{x['errors_caught']}/{x['phys_errors']} | {x['correct_flagged']} | {k}/{n} |")
    (DOCS / "pan-judge-vs-vlm.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
