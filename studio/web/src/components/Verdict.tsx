import { useMemo } from "react";
import { useRun } from "../lib/run";
import { pct } from "../lib/api";
import { baseP, beliefTrace, greyBand, isStory, withPrior, type TracePoint } from "../lib/clips";
import { useWidth } from "../lib/hooks";
import { corroborationOf } from "../lib/corroboration";
import CorroborationRows from "./Corroboration";
import s from "./Verdict.module.css";

/** Belief meter: A-certain on the left, B-certain on the right; the needle sits at P(B). */
export function BeliefMeter({ p, interval, band }: { p: number | null; interval?: [number, number] | null; band: [number, number] }) {
  const x = (pa: number) => (1 - pa) * 100;           // position from the left for a P(A)
  const [lo, hi] = band;
  return (
    <div className={s.meterWrap} aria-label={p == null ? "No belief yet" : `Belief: ${pct(p)} story A, ${pct(1 - p)} story B`}>
      <div className={s.ends}>
        <div className={s.end}><span className={s.numeral}>{p == null ? "–" : pct(p)}</span><span className={s.who}><i className="sw A" />Story A</span></div>
        <div className={`${s.end} ${s.endB}`}><span className={s.numeral}>{p == null ? "–" : pct(1 - p)}</span><span className={s.who}>Story B<i className="sw B" /></span></div>
      </div>
      <div className={s.meter}>
        <div className={s.za} style={{ width: `${x(hi)}%` }} />
        <div className={s.band} style={{ left: `${x(hi)}%`, width: `${x(lo) - x(hi)}%` }} />
        <div className={s.zb} style={{ left: `${x(lo)}%` }} />
        {interval && <div className={s.interval} style={{ left: `${x(interval[1])}%`, width: `${(interval[1] - interval[0]) * 100}%` }} />}
        <div className={s.needle} style={{ left: `${x(p ?? 0.5)}%`, opacity: p == null ? 0.3 : 1 }} />
      </div>
      <div className={s.scale}><span>A certain</span><span>can't tell</span><span>B certain</span></div>
    </div>
  );
}

/** Where the needle has been, one row per observed replay, newest at the bottom. */
export function Trace({ pts, band }: { pts: TracePoint[]; band: [number, number] }) {
  const [ref, w] = useWidth<HTMLDivElement>();
  const row = Math.max(14, Math.min(22, Math.floor(150 / Math.max(1, pts.length)))), top = 8, labelW = 44;
  const h = Math.max(1, pts.length) * row + top;
  const plotW = Math.max(0, w - labelW);
  const X = (pa: number) => labelW + (1 - pa) * plotW;
  if (!pts.length) return <div ref={ref} className={s.traceEmpty}>The needle's path appears here as replays are read.</div>;
  return (
    <div ref={ref} className={s.trace}>
      {w > 0 && (
        <svg width={w} height={h + 20} aria-label="Belief after each replay">
          <defs>
            <pattern id="hatch" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
              <line x1="0" y1="0" x2="0" y2="7" stroke="var(--undecided)" strokeWidth="1.5" />
            </pattern>
          </defs>
          <rect x={X(band[1])} y={0} width={X(band[0]) - X(band[1])} height={h} fill="url(#hatch)" />
          <line x1={X(0.5)} x2={X(0.5)} y1={0} y2={h} className={s.grid} />
          <polyline className={s.path} points={pts.map((p, i) => `${X(p.p)},${top + i * row}`).join(" ")} />
          {pts.map((p, i) => (
            <g key={i}>
              <text x={0} y={top + i * row + 5} className={s.tlabel}>{p.label}</text>
              {p.arm === "B"
                ? <rect x={X(p.p) - 5} y={top + i * row - 5} width={10} height={10} transform={`rotate(45 ${X(p.p)} ${top + i * row})`} className={s.ptB} />
                : <rect x={X(p.p) - 5} y={top + i * row - 5} width={10} height={10} className={s.ptA} />}
            </g>
          ))}
          <text x={0} y={h + 16} className={s.tcap}>Needle after each replay</text>
        </svg>
      )}
    </div>
  );
}

export default function VerdictPlate() {
  const { run, clips, events, verdict, prior, setPrior, revealed, setRevealed, status } = useRun();
  const { p: p0 } = useMemo(() => baseP(verdict, events, clips), [verdict, events, clips]);
  const p = withPrior(p0, prior);
  const band = greyBand(verdict);
  const pts = useMemo(() => beliefTrace(events, clips, verdict), [events, clips, verdict]);
  const story = clips.filter((c) => isStory(c.arm));
  const landed = story.filter((c) => c.has_ending).length;
  const total = Math.max(story.length, (run?.run?.params?.K || 0) * 2);
  const cant = !!verdict?.cant_tell;
  const pick = p == null ? null : p >= 0.5 ? "A" : "B";
  const truth: string | undefined = run?.case?.meta?.true_story;
  const corr = useMemo(() => corroborationOf(verdict, events), [verdict, events]);

  let big = "Waiting for replays";
  let sub = "Replays of both stories land here as they finish.";
  if (verdict && cant) { big = "Seer can't tell"; sub = "Neither story lands clearly closer to the real wreck."; }
  else if (verdict && pick) { big = `The wreck supports story ${pick}`; sub = `${pct(Math.max(p!, 1 - p!))} for story ${pick}. Open the evidence page to see why.`; }
  else if (p != null) {
    big = Math.abs(p - 0.5) < 0.1 ? "Too close to call yet" : `Leaning toward story ${pick}`;
    sub = "Not settled. Seer stops when the interval clears the can't-tell band, or says it can't tell.";
  }
  const statusText = verdict
    ? `Finished after ${landed} replay${landed === 1 ? "" : "s"}`
    : status === "error" ? "Lost the live stream" : `${landed} of ${total || "?"} replays read, still running`;

  const arms = verdict?.arms || {};
  const ab = (k: "A" | "B", f: (a: { a: number; n: number; valid: number }) => string) => arms[k] ? f(arms[k]) : "–";
  const judges = Object.entries(verdict?.blind_judges || {});
  const div = verdict?.divergence_p;
  const physics = verdict?.physics_judge?.line || verdict?.physics_judge?.summary
    || (verdict?.physics_judge?.prefilter ? (Object.values(verdict.physics_judge.prefilter).every(Boolean) ? "both stories possible" : "one story ruled out") : null);

  const reveal = (seer: string | null, abstainText: string) => (
    <div className={s.reveal}>
      {!revealed ? (
        <>
          <button className="btn secondary" onClick={() => setRevealed(true)}>Reveal ground truth</button>
          <p>Ask the room to pick A or B first.</p>
        </>
      ) : truth ? (
        <>
          <span className={`chip truth ${s.truthChip}`}><i className="sw truth" />Ground truth: story {truth}</span>
          <p className={s.outcome}>{!verdict ? "Seer is still running." : !seer ? abstainText : seer === truth ? "Seer agreed." : "Seer was wrong."}</p>
          <button className="btn quiet" onClick={() => setRevealed(false)}>Hide</button>
        </>
      ) : (
        <>
          <span className="chip">No ground truth for this case</span>
          <button className="btn quiet" onClick={() => setRevealed(false)}>Hide</button>
        </>
      )}
    </div>
  );

  if (corr) {
    const fin = corr.final === "A" || corr.final === "B" ? corr.final : null;
    const corrStatus = verdict ? `Finished after ${landed} replay${landed === 1 ? "" : "s"}` : statusText;
    return (
      <aside className={s.plate} aria-live="polite">
        <div>
          <div className={s.status}><i className={verdict ? s.done : s.live} aria-hidden="true" />{corrStatus}</div>
          <p className={s.lede}>FastPAN2 replays each driver's story. A physics sim and a VLM check them against the wreck.</p>
        </div>
        <CorroborationRows c={corr} done={!!verdict} />
        {reveal(fin, "Seer referred it to an adjuster.")}
      </aside>
    );
  }

  return (
    <aside className={s.plate} aria-live="polite">
      <div>
        <div className={s.status}><i className={verdict ? s.done : s.live} aria-hidden="true" />{statusText}</div>
        <p className={s.big}>{big}</p>
        <p className={s.sub}>{sub}</p>
      </div>
      {cant && (
        <div className={s.cant}>
          <i aria-hidden="true" />
          <div><b>Why it abstained</b><span>{(verdict?.reasons || [])[0] || "A can't-tell rule triggered."}</span></div>
        </div>
      )}
      <BeliefMeter p={p} interval={prior === 0.5 ? verdict?.interval || null : null} band={band} />
      <dl className="facts">
        <dt>Match the wreck, of readable</dt>
        <dd><i className="sw A" />{ab("A", (a) => `${Math.round(a.a)} of ${a.valid}`)}<span className="soft">/</span><i className="sw B" />{ab("B", (a) => `${Math.round(a.a)} of ${a.valid}`)}</dd>
        <dt>Stories end in different places</dt>
        <dd>{div == null ? (verdict ? "not testable" : "–") : div > 0.1 ? `no, p = ${(+div).toFixed(2)}` : `yes, p = ${(+div).toFixed(2)}`}</dd>
        {physics && (<><dt>Physics check</dt><dd>{physics.replace(/^FIXTURE:\s*/, "")}</dd></>)}
        {judges.length > 0 && (<><dt>Blind judges</dt><dd>{judges.map(([k, j]) => `${k === "gpt" ? "GPT" : k[0].toUpperCase() + k.slice(1)} ${typeof j === "object" ? (j.pick || j.vote || j.answer || "?") : j}`).join(", ")}</dd></>)}
        <dt>Prior on story A</dt>
        <dd className={s.prior}>
          <input type="range" min={5} max={95} value={Math.round(prior * 100)} onChange={(e) => setPrior(+e.target.value / 100)} aria-label="Prior on story A" />
          <span>{Math.round(prior * 100)}%</span>
        </dd>
      </dl>
      {reveal(cant ? null : pick, "Seer abstained.")}
    </aside>
  );
}
