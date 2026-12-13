# Closed-loop steering of FastPAN2 story rollouts

Status log (newest first). Numbers live in `docs/steering.json`; per-step logs are in
`runs/steering/<pair>/<arm>/<story>_s<seed>/events.jsonl`.

## Interim (dev pairs, running)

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
