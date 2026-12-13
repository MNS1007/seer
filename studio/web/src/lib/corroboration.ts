import type { Corroboration, EngineEvent, Side, Verdict } from "./types";

const side = (x: any): Side | null => (x === "A" || x === "B" ? x : null);

/**
 * The corroboration rows, from verdict.json when it has them, otherwise from the
 * corroborate_* events of a run that is still going. Null for runs from before corroboration.
 */
export function corroborationOf(verdict: Verdict | null, events: EngineEvent[]): Corroboration | null {
  if (verdict?.corroboration) return verdict.corroboration;
  const last = (stage: string) => [...events].reverse().find((e) => e.stage === stage)?.output;
  const physics = last("corroborate_physics"), vlm = last("corroborate_vlm"), fin = last("verdict");
  if (!physics && !vlm && !fin) return null;
  return { physics: physics || null, vlm: vlm || null, witness: fin?.witness || null, final: fin?.final ?? null, rule: fin?.rule ?? null };
}

const m = (x: number) => `${x.toFixed(1)} m`;

export function witnessRead(w: Corroboration["witness"]): { pick: Side | null; text: string; detail?: string; tip?: string } | null {
  if (!w) return null;
  // R3 witness: median distance from each story's replay endings to the real wreck.
  const d = w.median_D, nv = w.n_valid || {};
  if (d && d.A != null && d.B != null) {
    const pick = side(w.pick_or_none);
    const tip = [w.perm_p != null ? `Permutation test p = ${w.perm_p}` : "", w.seed_set || ""].filter(Boolean).join(". ");
    if (!pick) return { pick: null, text: "No clear lean", detail: `Story A replays end ${m(d.A)} from the wreck, story B ${m(d.B)} (${nv.A ?? "?"} and ${nv.B ?? "?"} replays).`, tip };
    const o: Side = pick === "A" ? "B" : "A";
    return { pick, text: `Replays favour story ${pick}`, detail: `They end ${m(d[pick]!)} from the wreck vs ${m(d[o]!)} for story ${o} (${nv[pick] ?? "?"} and ${nv[o] ?? "?"} replays).`, tip };
  }
  const a = w.votes_A ?? 0, b = w.votes_B ?? 0, n = a + b;
  const pick = side(w.pick_or_none);
  if (!n) return { pick: null, text: "No readable replays" };
  if (!pick) return { pick: null, text: `No clear lean, ${a} to ${b}` };
  return { pick, text: `Favours story ${pick}, ${pick === "A" ? a : b} of ${n}` };
}

export const pickOf = side;
