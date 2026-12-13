import { NavLink, useLocation } from "react-router-dom";
import { useMemo } from "react";
import { useRun } from "../lib/run";
import { fmtS } from "../lib/api";
import s from "./TopBar.module.css";

const INVESTIGATION = [
  { to: "/", label: "Case" },
  { to: "/evidence", label: "Evidence" },
  { to: "/reasoning", label: "Reasoning" },
];
const TOOLS = [
  { to: "/clips", label: "Clips" },
  { to: "/sim", label: "Sim lab" },
  { to: "/results", label: "Results" },
];

export default function TopBar() {
  const { search } = useLocation();
  const { clips, events, verdict } = useRun();
  const receipt = useMemo(() => {
    const n = clips.filter((c) => c.ready).length;
    const ts = events.map((e) => e.t).filter((t): t is number => typeof t === "number");
    const span = ts.length > 1 ? Math.max(...ts) - Math.min(...ts) : 0;
    const cost = events.reduce((a, e) => a + (+(e.cost_usd ?? 0) || 0), 0);
    return { n, span, cost };
  }, [clips, events]);
  const link = (to: string, label: string) => (
    <NavLink key={to} to={{ pathname: to, search }} end className={({ isActive }) => (isActive ? `${s.link} ${s.active}` : s.link)}>
      {label}
    </NavLink>
  );
  return (
    <header className={s.top}>
      <NavLink to={{ pathname: "/", search }} className={s.mark} aria-label="Seer Studio, case view">
        <span className={s.word}>Seer</span>
        <span className={s.sub}>Studio</span>
      </NavLink>
      <nav className={s.nav} aria-label="Pages">
        <div className={s.group}>{INVESTIGATION.map((l) => link(l.to, l.label))}</div>
        <i className={s.sep} aria-hidden="true" />
        <div className={s.group}>{TOOLS.map((l) => link(l.to, l.label))}</div>
      </nav>
      <div className={s.receipt} aria-label="This run">
        <div className={s.cell}><b>{fmtS(receipt.span)}</b><span>{verdict ? "to verdict" : "elapsed"}</span></div>
        <div className={s.cell}><b>{receipt.n}</b><span>clips</span></div>
        <div className={s.cell}><b>${receipt.cost.toFixed(2)}</b><span>model spend</span></div>
        <i className={s.vs} aria-hidden="true" />
        <div className={s.cell}><b>$250-600/hr</b><span>reconstruction expert</span></div>
      </div>
    </header>
  );
}
