import { useLayoutEffect, useRef, useState } from "react";
import s from "./Statement.module.css";

/** A driver's words, clamped to two lines; "Read all" lays the full quote over the page without moving it. */
export default function Statement({ arm, who, text }: { arm: "A" | "B"; who: string; text?: string }) {
  const [open, setOpen] = useState(false);
  const [clipped, setClipped] = useState(false);
  const ref = useRef<HTMLParagraphElement>(null);
  useLayoutEffect(() => { const el = ref.current; if (el) setClipped(el.scrollHeight > el.clientHeight + 2); }, [text]);
  const quote = text ? `“${text.trim()}”` : "No statement recorded.";
  return (
    <div className={`${s.st} ${s[arm]}`}>
      <h3>{arm === "A" ? <><i className="sw A" />{who}</> : <>{who}<i className="sw B" /></>}</h3>
      <p className={s.clamp} ref={ref}>{quote}</p>
      {clipped && <button className={`btn quiet ${s.more}`} onClick={() => setOpen(true)}>Read all</button>}
      {open && (
        <div className={s.pop} role="dialog" aria-label={`${who}, full statement`}>
          <h3>{arm === "A" ? <><i className="sw A" />{who}</> : <>{who}<i className="sw B" /></>}</h3>
          <p>{quote}</p>
          <button className="btn quiet" onClick={() => setOpen(false)}>Close</button>
        </div>
      )}
    </div>
  );
}
