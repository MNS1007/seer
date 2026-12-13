import { useRun } from "../lib/run";

/** Re-rolled originals stay hidden unless asked for; the toggle only appears when there are some. */
export default function RerollToggle() {
  const { rerolled, firstRolls, showRerolled, setShowRerolled } = useRun();
  if (!rerolled) return null;
  return (
    <label className="row" style={{ gap: 8, whiteSpace: "nowrap", cursor: "pointer" }} title={firstRolls ? "The witness scored the first rolls shown here. Re-rolls replaced replays that failed hygiene (an extra car, lost tracking)." : "Replays that failed hygiene (an extra car, lost tracking) and were re-rolled"}>
      <input type="checkbox" checked={showRerolled} onChange={(e) => setShowRerolled(e.target.checked)} />
      {firstRolls ? `Show re-rolls (${rerolled})` : `Show re-rolled (${rerolled})`}
    </label>
  );
}
