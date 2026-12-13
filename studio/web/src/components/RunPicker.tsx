import { useRun } from "../lib/run";

export default function RunPicker() {
  const { runs, key, openRun } = useRun();
  const label = (r: (typeof runs)[number]) =>
    `${r.fixture ? "Demo: " : ""}${r.replay_of ? "replay of " : ""}${r.case_id.replace(/_/g, " ")}, ${r.run_id}${!r.has_verdict ? " (running)" : r.final === "refer" ? " (refer)" : r.final ? ` (Seer: story ${r.final})` : ""}`;
  return (
    <select value={key || ""} onChange={(e) => openRun(e.target.value)} aria-label="Run" style={{ maxWidth: 300 }}>
      {!key && <option value="">Pick a run</option>}
      {runs.map((r) => <option key={`${r.case_id}/${r.run_id}`} value={`${r.case_id}/${r.run_id}`}>{label(r)}</option>)}
    </select>
  );
}
