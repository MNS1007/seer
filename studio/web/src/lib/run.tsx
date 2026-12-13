import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, post } from "./api";
import { replacedBy, rerollOf } from "./clips";
import type { Clip, EngineEvent, RunPayload, RunSummary, Verdict } from "./types";

type Status = "idle" | "live" | "finished" | "error";

interface RunState {
  runs: RunSummary[];
  key: string | null;
  run: RunPayload | null;
  /** Replays in play: re-rolled originals are left out unless showRerolled. */
  clips: Clip[];
  allClips: Clip[];
  rerolled: number;
  /** The witness scored the first rolls (R3 runs): show those, hide the re-rolls. */
  firstRolls: boolean;
  showRerolled: boolean;
  setShowRerolled: (b: boolean) => void;
  events: EngineEvent[];
  verdict: Verdict | null;
  status: Status;
  notice: string;
  prior: number;
  revealed: boolean;
  setPrior: (p: number) => void;
  setRevealed: (b: boolean) => void;
  openRun: (key: string) => Promise<void>;
  refreshRuns: () => Promise<RunSummary[]>;
  replay: (speed: number) => Promise<void>;
  setNotice: (s: string) => void;
}

const Ctx = createContext<RunState | null>(null);

export function useRun() {
  const c = useContext(Ctx);
  if (!c) throw new Error("useRun outside RunProvider");
  return c;
}

const keyOf = (r: RunSummary) => `${r.case_id}/${r.run_id}`;

function urlRun(): string | null {
  return new URLSearchParams(location.search).get("run");
}

export function RunProvider({ children }: { children: ReactNode }) {
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [key, setKey] = useState<string | null>(null);
  const [run, setRun] = useState<RunPayload | null>(null);
  const [clipMap, setClipMap] = useState<Map<string, Clip>>(new Map());
  const [events, setEvents] = useState<EngineEvent[]>([]);
  const [verdict, setVerdict] = useState<Verdict | null>(null);
  const [status, setStatus] = useState<Status>("idle");
  const [notice, setNotice] = useState("");
  const [prior, setPrior] = useState(0.5);
  const [revealed, setRevealed] = useState(false);
  const [showRerolled, setShowRerolled] = useState(false);
  const es = useRef<EventSource | null>(null);

  const refreshRuns = useCallback(async () => {
    const r = await api<RunSummary[]>("/api/runs");
    setRuns((old) => (JSON.stringify(old) === JSON.stringify(r) ? old : r));
    return r;
  }, []);

  const openRun = useCallback(async (k: string) => {
    const [c, r] = k.split("/");
    es.current?.close();
    setKey(k);
    setRevealed(false);
    const d = await api<RunPayload>(`/api/runs/${c}/${r}`);
    setRun(d);
    setClipMap(new Map(d.clips.map((x) => [x.name, x])));
    setEvents(d.events);
    setVerdict(d.verdict);
    setStatus(d.verdict ? "finished" : "live");
    const q = new URLSearchParams(location.search);
    q.set("run", k);
    history.replaceState(history.state, "", `${location.pathname}?${q.toString()}${location.hash}`);

    const src = new EventSource(`/api/runs/${c}/${r}/stream?skip=${d.events.length}`);
    es.current = src;
    src.addEventListener("error", () => setStatus("error"));
    src.addEventListener("event", (m) => {
      const ev = JSON.parse((m as MessageEvent).data);
      setEvents((old) => [...old, ev]);
      setStatus((s) => (s === "finished" ? s : "live"));
    });
    src.addEventListener("clip", (m) => {
      const ci = JSON.parse((m as MessageEvent).data) as Clip;
      setClipMap((old) => new Map(old).set(ci.name, ci));
    });
    src.addEventListener("verdict", (m) => {
      setVerdict(JSON.parse((m as MessageEvent).data));
      setStatus("finished");
      refreshRuns().catch(() => {});
    });
  }, [refreshRuns]);

  // boot: pick the run from ?run=, else the newest real run, else the first
  useEffect(() => {
    refreshRuns()
      .then((r) => {
        const want = urlRun() || (r.find((x) => !x.fixture) && keyOf(r.find((x) => !x.fixture)!)) || (r[0] && keyOf(r[0]));
        if (want) return openRun(want);
        setNotice("No runs yet. Build the demo fixture with: python3 studio/make_fixture.py");
      })
      .catch((e) => { setNotice("Could not load runs: " + e.message); setStatus("error"); });
    const t = setInterval(() => refreshRuns().catch(() => {}), 5000);
    return () => { clearInterval(t); es.current?.close(); };
  }, [openRun, refreshRuns]);

  const replay = useCallback(async (speed: number) => {
    if (!key || !run) return;
    const [c, r] = key.split("/");
    const srcRun = run.run.replay_of ? String(run.run.replay_of).split("/") : [c, r];
    try {
      const res = await post<{ case_id: string; run_id: string }>("/api/replay", { case_id: srcRun[0], run_id: srcRun[1], speed });
      await new Promise((ok) => setTimeout(ok, 300));
      await refreshRuns();
      await openRun(`${res.case_id}/${res.run_id}`);
    } catch (e: any) {
      setNotice("Replay failed: " + e.message);
    }
  }, [key, run, openRun, refreshRuns]);

  const allClips = useMemo(() => [...clipMap.values()], [clipMap]);
  const firstRolls = !!verdict?.corroboration?.witness?.seed_set;
  const hidden = useCallback((c: Clip) => (firstRolls ? !!rerollOf(c) : !!replacedBy(c)), [firstRolls]);
  const rerolled = useMemo(() => allClips.filter(hidden).length, [allClips, hidden]);
  const clips = useMemo(() => (showRerolled ? allClips : allClips.filter((c) => !hidden(c))), [allClips, showRerolled, hidden]);

  const value: RunState = {
    runs, key, run, clips, allClips, rerolled, firstRolls, showRerolled, setShowRerolled, events, verdict, status, notice, prior, revealed,
    setPrior, setRevealed, openRun, refreshRuns, replay, setNotice,
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
