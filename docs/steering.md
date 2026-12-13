# Closed-loop steering of FastPAN2 story rollouts

Status log (newest first). Numbers live in `docs/steering.json`; per-step logs are in
`runs/steering/<pair>/<arm>/<story>_s<seed>/events.jsonl`.

## 13:32 final: held-out (3 frozen pairs = 6 cases, K = 10), V0 vs V0r only (the steered arm failed the gate)

Held-out pairs are the first three on the frozen list in `docs/pan-judge.md`: tbone_t10_j189a_v0_rA,
leftturn_t10_j532a_v0_rA and tbone_t10_j23c_v0_rA.

| Arm | Videos | Tracker-valid | Duplicate subject car | Vanished | Contact | End err true / false (m) | Votes correct / wrong / abstain | Cases decided | Wrong calls | Pair flips (median rule) |
|---|---|---|---|---|---|---|---|---|---|---|
| V0 | 60 | 57/60 | 10/60 | 3/60 | 56/60 | 4.88 / 8.72 | 35 / 19 / 6 | 2/6 | 0 | 2/3 |
| **V0r** | 60 | **59/60** | **5/60** | **1/60** | 56/60 | 4.76 / 8.83 | 37 / 21 / 2 | **3/6** | **0** | 2/3 |

Per case (true-story votes : false-story votes):

| Case | V0 | V0r |
|---|---|---|
| leftturn_j532a tx | 3:7 | 3:7 |
| leftturn_j532a ty | 6:4 | 6:4 |
| tbone_j189a tx | 7:2, called | 8:2, called |
| tbone_j189a ty | 6:3 | 5:5 |
| tbone_j23c tx | 7:1, called | 8:1, called |
| tbone_j23c ty | 6:2 | 7:2, called |

The re-roll is not free of noise. On tbone_j189a ty, replacing two invalid seeds turned 6:3 into 5:5.

## Recommendation

1. **Don't use the closed loop for the judge.** On dev at K = 10, steering (kr) decided 1/4 cases against V0's 3/4,
   and its votes were 24/40 correct against 33/38. The template-only control (krt) did just as badly. Steering also
   did *not* measurably improve story adherence. At t = 1.5 and 2.0 s before the gate, the error against the story-only
   sim is 3.44 m for V0, 3.43 m for kr and 3.42 m for krt (left-turn dev pair, n = 24-27 samples; the T-bone pair gates
   before 1.5 s). The earlier 1.59 m against 1.83 m came from samples before the first restart, which kr and krt share,
   so it says nothing about steering. What the chained arms lose is the post-contact slide, and the slide is where the
   stories separate.
2. **V0r buys validity, not separation.** V0r is V0 plus a tracker-only validity re-roll: re-roll with seed+1000 if a
   blue or red car is lost or duplicated, up to 2 times, with the same rule for both stories and no position
   criterion.
   - It cost 16 extra clips over 100 chains (dev 7/40, held-out 9/60).
   - Valid: 39/40 to 40/40 on dev and 57/60 to 59/60 on held-out. Abstentions on held-out: 6 to 2.
   - Vote accuracy is unchanged: held-out 35/54 (65%) for V0 against 37/58 (64%) for V0r.
   - Held-out decided cases went 2/6 to 3/6, but that is one case crossing p < 0.1 (6:2 to 7:2), while another went
     6:3 to 5:5. Treat it as within noise.
   - "0 wrong calls" is fragile: leftturn_j532a tx sits at 3:7 *against* the truth in both arms, one vote short of a
     wrong call.
   - Use V0r as cheap hygiene, not as a fix for separation.
3. **Never use a scene-only final clip.** It makes PAN drive the cars through each other and off the frame.

**Scope of the negative result.**

- It covers one cut length (1.0 s), about one steered step per chain (the cars come within 4 m by about 1.2 s on
  T-bone and 2.2 s on left turn), and 2 dev pairs at K = 10.
- V0 here is the pan_prompts `rich_pos` builder caption, not pan-judge's S1, so these numbers are not comparable with
  `docs/pan-judge.md`.
- `D` here is physics/run_lab's `D`: sigma 3.5 m / 45 deg, heading compared mod 180 because tracker headings are
  axial. pan_judge's `d_full` wraps heading at 360.
- Held-out V0r was run although the gate text said "V0 only"; it is a non-steered control and needs no LLM calls.
- "Extra car" in every table means a **duplicate blue or red car-sized blob (tracker)**. Non-subject vehicles, such as
  the white car in the chained clips on the contact sheet, are **not measured** here.

**Dashboard.** The loop logs are `runs/steering/<pair>/<arm>/<story>_s<seed>/events.jsonl`, using seer.engine's keys
plus a `caption` stage. The studio server only lists `runs/<case>/<run>/` directories that contain a `run.json`, so
these runs are **not visible** on the Reasoning page as they stand.

Budget used: 322 of 450 Reactor clips and 147 of 200 LLM calls.

## 13:25 dev result at K = 10 (matched seeds 1-10, 2 dev pairs = 4 cases): steering does not help separation

Votes are per case. Each seed votes for the story whose ending is closer to that case's aftermath (playbook D, valid
clips only); a seed abstains if either story's clip is tracker-invalid. A case is decided when the one-sided sign test
gives p < 0.1.

| Arm | Videos | Steered steps | Re-rolls (A / B) | Seconds | Tracker-valid | Duplicate subject car | Vanished | Contact | Still moving at end | Adherence (m) | End err true / false (m) | Votes correct / wrong / abstain | Cases decided | Wrong calls |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **V0** single 8 s | 40 | 0 | 0 / 0 | 8.0 | 39/40 | 5/40 | 1/40 | 39/40 | 2/40 | 1.83 | 4.98 / 6.98 | 33 / 5 / 2 | **3/4** | 0 |
| **V0r** (V0 + validity re-roll) | 40 | 0 | 4 / 3 | 8.0 | **40/40** | **0/40** | 0/40 | 39/40 | 2/40 | 1.83 | 5.03 / 6.99 | **35 / 5 / 0** | **3/4** | 0 |
| V1c1p0kr (steered, keep last, re-roll) | 40 | 1.02 | 3 / 5 | 6.0 | 40/40 | 8/40 | 0/40 | 38/40 | 5/40 | 1.59 | 5.54 / 7.18 | 24 / 16 / 0 | 1/4 | 0 |
| V1c1p0krt (same, template only, no LLM) | 40 | 0 | 5 / 4 | 6.0 | 38/40 | 6/40 | 2/40 | 38/40 | 5/40 | 1.59 | 5.44 / 6.90 | 21 / 15 / 4 | 1/4 | 0 |
| V1c1p0k (seeds 1-3) | 12 | 1.0 | 0 | 6.0 | 11/12 | 1/12 | 1/12 | 12/12 | 1/12 | 1.62 | 5.39 / 6.65 | 5 / 5 / 2 | 0/4 | 0 |
| V1c1p0 (neutral final, seeds 1-3) | 12 | 1.0 | 0 | 8.5 | 3/12 | 7/12 | 9/12 | 10/12 | 7/12 | 1.60 | 18.5 / 17.1 | 0 / 0 / 12 | 0/4 | 0 |
| V1c2p5 (spec'd cut, seeds 1-3) | 12 | 0 | 0 | 8.2 | 5/12 | 6/12 | 7/12 | 7/12 | 7/12 | 2.24 | 9.9 / 10.4 | 4 / 0 / 8 | 0/4 | 0 |
| V2 (full steps, seeds 1-3) | 12 | 0 | 0 | 10.1 | 10/12 | 2/12 | 2/12 | 12/12 | 4/12 | 2.24 | 9.8 / 11.8 | 4 / 4 / 4 | 0/4 | 0 |

Per case (true-story votes : false-story votes):

| Case | V0 | V0r | kr |
|---|---|---|---|
| leftturn tx | 7:3 | 7:3 | 5:5 |
| leftturn ty | 8:2, called | 8:2, called | 3:7 |
| tbone tx | 9:0, called | 10:0, called | 10:0, called |
| tbone ty | 9:0, called | 10:0, called | 6:4 |

**The pre-registered held-out gate fails.** kr is valid 40/40 against V0's 39/40, but its votes are 24/40 correct
against 33/38, and it decides 1/4 cases against 3/4. **Held-out runs V0 and V0r only; no steered held-out clips.**

Why it fails (contact sheet `docs/steering.png`, bottom block: tbone seed 2, rows V0 A/B, kr A/B, krt A/B):

- **V0's two stories end visibly differently.** For story A the red car ends above the blue one; for story B the blue
  car ends above, turned the other way.
- **In both chained arms the cars meet, stick and stop almost where they met, for both stories.** The ending
  collapses to the meeting point, so the story information carried by the slide is lost. Re-timing a 5 s caption from a
  mid-approach frame leaves PAN about 1-2 s of "after" text and little momentum to carry.
- **A white extra car also drives in at the top in the chained clips.** The re-roll rule does not catch it, because
  the tracker only checks blue and red blobs.
- **The adherence column (1.59 m against 1.83 m) is mostly made of samples before the first restart.** It is
  superseded by the 1.5-2.0 s comparison under Recommendation: V0 3.44 m, kr 3.43 m, krt 3.42 m, so there is no
  steering gain. No Astra note was rejected by the lint (0 rejections in the kr logs).
- **The neutral final clip (V1c1p0, V1c2p5) is the worst arm.** Told nothing about motion, PAN drives the cars through
  each other and off the frame (top block of the sheet).

**Validity re-roll on the single shot (V0r) fixes validity (separation unchanged; see Recommendation).** It re-rolls a seed when the tracker loses a car or sees
a duplicate. It costs 7 extra clips out of 40 and takes tracker-valid to 40/40 with 0 duplicate subject cars. Votes go 35/5 with no
abstentions, against 33/5/2. Decided cases stay 3/4 with 0 wrong.

Caveat on pairing: a re-rolled seed uses seed+1000r, so that story's clip is not strictly same-seed paired with the
other story's.

Budget so far: 301 of 450 Reactor clips (`runs/steering/ledger.jsonl`) and 147 of 200 LLM calls.

Example videos:

- V0, tbone seed 2: `runs/steering/tbone_t10_j23b_v0_rB/V0/A_s2/stitched.mp4` and `.../V0/B_s2/stitched.mp4`
- kr, tbone seed 2: `runs/steering/tbone_t10_j23b_v0_rB/V1c1p0kr/A_s2/stitched.mp4` and `.../B_s2/stitched.mp4`
- Steered loop with logs, leftturn seed 1: `runs/steering/leftturn_t10_j189a_v0_rA/V1c1p0kr/A_s1/`
  (`events.jsonl` holds the frame used, the observer verdict and the rewritten caption for each step)
- Neutral-final failure: `runs/steering/leftturn_t10_j189a_v0_rA/V1c1p0/A_s1/stitched.mp4`

**Keep-last caveat.** In the k arms the footage after the gate runs under the step's story-arm builder caption. That
caption has the same wording family as V0, and it carries Astra's pre-contact notes only in event 0. No LLM text is
written after the gate. This is a deviation from "scene and subjects only after contact", and it is disclosed here. In 34 of the 37 kr chains
that gated in a steered step, the gate falls inside event 0's time window, so Astra's pre-contact speed/heading notes
are in the caption while contact happens. The notes never describe contact, but they are present. krt has no LLM text
at all and scores the same, so it is the clean control.

## 13:05 decision rule (written before dev K = 10 is scored)

At 1-3 matched dev seeds, the keep-last arms fix the rendering problem:

| Arm | Tracker-valid | Paired votes correct | Pair flips |
|---|---|---|---|
| V1c1p0kr | 12/12 | 8/12 | 1/2 |
| V1c1p0k | 11/12 | 5/10 | 1/2 |
| V0 | 11/12 | 8/10 | 2/2 |

kr is not better than V0 on votes yet, so the held-out gate is not met.

Two controls are added so that any gain can be attributed:

- **V0r:** V0 with the same validity-only re-roll rule.
- **V1c1p0krt:** the same cuts, re-timed captions and re-rolls as kr, but no Carbon or Astra. This is plain
  short-horizon re-anchoring.

**Rule for running kr on held-out.** On dev at seeds 1-10, all of these must hold:

1. kr tracker-valid >= V0.
2. kr paired-vote correct rate >= V0's.
3. kr wrong calls (sign test p < 0.1 per case) <= V0's.
4. kr beats both V0r and V1c1p0krt on correct votes.

Otherwise held-out runs V0 only (it is already generating) and the steering result is reported as negative.

## 12:52 interim: dev pairs at K = 3 (V0 has more seeds landing): chaining into the collision breaks rendering

Scored on the remote box with the same tracker -> `ending` pipeline for every arm (`docs/steering.json`).

| Arm | Videos | Steered steps per chain | Tracker-valid | Extra car | Vanished | Contact | Adherence before contact (median m) | End err true / false (m) | Paired seed votes correct | Pair flips |
|---|---|---|---|---|---|---|---|---|---|---|
| V0 single 8 s | 24 | 0 | 23/24 | 4/24 | 1/24 | 23/24 | 1.92 | 4.98 / 7.00 | 18/22 | 1/2 (2 called) |
| V1c2p5 | 12 | 0.0 | 5/12 | 6/12 | 7/12 | 7/12 | 2.24 | 9.9 / 10.4 | 4/4 | 0/2 (0 called) |
| V1c1p0 | 12 | 1.0 | 3/12 | 7/12 | 9/12 | 10/12 | **1.60** | 18.5 / 17.1 | 0/0 | 0/2 (0 called) |
| V2 | 12 | 0.0 | 10/12 | 2/12 | 2/12 | 12/12 | 2.24 | 9.8 / 11.8 | 4/8 | 0/2 (2 called) |

What I see:

- **Steering does help before contact.** V1c1p0 is the only arm with a real steered step. Its position error against
  the story-only sim, measured before the gate, is 1.60 m, against 1.92 m for V0. Astra's notes are sensible, e.g.
  "the blue sedan is moving at 22 km/h instead of about 6 km/h" leads to the note "slows to about 6 km/h and creeps
  right while waiting to turn left".
- **The neutral final clip ruins the ending.** The contact sheet is `docs/steering.png`: rows are V0 A/B, V1c1p0 A/B
  and V2 A/B, for leftturn seed 1. Once the caption says nothing about motion, PAN drives the two cars *through* each
  other and off the frame. Most V1 videos therefore end with a car missing (vanished 7-9 of 12). Each restart also
  loses scene detail: the yellow box-junction grid fades by the second regenerated frame.
- **V2 is a re-anchoring control, not steering.** On both dev pairs the 4 m gate falls inside the first 5 s clip.
- **Next arms (running):** V1c1p0k keeps the gated step's whole clip, so the post-contact part is PAN's own rollout
  under the same story-arm caption family as V0, with no notes after contact. V1c1p0kr does the same and also re-rolls a
  step whose tracker check fails (car lost, duplicate car). The re-roll uses the same rule for both stories and has
  no position criterion.

## Design

**Question.** Does splitting a story rollout into short steps, with a frontier model steering between steps, make
FastPAN2 keep each driver's claimed motion better? If it does, do PAN's own endings separate the two stories better
than a single 8 s clip?

**Arms.** The arm list grew during the run: V0r and the k/r/t variants were added. See Commands for the naming.
All arms use the same seeds and the same caption family: pan_prompts `rich_pos`, which is the "only these
two cars" wording. In the prompt-lab extras log it had the fewest extra cars with a usable n: EA 1/8, EB 1/7, EC 2/6,
R3 8/24.

| Arm | What it does |
|---|---|
| V0 | Single 8 s clip from the pre-crash frame (cached prompt-lab EA clips are reused where the spec matches). |
| V1c2p5 | 5 s steps, cut at 2.5 s. This is the spec'd arm. |
| V1c1p0 | 5 s steps, cut at 1.0 s. Added because the story sims put the cars within 4 m by about 1.25 s (T-bone) and 2.2 s (left turn), so a 2.5 s cut leaves almost nothing to steer. |
| V2 | Full 5 s steps restarted from `last_frame`. The 4 m gate is reached inside the first clip on both dev pairs, so V2 is "5 s clip + 5 s unsteered clip" with no steered step. |

**Loop (V1/V2).** Each step runs these in order:

1. Generate a 5 s clip from the current frame.
2. Extract the cut frame by exact frame index (1248x704 PNG).
3. Track both cars on the kept segment with `physics.track`.
4. Contact gate: if the tracked outline gap is at most 4 m, cut there and stop steering. The gap is measured
   rectangle to rectangle, not centre to centre. The gate uses tracker geometry, never the LLM.
5. Otherwise, gemini-4-carbon (video inline, fps 8, thinking medium) reports rendering anomalies on the kept segment:
   extra vehicles, vanished or morphed cars, camera motion.
6. gpt-6.3-astra (Responses API, strict json_schema, effort high) writes short notes that restate speeds and headings
   or correct them. Its inputs are the teller's statement, the claimed remaining actions, the tracked poses now, the
   story-only sim pose at this story time (only while the sim has not made contact) and the observer's anomalies.
7. The notes are inserted into the deterministic re-timed builder caption, which is restarted from the tracked poses.
8. The builder's `validate` checks the caption (outcome-word lint, 7 keys, timing). If it fails, the step uses the
   plain template.

After the gate, one final 5 s clip runs from the last kept frame. Its caption is the same neutral template for both
stories: the scene, the subjects and where the cars are, with no motion instructions. The collision and the slide are
PAN's alone.

**Honesty guards in code.** The guards are in `steer/loop.py`:

- `StorySim` drops the sim's contact, rest and post-contact data and returns poses only before its own contact time.
- Aftermath files, truth rest and `true_story` are never read during generation. Truth is read only in
  `steer/run.py score`.

## Commands

Arm names:

- `V0`: single 8 s clip.
- `V0r`: V0 with the validity re-roll.
- `V1c<cut>`: short steps with a scene-only final clip.
- `k` suffix: keep the gated step whole.
- `r` suffix: re-roll a step whose rendering broke.
- `t` suffix: template only, no LLM.
- `V2`: full steps from `last_frame`.

```
# generate (laptop: Reactor + LLM)
python3 -m steer.run gen --pairs leftturn_t10_j189a_v0_rA tbone_t10_j23b_v0_rB --seeds 1 2 3 4 5 6 7 8 9 10 \
    --arms V0 V0r V1c1.0kr V1c1.0krt --workers 4
python3 -m steer.run gen --pairs tbone_t10_j189a_v0_rA leftturn_t10_j532a_v0_rA tbone_t10_j23c_v0_rA \
    --seeds 1 2 3 4 5 6 7 8 9 10 --arms V0 V0r --workers 3
# score (anywhere with the cases; STEER_CASES / STEER_OUT point at other copies, e.g. the scoring VM)
python3 -m steer.run score --pairs leftturn_t10_j189a_v0_rA tbone_t10_j23b_v0_rB --seeds 1 2 3 4 5 6 7 8 9 10 --set dev
python3 -m steer.run score --pairs tbone_t10_j189a_v0_rA leftturn_t10_j532a_v0_rA tbone_t10_j23c_v0_rA --set heldout
# contact sheet
python3 -m steer.run sheet --pair tbone_t10_j23b_v0_rB --seed 2 --arms V0 V1c1p0kr V1c1p0krt
```
