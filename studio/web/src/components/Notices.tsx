import { useLocation } from "react-router-dom";
import { useRun } from "../lib/run";

export default function Notices() {
  const { run, notice } = useRun();
  const { pathname } = useLocation();
  // the case page says "demo fixture" in its own subtitle, to keep the 1080p view free of bars
  const fixture = run?.summary.fixture && pathname !== "/";
  if (!fixture && !notice) return null;
  return (
    <div style={{ display: "grid", gap: 8, marginTop: 12 }}>
      {fixture && (
        <div className="notice" role="status">
          <b>Demo data.</b>
          <span>The clips are real gate 1 FastPAN2 outputs; the endings, events and verdict numbers are hand-made to show the layout.</span>
        </div>
      )}
      {notice && <div className="notice" role="status">{notice}</div>}
    </div>
  );
}
