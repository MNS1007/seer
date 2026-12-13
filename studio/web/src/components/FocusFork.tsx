import { useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useRun } from "../lib/run";
import { hygieneNotes, replacedBy, rerollOf, armClips, carName, isStory, tagOf, validity, type Validity } from "../lib/clips";
import type { Clip } from "../lib/types";
import { useInspector } from "./Inspector";
import RerollToggle from "./RerollToggle";
import Tile from "./Tile";
import { zoom } from "./Lightbox";
import Statement from "./Statement";
import Scrub from "./Scrub";
import s from "./FocusFork.module.css";

const RANK: Record<Validity, number> = { match: 0, valid: 1, warn: 2, observing: 3, bad: 4, pending: 5 };
const best = (list: Clip[], first = false) => [...list].sort((a, b) => (first ? +!!rerollOf(a) - +!!rerollOf(b) : +!!replacedBy(a) - +!!replacedBy(b)) || RANK[validity(a).kind] - RANK[validity(b).kind] || (a.seed ?? 0) - (b.seed ?? 0))[0];

/**
 * Focus view: one replay of each story plays large, side by side; the other seeds wait in a
 * strip either side of the two real frames. Clicking a seed swaps it into focus.
 * No fan lines here: the role-coloured top edges and the A-left, B-right layout carry the fork.
 */
export default function FocusFork() {
  const { run, clips, allClips, firstRolls } = useRun();
  const { open } = useInspector();
  const why = (n: string) => hygieneNotes(allClips.find((c) => c.name === n) || ({} as any));
  const nav = useNavigate();
  const { search } = useLocation();
  const root = useRef<HTMLDivElement>(null);
  const [playing, setPlaying] = useState(true);
  const [pick, setPick] = useState<Record<string, string | null>>({ A: null, B: null });

  const lists = useMemo(() => ({ A: armClips(clips, "A"), B: armClips(clips, "B") }), [clips]);
  // the large replay is the story's typical one: the valid replay at the median distance to the wreck
  const typical = (list: Clip[]) => {
    const ok = list.filter((c) => (firstRolls ? !rerollOf(c) : !replacedBy(c)) && ["match", "valid"].includes(validity(c).kind)
      && typeof (c.ending as any)?.D === "number").sort((a, b) => (a.ending as any).D - (b.ending as any).D);
    return ok.length ? ok[Math.floor((ok.length - 1) / 2)] : undefined;
  };
  const focus = (arm: "A" | "B") => lists[arm].find((c) => c.name === pick[arm]) || typical(lists[arm]) || best(lists[arm], firstRolls);
  const fA = focus("A"), fB = focus("B");
  // a new run resets the choice
  useEffect(() => setPick({ A: null, B: null }), [run?.summary.case_id, run?.summary.run_id]);

  const cs = run?.case;
  const story = run?.story_json || {};
  const who = (arm: "A" | "B") => `Story ${arm}, the ${carName(cs, story[arm]?.teller || arm)}'s driver`;

  const hero = (arm: "A" | "B", c?: Clip) => (
    <figure className={s.hero} data-hero={arm}>
      {c ? <Tile whyRerolled={why} key={c.name} clip={c} tag={tagOf(c, clips)} playing={playing} onOpen={open} size="hero" />
        : <div className={s.waiting}>Replays of story {arm} land here</div>}
    </figure>
  );
  const strip = (arm: "A" | "B") => (
    <div className={`${s.strip} ${s["strip" + arm]}`} style={{ ["--cols" as any]: lists[arm].length <= 4 ? 2 : lists[arm].length <= 6 ? 3 : 4 }} data-mini={lists[arm].length > 6 || undefined} data-strip={arm} aria-label={`Story ${arm} replays`}>
      {lists[arm].map((c) => (
        <Tile whyRerolled={why} key={c.name} clip={c} tag={tagOf(c, clips)} playing={playing} size="thumb"
          selected={c.name === (arm === "A" ? fA : fB)?.name}
          onOpen={() => setPick((p) => ({ ...p, [arm]: c.name }))} />
      ))}
    </div>
  );
  const controls = clips.filter((c) => !isStory(c.arm)).sort((a, b) => a.arm.localeCompare(b.arm) || (a.seed ?? 0) - (b.seed ?? 0));

  return (
    <div className={s.wrap} ref={root}>
      <div className={s.statements}>
        <Statement arm="A" who={who("A")} text={run?.stories?.A} />
        <Statement arm="B" who={who("B")} text={run?.stories?.B} />
      </div>
      <div className={s.heroes}>
        {hero("A", fA)}
        {hero("B", fB)}
      </div>
      <div className={s.lower}>
        {strip("A")}
        <figure className="frame">
          <figcaption>Start frame <span>sent to every replay</span></figcaption>
          <button className="img" onClick={() => zoom({ src: run?.start_frame?.url || cs?.pre_crash || "", title: "Start frame", note: "sent to every replay" })} title="Click to enlarge">
            {run?.start_frame?.url || cs?.pre_crash ? <img src={run?.start_frame?.url || cs?.pre_crash || ""} alt="Start frame sent to FastPAN2" /> : null}
          </button>
        </figure>
        <figure className="frame truth">
          <figcaption><i className="sw truth" />Real wreck <span>where the cars stopped</span></figcaption>
          <button className="img" onClick={() => cs?.aftermath && zoom({ src: cs.aftermath, title: "Real wreck", note: "where the cars stopped", truth: true })} title="Click to enlarge">
            {cs?.aftermath ? <img src={cs.aftermath} alt="Real aftermath" /> : null}
          </button>
        </figure>
        {strip("B")}
      </div>
      <div className={s.foot}>
        {controls.length > 0 && (
          <div className={s.controls}>
            <span className={s.ctlLabel}>Controls<small>no story, to check the model isn't guessing</small></span>
            {controls.map((c) => <div key={c.name} className={s.ctlTile}><Tile whyRerolled={why} clip={c} tag={tagOf(c, clips)} playing={playing} onOpen={open} size="thumb" /></div>)}
          </div>
        )}
        <RerollToggle />
        <Scrub scope={root} playing={playing} setPlaying={setPlaying} />
      </div>
    </div>
  );
}
