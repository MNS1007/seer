import { useMemo, useState } from "react";
import { useRun } from "../lib/run";
import { carName, isStory, tagOf } from "../lib/clips";
import { useWidth } from "../lib/hooks";
import { useInspector } from "./Inspector";
import type { Clip } from "../lib/types";
import s from "./RestMap.module.css";

interface Pt { gx: number; gy: number; car: "A" | "B"; arm: string; clip: Clip; ok: boolean }
type Car = "A" | "B";

const ROLE: Record<string, string> = { A: "var(--A)", B: "var(--B)" };
// CARLA ground plane seen from the case camera (yaw 0): image up is +x, image right is +y.
const toScreen = (x: number, y: number) => ({ gx: y, gy: -x });

function ellipse(pts: { gx: number; gy: number }[]) {
  const n = pts.length;
  const mx = pts.reduce((a, p) => a + p.gx, 0) / n, my = pts.reduce((a, p) => a + p.gy, 0) / n;
  if (n < 2) return { mx, my, rx: 2.5, ry: 2.5, deg: 0 };
  let sxx = 0, syy = 0, sxy = 0;
  for (const p of pts) { sxx += (p.gx - mx) ** 2; syy += (p.gy - my) ** 2; sxy += (p.gx - mx) * (p.gy - my); }
  sxx /= n; syy /= n; sxy /= n;
  const tr = sxx + syy, det = sxx * syy - sxy * sxy, d = Math.sqrt(Math.max(0, tr * tr / 4 - det));
  const l1 = tr / 2 + d, l2 = tr / 2 - d;
  const deg = (Math.atan2(l1 - sxx, sxy || 1e-9) * 180) / Math.PI;
  const rx = Math.max(2.5, 2 * Math.sqrt(l1));
  return { mx, my, rx, ry: Math.max(2.5, rx * 0.35, 2 * Math.sqrt(Math.max(0, l2))), deg };
}

const median = (a: number[]) => { if (!a.length) return null; const b = [...a].sort((x, y) => x - y); const m = b.length >> 1; return b.length % 2 ? b[m] : (b[m - 1] + b[m]) / 2; };

export function useRestStats() {
  const { run, clips, verdict } = useRun();
  return useMemo(() => {
    const truth = run?.case?.truth || {};
    const tr: Partial<Record<Car, { gx: number; gy: number }>> = {};
    const fr: Partial<Record<Car, { gx: number; gy: number }>> = {};
    for (const car of ["A", "B"] as Car[]) {
      if (truth.rest?.[car]) tr[car] = toScreen(+truth.rest[car].x, +truth.rest[car].y);
      if (truth.false_rest?.[car]) fr[car] = toScreen(+truth.false_rest[car].x, +truth.false_rest[car].y);
    }
    const pts: Pt[] = [];
    for (const ci of clips) for (const car of ["A", "B"] as Car[]) {
      const r = ci.ending?.rest?.[car];
      if (r) pts.push({ ...toScreen(+r.x, +r.y), car, arm: ci.arm, clip: ci, ok: ci.ending?.valid !== false });
    }
    const miss: Record<string, number | null> = {};
    for (const arm of ["A", "B"]) {
      const d = pts.filter((p) => p.arm === arm && p.ok && tr[p.car]).map((p) => Math.hypot(p.gx - tr[p.car]!.gx, p.gy - tr[p.car]!.gy));
      miss[arm] = median(d);
    }
    const tol = verdict?.params?.sigma_pos ?? null;
    return { pts, tr, fr, miss, tol };
  }, [run, clips, verdict]);
}

export default function RestMap({ height = 540 }: { height?: number }) {
  const { run, clips } = useRun();
  const { open } = useInspector();
  const { pts, tr, fr } = useRestStats();
  const [ref, w] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<string | null>(null);
  const cs = run?.case;

  const all = [...pts, ...Object.values(tr), ...Object.values(fr)] as { gx: number; gy: number }[];
  if (!all.length) return <div ref={ref} className={s.empty} style={{ height }}>Rest positions appear here once Seer has read where the cars ended up.</div>;

  const pad = 8;
  const x0 = Math.min(...all.map((p) => p.gx)) - pad, x1 = Math.max(...all.map((p) => p.gx)) + pad;
  const y0 = Math.min(...all.map((p) => p.gy)) - pad, y1 = Math.max(...all.map((p) => p.gy)) + pad;
  const W = w || 800, H = height;
  const k = Math.min(W / (x1 - x0), H / (y1 - y0));
  const ox = (W - (x1 - x0) * k) / 2, oy = (H - (y1 - y0) * k) / 2;
  const X = (gx: number) => ox + (gx - x0) * k, Y = (gy: number) => oy + (gy - y0) * k;

  const grid: JSX.Element[] = [];
  const step = 5;
  for (let g = Math.ceil(x0 / step) * step; g <= x1; g += step) grid.push(<line key={"x" + g} x1={X(g)} x2={X(g)} y1={0} y2={H} />);
  for (let g = Math.ceil(y0 / step) * step; g <= y1; g += step) grid.push(<line key={"y" + g} y1={Y(g)} y2={Y(g)} x1={0} x2={W} />);

  // one cloud per story per car, only where there are at least two readable endings to spread
  const clouds = (["A", "B"] as const).flatMap((arm) => (["A", "B"] as Car[]).map((car) => {
    const ps = pts.filter((p) => p.arm === arm && p.car === car && p.ok);
    return ps.length >= 3 ? { arm, car, ...ellipse(ps) } : null;
  })).filter(Boolean) as ({ arm: string; car: Car } & ReturnType<typeof ellipse>)[];

  const star = (cx: number, cy: number, r: number) => {
    const p: string[] = [];
    for (let i = 0; i < 10; i++) { const a = (Math.PI / 5) * i - Math.PI / 2, rr = i % 2 ? r * 0.45 : r; p.push(`${cx + rr * Math.cos(a)},${cy + rr * Math.sin(a)}`); }
    return p.join(" ");
  };

  return (
    <div ref={ref} className={s.wrap}>
      {w > 0 && (
        <svg width={W} height={H} className={s.map} role="img" aria-label="Rest positions of each car per replay, against the real rest positions">
          <g className={s.grid}>{grid}</g>
          {/* thin evidence: a soft halo per readable ending instead of a stretched ellipse */}
          {pts.filter((p) => p.ok && isStory(p.arm) && !clouds.some((c) => c.arm === p.arm && c.car === p.car)).map((p, i) => (
            <circle key={"h" + i} cx={X(p.gx)} cy={Y(p.gy)} r={Math.max(14, 2.5 * k)} className={p.arm === "A" ? s.haloA : s.haloB} />
          ))}
          {clouds.map((c) => (
            <g key={c.arm + c.car}>
              <ellipse cx={X(c.mx)} cy={Y(c.my)} rx={c.rx * k} ry={c.ry * k} transform={`rotate(${c.deg} ${X(c.mx)} ${Y(c.my)})`}
                className={c.arm === "A" ? s.cloudA : s.cloudB} />
            </g>
          ))}
          {(["A", "B"] as Car[]).map((car) => fr[car] && (
            <g key={"f" + car}>
              <polygon points={star(X(fr[car]!.gx), Y(fr[car]!.gy), 10)} className={s.falseStar} />
              <text x={X(fr[car]!.gx) + (car === "A" ? -14 : 14)} y={Y(fr[car]!.gy) + (car === "A" ? 18 : 18)} textAnchor={car === "A" ? "end" : "start"} className={s.soft}>false story, {carName(cs, car)}</text>
            </g>
          ))}
          {pts.map((p, i) => {
            const col = ROLE[p.arm] || "var(--text-soft)";
            const cx = X(p.gx), cy = Y(p.gy), hot = hover === p.clip.name;
            const common = {
              style: { fill: p.ok && isStory(p.arm) ? col : "none", stroke: p.ok && isStory(p.arm) ? "var(--well)" : col, cursor: "pointer" },
              className: `${s.mark} ${p.ok ? "" : s.invalid} ${hot ? s.hot : ""}`,
              onMouseEnter: () => setHover(p.clip.name), onMouseLeave: () => setHover(null), onClick: () => open(p.clip),
            };
            const title = <title>{`${tagOf(p.clip, clips)}: ${carName(cs, p.car)}${p.ok ? "" : ", unreadable replay"}`}</title>;
            return p.car === "A"
              ? <circle key={i} cx={cx} cy={cy} r={hot ? 9 : 7} {...common}>{title}</circle>
              : <polygon key={i} points={`${cx},${cy - (hot ? 10 : 8)} ${cx + (hot ? 9 : 7.5)},${cy + (hot ? 7 : 6)} ${cx - (hot ? 9 : 7.5)},${cy + (hot ? 7 : 6)}`} {...common}>{title}</polygon>;
          })}
          {(["A", "B"] as Car[]).map((car) => tr[car] && (
            <g key={"t" + car}>
              <polygon points={star(X(tr[car]!.gx), Y(tr[car]!.gy), 13)} className={s.star} />
              <text x={X(tr[car]!.gx) + (car === "A" ? -18 : 18)} y={Y(tr[car]!.gy) + (car === "A" ? -14 : 22)} textAnchor={car === "A" ? "end" : "start"} className={s.label}>Real rest, {carName(cs, car)}</text>
            </g>
          ))}
          <g transform={`translate(16 ${H - 18})`} className={s.scale}>
            <line x1={0} x2={5 * k} y1={0} y2={0} />
            <line x1={0} x2={0} y1={-4} y2={4} /><line x1={5 * k} x2={5 * k} y1={-4} y2={4} />
            <text x={5 * k + 8} y={4}>5 m</text>
          </g>
        </svg>
      )}
    </div>
  );
}
