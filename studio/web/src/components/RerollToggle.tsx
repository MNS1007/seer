import { useRun } from "../lib/run";

/** Re-rolled originals stay hidden unless asked for; the toggle only appears when there are some. */
export default function RerollToggle() {
  const { rerolled, showRerolled, setShowRerolled } = useRun();
  if (!rerolled) return null;
  return (
    <label className="row" style={{ gap: 8, whiteSpace: "nowrap", cursor: "pointer" }} title="Replays that failed hygiene (an extra car, lost tracking) and were re-rolled">
      <input type="checkbox" checked={showRerolled} onChange={(e) => setShowRerolled(e.target.checked)} />
      Show re-rolled ({rerolled})
    </label>
  );
}
