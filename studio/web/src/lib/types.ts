// Shapes of the studio/server.py payloads. Loose on purpose: the engine contract tolerates
// missing fields, so everything optional is optional here too.

export type Arm = "A" | "B" | "neutral" | "wishful" | string;

export interface Pose { x: number; y: number; yaw?: number | null }

export interface Ending {
  valid: boolean | null;
  flag: string;
  rest: Partial<Record<"A" | "B", Pose>>;
  match: number | boolean | null;
  D?: number | null;
  raw?: Record<string, any>;
}

export interface Clip {
  id: string;
  case_id: string;
  run_id: string;
  name: string;
  arm: Arm;
  seed: number | null;
  video?: string | null;
  last_frame?: string | null;
  ready: boolean;
  has_ending: boolean;
  ending: Ending;
  spec?: Record<string, any>;
  result?: Record<string, any>;
  fixture?: boolean;
}

export interface EngineEvent {
  t?: number;
  stage?: string;
  model?: string | null;
  summary?: string;
  input?: any;
  output?: any;
  latency_s?: number | null;
  cost_usd?: number | null;
}

export interface ArmStats { a: number; n: number; valid: number }

export type Side = "A" | "B";

/** Engine v1: the witness (FastPAN2) is corroborated by a physics sim and a VLM. */
export interface Corroboration {
  physics?: { P_A?: number | null; log10_LR?: number | null; pick?: Side | null; accepted?: { A?: number; B?: number }; n_per_story?: number } | null;
  vlm?: { pick?: Side | null; confidence?: number | null; reasoning?: string | null; model?: string | null } | null;
  witness?: { votes_A?: number; votes_B?: number; pick_or_none?: Side | null; agrees_with_final?: boolean | null;
    seed_set?: string; median_D?: { A?: number | null; B?: number | null }; n_valid?: { A?: number; B?: number }; perm_p?: number | null } | null;
  final?: Side | "refer" | null;
  rule?: string | null;
}

export interface Verdict {
  corroboration?: Corroboration | null;
  P_A?: number;
  interval?: [number, number];
  cant_tell?: boolean;
  reasons?: string[];
  arms?: Record<string, ArmStats>;
  divergence_p?: number | null;
  physics_judge?: Record<string, any>;
  blind_judges?: Record<string, any>;
  pick?: string | null;
  fixture?: boolean;
  params?: Record<string, any>;
  [k: string]: any;
}

export interface RunSummary {
  case_id: string;
  run_id: string;
  fixture: boolean;
  label: string | null;
  replay_of: string | null;
  clips: number;
  has_verdict: boolean;
  P_A: number | null;
  cant_tell: boolean | null;
  /** Corroborated verdict: "A", "B" or "refer"; absent on runs from before corroboration. */
  final?: string | null;
  mtime: number;
}

export interface Crop { x: number; y: number; w: number; h: number; src_w: number; src_h: number; exact: boolean }

export interface StartFrame {
  path?: string;
  url?: string;
  sha256?: string;
  sha256_now?: string;
  sha_ok?: boolean | null;
  file_id?: string;
  made_by?: string | null;
  crop?: Crop;
}

export interface CaseInfo {
  case_id?: string;
  meta?: Record<string, any>;
  truth?: Record<string, any>;
  aftermath?: string | null;
  pre_crash?: string | null;
  clip?: string | null;
  false_aftermath?: string | null;
  note?: string | null;
  [k: string]: any;
}

export interface RunPayload {
  summary: RunSummary;
  run: Record<string, any>;
  verdict: Verdict | null;
  events: EngineEvent[];
  clips: Clip[];
  case: CaseInfo | null;
  stories: Partial<Record<"A" | "B", string>>;
  story_json: Record<string, any>;
  captions: Record<string, string>;
  start_frame: StartFrame;
}

export interface Lint {
  json_ok: boolean;
  keys_ok: boolean;
  missing_keys: string[];
  banned_ok: boolean;
  banned_words: string[];
  tokens_est: number;
}
