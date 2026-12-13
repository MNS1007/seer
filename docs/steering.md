# Closed-loop steering of FastPAN2 story rollouts

Status log (newest first). Numbers live in `docs/steering.json`; per-step logs are in
`runs/steering/<pair>/<arm>/<story>_s<seed>/events.jsonl`.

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

**Arms.** All arms use the same seeds and the same caption family: pan_prompts `rich_pos`, which is the "only these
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

```
python3 -m steer.run gen --pairs leftturn_t10_j189a_v0_rA tbone_t10_j23b_v0_rB --seeds 1 2 3 --workers 4
python3 -m steer.run score --jobs 4
python3 -m steer.run sheet --pair tbone_t10_j23b_v0_rB --seed 1
```
