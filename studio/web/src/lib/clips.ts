import type { CaseInfo, Clip, EngineEvent, Verdict } from "./types";

export type Validity = "pending" | "observing" | "valid" | "match" | "warn" | "bad";

const WARN: Record<string, string> = {
  not_at_rest: "still moving",
  still_moving: "still moving",
  moving: "still moving",
  no_contact: "no contact",
};
const OK = new Set(["valid", "scorable", "ok"]);

/** One wording and one class per clip state, used by tiles, cards, the atlas and the inspector. */
export function validity(ci: Clip): { kind: Validity; label: string } {
  if (!ci.ready) return { kind: "pending", label: "rendering" };
  if (!ci.has_ending) return { kind: "observing", label: "reading ending" };
  const e = ci.ending || ({} as Clip["ending"]);
  const flag = (e.flag || "").toLowerCase();
  if (WARN[flag]) return { kind: "warn", label: WARN[flag] };
  if (OK.has(flag) || (e.valid && !flag.includes("invalid"))) {
    return isMatch(ci) ? { kind: "match", label: "matches wreck" } : { kind: "valid", label: "valid" };
  }
  const h = hygieneNotes(ci);
  if (h.length) return { kind: "bad", label: hygieneShort(h[0]) };
  return { kind: "bad", label: invalidReason(ci) };
}

export function isMatch(ci: Clip) {
  const m = ci.ending?.match;
  return m === true || (typeof m === "number" && m >= 0.5);
}

function invalidReason(ci: Clip): string {
  const raw = ci.ending?.raw || {};
  const f = raw.flags || {};
  if (f.missing_A || f.missing_B) return "car vanished";
  if (f.duplicated_A || f.duplicated_B) return "car duplicated";
  if (f.camera_drift) return "camera moved";
  const flag = (ci.ending?.flag || "").toLowerCase();
  if (/guard|block|moderat/.test(flag)) return "blocked";
  if (!flag || flag === "invalid" || flag === "unknown") return "unreadable";
  return flag.replace(/_/g, " ");
}

export const isStory = (arm: string) => arm === "A" || arm === "B";

/** One story's replays in slot order: a re-roll sits where the replay it replaced sat. */
export function armClips(clips: Clip[], arm: string) {
  const slot = (c: Clip) => seedOfName(rerollOf(c) || c.name);
  return clips.filter((c) => c.arm === arm).sort((a, b) => slot(a) - slot(b) || (a.seed ?? 0) - (b.seed ?? 0));
}

// ------------------------------------------------------------------ re-rolls
// The engine re-rolls a replay that fails hygiene (extra car, tracker lost). The original's
// ending.json gets replaced_by, the new one reroll_of; both keep their own hygiene notes.
const raw = (c: Clip): Record<string, any> => (c.ending?.raw as any) || {};
export const replacedBy = (c: Clip): string | null => raw(c).replaced_by || null;
export const rerollOf = (c: Clip): string | null => raw(c).reroll_of || null;
export function hygieneNotes(c: Clip): string[] {
  const h = raw(c).hygiene;
  return Array.isArray(h) ? h.filter(Boolean).map(String) : typeof h === "string" && h ? [h] : [];
}
/** "extra vehicle: A white car ..." -> "extra car"; "tracker: invalid" -> "tracker lost". */
export function hygieneShort(note: string | undefined): string {
  const head = (note || "").split(":")[0].trim().toLowerCase();
  if (head.startsWith("extra vehicle")) return "extra car";
  if (head.startsWith("tracker")) return "tracker lost";
  return head || "failed a check";
}
/** The slot a replay fills: the first clip of its re-roll chain. */
const slotName = (c: Clip) => rerollOf(c) || c.name;
const seedOfName = (n: string) => +(n.match(/_s(\d+)$/)?.[1] ?? 0);

/** "A1" … "A6" by slot within a story (a re-roll keeps its slot's tag); controls are named in words. */
export function tagOf(ci: Clip, all: Clip[]): string {
  const slots = [...new Set(all.filter((c) => c.arm === ci.arm).map(slotName))].sort((a, b) => seedOfName(a) - seedOfName(b));
  const i = slots.indexOf(slotName(ci));
  const old = replacedBy(ci) ? ", replaced" : "";
  if (!isStory(ci.arm)) {
    const n = slots.length > 1 ? ` ${i + 1}` : "";
    return `${ci.arm[0].toUpperCase()}${ci.arm.slice(1)}${n}${old}`;
  }
  return `${ci.arm}${i + 1}${old}`;
}

/** Name cars by paint, never "car A". */
export function carName(cs: CaseInfo | null | undefined, car: "A" | "B"): string {
  const col = cs?.meta?.cars?.[car]?.colour;
  return col ? `${col} car` : car === "A" ? "first car" : "second car";
}

export function caseTitle(cs: CaseInfo | null | undefined, caseId: string): string {
  const m = cs?.meta || {};
  const kind: Record<string, string> = {
    leftturn: "Left turn across traffic",
    left_turn: "Left turn across traffic",
    tbone: "Side-street T-bone",
    rearend: "Rear-end",
    rear_end: "Rear-end",
    headon: "Head-on",
    head_on: "Head-on",
  };
  if (m.crash_type) {
    const raw = String(m.crash_type).replace(/_/g, " ");
    const k = kind[m.crash_type] || raw[0].toUpperCase() + raw.slice(1);
    return m.junction ? `${k} at junction ${m.junction}` : k;
  }
  return caseId.replace(/_/g, " ");
}

// ------------------------------------------------------------------ belief

export const jeffreys = (a: number, n: number) => (a + 0.5) / (n + 1);

export function withPrior(p: number | null, prior: number) {
  if (p == null) return null;
  return (prior * p) / (prior * p + (1 - prior) * (1 - p));
}

function liveP(clips: Clip[]): number | null {
  const c: Record<string, [number, number]> = { A: [0, 0], B: [0, 0] };
  for (const ci of clips) {
    if (!(ci.arm in c) || !ci.has_ending || ci.ending.valid === false || ci.ending.match == null) continue;
    c[ci.arm][0] += +ci.ending.match;
    c[ci.arm][1] += 1;
  }
  if (c.A[1] + c.B[1] === 0) return null;
  const pa = jeffreys(...c.A), pb = jeffreys(...c.B);
  return pa / (pa + pb);
}

/** P(A) at a 50/50 prior: verdict, else the latest engine-reported P_A, else a live count. */
export function baseP(verdict: Verdict | null, events: EngineEvent[], clips: Clip[]): { p: number | null; src: string } {
  if (verdict?.P_A != null) return { p: verdict.P_A, src: "verdict" };
  for (let i = events.length - 1; i >= 0; i--) {
    const o = events[i].output;
    if (o && typeof o === "object" && o.P_A != null) return { p: o.P_A, src: "engine" };
  }
  const p = liveP(clips);
  return { p, src: p == null ? "none" : "live count" };
}

export interface TracePoint { p: number; label: string; arm: string }

const CLIP_RE = /^(?:FIXTURE\s*·\s*)?([A-Za-z]+_s-?\d+)\s*:/;

/** Where the needle has been: one point per observed clip, in the order the engine saw them. */
export function beliefTrace(events: EngineEvent[], clips: Clip[], verdict: Verdict | null): TracePoint[] {
  const byName = new Map(clips.map((c) => [c.name, c]));
  const seen: Clip[] = [];
  const pts: TracePoint[] = [];
  for (const ev of events) {
    const st = (ev.stage || "").toLowerCase();
    if (st.startsWith("observe")) {
      const m = (ev.summary || "").match(CLIP_RE);
      const ci = m && byName.get(m[1]);
      if (!ci || !isStory(ci.arm) || seen.includes(ci)) continue;
      seen.push(ci);
      const p = liveP(seen);
      pts.push({ p: p ?? 0.5, label: tagOf(ci, clips), arm: ci.arm });
    } else if (ev.output && typeof ev.output === "object" && typeof ev.output.P_A === "number" && pts.length) {
      pts[pts.length - 1].p = ev.output.P_A;
    }
  }
  if (verdict?.P_A != null && pts.length) pts[pts.length - 1].p = verdict.P_A;
  return pts;
}

/** The engine's abstain band on P(A); the judge's grey zone defaults to 0.1–0.9. */
export function greyBand(verdict: Verdict | null): [number, number] {
  const g = verdict?.params?.grey_zone || verdict?.params?.grey;
  if (Array.isArray(g) && g.length === 2) return [+g[0], +g[1]];
  return [0.1, 0.9];
}

// ------------------------------------------------------------------ timeline steps

export const STEPS: { key: string; name: string; stages: string[]; plain: string }[] = [
  { key: "intake", name: "Intake", stages: ["load", "intake"], plain: "Read both statements" },
  { key: "prefilter", name: "Plausibility", stages: ["prefilter", "physics"], plain: "Could each story happen at all (a quick rule check, not the physics sim)" },
  { key: "scene", name: "Scene", stages: ["scene", "observe_aftermath"], plain: "Start frame and the real wreck" },
  { key: "director", name: "Director", stages: ["director"], plain: "Write one caption per story" },
  { key: "simulate", name: "Simulate", stages: ["simulate", "simulate_submit", "simulate_done"], plain: "Replay each story in FastPAN2" },
  { key: "observe", name: "Observe", stages: ["observe"], plain: "Read where the cars ended up" },
  { key: "hygiene", name: "Hygiene", stages: ["hygiene", "reroll"], plain: "Throw out replays with extra cars or lost tracking, and re-roll them" },
  { key: "judge", name: "Judge", stages: ["judge", "probe"], plain: "Score the endings against the wreck" },
  { key: "corroborate", name: "Corroborate", stages: ["corroborate_physics", "corroborate_vlm", "verdict"], plain: "Check with a physics sim and a VLM" },
  { key: "report", name: "Report", stages: ["report"], plain: "Write the verdict" },
];

export function stepOf(stage: string | undefined): string {
  const s = (stage || "").toLowerCase();
  for (const st of STEPS) if (st.stages.includes(s)) return st.key;
  for (const st of STEPS) if (s.startsWith(st.key)) return st.key;
  return "judge";
}

export const stripFixture = (s: string | undefined) => (s || "").replace(/^FIXTURE\s*·\s*/, "");
