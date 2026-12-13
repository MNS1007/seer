import { useRun } from "../lib/run";
import { caseTitle, carName } from "../lib/clips";
import RestMap, { useRestStats } from "../components/RestMap";
import Overlay from "../components/Overlay";
import { Trace } from "../components/Verdict";
import { beliefTrace, greyBand } from "../lib/clips";
import { useMemo } from "react";
import s from "./EvidencePage.module.css";

export default function EvidencePage() {
  const { run, verdict, revealed, setRevealed, events, clips } = useRun();
  const pts = useMemo(() => beliefTrace(events, clips, verdict), [events, clips, verdict]);
  const { miss, tol } = useRestStats();
  const cs = run?.case || {};
  const t = cs.truth || {}, m = cs.meta || {};
  const f = (v: number | null | undefined) => (v == null ? "–" : `${v.toFixed(1)} m`);
  return (
    <div className={s.page}>
      <header className={s.head}>
        <h1 className="h2">Evidence</h1>
        <p className="soft">{run ? caseTitle(cs, run.summary.case_id) : ""}. Where each replay left the cars, against where the real cars stopped.</p>
      </header>

      <div className={s.top}>
        <section>
          <div className="panel-h"><h2>Where the cars stopped</h2><p>Top-down, in metres. One mark per car per replay.</p></div>
          <div className={s.mapRow}>
            <RestMap height={500} />
            <div className={s.readout}>
              <div className={s.row}><i className="sw A" /><span>Story A, median miss</span><b>{f(miss.A)}</b></div>
              <div className={s.row}><i className="sw B" /><span>Story B, median miss</span><b>{f(miss.B)}</b></div>
              <div className={s.row}><i className="sw truth" /><span>Position tolerance</span><b>{f(tol)}</b></div>
              <div className={s.legend}>
                <span><svg width="14" height="14"><circle cx="7" cy="7" r="5.5" fill="none" stroke="currentColor" strokeWidth="1.5" /></svg>{carName(cs, "A")}</span>
                <span><svg width="14" height="14"><polygon points="7,1.5 13,12 1,12" fill="none" stroke="currentColor" strokeWidth="1.5" /></svg>{carName(cs, "B")}</span>
                <span><svg width="14" height="14"><circle cx="7" cy="7" r="5" fill="none" stroke="currentColor" strokeWidth="1.5" strokeDasharray="2 2" /></svg>unreadable replay</span>
                <span><svg width="14" height="14"><polygon points="7,1 8.8,5.2 13,5.6 9.8,8.4 10.8,12.8 7,10.6 3.2,12.8 4.2,8.4 1,5.6 5.2,5.2" fill="none" stroke="currentColor" strokeDasharray="2 1.5" /></svg>where the false story ends, in CARLA</span>
              </div>
            </div>
          </div>
          <div className={s.trace}>
            <div className="panel-h"><h2>How the belief moved</h2><p>P(A) after each replay was read; left is story A, right is story B.</p></div>
            <Trace pts={pts} band={greyBand(verdict)} />
          </div>
        </section>
        <section>
          <div className="panel-h"><h2>Imagined vs real</h2><p>Drag across the image.</p></div>
          <Overlay />
          <div className={s.why}>
            <h3>Why Seer said this</h3>
            {verdict?.reasons?.length ? (
              <ul>{verdict.reasons.map((r, i) => <li key={i}>{r.replace(/^FIXTURE\s*/, "")}</li>)}</ul>
            ) : <p className="soft">The reasons appear when the verdict is in.</p>}
          </div>
        </section>
      </div>

      <section className={s.gt}>
        <div className="panel-h"><h2>Ground truth from CARLA</h2><p>What really happened, and what the false story would have produced.</p></div>
        <div className={s.gtGrid}>
          <figure className="frame truth">
            <figcaption><i className="sw truth" />Real crash</figcaption>
            {cs.clip ? <video src={cs.clip} controls muted playsInline /> : <div className="empty">No real crash clip saved for this case</div>}
          </figure>
          <figure className="frame truth">
            <figcaption><i className="sw truth" />Real aftermath</figcaption>
            {cs.aftermath ? <img src={cs.aftermath} alt="" /> : <div className="empty">No aftermath</div>}
          </figure>
          <figure className="frame">
            <figcaption>False story, run in CARLA</figcaption>
            {cs.false_aftermath ? <img src={cs.false_aftermath} alt="" /> : <div className="empty">No false-story run for this case</div>}
          </figure>
          <dl className="facts">
            {m.crash_type && (<><dt>Crash type</dt><dd>{String(m.crash_type).replace(/_/g, " ")}</dd></>)}
            {m.separable != null && (<><dt>Stories separable</dt><dd>{m.separable ? "yes" : "no"}</dd></>)}
            {t.speeds_mps && (<><dt>Speeds</dt><dd>{carName(cs, "A")} {(+t.speeds_mps.A).toFixed(1)} m/s, {carName(cs, "B")} {(+t.speeds_mps.B).toFixed(1)} m/s</dd></>)}
            {t.impact_side && (<><dt>Impact side</dt><dd>{carName(cs, "A")} {t.impact_side.A}, {carName(cs, "B")} {t.impact_side.B}</dd></>)}
            {t.hit_t_s != null && (<><dt>Impact at</dt><dd>{(+t.hit_t_s).toFixed(1)} s</dd></>)}
            <dt>True story</dt>
            <dd>{revealed ? (m.true_story ? <span className="chip truth"><i className="sw truth" />Story {m.true_story}</span> : "none recorded")
              : <button className="btn small secondary" onClick={() => setRevealed(true)}>Reveal</button>}</dd>
          </dl>
        </div>
      </section>
    </div>
  );
}
