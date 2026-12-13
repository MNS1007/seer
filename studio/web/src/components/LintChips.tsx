import type { Lint } from "../lib/types";

/** Caption checks: pass is ink, fail is wine with the offending words named. */
export default function LintChips({ lint, raw = true }: { lint: Lint; raw?: boolean }) {
  return (
    <div className="row" style={{ gap: 6, margin: "8px 0" }}>
      {raw && <span className={`chip ${lint.json_ok ? "ok" : "bad"}`}>{lint.json_ok ? "valid JSON" : "not JSON"}</span>}
      {raw && <span className={`chip ${lint.keys_ok ? "ok" : "bad"}`}>{lint.keys_ok ? "7 keys" : `missing ${lint.missing_keys.join(", ")}`}</span>}
      <span className={`chip ${lint.banned_ok ? "ok" : "bad"}`}>{lint.banned_ok ? "no outcome words" : `outcome words: ${lint.banned_words.join(", ")}`}</span>
      <span className="chip">about {lint.tokens_est} tokens</span>
    </div>
  );
}
