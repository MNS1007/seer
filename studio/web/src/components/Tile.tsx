import type { Clip } from "../lib/types";
import { validity } from "../lib/clips";
import s from "./Tile.module.css";

interface Props {
  clip: Clip;
  tag: string;
  playing: boolean;
  onOpen: (c: Clip) => void;
  size?: "lane" | "control" | "hero" | "thumb";
  selected?: boolean;
}

const ROLE: Record<string, string> = { A: "var(--A)", B: "var(--B)" };

/** One replay. PAN output is imagination: no box border, a role-colour top edge, corner ticks on focus. */
export default function Tile({ clip, tag, playing, onOpen, size = "lane", selected = false }: Props) {
  const v = validity(clip);
  const role = ROLE[clip.arm];
  const pending = v.kind === "pending";
  return (
    <button
      className={`${s.tile} ${s[size] || ""} ${pending ? s.pending : ""} ${selected ? s.selected : ""}`}
      aria-pressed={size === "thumb" ? selected : undefined}
      style={{ ["--c" as any]: role || "var(--text-soft)" }}
      data-clip={clip.name}
      onClick={() => onOpen(clip)}
      title={size === "thumb" ? `${tag}, seed ${clip.seed ?? "?"}: show it large` : `${tag}, seed ${clip.seed ?? "?"}: open the clip`}
    >
      {clip.video && !pending ? (
        <video src={clip.video} poster={clip.last_frame || undefined} muted loop playsInline autoPlay={playing} preload="auto" />
      ) : clip.last_frame ? (
        <img src={clip.last_frame} alt="" />
      ) : (
        <span className={s.blank} />
      )}
      {pending && <span className={s.state}>Rendering</span>}
      <span className={s.tag}>
        {role ? <i className={`sw ${clip.arm}`} /> : <i className="sw ctl" />}
        {tag}
      </span>
      {!pending && <span className={`badge ${v.kind} ${s.badge}`}>{v.label}</span>}
    </button>
  );
}
