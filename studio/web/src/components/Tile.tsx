import type { Clip } from "../lib/types";
import { useRun } from "../lib/run";
import { hygieneNotes, hygieneShort, replacedBy, rerollOf, validity } from "../lib/clips";
import s from "./Tile.module.css";

interface Props {
  clip: Clip;
  tag: string;
  playing: boolean;
  onOpen: (c: Clip) => void;
  size?: "lane" | "control" | "hero" | "thumb";
  selected?: boolean;
  /** Hygiene notes of the clip this one re-rolled, by name. */
  whyRerolled?: (name: string) => string[];
}

const ROLE: Record<string, string> = { A: "var(--A)", B: "var(--B)" };

/** One replay. PAN output is imagination: no box border, a role-colour top edge, corner ticks on focus. */
export default function Tile({ clip, tag, playing, onOpen, size = "lane", selected = false, whyRerolled }: Props) {
  const v = validity(clip);
  const role = ROLE[clip.arm];
  const pending = v.kind === "pending";
  const { firstRolls } = useRun();
  // R3 runs: first rolls are what the witness scored, so they are never "replaced" on screen.
  const was = rerollOf(clip), gone = firstRolls ? null : replacedBy(clip);
  const why = was ? (whyRerolled?.(was) || []) : [];
  const note = gone ? "Replaced by a re-roll" : was ? `Re-roll${why.length ? `, first try had ${hygieneShort(why[0])}` : ""}` : null;
  const own = hygieneNotes(clip);
  return (
    <button
      className={`${s.tile} ${s[size] || ""} ${pending ? s.pending : ""} ${selected ? s.selected : ""} ${gone ? s.replaced : ""}`}
      aria-pressed={size === "thumb" ? selected : undefined}
      style={{ ["--c" as any]: role || "var(--text-soft)" }}
      data-clip={clip.name}
      onClick={() => onOpen(clip)}
      title={[size === "thumb" ? `${tag}, seed ${clip.seed ?? "?"}: show it large` : `${tag}, seed ${clip.seed ?? "?"}: open the clip`,
        was ? `Re-roll of ${was}${why.length ? `: ${why[0]}` : ""}` : "", ...own].filter(Boolean).join("\n")}
    >
      {clip.video && !pending ? (
        <video src={clip.video} poster={clip.last_frame || undefined} muted loop playsInline autoPlay={playing} preload="auto" />
      ) : clip.last_frame ? (
        <img src={clip.last_frame} alt="" />
      ) : (
        <span className={s.blank} />
      )}
      {pending && <span className={s.state}>Rendering</span>}
      {note && size !== "thumb" && <span className={s.note}>{note}</span>}
      <span className={s.tag}>
        {role ? <i className={`sw ${clip.arm}`} /> : <i className="sw ctl" />}
        {size === "thumb" || firstRolls ? tag.replace(", replaced", "") : tag}
      </span>
      {!pending && (gone && size === "thumb" ? <span className={`badge ${s.badge}`}>replaced</span> : v.kind === "match" || v.kind === "valid" ? null : <span className={`badge ${v.kind} ${s.badge}`}>{v.label}</span>)}
    </button>
  );
}
