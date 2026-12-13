import { useEffect, useMemo, useState } from "react";
import { useRun } from "../lib/run";
import { lint as lintApi, pretty } from "../lib/api";
import { STEPS, stepOf, stripFixture } from "../lib/clips";
import type { EngineEvent, Lint } from "../lib/types";
import { CropFrame, cropText } from "../components/Inspector";
import LintChips from "../components/LintChips";
import s from "./ReasoningPage.module.css";

type StepState = "done" | "running" | "waiting";

function EventRow({ ev, t0, open }: { ev: EngineEvent; t0: number; open: boolean }) {
  return (
    <details className={s.ev} open={open}>
      <summary>
        <span className={s.sum}>{stripFixture(ev.summary) || ev.stage}</span>
        <span className={s.meta}>{ev.model || "code"}</span>
        <span className={s.meta}>{typeof ev.t === "number" ? `+${(ev.t - t0).toFixed(1)} s` : ""}</span>
        <span className={s.meta}>{ev.latency_s != null ? `${(+ev.latency_s).toFixed(1)} s` : ""}</span>
        <span className={s.meta}>{ev.cost_usd != null ? `$${(+ev.cost_usd).toFixed(3)}` : ""}</span>
      </summary>
      <div className={s.io}>
        <div><h4>Input</h4><pre className="json">{ev.input == null ? "–" : pretty(ev.input)}</pre></div>
        <div><h4>Output</h4><pre className="json">{ev.output == null ? "–" : pretty(ev.output)}</pre></div>
      </div>
    </details>
  );
}

function Given() {
  const { run } = useRun();
  const caps = run?.captions || {};
  const arms = ["A", "B", "neutral", "wishful", ...Object.keys(caps).filter((k) => !["A", "B", "neutral", "wishful"].includes(k))].filter((k) => caps[k]);
  const [arm, setArm] = useState<string>("A");
  const [lint, setLint] = useState<Lint | null>(null);
  useEffect(() => { if (!arms.includes(arm) && arms[0]) setArm(arms[0]); }, [arms.join(), arm]);
  useEffect(() => { let live = true; if (caps[arm]) lintApi(caps[arm], arm).then((l) => live && setLint(l)); return () => { live = false; }; }, [arm, run]);
  const sf = run?.start_frame || {};
  const label = (a: string) => (a === "A" || a === "B" ? `Story ${a}` : a[0].toUpperCase() + a.slice(1));
  return (
    <section className={s.given}>
      <div className="panel-h"><h2>What PAN was given</h2></div>
      <CropFrame url={sf.url} crop={sf.crop} />
      <dl className="facts left" style={{ marginTop: 12 }}>
        <dt>sha256</dt><dd className="raw">{sf.sha256 ? `${sf.sha256.slice(0, 24)}…` : "–"}</dd>
        <dt>Hash check</dt><dd>{sf.sha_ok == null ? "not recorded" : sf.sha_ok ? "matches the file on disk" : "does not match"}</dd>
        <dt>Reactor file id</dt><dd className="raw">{sf.file_id || "not recorded"}</dd>
        <dt>Crop</dt><dd>{cropText(sf.crop)}</dd>
      </dl>
      <div className={s.capHead}>
        <h3>Caption, exactly as sent</h3>
        <div className={s.armTabs} role="tablist">
          {arms.map((a) => (
            <button key={a} role="tab" aria-selected={a === arm} onClick={() => setArm(a)}>
              {a === "A" || a === "B" ? <i className={`sw ${a}`} /> : <i className="sw ctl" />}{label(a)}
            </button>
          ))}
        </div>
      </div>
      {lint && <LintChips lint={lint} />}
      <pre className="json" style={{ maxHeight: 360 }}>{caps[arm] ? pretty(caps[arm]) : "No caption recorded for this run."}</pre>
    </section>
  );
}

export default function ReasoningPage() {
  const { events, verdict } = useRun();
  const grouped = useMemo(() => {
    const g: Record<string, EngineEvent[]> = {};
    for (const st of STEPS) g[st.key] = [];
    for (const ev of events) g[stepOf(ev.stage)].push(ev);
    return g;
  }, [events]);
  const lastIdx = STEPS.reduce((m, st, i) => (grouped[st.key].length ? i : m), -1);
  const stateOf = (i: number): StepState => (!grouped[STEPS[i].key].length ? "waiting" : i === lastIdx && !verdict ? "running" : "done");
  const [sel, setSel] = useState<string | null>(null);
  const current = sel || STEPS[Math.max(0, lastIdx)]?.key || "intake";
  const step = STEPS.find((st) => st.key === current)!;
  const t0 = events.find((e) => typeof e.t === "number")?.t ?? 0;
  const evs = grouped[current] || [];
  const latency = evs.reduce((a, e) => a + (+(e.latency_s ?? 0) || 0), 0);
  const cost = evs.reduce((a, e) => a + (+(e.cost_usd ?? 0) || 0), 0);
  const models = [...new Set(evs.map((e) => e.model).filter(Boolean))].join(", ");

  return (
    <div className={s.page}>
      <header>
        <h1 className="h2">Reasoning</h1>
        <p className="soft">Every step Seer took, in order. Frontier models reason, FastPAN2 imagines, code measures.</p>
      </header>
      <ol className={s.steps}>
        {STEPS.map((st, i) => {
          const list = grouped[st.key];
          const last = list[list.length - 1];
          return (
            <li key={st.key}>
              <button className={s.step} data-state={stateOf(i)} aria-current={st.key === current} onClick={() => setSel(st.key)}>
                <span className={s.stage}>{st.name}<em>{i + 1}</em></span>
                <span className={s.stepSum}>{last ? stripFixture(last.summary) : st.plain}</span>
                <span className={s.stepMeta}>{list.length ? `${list.length} event${list.length === 1 ? "" : "s"}` : "waiting"}</span>
              </button>
            </li>
          );
        })}
      </ol>
      <div className={s.grid}>
        <section>
          <div className={s.detailHead}>
            <h2 className="h3">{step.name}</h2>
            <p className="soft">{step.plain}.</p>
            <dl className={s.totals}>
              <div><dt>Events</dt><dd>{evs.length}</dd></div>
              <div><dt>Model time</dt><dd>{latency ? `${latency.toFixed(1)} s` : "–"}</dd></div>
              <div><dt>Cost</dt><dd>{cost ? `$${cost.toFixed(3)}` : "–"}</dd></div>
              <div><dt>Models</dt><dd>{models || "code only"}</dd></div>
            </dl>
          </div>
          <div className={s.list}>
            {evs.length ? evs.map((ev, i) => <EventRow key={i} ev={ev} t0={t0} open={evs.length === 1} />)
              : <p className="soft">Nothing yet. This step runs after the ones before it finish.</p>}
          </div>
        </section>
        <Given />
      </div>
    </div>
  );
}
