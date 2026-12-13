import { useEffect, useMemo, useState } from "react";
import { api, lint as lintApi, post, pretty } from "../lib/api";
import { useRun } from "../lib/run";
import { useAsync } from "../lib/hooks";
import type { Clip, Crop, Lint } from "../lib/types";
import { CropFrame } from "../components/Inspector";
import LintChips from "../components/LintChips";
import ClipCard from "../components/ClipCard";
import s from "./ToolPage.module.css";

export default function SimPage() {
  const { run, clips, key, refreshRuns } = useRun();
  const sim = useAsync(() => api<any>("/api/sim/status").catch(() => ({ up: false })), []);
  const health = useAsync(() => api<any>("/api/health").catch(() => ({})), []);
  const cases = useAsync(() => api<any[]>("/api/cases").catch(() => []), []);

  // CARLA scenario
  const [scPrompt, setScPrompt] = useState("");
  const [scOut, setScOut] = useState<string>("Command output appears here.");
  const scenario = async (action: string) => {
    setScOut("Running…");
    const r = await fetch("/api/sim/scenario", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ prompt: scPrompt, action }) });
    setScOut(pretty(await r.json().catch(() => ({ status: r.status }))));
  };

  // FastPAN2
  const frames = useMemo(() => {
    const o: [string, string][] = [];
    for (const c of cases.data || []) if (c.pre_crash) o.push([c.pre_crash.replace("/files/", ""), `${String(c.case_id).replace(/_/g, " ")}, pre-crash frame`]);
    if (run?.start_frame?.path) o.push([run.start_frame.path, `This run's start frame (${key})`]);
    for (const ci of clips) if (ci.last_frame) o.push([ci.last_frame.replace("/files/", ""), `${ci.name}, last frame`]);
    return o;
  }, [cases.data, run, clips, key]);
  const [frame, setFrame] = useState("");
  const [framePath, setFramePath] = useState("");
  const [frameImg, setFrameImg] = useState<{ url?: string; crop?: Crop }>({});
  const [mode, setMode] = useState<"plain" | "raw">("plain");
  const [write, setWrite] = useState(false);
  const [prompt, setPrompt] = useState("");
  const [secs, setSecs] = useState(5);
  const [seeds, setSeeds] = useState("1 2 3");
  const [dry, setDry] = useState(true);
  const [lint, setLint] = useState<Lint | null>(null);
  const [out, setOut] = useState("Specs and results appear here.");
  const [busy, setBusy] = useState(false);
  const [landed, setLanded] = useState<Clip[]>([]);
  useEffect(() => { if (!frame && frames.length) setFrame(frames[0][0]); }, [frames, frame]);
  const path = framePath.trim() || frame;
  useEffect(() => {
    if (!path) return;
    api<any>(`/api/inspect?path=${encodeURIComponent(path)}`).then((ins) => setFrameImg({ url: ins.url, crop: ins.crop })).catch(() => setFrameImg({}));
  }, [path]);
  useEffect(() => { if (!prompt) { setLint(null); return; } const t = setTimeout(() => lintApi(prompt, "studio").then(setLint), 300); return () => clearTimeout(t); }, [prompt]);

  const generate = async () => {
    const seedList = seeds.split(/[\s,]+/).filter(Boolean).map(Number);
    const body: Record<string, unknown> = { start_frame: path || null, seconds: secs, seeds: seedList, dry_run: dry, label: "sim lab" };
    if (mode === "raw") { body.caption = prompt; body.mode = "raw"; } else { body.prompt = prompt; body.write_caption = write; }
    if (!dry && !window.confirm(`Send ${seedList.length} FastPAN2 clip(s) to Reactor?`)) return;
    setBusy(true); setOut("Working…");
    try {
      const res = await post<any>("/api/generate", body);
      setOut(pretty(res));
      if (!res.dry_run) {
        setLanded([]);
        const es = new EventSource(`/api/runs/studio/${res.run_id}/stream`);
        es.addEventListener("clip", (m) => setLanded((o) => [...o.filter((c) => c.name !== JSON.parse((m as MessageEvent).data).name), JSON.parse((m as MessageEvent).data)]));
        es.addEventListener("event", (m) => { const ev = JSON.parse((m as MessageEvent).data); if (/done|failed/.test(ev.summary || "")) setTimeout(() => es.close(), 3000); });
        refreshRuns().catch(() => {}); health.reload();
      }
    } catch (e: any) { setOut("Error: " + e.message); } finally { setBusy(false); }
  };

  const st = sim.data || {};
  const h = health.data || {};
  return (
    <div className={s.page}>
      <header className={s.head}>
        <div>
          <h1 className="h2">Sim lab</h1>
          <p className="soft">Stage a crash in CARLA, or send any frame and prompt to FastPAN2.</p>
        </div>
      </header>
      <div className={s.two}>
        <section className={s.block}>
          <div className="panel-h"><h2>CARLA</h2><p>{st.up ? `Live view at ${st.url}` : "Live view offline"}</p></div>
          {st.up ? <img className={s.mjpeg} src={st.stream || String(st.url).replace(/\/$/, "") + "/stream"} alt="CARLA live view" />
            : <div className="notice">CARLA view not reachable at {st.url || "localhost:8080"}. Start carla/live_view.py on the VM, then forward it: ssh -L 8080:localhost:8080 &lt;vm&gt;</div>}
          <label className="field"><span>Scenario</span>
            <textarea value={scPrompt} onChange={(e) => setScPrompt(e.target.value)} placeholder="Blue sedan pulls out of the side street, red car going 30 mph on the main road" />
          </label>
          <div className="row">
            <button className="btn secondary" onClick={() => scenario("truth")}>Run truth</button>
            <button className="btn secondary" onClick={() => scenario("false")}>Run the false story</button>
            <button className="btn quiet" onClick={() => scenario("save")}>Save as case</button>
          </div>
          <pre className="json">{scOut}</pre>
        </section>
        <section className={s.block}>
          <div className="panel-h"><h2>FastPAN2</h2>
            <p>Reactor key {h.keys?.REACTOR_API_KEY ? "present" : "missing"}. {h.clips_spent ?? 0} of {h.clip_budget ?? "?"} studio clips used this session.</p></div>
          <label className="field"><span>Start frame</span>
            <select value={frame} onChange={(e) => setFrame(e.target.value)}>{frames.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select>
          </label>
          <label className="field"><span>Or a path under the data root</span>
            <input type="text" value={framePath} onChange={(e) => setFramePath(e.target.value)} placeholder="data/cases/x/pre_crash.png" />
          </label>
          <div style={{ maxWidth: 560 }}><CropFrame url={frameImg.url} crop={frameImg.crop} /></div>
          <div className="row">
            <label className="check"><input type="radio" checked={mode === "plain"} onChange={() => setMode("plain")} /> Plain prompt</label>
            <label className="check"><input type="radio" checked={mode === "raw"} onChange={() => setMode("raw")} /> Raw 7-key caption</label>
            {mode === "plain" && <label className="check"><input type="checkbox" checked={write} onChange={(e) => setWrite(e.target.checked)} /> Have Gemini write the caption first</label>}
          </div>
          <textarea value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder="The blue car drives out of the side street; the red car keeps going left."
            style={mode === "raw" ? { fontFamily: "var(--font-raw)", fontSize: "var(--fs-raw)", minHeight: 200 } : undefined} />
          {lint && <LintChips lint={lint} raw={mode === "raw"} />}
          <div className="row">
            <label className="field inline"><span>Seconds</span><input type="number" min={5} max={20} value={secs} onChange={(e) => setSecs(+e.target.value)} /></label>
            <label className="field inline"><span>Seeds</span><input type="text" value={seeds} onChange={(e) => setSeeds(e.target.value)} /></label>
            <label className="check"><input type="checkbox" checked={dry} onChange={(e) => setDry(e.target.checked)} /> Dry run</label>
            <span className="spacer" />
            <button className="btn primary" disabled={busy || !prompt.trim()} onClick={generate}>{dry ? "Show the request" : "Generate"}</button>
          </div>
          <pre className="json">{out}</pre>
          {landed.length > 0 && <div className={s.cards}>{landed.map((c) => <ClipCard key={c.name} clip={c} actions={false} />)}</div>}
        </section>
      </div>
    </div>
  );
}
