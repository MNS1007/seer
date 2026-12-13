import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api, lint as lintApi, post, pretty } from "../lib/api";
import { useRun } from "../lib/run";
import type { Clip, Crop, Lint, StartFrame } from "../lib/types";
import { tagOf, validity } from "../lib/clips";
import LintChips from "./LintChips";
import s from "./Inspector.module.css";

type Mode = { kind: "clip"; clip: Clip } | { kind: "start" } | { kind: "fork"; clip: Clip };

interface Ctx { open: (clip: Clip | null) => void; fork: (clip: Clip) => void }
const InspectorCtx = createContext<Ctx>({ open: () => {}, fork: () => {} });
export const useInspector = () => useContext(InspectorCtx);

export function InspectorProvider({ children }: { children: ReactNode }) {
  const [mode, setMode] = useState<Mode | null>(null);
  const ref = useRef<HTMLDialogElement>(null);
  const open = useCallback((clip: Clip | null) => setMode(clip ? { kind: "clip", clip } : { kind: "start" }), []);
  const fork = useCallback((clip: Clip) => setMode({ kind: "fork", clip }), []);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (mode && !d.open) d.showModal();
    if (!mode && d.open) d.close();
  }, [mode]);
  return (
    <InspectorCtx.Provider value={{ open, fork }}>
      {children}
      <dialog ref={ref} className="drawer" onClose={() => setMode(null)} onClick={(e) => e.target === ref.current && setMode(null)}>
        {mode && (
          <div className={s.wrap}>
            {mode.kind === "fork" ? <ForkEditor clip={mode.clip} onClose={() => setMode(null)} />
              : <InspectorBody clip={mode.kind === "clip" ? mode.clip : null} onClose={() => setMode(null)} />}
          </div>
        )}
      </dialog>
    </InspectorCtx.Provider>
  );
}

export function CropFrame({ url, crop }: { url?: string; crop?: Crop }) {
  return (
    <div className={s.crop}>
      {url ? <img src={url} alt="Start frame" /> : <div className="empty">No start frame recorded</div>}
      {crop && !crop.exact && (
        <div className={s.box} style={{ left: `${(crop.x / crop.src_w) * 100}%`, top: `${(crop.y / crop.src_h) * 100}%`,
          width: `${(crop.w / crop.src_w) * 100}%`, height: `${(crop.h / crop.src_h) * 100}%` }}>
          <span>Crop Reactor applies</span>
        </div>
      )}
    </div>
  );
}

export function cropText(crop?: Crop) {
  if (!crop) return "–";
  return crop.exact ? "1248×704, no crop needed" : `${Math.round(crop.w)}×${Math.round(crop.h)} centre crop of ${crop.src_w}×${crop.src_h}`;
}

function InspectorBody({ clip, onClose }: { clip: Clip | null; onClose: () => void }) {
  const { run, clips } = useRun();
  const [sf, setSf] = useState<StartFrame>(run?.start_frame || {});
  const [lint, setLint] = useState<Lint | null>(null);
  const caption = clip ? clip.spec?.prompt ?? clip.spec?.caption ?? clip.result?.caption ?? null : null;

  useEffect(() => {
    let live = true;
    const p = clip?.spec?.start_frame?.path || null;
    if (p) {
      api(`/api/inspect?path=${encodeURIComponent(p)}`).then((ins: any) => live && setSf({
        url: ins.url, path: ins.path, crop: ins.crop, sha256: clip!.spec!.start_frame.sha256, sha256_now: ins.sha256,
        sha_ok: clip!.spec!.start_frame.sha256 ? clip!.spec!.start_frame.sha256 === ins.sha256 : null, file_id: clip!.spec!.start_frame.file_id,
      })).catch(() => {});
    } else setSf(run?.start_frame || {});
    if (caption && clip) lintApi(caption, clip.arm).then((l) => live && setLint(l));
    return () => { live = false; };
  }, [clip, run, caption]);

  const v = clip ? validity(clip) : null;
  const title = clip ? `${tagOf(clip, clips.length ? clips : [clip])}, seed ${clip.seed ?? "?"}` : "What PAN was given";
  return (
    <>
      <div className={s.head}>
        <h2 className="h2">{title}</h2>
        {clip && <span className={`badge ${v!.kind}`}>{v!.label}</span>}
        {clip && <span className="soft small">{clip.case_id} / {clip.run_id} / {clip.name}</span>}
        <span className="spacer" />
        <button className="btn secondary" onClick={onClose}>Close</button>
      </div>
      <div className={s.body}>
        <div className={s.two}>
          <section>
            <h3 className={s.h}>Start frame, exactly as sent</h3>
            <CropFrame url={sf.url} crop={sf.crop} />
            <dl className="facts left" style={{ marginTop: 12 }}>
              <dt>File</dt><dd className="raw">{sf.path || "–"}</dd>
              <dt>sha256</dt><dd className="raw">{sf.sha256 || sf.sha256_now || "–"}</dd>
              <dt>Hash check</dt><dd>{sf.sha_ok == null ? "not recorded" : sf.sha_ok ? "matches the file on disk" : "does not match the file on disk"}</dd>
              <dt>Reactor file id</dt><dd className="raw">{sf.file_id || "not recorded"}</dd>
              <dt>Crop</dt><dd>{cropText(sf.crop)}</dd>
              {clip && (<>
                <dt>Seed, length, mode</dt>
                <dd>{clip.spec?.seed ?? clip.result?.seed ?? "?"}, {clip.spec?.seconds ?? clip.result?.seconds ?? "?"} s, {clip.spec?.mode ?? clip.spec?.prompt_mode ?? clip.result?.prompt_mode ?? "?"}</dd>
                <dt>Rewrite status</dt><dd>{clip.result?.rewrite_status || "–"}</dd>
              </>)}
            </dl>
          </section>
          <section>
            {clip ? (<>
              <h3 className={s.h}>What PAN made</h3>
              {clip.video ? <video className={s.media} src={clip.video} controls autoPlay muted loop playsInline /> : <div className="empty">No video yet</div>}
              <div className={s.pair}>
                <figure className="frame"><figcaption>Last frame</figcaption>{clip.last_frame ? <img src={clip.last_frame} alt="" /> : <div className="empty">–</div>}</figure>
                <figure className="frame truth"><figcaption><i className="sw truth" />Real wreck</figcaption>{run?.case?.aftermath ? <img src={run.case.aftermath} alt="" /> : <div className="empty">None</div>}</figure>
              </div>
            </>) : (<>
              <h3 className={s.h}>Captions for this run</h3>
              <pre className="json">{pretty(run?.captions || {})}</pre>
            </>)}
          </section>
        </div>
        {clip && (
          <div className={s.two} style={{ marginTop: 24 }}>
            <section>
              <h3 className={s.h}>Raw caption, exactly as sent</h3>
              {lint && <LintChips lint={lint} />}
              <pre className="json">{caption ? pretty(caption) : "–"}</pre>
            </section>
            <section>
              <h3 className={s.h}>Request and result</h3>
              <pre className="json">{pretty({ spec: clip.spec || {}, ending: clip.ending?.raw || {}, result: { ...(clip.result || {}), caption: clip.result?.caption ? "(see raw caption)" : null } })}</pre>
              <ClipActions clip={clip} />
            </section>
          </div>
        )}
      </div>
    </>
  );
}

/** Recreate, fork and continue, shared by the inspector and the clip library. */
export function ClipActions({ clip, dry }: { clip: Clip; dry?: boolean }) {
  const { run, refreshRuns, setNotice } = useRun();
  const { fork } = useInspector();
  const [out, setOut] = useState<unknown>(null);
  const [dryRun, setDry] = useState(dry ?? true);
  useEffect(() => { if (dry != null) setDry(dry); }, [dry]);
  const call = async (path: string, body: Record<string, unknown>) => {
    try {
      const res = await post(path, { ...body, dry_run: dryRun });
      setOut(res);
      if (!res.dry_run) { setNotice(`Submitted as runs/studio/${res.run_id}. It appears in the run list and the clip library.`); await refreshRuns(); }
    } catch (e: any) { setOut({ error: e.message }); }
  };
  const startFrame = clip.spec?.start_frame?.path ? null : run?.start_frame?.path;
  return (
    <div className={s.actions}>
      <div className="row">
        <button className="btn small secondary" title="Resubmit the identical spec" onClick={() => call("/api/clip/recreate", { clip: clip.id, start_frame: startFrame })}>Recreate</button>
        <button className="btn small secondary" onClick={() => fork(clip)}>Fork</button>
        <button className="btn small secondary" title="Chain a next clip from this last frame" onClick={() => {
          const p = window.prompt("Prompt for the next clip, starting from this clip's last frame. Leave empty to reuse the parent caption:", "");
          if (p !== null) call("/api/clip/continue", { clip: clip.id, prompt: p || null });
        }}>Continue</button>
        {dry == null && <label className="check small"><input type="checkbox" checked={dryRun} onChange={(e) => setDry(e.target.checked)} /> Dry run</label>}
      </div>
      {out != null && <pre className="json" style={{ marginTop: 8 }}>{pretty(out)}</pre>}
    </div>
  );
}

function ForkEditor({ clip, onClose }: { clip: Clip; onClose: () => void }) {
  const { run, refreshRuns } = useRun();
  const [text, setText] = useState(pretty(clip.spec?.prompt ?? clip.spec?.caption ?? clip.result?.caption ?? ""));
  const [seed, setSeed] = useState<number>(clip.spec?.seed ?? clip.seed ?? 1);
  const [secs, setSecs] = useState<number>(clip.spec?.seconds ?? 5);
  const [dry, setDry] = useState(true);
  const [lint, setLint] = useState<Lint | null>(null);
  const [out, setOut] = useState<any>(null);
  const [landed, setLanded] = useState<Clip[]>([]);
  useEffect(() => { const t = setTimeout(() => lintApi(text, clip.arm).then(setLint), 250); return () => clearTimeout(t); }, [text, clip.arm]);
  const submit = async () => {
    let prompt = text;
    try { prompt = JSON.stringify(JSON.parse(text)); } catch { /* plain prompt */ }
    const res = await post("/api/clip/fork", { clip: clip.id, edits: { prompt, seed, seconds: secs },
      start_frame: clip.spec?.start_frame?.path ? null : run?.start_frame?.path, dry_run: dry }).catch((e) => ({ error: e.message }));
    setOut(res);
    if ((res as any).run_id && !(res as any).dry_run) {
      await refreshRuns();
      const es = new EventSource(`/api/runs/studio/${(res as any).run_id}/stream`);
      es.addEventListener("clip", (m) => setLanded((o) => [...o, JSON.parse((m as MessageEvent).data)]));
      es.addEventListener("event", (m) => { const ev = JSON.parse((m as MessageEvent).data); if (/done|failed/.test(ev.summary || "")) setTimeout(() => es.close(), 3000); });
    }
  };
  return (
    <>
      <div className={s.head}>
        <h2 className="h2">Fork {clip.name}</h2>
        <span className="soft">Change one thing, then send it.</span>
        <span className="spacer" />
        <button className="btn secondary" onClick={onClose}>Close</button>
      </div>
      <div className={s.body}>
        <div className={s.two}>
          <section>
            <h3 className={s.h}>Parent</h3>
            {clip.video ? <video className={s.media} src={clip.video} muted loop autoPlay playsInline /> : <div className="empty">No video</div>}
            {landed.map((c) => (
              <div key={c.name} style={{ marginTop: 16 }}>
                <h3 className={s.h}>Fork result, {c.name}</h3>
                {c.video ? <video className={s.media} src={c.video} muted loop autoPlay playsInline /> : null}
              </div>
            ))}
          </section>
          <section>
            <h3 className={s.h}>Caption</h3>
            <textarea value={text} onChange={(e) => setText(e.target.value)} style={{ minHeight: 320, fontFamily: "var(--font-raw)", fontSize: "var(--fs-raw)" }} />
            {lint && <LintChips lint={lint} />}
            <div className="row" style={{ marginTop: 12 }}>
              <label className="field inline"><span>Seed</span><input type="number" value={seed} onChange={(e) => setSeed(+e.target.value)} /></label>
              <label className="field inline"><span>Seconds</span><input type="number" min={5} max={20} value={secs} onChange={(e) => setSecs(+e.target.value)} /></label>
              <label className="check"><input type="checkbox" checked={dry} onChange={(e) => setDry(e.target.checked)} /> Dry run</label>
              <span className="spacer" />
              <button className="btn primary" onClick={submit}>{dry ? "Show the request" : "Send fork"}</button>
            </div>
            {out && <pre className="json" style={{ marginTop: 12 }}>{pretty(out)}</pre>}
          </section>
        </div>
      </div>
    </>
  );
}
