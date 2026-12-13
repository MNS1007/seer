import type { Clip } from "../lib/types";
import { validity } from "../lib/clips";
import { useInspector, ClipActions } from "./Inspector";
import s from "./ClipCard.module.css";

const ROLE: Record<string, string> = { A: "var(--A)", B: "var(--B)" };

/** Library and atlas card: the clip, its state, its exact spec in one line, and what you can do with it. */
export default function ClipCard({ clip, parent, dry, actions = true, note }: { clip: Clip; parent?: Clip | null; dry?: boolean; actions?: boolean; note?: string }) {
  const { open } = useInspector();
  const v = validity(clip);
  const role = ROLE[clip.arm];
  const armLabel = role ? `Story ${clip.arm}` : clip.arm[0].toUpperCase() + clip.arm.slice(1);
  return (
    <article className={s.card} style={{ ["--c" as any]: role || "var(--text-soft)" }}>
      <button className={s.media} onClick={() => open(clip)} title="Inspect this clip">
        {clip.video ? (
          <video src={clip.video} poster={clip.last_frame || undefined} muted loop playsInline preload="metadata"
            onMouseEnter={(e) => e.currentTarget.play().catch(() => {})} onMouseLeave={(e) => e.currentTarget.pause()} />
        ) : clip.last_frame ? <img src={clip.last_frame} alt="" /> : <span className="empty">No media yet</span>}
        <span className={`badge ${v.kind} ${s.badge}`}>{v.label}</span>
      </button>
      {parent && (
        <div className={s.parent}>
          {parent.last_frame && <img src={parent.last_frame} alt="" />}
          <span>{clip.spec?.op || "child"} of {parent.name}</span>
        </div>
      )}
      <div className={s.title}>
        {role ? <i className={`sw ${clip.arm}`} /> : <i className="sw ctl" />}
        <b>{armLabel}, seed {clip.seed ?? "?"}</b>
        {clip.fixture && <span className="chip fixture">demo</span>}
        {clip.spec?.lint && !clip.spec.lint.banned_ok && <span className="chip bad">outcome words</span>}
      </div>
      <p className={s.meta}>
        {clip.case_id.replace(/_/g, " ")}, {clip.run_id}. {clip.spec?.seconds ?? clip.result?.seconds ?? "?"} s, {clip.spec?.mode ?? clip.spec?.prompt_mode ?? clip.result?.prompt_mode ?? "?"} mode, rewrite {clip.result?.rewrite_status ?? "–"}.
      </p>
      {note && <p className={s.meta}>{note}</p>}
      {actions && <ClipActions clip={clip} dry={dry} />}
    </article>
  );
}
