# Seer: deck outline (9 slides, 3-minute pitch)

Colours on every slide: story A is blue, story B is orange, ground truth is green.
- In the CARLA images, car A is a blue car and car B is a **red** car.
- In charts and the UI, story B is drawn orange.

**Timing:** the slides sum to 180 s. The live version is the `docs/pitch.md` script, 2:30, played over slides 1, 2, 3, 5 and 6. Slides 4, 7, 8 and 9 take the last 30 s, or go in the submitted deck only.

Every number below comes from `docs/insurance.md`, where its source is listed. Fill in `[TBD]` from the eval run, and never round up.

---

## 1. Hook: "Two drivers, two stories, no dashcam" (10 s)
- **Visual:** the real aftermath photo in the centre, with two speech bubbles.
  - Blue: "I'd stopped. He swerved into me."
  - Red: "She pulled out right in front of me."
- **Line:** "Who's telling the truth? The wreck already knows."
- **Optional second visual (the fork):** one pre-crash frame, with story A's six imagined futures fanning out left and story B's six fanning right.

## 2. Problem (20 s)
- 6.1M police-reported crashes in the US in 2023 (NHTSA).
- About 30% of drivers have a dashcam (AutoInsurance.com survey, June 2025, n=989). So for most drivers the evidence is two statements and some photos.
  - Footnote on the slide: dashcam ownership is only a proxy, since CCTV or a doorbell camera may still exist.
- When carriers disagree, they arbitrate: in 2025, Arbitration Forums members filed 1.1M arbitration disputes and 2.3M subrogation demands, close to $27B claimed (all lines).
  - The auto share of inter-company disputes was over 85% in 2012.
- The fallback is a reconstruction expert at about $250 to $595/hr (expert directory rates). So that is used only on big claims.
- **Do not say:** "X% of claims are disputed" (no source found) or "$5k per reconstruction" (unverified estimate).

## 3. Demo (60 s, live; see `docs/pitch.md`)
- Seer Studio, Case tab, on a held-out CARLA case.
- The audience votes first. Then Replay: seed tiles stream in, and the belief meter moves.
- Then the rest-position heatmap (blue cloud, orange cloud, green star) and the verdict. Reveal the ground truth.
- Backup: `studio/replay.py` plays the cached run and looks identical.

## 4. How it works: the harness (20 s)
```
statements + aftermath photo
   │
 [Intake · LLM] ─► story A / story B as structured driver actions
   │
 [Physics pre-filter · code] ─► "impossible as told" stops here (no clips spent)
   │
 [Director · LLM] ─► FastPAN2 caption per story (driver inputs only, outcome words banned)
   │
 [FastPAN2 · many seeds from the SAME pre-crash frame] ─► A×K, B×K, neutral, wishful
   │
 [Observe · CV] ─► where each car ended up, valid / invalid clip
   │
 [Judge · math + blind judges] ─► P(A) with interval, or "can't tell"
```
- **Message:** the LLMs write and read, PAN2 imagines, and the numbers decide. The models never decide the verdict alone, and the blind judges never see the stories.
- **Why PAN2:** the input is a photo of the real scene plus a structured caption, so each story gets imagined in *this* intersection, many times.

## 5. Where the world model breaks: physics lab honesty slide (20 s)
- From gate 1 (`docs/gate1.md`), n=4 clips on one CARLA frame, which was not itself a car-to-car crash:
  - 2 of 4 clips followed the story fully and 2 partly.
  - Contact was rendered in 0 to 1 of 4 clips.
  - Endings depend on clip length.
- Strategies tested against CARLA ground truth (S0 plain caption … S3 sim-written caption with physics-checked best-of-K): `[TBD from docs/physics-lab.md]`.
  - Table: end-position error, contact rate, story accuracy per strategy.
- Failure atlas, as rates per crash type: car vanished, car duplicated, no contact, kept driving, first-frame pop `[TBD]`.
- **Message:** "We measure where it breaks, and Seer abstains there." `[confirm with engine: invalid clips excluded, can't-tell rule]`

## 6. Eval results (15 s)
- Ground truth: crashes we staged in CARLA. Each case has a true story and a simulated false story, and the false story's aftermath is rendered too.
- Held-out cases: `[TBD n]`. Cases are balanced by which story is true and by crash type.
- Results table. One row each for Seer, the VLM-only baseline (sees the photo and both stories), the momentum judge alone, and a coin flip. Columns:
  - accuracy on separable cases `[TBD]` (Wilson interval);
  - **wrong-verdict rate** `[TBD]`, the number insurers care about;
  - correct "can't tell" on indistinguishable cases `[TBD]`.
- Receipt: "verdict in `[TBD]` s, `[TBD]` clips, $`[TBD]`".
  - **Gate rule:** if Seer does not beat the VLM baseline, this slide leads with the failure modes instead. Do not hide it.

## 7. Market proof (15 s)
- **Carriers are patenting adjacent pieces:**
  - USAA US12374035B1: simulations from witness testimony, compared for inconsistencies.
  - USAA US12284402B1: synthetic scenario video consistent with recorded footage.
  - Assured US12315020B2: corroboration across parties plus fraud scores.
  - State Farm US12315316B2: forensic simulation of a collision for claims.
- **Incumbents cover the neighbouring steps:**
  - CCC and Tractable do damage estimating, and Tractable also flags story/damage mismatches.
  - Verisk Liability Navigator does liability from structured facts.
  - Arbitration Forums handles the disputes.
- **Prior art we build on:** Kimbrough 2004 (Monte Carlo over competing scenarios) and NFI MC-Crash.
- **Our angle:** many seeds per story, scored against the real wreck, with abstention, and an accuracy number measured on ground truth. The USAA '035 patent already compares generated simulations, so the angle is not "generative video" alone.
- Never say "first".

## 8. Roadmap (10 s)
- **Photo-only path:** remove the cars from a real aftermath photo, re-place them per story, and use the same process for both stories.
- An arbitration exhibit PDF; a recorded-statement check while the adjuster can still ask follow-ups; an SIU signal.
- Real-world validation on CCTV crash datasets, then a pilot on closed claims that have known liability outcomes.

## 9. Ask (10 s)
- "Give us 100 closed, disputed, no-video claims with known outcomes. We'll tell you how often Seer agrees, and how often it knows to say 'can't tell'."
- Team, repo link, demo video link, @IFM_AI.

---

### Judging criteria → slide map
| Criterion | Where |
|---|---|
| Innovation | 1, 4, 7 (story-vs-wreck as a world-model rollout test) |
| Use of PAN2 | 4, 5 (many seeds from a real frame; raw captions; measured limits) |
| Technical implementation | 4, 5, 6 (harness, physics lab, held-out eval) |
| Real-world impact | 2, 7, 9 (claims process, arbitration volumes, pilot ask) |
| Demo & storytelling | 1, 3 (audience votes, live reveal, "can't tell" case) |
| Social traction | X thread in `docs/pitch.md`; the fork image from slide 1 |
