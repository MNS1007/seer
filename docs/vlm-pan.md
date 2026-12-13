# PAN as a tool for the reasoner: does showing a VLM FastPAN2's replays help it pick the true story?

Status: protocol committed before any V+P call (commit b3de890, 13:45; first V+P call 13:46). Results are added
below it after the runs. Section times below are commit times from `git log`.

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

## Addendum (commit 02cb6a1, 13:53; before any screening call)

At this point Astra's full-evidence V+P verdicts (22/22) had been printed and read; no degraded-condition V+P
result existed yet.

The w24 rule above picked W = 24 (Astra calibration 96 px 28/28, 48 px 28/28, 24 px 25/28), so the low-res arm has
little headroom. More degradations, each applied identically to V, V+P and shuffled:

- `nospeed`: speeds stripped from both statements (`strip_speeds`: "at about 22 mph", "about 4 mph," etc. removed;
  actions such as "waiting to turn", "barely rolling", "swerved" kept). Both stills kept. Confound: PAN replays were
  generated from the full statements, so they carry the speed information the V+P text no longer has.
- `crop`: aftermath cropped to the two cars (largest red and largest blue blob found in the aftermath image itself,
  12 px margin, no truth file used), upscaled to 768 px on the long side; pre-crash full.
- `lo160`: both stills downscaled to 160 px wide.
- `obl`: oblique-camera stills from data/cases_oblique/ (prompt says "fixed pole-mounted camera" instead of "fixed
  overhead camera", in all three arms); PAN replays from the oblique arm O1 (runs/pan_judge_oblique/<pair>/S1/), same
  frozen 4-lowest-paired-valid-seeds rule. Held-out on oblique = 9 pairs (18 cases), calibration = 13 pairs.
- `ns_crop`: nospeed + crop together.

**Screening** (calibration, V only, astra and carbon). **Selection rule:** a degradation goes to held-out if for at
least one of the two models V's calibration accuracy over all cases is <= 85% or its pair flips are <= 80% of pairs.
Every selected degradation is run on held-out once (V, V+P, shuffled; astra and carbon) and every one is reported.
Held-out is not used to choose anything.

**Product-level row (secondary).** Seer without PAN = VLM V verdict + physics; Seer with PAN = VLM V+P verdict +
physics. Rule (same for both): verdict only when the VLM and the physics ABC verdict agree on A or B, otherwise refer to
an adjuster. Physics verdict per case from runs/pan_judge/abc_all.json (overhead) or abc_oblique.json (oblique), eps =
3.0 m: A if acc_A > acc_B, B if acc_B > acc_A, else none (refer). Reported: decided %, accuracy on decided, wrong
verdicts, refer rate. Caveat: physics ABC compares against the rest poses in truth.json (an exact reading of the
undegraded aftermath), so this leg is not degraded and is optimistic compared with a real deployment.

**Hard / obstacle cases** (data/cases_hard/, data/cases_obstacle/, from another agent), if they land in time: V first,
then PAN replays (prompt builder "rich", K = 4 per story, Reactor concurrency 2) and V+P plus shuffled on all pairs
(not only V failures, so the comparison is not selected on V's errors; V-failure pairs reported as a subset).
Reported separately from the degraded-evidence conditions.

## Addendum (commit 6ec7b44, 14:03; Gemini outage; more calibration conditions)

At this point only full-evidence V+P results (Astra) had been read; no degraded-condition held-out V+P result was read.

- gemini-4-carbon returns HTTP 402 (prepaid credits used up) since about 13:50; every Carbon call after that failed
  (195 records, moved to runs/vlm_pan/failed_carbon_402/, never scored). **Second model is now claude-fable-5-2**
  (effort high, same prompt and call path). Carbon is missing from every row after the outage; it is added back if
  credits return.
- Astra calibration screening (V only): w96 28/28, w48 28/28, w24 25/28 (3 abstain, 11/14 flips), nospeed 28/28,
  crop 26/28 (2 abstain, 12/14), lo160 28/28, obl 26/26. Under the 14:05 rule only **w24** qualifies (flips 11/14 <= 80%).
- More calibration conditions, same selection rule, screened before any held-out run of them: `ns_w24` (no speeds +
  24 px aftermath), `obl_ns` (oblique + no speeds), plus `ns_crop`. Fable is screened on w24, crop, ns_crop, ns_w24,
  obl_ns. A condition is selected if either model meets the rule.
- Obstacle cases (3 pairs, data/cases_obstacle/): V run first (Astra 6/6, 3/3 flips). PAN replays from
  `vlm_pan.gen_obstacle` (R3 + one sentence giving the parked van's colour, place in the frame and distance to the nearest
  car, from its start-frame pose only), K = 4 per story, seeds 1-4, no tracker filter (the tracker is not validated with
  a third vehicle), Reactor concurrency 2.

## Calibration screening result and selection (commit 4db1fc1, 14:12, before any held-out run of these conditions)

V only, accuracy over all calibration cases / pair flips (wrong verdicts in brackets):

| Condition | Astra | Fable |
|---|---|---|
| full (baseline) | 28/28, 14/14 | 28/28, 14/14 |
| w96 / w48 aftermath | 28/28, 14/14 / 28/28, 14/14 | - |
| w24 aftermath | 25/28, 11/14 (0 wrong) | 27/28, 13/14 (1 wrong) |
| nospeed | 28/28, 14/14 | - |
| crop | 26/28, 12/14 | 28/28, 14/14 |
| lo160 both stills | 28/28, 14/14 | - |
| obl | 26/26, 13/13 | - |
| ns_crop | 25/28, 11/14 (0) | 25/28, 11/14 (3 wrong) |
| **ns_w24** | **14/28, 4/14 (0 wrong, 14 abstain)** | 25/28, 11/14 (3 wrong) |
| obl_ns | 26/26, 13/13 | 24/26, 11/13 (2 wrong) |

Selected for held-out by the 14:05 rule: **w24, ns_crop, ns_w24** (obl_ns misses: Fable 92% and 85% flips).
Gemini outage window: HTTP 402 from about 13:50 to about 14:10; Carbon is back and is being run on held-out and on
the calibration screen for the selected conditions.

## Addendum (commit 6132dcc, 14:25): post-hoc placebo arm (added after seeing that shuffled = V+P under ns_w24 / w24 for Astra)

`sham`: identical prompt and PAN wording, but each of the 8 replays is shown at its **first** frame (the start of the
PAN clip, before any motion), so the model gets 8 extra sharp views of the scene in PAN's rendering but no predicted
ending. Astra only, ns_w24 and w24, held-out. Labelled post-hoc. If sham recovers as much as V+P, the gain comes from
extra images / scene reference, not from what PAN predicts.

## Addendum (commits 6f3aceb 14:28, 5da144c 14:35): hard sets (each reported separately, never pooled with held-out)

- Cache keys include the condition (`obst`, `hard`), so obstacle calls never reuse main-dataset entries with the same
  case id; images are read from data/cases_obstacle/ (checked: the built image paths point there).
- **Chain set** (data/cases_hard/, 2 pairs `_chain`, a moving black van makes a second impact in variant Y only): V on
  astra, fable, carbon; PAN clips from the CARLA agent (runs/pan_hard/<pair>/R3van/, R3 + van sentence), the 4 lowest
  seeds with both stories' clips present, no tracker filter; V+P and shuffled.
- **Equal-travel set** (pre-registered now, before any call on it): 5 pairs `_eq3p0` (travel differs by at most 2.5 m
  per car between X and Y). Same models, arms and clip rule (runs/pan_hard/<pair>/R3/). Metrics as for held-out, with
  pair flips the key one; V-failure pairs reported as a subset, but all pairs are run.
- **Post-hoc placebo `sham`** (14:35) result on held-out is reported with the main table.

## Results (commit f9b0118, 14:58; revised after review). Numbers from docs/vlm-pan.json (`python3 -m vlm_pan.run score`)

**Answer: no. PAN's replays, shown as last-frame stills, do not measurably help a frontier VLM pick the true
story** (the inline-video arm was never run). Where adding replays helps (Astra on a blurred aftermath), the
shuffled-label control and the post-hoc sham placebo (replay *first* frames, so no predicted ending) help exactly as
much. So the gain comes from the extra images and/or the added prompt paragraph (sham carries both), not from what PAN
predicts for each story. Astra's whole V shortfall was abstention (0 wrong), so sham, not V, is the fair baseline for
it, and V+P = sham. For Fable, V+P vs shuffled has no consistent direction (+2, -2, -1, -2 cases across w24, ns_crop,
ns_w24, after_only); differences are 1 to 3 cases and not significant at n = 22.

### Held-out (11 frozen pairs, 22 cases). Cell = correct / 22 (wrong, abstain), pair flips / 11

| Condition / model | V | V+P | V+shuffled | sham (post-hoc) | P vs V: right->wrong / right->abstain / not right->right | shuffled vs P: verdicts changed |
|---|---|---|---|---|---|---|
| full / astra | 22 (0w, 0ab), 11 | 22 (0w, 0ab), 11 | 22 (0w, 0ab), 11 | - | 0 / 0 / 0 | 0 |
| full / fable | 22 (0w, 0ab), 11 | 22 (0w, 0ab), 11 | 22 (0w, 0ab), 11 | - | 0 / 0 / 0 | 0 |
| w24 / astra | 18 (0w, 4ab), 7 | 22 (0w, 0ab), 11 | 22 (0w, 0ab), 11 | 22 (0w, 0ab), 11 | 0 / 0 / 4 | 0 |
| w24 / fable | 21 (1w, 0ab), 10 | 22 (0w, 0ab), 11 | 20 (0w, 2ab), 9 | - | 0 / 0 / 1 | 2 |
| ns_crop / astra | 21 (0w, 1ab), 10 | 20 (0w, 2ab), 9 | 21 (1w, 0ab), 10 | - | 0 / 1 / 0 | 2 |
| ns_crop / fable | 22 (0w, 0ab), 11 | 19 (3w, 0ab), 8 | 21 (1w, 0ab), 10 | - | 3 / 0 / 0 | 2 |
| ns_w24 / astra | 12 (0w, 10ab), 3 | 22 (0w, 0ab), 11 | 22 (0w, 0ab), 11 | 22 (0w, 0ab), 11 | 0 / 0 / 10 | 0 |
| ns_w24 / fable | 21 (1w, 0ab), 10 | 18 (2w, 2ab), 8 | 19 (2w, 1ab), 8 | - | 1 / 2 / 0 | 1 |
| after_only / astra (secondary) | 11 (3w, 8ab), 2 | 17 (3w, 2ab), 6 | 17 (2w, 3ab), 6 | - | 0 / 0 / 6 | 2 |
| after_only / fable (secondary) | 19 (3w, 0ab), 8 | 17 (5w, 0ab), 6 | 19 (3w, 0ab), 8 | - | 5 / 0 / 3 | 8 |

Wilson 95% on pair flips, ns_w24 / astra: V 0.10-0.57, V+P 0.74-1.00, shuffled 0.74-1.00, sham 0.74-1.00 (the
V -> V+P jump is real, but the controls make the same jump). Accuracy on decided calls is 1.00 for Astra in every arm
except after_only and the ns_crop shuffled arm (1 wrong). Mean confidence drops slightly with replays (for example full / astra 0.97 -> 0.96).

- **Do-no-harm on clean evidence:** 0 of 44 calls changed (Astra and Fable). PAN neither helps nor hurts at ceiling.
- **Astra:** every gain (w24 +4, ns_w24 +10, after_only +6) is abstentions turned into right calls, and the shuffled
  labels give the same gain (0 verdicts changed between V+P and shuffled under w24 and ns_w24). Its reasoning in the
  shuffled arm credits "statement B's replays" for the true story even when those images are story A's: the replays
  are used as after-the-fact support, not as evidence.
- **Fable:** V+P scores below V under ns_crop (3 right -> wrong), ns_w24 (1 wrong, 2 abstain) and after_only (5
  right -> wrong, 3 wrong -> right), and above V under w24 (+1). The labels do move some verdicts (8 change under
  after_only when shuffled), but the direction is not consistent across conditions, and these are 1 to 3 case
  differences at n = 22 (see the rerun-noise addendum). Consistent with pan-judge (story text moves PAN's endings less
  than the seed does), there is no sign of a usable per-story signal.
- **Carbon:** not in the held-out table, and its equal-travel row (only 1 pair complete) is left out. The 402 outage ran 13:50-14:10. From about 14:50 the project hit its
  monthly spending cap (HTTP 429), so Carbon's held-out arms are incomplete; failed calls are never scored.

### Product-level row (secondary): verdict only when the VLM and physics ABC (eps 3 m) agree, else refer

Physics alone: 20/22 right, 2 wrong (reads the truth.json rest poses, so it is never degraded). Neither Seer row makes
a wrong call on any held-out condition, apart from one ns_crop / fable call with PAN.

| Condition / model | Seer without PAN: decided / right / wrong / refer | Seer with PAN |
|---|---|---|
| full / astra, fable | 20 / 20 / 0 / 9% | 20 / 20 / 0 / 9% |
| w24 / astra | 18 / 18 / 0 / 18% | 20 / 20 / 0 / 9% |
| w24 / fable | 19 / 19 / 0 / 14% | 20 / 20 / 0 / 9% |
| ns_crop / astra | 19 / 19 / 0 / 14% | 18 / 18 / 0 / 18% |
| ns_crop / fable | 20 / 20 / 0 / 9% | 19 / 18 / 1 / 14% |
| ns_w24 / astra | 11 / 11 / 0 / 50% | 20 / 20 / 0 / 9% |
| ns_w24 / fable | 19 / 19 / 0 / 14% | 16 / 16 / 0 / 27% |
| after_only / astra | 10 / 10 / 0 / 55% | 15 / 15 / 0 / 32% |
| after_only / fable | 17 / 17 / 0 / 23% | 15 / 15 / 0 / 32% |

Where Seer with PAN refers less (Astra), the shuffled and sham arms would do the same, so that is not credit to PAN.

### Hard sets (reported separately; correct / cases (wrong), pair flips)

| Set / model | V | V+P | V+shuffled |
|---|---|---|---|
| obstacle (3 pairs) / astra | 6/6, 3/3 | 6/6, 3/3 | 6/6, 3/3 |
| obstacle / fable | 6/6, 3/3 | 6/6, 3/3 | 6/6, 3/3 |
| chain (2 pairs) / astra | 4/4, 2/2 | 4/4, 2/2 | 4/4, 2/2 |
| chain / fable | 4/4, 2/2 | 4/4, 2/2 | 4/4, 2/2 |
| chain / carbon | 3/4 (1w), 1/2 | 2/4 (2w), 0/2 | 4/4, 2/2 |
| equal travel (5 pairs) / astra | 10/10, 5/5 | 10/10, 5/5 | 9/10 (1w), 4/5 |
| equal travel / fable | 10/10, 5/5 | 10/10, 5/5 | 10/10, 5/5 |

V is at ceiling on every hard set for Astra and Fable, so there is no room for PAN to help. On the one place with
errors (Carbon, chain) the labelled replays made it worse and the shuffled ones better: n = 2 pairs, an anecdote.
Carbon's equal-travel row is omitted (only 1 of 5 pairs complete before the spending cap).

### Caveats

- Held-out is 11 pairs; Wilson intervals are wide. The degradation was chosen on calibration, then held-out was run once.
- nospeed: the replays were made from the full statements, so in ns_* conditions V+P has speed information the V
  text lacks; even so, shuffled and sham match V+P for Astra.
- The sham arm was added after seeing the shuffled result (post-hoc), Astra only, w24 and ns_w24.
- V+P video (Carbon with inline clips) was not run: Carbon hit its spending cap.
- Total API cost logged for this experiment: about $66 (Carbon's failed calls cost nothing).

## Addendum 15:00 (post-hoc, before running): rerun noise and Fable sham

To tell a real Fable effect from run-to-run noise: Fable V is rerun once (`rerun`, same inputs) and Fable sham is run on
ns_crop and after_only (held-out, 88 calls). All post-hoc.

### Rerun noise and Fable sham: results (post-hoc)

| Fable, held-out | V | V rerun | V+P | V+shuffled | sham |
|---|---|---|---|---|---|
| ns_crop | 22 (0w), 11 flips | 22 (0w), 11 (0 verdicts changed vs V) | 19 (3w), 8 | 21 (1w), 10 | 21 (1w), 10 |
| after_only | 19 (3w), 8 | 18 (4w), 7 (1 changed vs V) | 17 (5w), 6 | 19 (3w), 8 | 22 (0w), 11 |

- Run-to-run noise for Fable V is 0 to 1 case of 22, so V+P's 3-case drop on ns_crop is larger than rerun noise.
  It is still a single run of 11 pairs.
- In both conditions the correctly labelled PAN endings are Fable's **worst** arm, below the shuffled and sham arms.
  So where PAN's predicted endings have any effect on Fable, it is slightly negative.
- Caution: in after_only, sham is not a pure placebo. Its 8 first frames are views of the start scene, which puts back
  the pre-crash image that after_only removes; that is why sham scores 22/22 there.
