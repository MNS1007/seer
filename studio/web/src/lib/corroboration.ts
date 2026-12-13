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

export function witnessRead(w: Corroboration["witness"]): { pick: Side | null; text: string } | null {
  if (!w) return null;
  const a = w.votes_A ?? 0, b = w.votes_B ?? 0, n = a + b;
  const pick = side(w.pick_or_none);
  if (!n) return { pick: null, text: "No readable replays" };
  if (!pick) return { pick: null, text: `No clear lean, ${a} to ${b}` };
  return { pick, text: `Favours story ${pick}, ${pick === "A" ? a : b} of ${n}` };
}

export const pickOf = side;
