import { pct } from "../lib/api";
import { pickOf, witnessRead } from "../lib/corroboration";
import type { Corroboration, Side } from "../lib/types";
import s from "./Corroboration.module.css";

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
          {w ? <p className={s.main}>{w.pick && <i className={`sw ${w.pick}`} />}{w.text}</p> : <p className={s.wait}>{done ? "Not recorded for this run" : "Replaying both stories"}</p>}
          <p className={s.note}>What the witness says.{w && final && final !== "refer" ? (w.pick ? (w.pick === final ? " It agrees with the verdict." : " It disagrees with the verdict.") : " It does not decide.") : ""}</p>
        </div>
      </div>
      <div className={s.row}>
        <div className={s.who}><b>Physics</b><span>2D impulse sim, ABC</span></div>
        <div className={s.what}>
          {phys?.P_A != null ? (
            <>
              <p className={s.main}>{physPick && <i className={`sw ${physPick}`} />}{pct(1 - phys.P_A)} story B</p>
              <Lean pA={phys.P_A} />
            </>
          ) : <p className={s.wait}>{waiting}</p>}
          {agree(physPick) === false && <p className={s.note}>Disagrees with the verdict.</p>}
        </div>
      </div>
      <div className={s.row}>
        <div className={s.who}><b>VLM</b><span>{vlm?.model || "GPT-6.3 Astra"}</span></div>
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
        <p className={s.rule}>{c.rule ? c.rule[0].toUpperCase() + c.rule.slice(1) + "." : final === "refer" ? "The checks disagree, so a person should look." : final ? "The physics sim and the VLM agree." : "The verdict needs the physics sim and the VLM; FastPAN2 alone never decides."}</p>
      </div>
    </div>
  );
}
