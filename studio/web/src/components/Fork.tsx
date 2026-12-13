import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useNavigate, useLocation } from "react-router-dom";
import { useRun } from "../lib/run";
import { hygieneNotes, armClips, carName, isStory, tagOf } from "../lib/clips";
import { useInspector } from "./Inspector";
import RerollToggle from "./RerollToggle";
import Tile from "./Tile";
import { zoom } from "./Lightbox";
import s from "./Fork.module.css";

/** One start frame in the middle, story A's replays fanning left, story B's fanning right. */
export default function Fork() {
  const { run, clips, allClips } = useRun();
  const { open } = useInspector();
  const why = (n: string) => hygieneNotes(allClips.find((c) => c.name === n) || ({} as any));
  const nav = useNavigate();
  const { search } = useLocation();
  const root = useRef<HTMLDivElement>(null);
  const startRef = useRef<HTMLButtonElement>(null);
  const [fan, setFan] = useState<{ d: string; arm: string }[]>([]);
  const [playing, setPlaying] = useState(true);
  const [t, setT] = useState(0);
  const [scrub, setScrub] = useState(0);

  const cs = run?.case;
  const story = run?.story_json || {};
  const teller = (arm: "A" | "B") => {
    const who = story[arm]?.teller || arm;
    return `Story ${arm}, the ${carName(cs, who)}'s driver`;
  };

  const drawFan = useCallback(() => {
    const el = root.current, st = startRef.current;
    if (!el || !st) return;
    const fr = el.getBoundingClientRect(), sr = st.getBoundingClientRect();
    const y0 = sr.top + sr.height / 2 - fr.top;
    const out: { d: string; arm: string }[] = [];
    for (const arm of ["A", "B"]) {
      const tiles = [...el.querySelectorAll<HTMLElement>(`[data-lane="${arm}"] [data-clip]`)];
      const rows = new Map<number, DOMRect[]>();
      tiles.forEach((tl) => { const r = tl.getBoundingClientRect(); const k = Math.round(r.top); rows.set(k, [...(rows.get(k) || []), r]); });
      const x0 = (arm === "A" ? sr.left : sr.right) - fr.left;
      for (const rs of rows.values()) {
        const inner = arm === "A" ? Math.max(...rs.map((r) => r.right)) : Math.min(...rs.map((r) => r.left));
        const x1 = inner - fr.left, y1 = rs[0].top + rs[0].height / 2 - fr.top, mx = (x0 + x1) / 2;
        out.push({ arm, d: `M${x0} ${y0} C${mx} ${y0} ${mx} ${y1} ${x1} ${y1}` });
      }
    }
    setFan(out);
  }, []);

  useLayoutEffect(() => {
    drawFan();
    const ro = new ResizeObserver(drawFan);
    if (root.current) ro.observe(root.current);
    return () => ro.disconnect();
  }, [drawFan, clips.length, run]);

  // one clock for every clip on the fork
  useEffect(() => {
    if (!playing) return;
    const id = setInterval(() => {
      const v = root.current?.parentElement?.querySelector("video");
      if (v && v.duration) { setT(v.currentTime); setScrub(Math.round((v.currentTime / v.duration) * 1000)); }
    }, 200);
    return () => clearInterval(id);
  }, [playing]);
  const videos = () => [...(root.current?.parentElement?.querySelectorAll("video") || [])];
  const togglePlay = () => {
    const next = !playing;
    setPlaying(next);
    videos().forEach((v) => { if (next) { v.currentTime = 0; v.play().catch(() => {}); } else v.pause(); });
  };
  const seek = (f: number) => {
    setPlaying(false); setScrub(Math.round(f * 1000));
    let tt = 0;
    videos().forEach((v) => { v.pause(); if (v.duration) { v.currentTime = Math.max(0, Math.min(v.duration - 0.05, f * v.duration)); tt = v.currentTime; } });
    setT(tt);
  };

  const lane = (arm: "A" | "B") => {
    const list = armClips(clips, arm);
    return (
      <div className={`${s.lane} ${s[arm]}`} data-lane={arm}>
        <div className={s.statement}>
          <h3>{arm === "B" ? <>{teller(arm)}<i className="sw B" /></> : <><i className="sw A" />{teller(arm)}</>}</h3>
          <p>{run?.stories?.[arm] ? `“${run.stories[arm]!.trim()}”` : "No statement recorded."}</p>
        </div>
        <div className={s.seeds} data-n={list.length > 4 ? "many" : "few"}>
          {list.length === 0 && <div className={s.waiting}>Replays of this story land here</div>}
          {list.map((c) => <Tile whyRerolled={why} key={c.name} clip={c} tag={tagOf(c, clips)} playing={playing} onOpen={open} />)}
        </div>
      </div>
    );
  };

  const controls = clips.filter((c) => !isStory(c.arm)).sort((a, b) => a.arm.localeCompare(b.arm) || (a.seed ?? 0) - (b.seed ?? 0));

  return (
    <div className={s.wrap}>
      <section className={s.fork} ref={root} aria-label="Each story replayed from the same start frame">
        <svg className={s.fan} aria-hidden="true">
          {fan.map((f, i) => <path key={i} d={f.d} className={f.arm === "A" ? s.fanA : s.fanB} />)}
        </svg>
        {lane("A")}
        <div className={s.spine}>
          <figure className="frame">
            <figcaption>Start frame <span>sent to every replay</span></figcaption>
            <button className="img" ref={startRef} onClick={() => zoom({ src: run?.start_frame?.url || cs?.pre_crash || "", title: "Start frame", note: "sent to every replay" })} title="Click to enlarge">
              {run?.start_frame?.url || cs?.pre_crash ? <img src={run?.start_frame?.url || cs?.pre_crash || ""} alt="Start frame sent to FastPAN2" onLoad={drawFan} /> : null}
            </button>
          </figure>
          <figure className="frame truth">
            <figcaption><i className="sw truth" />Real wreck <span>where the cars stopped</span></figcaption>
            <button className="img" onClick={() => cs?.aftermath && zoom({ src: cs.aftermath, title: "Real wreck", note: "where the cars stopped", truth: true })} title="Click to enlarge">
              {cs?.aftermath ? <img src={cs.aftermath} alt="Real aftermath" /> : null}
            </button>
          </figure>
        </div>
        {lane("B")}
      </section>
      <div className={s.foot}>
        {controls.length > 0 && (
          <div className={s.controls}>
            <span className={s.ctlLabel}>Controls<small>no story, to check the model isn't guessing</small></span>
            <div className={s.ctlTiles}>
              {controls.map((c) => <div key={c.name} className={s.ctlTile}><Tile whyRerolled={why} clip={c} tag={tagOf(c, clips)} playing={playing} onOpen={open} size="control" /></div>)}
            </div>
          </div>
        )}
        <RerollToggle />
        <div className={s.scrub}>
          <button className="btn quiet" onClick={togglePlay}>{playing ? "Pause all" : "Play all"}</button>
          <input type="range" min={0} max={1000} value={scrub} onChange={(e) => seek(+e.target.value / 1000)} aria-label="Scrub every clip" />
          <span className={s.time}>{t.toFixed(1)} s</span>
          <button className="btn quiet" onClick={() => seek(1)}>Last frames</button>
        </div>
      </div>
    </div>
  );
}
