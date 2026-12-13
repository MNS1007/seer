import { useState } from "react";
import { api, pct, pretty } from "../lib/api";
import { useAsync } from "../lib/hooks";
import type { Clip } from "../lib/types";
import { validity } from "../lib/clips";
import ClipCard from "../components/ClipCard";
import s from "./ToolPage.module.css";

function Accuracy() {
  const [fix, setFix] = useState(false);
  const { data, error } = useAsync(() => api<any>(`/api/eval?include_fixtures=${fix}`), [fix]);
  if (error) return <div className="notice">Could not load the eval table: {error}</div>;
  if (!data) return <p className="soft">Loading</p>;
  const sm = data.summary || {};
  const nums: [string, string][] = [
    [sm.accuracy_decided == null ? "–" : pct(sm.accuracy_decided), `accuracy on decided cases, n = ${sm.decided ?? 0}`],
    [sm.wilson95 ? `${pct(sm.wilson95[0])}–${pct(sm.wilson95[1])}` : "–", "95% interval"],
    [String(sm.wrong ?? 0), "wrong verdicts"],
    [`${sm.abstain_separable ?? 0} of ${sm.separable ?? 0}`, "abstained on separable cases"],
    [`${sm.correct_abstain ?? 0} of ${sm.inseparable ?? 0}`, "correct can't-tell"],
    [String(sm.cases ?? 0), "cases with a verdict"],
  ];
  return (
    <>
      <div className={s.nums}>{nums.map(([v, l]) => <div key={l}><b>{v}</b><span>{l}</span></div>)}</div>
      <div className="row"><label className="check"><input type="checkbox" checked={fix} onChange={(e) => setFix(e.target.checked)} /> Include demo fixtures</label></div>
      <table className="t">
        <thead><tr>{["Case", "Type", "Separable", "Truth", "P(A)", "Verdict", "Outcome", "Divergence p", "Main reason"].map((h) => <th key={h} className={h === "P(A)" || h === "Divergence p" ? "n" : ""}>{h}</th>)}</tr></thead>
        <tbody>
          {(data.latest || []).map((r: any) => (
            <tr key={`${r.case_id}/${r.run_id}`}>
              <td>{String(r.case_id).replace(/_/g, " ")}{r.fixture ? " (demo)" : ""}</td>
              <td>{r.crash_type || "–"}</td>
              <td>{r.separable == null ? "–" : r.separable ? "yes" : "no"}</td>
              <td>{r.true_story ? <span className="chip truth"><i className="sw truth" />{r.true_story}</span> : "–"}</td>
              <td className="n">{pct(r.P_A)}</td>
              <td>{r.cant_tell ? "can't tell" : r.pick ? <span className="row" style={{ gap: 6 }}><i className={`sw ${r.pick}`} />Story {r.pick}</span> : "–"}</td>
              <td><span className={`chip ${r.outcome === "correct" ? "ok" : r.outcome === "wrong" ? "bad" : ""}`}>{r.outcome}</span></td>
              <td className="n">{r.divergence_p == null ? "–" : (+r.divergence_p).toFixed(2)}</td>
              <td className="soft">{(r.reasons || [])[0] || ""}</td>
            </tr>
          ))}
          {!(data.latest || []).length && <tr><td colSpan={9} className="soft">No scored runs yet. Demo fixtures are left out unless ticked.</td></tr>}
        </tbody>
      </table>
      <p className="soft small">Latest non-replay run per case. Accuracy counts decided verdicts on separable cases, with a Wilson 95% interval.</p>
    </>
  );
}

function Physics() {
  const { data } = useAsync(() => api<any>("/api/physics"), []);
  if (!data) return <p className="soft">Loading</p>;
  if (!data.found) return <div className="notice">No physics lab results yet. The page reads docs/physics-lab.json once the experiments write it.</div>;
  const d = data.data;
  let rows = d.rows;
  if (!rows && d.table) rows = Object.entries(d.table).map(([k, v]: any) => ({ strategy: k, ...v }));
  const cols: string[] = Array.isArray(rows) && rows.length ? (d.metrics ? ["strategy", ...d.metrics] : Object.keys(rows[0])) : [];
  const clip = (id?: string) => { if (!id) return <span className="soft">–</span>; const p = id.split("/"); return <video src={`/files/runs/${p[0]}/${p[1]}/clips/${p[2]}/output.mp4`} muted loop autoPlay playsInline style={{ width: "100%", borderRadius: 2 }} />; };
  const strategies = [...new Set([...Object.keys(d.best || {}), ...Object.keys(d.worst || {})])];
  return (
    <>
      {cols.length > 0 && (
        <table className="t">
          <thead><tr>{cols.map((c) => <th key={c} className={c === "strategy" ? "" : "n"}>{c.replace(/_/g, " ")}</th>)}</tr></thead>
          <tbody>{rows.map((r: any, i: number) => <tr key={i}>{cols.map((c) => <td key={c} className={c === "strategy" ? "" : "n"}>{typeof r[c] === "number" ? (+r[c]).toFixed(3) : r[c] ?? "–"}</td>)}</tr>)}</tbody>
        </table>
      )}
      {strategies.length > 0 && (
        <div className={s.cards}>
          {strategies.map((st) => (
            <div key={st} className={s.block}>
              <b>{st}</b>
              <div className={s.two} style={{ gap: 12 }}><div><p className="soft small">best</p>{clip(d.best?.[st])}</div><div><p className="soft small">worst</p>{clip(d.worst?.[st])}</div></div>
            </div>
          ))}
        </div>
      )}
      <details><summary className="soft">Raw results</summary><pre className="json">{pretty(d)}</pre></details>
    </>
  );
}

function Atlas() {
  const { data } = useAsync(() => api<Clip[]>("/api/clips"), []);
  if (!data) return <p className="soft">Loading</p>;
  const groups = new Map<string, Clip[]>();
  for (const c of data) {
    const v = validity(c);
    if (v.kind === "valid" || v.kind === "match") continue;
    groups.set(v.label, [...(groups.get(v.label) || []), c]);
  }
  const sorted = [...groups.entries()].sort((a, b) => b[1].length - a[1].length);
  if (!sorted.length) return <p className="soft">No flagged clips.</p>;
  return (
    <>
      {sorted.map(([label, cs]) => (
        <section key={label} className={s.group}>
          <div className={s.groupHead}>
            <h2 className="h3">{label[0].toUpperCase() + label.slice(1)}</h2>
            <span className="soft">{cs.length} of {data.length} clips, {pct(cs.length / Math.max(1, data.length))}</span>
          </div>
          <div className={s.cards}>{cs.slice(0, 12).map((c) => <ClipCard key={c.id} clip={c} actions={false} note={c.ending?.raw?.note || c.ending?.raw?.error} />)}</div>
          {cs.length > 12 && <p className="soft small">and {cs.length - 12} more</p>}
        </section>
      ))}
    </>
  );
}

const SUBS = [
  { key: "eval", label: "Accuracy" },
  { key: "physics", label: "Physics lab" },
  { key: "atlas", label: "Failure atlas" },
];

export default function ResultsPage() {
  const [sub, setSub] = useState("eval");
  return (
    <div className={s.page}>
      <header className={s.head}>
        <div>
          <h1 className="h2">Results</h1>
          <p className="soft">How Seer does across every case, and where the world model breaks.</p>
        </div>
        <nav className={s.sub} role="tablist" aria-label="Results sections">
          {SUBS.map((x) => <button key={x.key} role="tab" aria-selected={sub === x.key} onClick={() => setSub(x.key)}>{x.label}</button>)}
        </nav>
      </header>
      {sub === "eval" && <Accuracy />}
      {sub === "physics" && <Physics />}
      {sub === "atlas" && <Atlas />}
    </div>
  );
}
