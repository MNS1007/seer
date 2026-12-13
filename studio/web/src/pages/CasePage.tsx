import { useState } from "react";
import { useRun } from "../lib/run";
import { caseTitle } from "../lib/clips";
import Fork from "../components/Fork";
import FocusFork from "../components/FocusFork";
import VerdictPlate from "../components/Verdict";
import RunPicker from "../components/RunPicker";
import WhatIf from "../components/WhatIf";
import Lightbox from "../components/Lightbox";
import s from "./CasePage.module.css";

export default function CasePage() {
  const { run, runs, key, openRun, replay } = useRun();
  const [speed, setSpeed] = useState(2);
  const [view, setViewState] = useState<"focus" | "all">(() => (localStorage.getItem("seer.caseView") === "all" ? "all" : "focus"));
  const setView = (v: "focus" | "all") => { setViewState(v); localStorage.setItem("seer.caseView", v); };
  // The same pair (start frame, statements) with the other wreck: case ids differ only in _tx / _ty.
  const caseId = run?.summary.case_id || "";
  const wreck = /_tx$/.test(caseId) ? "x" : /_ty$/.test(caseId) ? "y" : null;
  const twinCase = wreck ? caseId.replace(/_t[xy]$/, wreck === "x" ? "_ty" : "_tx") : null;
  const twin = twinCase ? [...runs].filter((r) => r.case_id === twinCase && !r.replay_of)
    .sort((a, b) => +(b.run_id === run?.summary.run_id) - +(a.run_id === run?.summary.run_id) || b.mtime - a.mtime)[0] : undefined;
  const goWreck = (w: "x" | "y") => { if (twin && w !== wreck) openRun(`${twin.case_id}/${twin.run_id}`); };
  const cs = run?.case;
  const m = cs?.meta || {};
  const sub = [
    run?.summary.fixture ? "Demo fixture" : m.split === "dev" || m.split === "test" ? "Held-out CARLA case" : "CARLA case",
    m.map ? `in ${String(m.map).replace(/_Opt$/, "")}` : null,
  ].filter(Boolean).join(" ") + (run?.summary.fixture
    ? ". Real gate 1 clips; endings and numbers are hand-made to show the layout."
    : ". Two drivers, one wreck, no dashcam.");
  return (
    <div className={s.page}>
      <div className={s.bar}>
        <div>
          <h1 className="h2">{run ? caseTitle(cs, run.summary.case_id) : "No run loaded"}</h1>
          <p className="soft">{run ? sub : "Pick a run to start."}</p>
        </div>
        <div className={s.actions}>
          <WhatIf /><Lightbox />
          {wreck && twin && (
            <div className={s.wreck}>
              <span>Change the wreck</span>
              <div className={s.views} role="tablist" aria-label="Change the wreck">
                <button role="tab" aria-selected={wreck === "x"} onClick={() => goWreck("x")}>Wreck 1</button>
                <button role="tab" aria-selected={wreck === "y"} onClick={() => goWreck("y")}>Wreck 2</button>
              </div>
            </div>
          )}
          <div className={s.views} role="tablist" aria-label="Replay layout">
            <button role="tab" aria-selected={view === "focus"} onClick={() => setView("focus")}>Focus</button>
            <button role="tab" aria-selected={view === "all"} onClick={() => setView("all")}>All replays</button>
          </div>
          <RunPicker />
          <select value={speed} onChange={(e) => setSpeed(+e.target.value)} aria-label="Replay speed" className={s.speed}>
            {[1, 2, 4, 10].map((v) => <option key={v} value={v}>{v}x speed</option>)}
          </select>
          <button className="btn primary" disabled={!key} onClick={() => replay(speed)} title="Play this run back with its original timing. No Reactor calls.">Replay this run</button>
        </div>
      </div>
      <div className={s.grid}>
        {view === "focus" ? <FocusFork /> : <Fork />}
        <VerdictPlate />
      </div>
    </div>
  );
}
