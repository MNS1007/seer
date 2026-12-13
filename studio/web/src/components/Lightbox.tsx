import { useEffect, useState } from "react";

type Shot = { src: string; title: string; note?: string; truth?: boolean };

/** Open an image large over the page. Call from anywhere. */
export function zoom(shot: Shot) {
  window.dispatchEvent(new CustomEvent<Shot>("seer:zoom", { detail: shot }));
}

/** Full-screen image pop-up; click anywhere or press Esc to close. */
export default function Lightbox() {
  const [shot, setShot] = useState<Shot | null>(null);
  useEffect(() => {
    const on = (e: Event) => setShot((e as CustomEvent<Shot>).detail);
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") setShot(null); };
    window.addEventListener("seer:zoom", on);
    window.addEventListener("keydown", key);
    return () => { window.removeEventListener("seer:zoom", on); window.removeEventListener("keydown", key); };
  }, []);
  if (!shot) return null;
  return (
    <div onClick={() => setShot(null)} role="dialog" aria-label={shot.title}
      style={{ position: "fixed", inset: 0, zIndex: 1000, background: "rgba(20,24,28,0.93)", display: "flex",
        flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 16, cursor: "zoom-out" }}>
      <div style={{ color: "#f3f1ea", fontFamily: "Grenze, serif", fontSize: 40, lineHeight: 1 }}>
        {shot.truth && <span style={{ color: "#8fae6b" }}>★ </span>}{shot.title}
        {shot.note && <span style={{ fontFamily: "Barlow, sans-serif", fontSize: 20, opacity: 0.75, marginLeft: 16 }}>{shot.note}</span>}
      </div>
      <img src={shot.src} alt={shot.title}
        style={{ maxWidth: "88vw", maxHeight: "80vh", objectFit: "contain", borderRadius: 6,
          border: `4px solid ${shot.truth ? "#6f8f4e" : "#f3f1ea"}`, boxShadow: "0 20px 60px rgba(0,0,0,0.5)" }} />
      <div style={{ color: "#f3f1ea", opacity: 0.6, fontFamily: "Barlow, sans-serif", fontSize: 16 }}>Click anywhere or press Esc to close</div>
    </div>
  );
}
