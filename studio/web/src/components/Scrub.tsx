import { useEffect, useState, type RefObject } from "react";
import s from "./Scrub.module.css";

/** One clock for every video inside `scope`: play/pause all, scrub all, jump to last frames. */
export default function Scrub({ scope, playing, setPlaying }: { scope: RefObject<HTMLElement>; playing: boolean; setPlaying: (b: boolean) => void }) {
  const [t, setT] = useState(0);
  const [pos, setPos] = useState(0);
  const videos = () => [...(scope.current?.querySelectorAll("video") || [])];
  useEffect(() => {
    if (!playing) return;
    const id = setInterval(() => {
      const v = videos().find((x) => x.duration);
      if (v) { setT(v.currentTime); setPos(Math.round((v.currentTime / v.duration) * 1000)); }
    }, 200);
    return () => clearInterval(id);
  });
  const toggle = () => {
    const next = !playing;
    setPlaying(next);
    videos().forEach((v) => { if (next) { v.currentTime = 0; v.play().catch(() => {}); } else v.pause(); });
  };
  const seek = (f: number) => {
    setPlaying(false); setPos(Math.round(f * 1000));
    let tt = 0;
    videos().forEach((v) => { v.pause(); if (v.duration) { v.currentTime = Math.max(0, Math.min(v.duration - 0.05, f * v.duration)); tt = v.currentTime; } });
    setT(tt);
  };
  return (
    <div className={s.scrub}>
      <button className="btn quiet" onClick={toggle}>{playing ? "Pause all" : "Play all"}</button>
      <input type="range" min={0} max={1000} value={pos} onChange={(e) => seek(+e.target.value / 1000)} aria-label="Scrub every clip" />
      <span className={s.time}>{t.toFixed(1)} s</span>
      <button className="btn quiet" onClick={() => seek(1)}>Last frames</button>
    </div>
  );
}
