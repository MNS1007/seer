import { pct } from "../lib/api";
import { pickOf, witnessRead } from "../lib/corroboration";
import type { Corroboration, Side } from "../lib/types";
import s from "./Corroboration.module.css";

/** "gpt-6.3-astra" -> "GPT-6.3 Astra"; anything else is shown as written. */
const modelName = (m?: string | null) => {
  const g = (m || "").match(/^gpt-([\d.]+)-?(\w*)$/i);
  return !m ? "GPT-6.3 Astra" : g ? `GPT-${g[1]}${g[2] ? " " + g[2][0].toUpperCase() + g[2].slice(1) : ""}` : m;
};

const Pick = ({ p }: { p: Side }) => <><i className={`sw ${p}`} />Story {p}</>;

/** Slim A-to-B bar for one number: the mark sits at P(B), A on the left. */
function Lean({ pA }: { pA: number }) {
  return (
    <div className={s.lean} aria-hidden="true">
      <div className={s.mark} style={{ left: `${(1 - pA) * 100}%` }} />
    </div>
  );
}

/**
 * Three rows: what the witness (FastPAN2) says, then the two checks that decide,
 * a physics sim and a vision-language model. The final line sits below them.
 */
export default function CorroborationRows({ c, done }: { c: Corroboration; done: boolean }) {
  const w = witnessRead(c.witness);
  const final = c.final === "refer" ? "refer" : pickOf(c.final);
  const phys = c.physics, vlm = c.vlm;
  const physPick = pickOf(phys?.pick) || (phys?.P_A != null ? (phys.P_A >= 0.5 ? "A" : "B") : null);
  const vlmPick = pickOf(vlm?.pick);
  const agree = (p: Side | null) => (!final || final === "refer" || !p ? null : p === final);
  const waiting = done ? "Not recorded for this run" : "Waiting";

  return (
    <div className={s.rows}>
      <div className={s.row}>
        <div className={s.who}><b>Witness</b><span>FastPAN2</span></div>
        <div className={s.what}>
          {w ? <p className={s.main} title={w.tip}>{w.pick && <i className={`sw ${w.pick}`} />}{w.text}</p> : <p className={s.wait}>{done ? "Not recorded for this run" : "Replaying both stories"}</p>}
          {w?.detail && <p className={s.detail} title={w.tip}>{w.detail}</p>}
          <p className={s.note}>What the witness says.{w && final ? (final !== "refer" ? " One of three votes; it agrees." : w.pick ? " One of three votes." : " It makes no call, so Seer refers.") : " One of three votes."}</p>
        </div>
      </div>
      <div className={s.row}>
        <div className={s.who}><b>Physics</b><span>2D impulse sim, ABC</span></div>
        <div className={s.what}>
          {phys?.P_A != null ? (
            <>
              <p className={s.main}>{physPick && <i className={`sw ${physPick}`} />}{physPick === "A" ? `${pct(phys.P_A)} story A` : `${pct(1 - phys.P_A)} story B`}</p>
              <Lean pA={phys.P_A} />
            </>
          ) : <p className={s.wait}>{waiting}</p>}
          {phys?.accepted && (phys.accepted.A != null || phys.accepted.B != null) && (
            <p className={s.note}>Sims that end at the real wreck: story A {phys.accepted.A ?? 0}, story B {phys.accepted.B ?? 0}{phys.n_per_story ? ` of ${phys.n_per_story} each` : ""}.</p>
          )}
          {agree(physPick) === false && <p className={s.note}>Disagrees with the verdict.</p>}
        </div>
      </div>
      <div className={s.row}>
        <div className={s.who}><b>VLM</b><span>{modelName(vlm?.model)}</span></div>
        <div className={s.what}>
          {vlmPick ? (
            <>
              <p className={s.main}><Pick p={vlmPick} />{vlm?.confidence != null && <span className={s.conf}>{pct(vlm.confidence)} sure</span>}</p>
              {vlm?.reasoning && <p className={s.reason} title={vlm.reasoning}>{vlm.reasoning}</p>}
            </>
          ) : <p className={s.wait}>{vlm ? "No pick" : waiting}</p>}
        </div>
      </div>
      <div className={`${s.final} ${final === "refer" ? s.refer : final ? s[final] : ""}`}>
        {final === "refer" ? <p className={s.big}>Refer to adjuster</p>
          : final ? <p className={s.big}><i className={`sw ${final}`} />Seer: story {final}</p>
          : <p className={`${s.big} ${s.pending}`}>Seer: waiting for both checks</p>}
        <p className={s.rule} title={c.rule || undefined}>
          {final === "refer" ? "The witness, the physics sim and the VLM do not all agree, so a person should look."
            : final ? `The witness, the physics sim and the VLM all pick story ${final}.`
            : "Seer decides only when the witness, the physics sim and the VLM all agree."}
        </p>
      </div>
    </div>
  );
}
