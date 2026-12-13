# PAN as a tool for the reasoner: does showing a VLM FastPAN2's replays help it pick the true story?

Status: protocol fixed before any V+P call (13:58). Results are added below it after the runs.

## Starting point (known before this protocol)

The VLM-only baseline (docs/vlm-baseline.md on the baseline branch) is at ceiling: gpt-6.3-astra, gemini-4-carbon
and claude-fable-5-2 each call 22/22 held-out cases and 58/58 overall correctly (11/11 and 29/29 pair flips). On full
evidence V+P can only tie or hurt. So the test has three parts:

1. **Do-no-harm (held-out, full evidence).** Does adding PAN replays ever turn a correct call wrong or into an
   abstention? Reported as per-case changes against V, plus mean confidence.
2. **Headroom test (degraded evidence).** Degrade the aftermath the way real claims are degraded (low-resolution
   still), choose the level on calibration pairs with V only, then compare V vs V+P vs shuffled on held-out at that
   level. Added because V hit ceiling, before any V+P result was seen.
3. **Secondary headroom arm: aftermath only** (the baseline's `after_only` mode: no pre-crash image), V vs V+P vs
   shuffled on held-out. Confound: PAN frames are generated from the pre-crash frame, so a gain here can come from
   scene information (where the cars started) rather than from PAN's physics.

## Arms

- **V**: the baseline prompt (`baseline/vlm.py` `PROMPT`, byte-identical, copied into `vlm_pan/run.py`), same images
  (`pre_crash.png`, `aftermath.png`), same call path `llm._FN[prov](model, prompt, None, images, True, 16000)`, same
  models and settings, one retry on API error or bad JSON only. For full evidence and `after_only` the baseline's
  cached records (runs/vlm_baseline/) are the V arm (not re-run). For the degraded arm V is run here with the same code.
- **V+P frames**: V's prompt with one block inserted just before the final "Reply with JSON only" line, and 8 more
  images appended after V's images:

  > Additional evidence: replays from a video world model (FastPAN2). Starting from image 1, the world model was
  > asked to play out each statement. Images 3-6 are the final frames of 4 independent replays of statement A (where
  > the world model predicts the cars end up if statement A is true). Images 7-10 are the final frames of 4
  > independent replays of statement B. World-model replays can be imperfect (cars may drift, distort or vanish).
  > Use them as one input when comparing each statement with where the cars actually stopped in image 2.

  In `after_only` mode the image numbers shift down by one (aftermath = image 1, replays = images 2-9) and "Starting
  from image 1" becomes "Starting from the scene 3 s before the crash (not shown)".
- **V+shuffled (control)**: identical text and images, but the A and B replay sets are swapped under the labels
  (images 3-6 are story B's replays, 7-10 story A's). If the verdicts follow the labels, the model uses the replays.
  If unchanged, either the model ignores them or the replays carry little story signal; pan-judge found the story
  moves PAN's endings about a third as much as the seed does, so an unchanged control cannot separate those two.
- **V+P video** (gemini-4-carbon, 4+4 clips inline): only if time remains after the above; not expected.

## PAN clips (frozen rule)

- Arm **S1** from pan-judge (runs/physics_lab/<pair>/S1/), the only arm covering all 11 held-out pairs.
- Per pair: the **4 lowest seeds whose A and B clips are both tracker-`valid`** (`ending.json`). Same seeds for both
  stories. No selection on `strict`, `pick`, distances or how the frame looks. `last_frame.png` is the raw PAN frame
  (no overlays). sideswipe_t10_j10_v1_rA has exactly 4 such seeds (3, 5, 6, 9).
- PAN clips are made per pair from the start frame and statements, so `_tx` and `_ty` get identical replay images;
  only the aftermath differs. Pair flips stay the key metric.
- Calibration pairs have no S1 clips; calibration is used only to choose the degradation with V.

## Degradation (chosen on calibration, V only)

- Aftermath downscaled to W px wide (aspect kept, area filter), then upscaled back to 1248x704 (bicubic), saved as
  PNG in runs/vlm_pan/degraded/. Pre-crash image stays full resolution (the insurer has it; PAN replays start from it).
- Levels W in {96, 48, 24}, run with gpt-6.3-astra on the 28 calibration cases (14 pairs from docs/pan-judge.md).
- Rule: pick the level whose Astra calibration accuracy over all cases (correct / 28) is closest to 70%; ties go to
  the milder (larger W) level. If every level is >= 90%, pick W = 24; if every level is <= 50%, pick W = 96.
- Then on held-out at that level: V, V+P, V+shuffled for astra and carbon.

## Metrics (held-out, 22 cases, 11 pairs)

Per model and arm: accuracy on decided, decided %, wrong-verdict rate (wrong / all), pair flips (both `_tx` and `_ty`
right), wrong flips, Wilson 95% intervals, mean confidence. Per-case discordance against V: cases that went
right -> wrong / right -> abstain / wrong-or-abstain -> right. Shuffled: share of decided verdicts that follow the
shuffled labels' replays vs V.

Models: gpt-6.3-astra (effort high, the client default; images sent at the API default detail, same as the baseline),
gemini-4-carbon (default thinking). Fable only if time. Cache: runs/vlm_pan/ (one json per call).
Never shown to any model: truth.json, false_aftermath.png, clip.mp4, meta.json beyond car colours.
