import { useCallback, useEffect, useRef, useState } from "react";
import { api, post } from "../lib/api";
import { useRun } from "../lib/run";
import { armClips, carName, validity, type Validity } from "../lib/clips";
import type { Clip } from "../lib/types";
import s from "./WhatIf.module.css";

type Side = "A" | "B";
interface Original { name: string; clip_url?: string | null; last_frame_url?: string | null; distance_m?: number | null;
  per_car_m?: Partial<Record<Side, number>>; bucket?: string | null; seconds?: number | null }
interface WhatIfStatus {
  id: string; case: string; run: string; story: Side; change: string;
  stage: "queued" | "rewrite" | "render" | "measure" | "done" | "error";
  error?: string | null; created?: number;
  timings?: { rewrite_s?: number; render_s?: number; measure_s?: number; total_s?: number };
  clip_url?: string | null; last_frame_url?: string | null;
  distance_to_wreck_m?: number | null; per_car_m?: Partial<Record<Side, number>>; bucket?: string | null; match?: boolean;
  original?: Original | null; original_distance_m?: number | null;
}

const STEPS: { key: "rewrite" | "render" | "measure"; label: string; t: "rewrite_s" | "render_s" | "measure_s" }[] = [
  { key: "rewrite", label: "Rewriting the story", t: "rewrite_s" },
  { key: "render", label: "Rendering with FastPAN2", t: "render_s" },
  { key: "measure", label: "Measuring the ending", t: "measure_s" },
];
const ORDER = ["queued", "rewrite", "render", "measure", "done"];
const WHY: Record<string, string> = {
  invalid: "the observer lost a car in the last frame",
  unscorable: "the camera moved too much to measure",
  not_at_rest: "the cars were still moving when the clip ended",
};
const question = (c: string) => {
  const t = c.trim().replace(/[.!]+$/, "");
  const q = /^what if/i.test(t) ? t : `What if ${t}`;
  return q.charAt(0).toUpperCase() + q.slice(1) + (q.endsWith("?") ? "" : "?");
};
const RANK: Record<Validity, number> = { match: 0, valid: 1, warn: 2, observing: 3, bad: 4, pending: 5 };
const bestOf = (list: Clip[]) => [...list].filter((c) => c.video).sort((a, b) => RANK[validity(a).kind] - RANK[validity(b).kind] || (a.seed ?? 0) - (b.seed ?? 0))[0];
const metres = (m?: number | null) => (m == null ? "–" : `${m < 10 ? m.toFixed(1) : Math.round(m)} m`);

/** "What if…": edit one driver's story in words, replay it with FastPAN2, and compare its ending to the real wreck. */
export default function WhatIf() {
  const { run, clips } = useRun();
  const cs = run?.case;
  const caseId = run?.summary.case_id, runId = run?.summary.run_id;
  const [story, setStory] = useState<Side>("B");
  const [change, setChange] = useState("");
  const [st, setSt] = useState<WhatIfStatus | null>(null);
  const [err, setErr] = useState("");
  const [now, setNow] = useState(Date.now());
  const dlg = useRef<HTMLDialogElement>(null);
  const timer = useRef<number | null>(null);

  const stop = () => { if (timer.current) window.clearInterval(timer.current); timer.current = null; };
  const poll = useCallback((c: string, r: string, id: string) => {
    stop();
    const tick = async () => {
      try {
        const x = await api<WhatIfStatus>(`/api/whatif/${c}/${r}/${id}`);
        setSt(x); setNow(Date.now());
        if (x.stage === "done" || x.stage === "error") stop();
      } catch (e) { setErr(String((e as Error).message)); stop(); }
    };
    tick();
    timer.current = window.setInterval(tick, 700);
  }, []);
  useEffect(() => stop, []);
  useEffect(() => { stop(); setSt(null); }, [caseId, runId]);

  // ?whatif=<id> reopens a stored answer (demo deep link)
  useEffect(() => {
    const q = new URLSearchParams(location.search);
    const id = q.get("whatif");
    if (id && caseId && runId) {
      // open once, then drop the param so switching runs does not reopen it
      q.delete("whatif");
      history.replaceState(null, "", location.pathname + (q.toString() ? "?" + q.toString() : "") + location.hash);
      api<WhatIfStatus>(`/api/whatif/${caseId}/${runId}/${id}`).then((x) => setStory(x.story)).catch(() => {});
      poll(caseId, runId, id); dlg.current?.showModal();
    }
  }, [caseId, runId, poll]);

  const ask = async () => {
    if (!caseId || !runId || !change.trim()) return;
    setErr("");
    try {
      const r = await post<{ id: string }>("/api/whatif", { case: caseId, run: runId, story, change: change.trim() });
      setSt(null);
      poll(caseId, runId, r.id);
    } catch (e) { setErr(String((e as Error).message)); }
  };

  const running = !!st && st.stage !== "done" && st.stage !== "error";
  const side: Side = st?.story || story;
  const teller = carName(cs, side);
  const at = ORDER.indexOf(st?.stage || "queued");
  const elapsed = st?.created ? Math.max(0, now / 1000 - st.created) : 0;
  const local = bestOf(armClips(clips, side));
  const orig: Original | null | undefined = st?.original ?? (local ? { name: local.name, clip_url: local.video, last_frame_url: local.last_frame, seconds: local.spec?.seconds } : null);
  const dW = st?.distance_to_wreck_m, dO = st?.original_distance_m ?? orig?.distance_m;
  const verdict = st?.stage !== "done" ? null
    : dW == null ? `No distance for the what-if: ${WHY[st.bucket || ""] || "its ending could not be read"}.`
    : dO == null ? `The what-if ends ${metres(dW)} from where the cars really stopped.`
    : Math.abs(dO - dW) < 1 ? `Both endings are about as far from the real wreck.`
    : dW < dO ? `The what-if ends ${metres(dO - dW)} closer to the real wreck than the story as told.`
    : `The what-if ends ${metres(dW - dO)} further from the real wreck than the story as told.`;

  const pane = (kind: "told" | "whatif") => {
    const v = kind === "told" ? orig?.clip_url : st?.clip_url;
    const still = kind === "told" ? orig?.last_frame_url : st?.last_frame_url;
    const d = kind === "told" ? dO : dW;
    const per = kind === "told" ? orig?.per_car_m : st?.per_car_m;
    const secs = kind === "told" ? orig?.seconds : 5;
    return (
      <figure className={s.pane} data-kind={kind}>
        <figcaption>
          <i className={`sw ${side}`} />
          {kind === "told" ? <>As told <span>story {side}, {orig?.name ? `replay ${orig.name.replace("_s", " seed ")}` : "no replay"}{secs ? `, ${secs} s` : ""}</span></>
            : <>What if <span>one new FastPAN2 replay, same start frame, 5 s</span></>}
        </figcaption>
        <div className={s.screen} style={{ ["--c" as string]: `var(--${side})` }}>
          {v ? <video key={v} src={v} poster={still || undefined} autoPlay loop muted playsInline />
            : <div className={s.wait}>{kind === "whatif" && running ? (st?.stage === "render" ? "FastPAN2 is rendering" : "Waiting for the new story") : kind === "told" ? "No replay of this story" : st ? "No clip" : "Ask a question and the new replay plays here"}</div>}
          {kind === "whatif" && running && <span className={s.rule} />}
        </div>
        <div className={s.read}>
          <b>{d == null ? (kind === "whatif" && running ? "…" : "–") : metres(d)}</b>
          <span>{d == null && !st ? "distance to the real wreck, once you ask" : d == null ? (kind === "whatif" && running ? "measuring once the clip lands" : "no distance: " + (WHY[(kind === "told" ? orig?.bucket : st?.bucket) || ""] || "ending unreadable"))
            : "from where the cars really stopped"}</span>
          {per && Object.keys(per).length > 0 && (
            <small>{(["A", "B"] as Side[]).filter((c) => per[c] != null).map((c) => `${carName(cs, c)} ${metres(per[c])}`).join(", ")}
              {(kind === "told" ? orig?.bucket : st?.bucket) === "not_at_rest" ? ", still moving at the end" : ""}</small>
          )}
        </div>
      </figure>
    );
  };

  return (
    <>
      <button className="btn secondary" disabled={!run} onClick={() => dlg.current?.showModal()}
        title="Change one driver's story in words and watch FastPAN2 replay it">What if…</button>

      <dialog ref={dlg} className={`drawer ${s.dialog}`} onClick={(e) => e.target === dlg.current && dlg.current?.close()}>
        <div className={s.wrap}>
          <header className={s.head}>
            <div>
              <h2 className="h2">{st ? question(st.change) : "What if…"}</h2>
              <p className="soft">{st ? `Story ${side}, the ${teller}'s driver, rewritten with that one change and replayed from the same start frame.`
                : "Change one driver's story in words. FastPAN2 replays it from the same start frame, and Seer measures where the cars stop."}</p>
            </div>
            <button className="btn quiet" onClick={() => dlg.current?.close()}>Close</button>
          </header>

          <form className={s.ask} onSubmit={(e) => { e.preventDefault(); ask(); }} aria-label="Ask the witness what if">
            <div className={s.who} role="radiogroup" aria-label="Which driver's story to change">
              {(["A", "B"] as Side[]).map((k) => (
                <button key={k} type="button" role="radio" aria-checked={story === k} onClick={() => setStory(k)}
                  title={`Change story ${k}, the ${carName(cs, k)}'s driver`}><i className={`sw ${k}`} />Story {k}</button>
              ))}
            </div>
            <input type="text" value={change} onChange={(e) => setChange(e.target.value)} maxLength={300} disabled={!run} autoFocus
              placeholder={`What if the ${carName(cs, story === "A" ? "B" : "A")} was doing 40 mph?`} aria-label="What if" />
            <button className="btn primary" type="submit" disabled={!run || !change.trim() || running}>{running ? "Asking the witness" : "Ask the witness"}</button>
          {err && <span className={s.err} role="alert">{err}</span>}
          </form>

          <ol className={s.steps} aria-label="Progress">
            {STEPS.map((p, i) => {
              const state = st?.stage === "error" && at === i + 1 ? "failed" : at > i + 1 ? "done" : at === i + 1 ? "running" : "waiting";
              const t = st?.timings?.[p.t];
              return (
                <li key={p.key} data-state={state}>
                  <span>{p.label}</span>
                  <small>{state === "done" ? (t != null ? `${t.toFixed(1)} s` : "done") : state === "running" ? "now" : state === "failed" ? "stopped" : ""}</small>
                </li>
              );
            })}
            <li className={s.clock} aria-live="polite">{st?.stage === "done" ? `Answered in ${(st.timings?.total_s ?? elapsed).toFixed(0)} s` : running ? `${elapsed.toFixed(0)} s` : ""}</li>
          </ol>

          {st?.stage === "error" && <p className={s.error} role="alert">{st.error}. Change the wording and ask again.</p>}

          <div className={s.pair}>
            {pane("told")}
            {pane("whatif")}
            <aside className={s.side}>
              <figure className="frame truth">
                <figcaption><i className="sw truth" />Real wreck <span>where the cars stopped</span></figcaption>
                {cs?.aftermath && <img src={cs.aftermath} alt="Real aftermath" />}
              </figure>
              <p className={s.verdict}>{verdict || (running ? "The witness is answering." : "")}</p>
            </aside>
          </div>
        </div>
      </dialog>
    </>
  );
}
