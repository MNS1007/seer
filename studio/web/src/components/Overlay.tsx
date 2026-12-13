import { useEffect, useMemo, useState } from "react";
import { useRun } from "../lib/run";
import { armClips, tagOf, validity } from "../lib/clips";
import s from "./Overlay.module.css";

/** The real wreck under a replay's last frame, split by a draggable seam. */
export default function Overlay() {
  const { run, clips } = useRun();
  const options = useMemo(() => [...armClips(clips, "A"), ...armClips(clips, "B"), ...clips.filter((c) => c.arm !== "A" && c.arm !== "B")].filter((c) => c.last_frame), [clips]);
  const [name, setName] = useState<string>("");
  const [seam, setSeam] = useState(50);
  useEffect(() => {
    if (!options.some((c) => c.name === name)) {
      const best = options.find((c) => validity(c).kind === "match") || options.find((c) => validity(c).kind === "valid") || options[0];
      setName(best?.name || "");
    }
  }, [options, name]);
  const ci = options.find((c) => c.name === name);
  const after = run?.case?.aftermath;
  return (
    <div className={s.wrap}>
      <label className="field inline"><span>Replay</span>
        <select value={name} onChange={(e) => setName(e.target.value)}>
          {options.map((c) => <option key={c.name} value={c.name}>{tagOf(c, clips)}, {validity(c).label}</option>)}
        </select>
      </label>
      <div className={s.stack}>
        {after ? <img src={after} alt="Real wreck" /> : <div className="empty">No real aftermath for this case</div>}
        {ci?.last_frame && <img className={s.top} src={ci.last_frame} alt="Replay last frame" style={{ clipPath: `inset(0 0 0 ${seam}%)` }} />}
        <span className={s.seam} style={{ left: `${seam}%` }} aria-hidden="true" />
        <input className={s.range} type="range" min={0} max={100} value={seam} onChange={(e) => setSeam(+e.target.value)} aria-label="Move the seam between the real wreck and the replay" />
      </div>
      <div className={s.ends}><span><i className="sw truth" /> Real wreck</span><span>{ci ? tagOf(ci, clips) : "Replay"} last frame</span></div>
    </div>
  );
}
