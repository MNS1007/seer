# PAN as judge: can FastPAN2's own replays pick the true story?

Status log (newest first). Final table and go/no-go at the end once runs finish.

## 13:44 bias-correction search on dev + calibration: one rule frozen before held-out

`python3 -m pan_judge.search` ranks 252 rules (7 features x 2 filters x 6 statistics x 3 debias options) on the
22 complete dev+cal (pair, arm) groups: oblique S1 13, overhead R3 6, overhead S1 3. Selection: correct flips minus
twice the wrong flips, then cases right minus wrong. Full ranking in docs/pan-judge-search.json.

| Rule (dev + cal, 22 pairs) | Correct flips | Wrong flips | No flip | Cases right |
|---|---|---|---|---|
| baseline full / valid / median / none (the frozen 11:50 rule) | 6 | 1 | 15 | 27/44 |
| **PRIMARY, PAN alone: dir / strict / mean / none** | **11** | **0** | 11 | 33/44 |
| SECONDARY, PAN + sim counterfactual: full / strict / median / cf | 20 | 2 | 0 | 40/44 |

- `dir` is the direction each car moved from the shared pre-crash pose (1 - cos angle against the aftermath's move).
  `strict` means both cars are at rest and in frame at the end.
- `cf` scores each story by how much nearer its clips end to this aftermath than to the pair's other aftermath.
  The other aftermath is what the sim says the other story produces. So `cf` is PAN + sim, and it always produces a
  flip by construction: both truths are scored against the same two endings, with opposite sign.
- Choosing the best of 252 rules on 22 pairs is optimistic. Held-out is the test.
- Frozen in `pan_judge/search.py` (FROZEN, FROZEN_CF) and committed before `--apply`. It is applied once, after R3
  K=8 finishes on the 6 held-out pairs that lacked it (96 clips, 2 Reactor sessions).

## FINAL (draft 13:41; updated below): summary, recommendation, reproduce

**Recommendation: no-go for PAN as the judge or auditor. Physics (sim ABC) decides; a VLM reading the aftermath is
the better check; PAN supplies the rendered video of each story.**
Held-out = the frozen 11 overhead pairs (22 cases); oblique = 9 of them. Chance per pair = 25%. Clips used: 961 of
1200 (592 overhead, 352 oblique plus 17 old oblique that are not used).

| Arm (held-out) | Clips | Valid % | Strict % | Contact % | Med end err true / false (m) | Pair flips (Wilson 95%) | Wrong flips |
|---|---|---|---|---|---|---|---|
| Sim-only ABC eps 3 (no video) | 0 | | | | | 9/11 (0.52-0.95) | 0 (2 cases wrong) |
| S1 overhead K=10, median-D, valid (frozen rule) | 219 | 91.3 | 53.4 | 80.8 | 7.63 / 7.80 | 3/11 (0.10-0.57) | 0 |
| S1 overhead, strict (post-hoc) | 219 | 91.3 | 53.4 | 80.8 | 5.90 / 5.29 | 5/11 (0.21-0.72) | 0 |
| S1 overhead vote (sign p<0.1) | 219 | | | | | 1/11 (0.02-0.38), 10 can't tell | 0 |
| R3 rich overhead K=8 (complete pairs) | 80 | 87.5 | 67.5 | 91.2 | 5.22 / 8.40 | 3/5 (0.23-0.88) | 0 |
| O1 oblique K=8 (9 pairs, 8 complete) | 130 | 90.0 | 67.7 | 70.0 | 9.14 / 9.11 | 1/8 (0.02-0.47) | 0 |
| VLM alone (other agent; each of 3 models) | 0 | | | | | 11/11 | 0 |
| Dev only: E4 brake-to-stop S1stop | 36 | | 78 | | | 1/3 (2 cases wrong) | |
| Dev only: E5 chaining S5chain | 41 | 82.9 | 43.9 | | ~12.5 | 0/3 | |

- Fusion (13:36): PAN changes the physics call only on cases physics ties, and there it follows its story bias.
- Auditor (13:40): the PAN rule chosen on dev+cal catches 0 of 2 physics errors. PAN's margin does not separate
  physics-right from physics-wrong cases.
- Head-to-head (13:45): each VLM auditor catches 2 of 2 errors and flags 0 correct calls.
- Why PAN fails as a judge: same seed, other story moves the ending 1.9 m; same story, other seed moves it 5.0 m
  (ratio 0.37). The seed dominates the story, and the residual story effect is a fixed preference, not one that
  follows the truth.
- Best held-out clips (lowest end distance to truth): runs/physics_lab/leftturn_t10_j189a_v1_rA/S1/B_s8 (D 0.36) and
  .../S1/A_s2 (D 0.40), the one pair that flips. Full list: docs/pan-judge.json `best_clips_heldout`.
- Oblique (E3): re-render done by the integrator for 22 of 25 pairs. The tracker works on it with looser size gates:
  15 of 16 overlays sit on the right car (runs/pan_judge/oblique_track_check*.png). It does not improve decisions.
  The selection of the view leaked from held-out pair j532a.
- Rejected: robust_track (false re-acquisitions); the E2 best-of-K picker (never beat plain valid).

**Reproduce** (from the repo root; scoring offloaded to the Lambda VM by `pan_judge/vm_score.sh`; never copy .env):
```
python3 -m pan_judge.e1                                                     # E1 on existing clips
python3 -m pan_judge.gen --pairs <held-out + dev pairs> --strategies S1 --k 10 --budget 680
python3 -m pan_judge.gen --pairs <28 pairs> --strategies R3 --k 8 --budget 1150 --workers 3
python3 -m pan_judge.chain --pairs <dev pairs>                              # E5
PJ_CASES=$PWD/../../../data/cases_oblique PJ_LAB=<runs>/pan_judge_oblique PJ_VIEW=oblique \
  python3 -m pan_judge.gen --pairs <22 oblique pairs> --strategies S1 --k 8 --budget 450 --workers 4
pan_judge/vm_score.sh physics_lab 24 ; pan_judge/vm_score.sh pan_judge_oblique 12
# sim ABC on the VM: PJ_CASES=<cases> python3 -m pan_judge.abc_all --n 300 --workers 28 --out <abc json>
python3 -m pan_judge.extras_run --root <lab> --strategies R3                # extra-car screen (Gemini key)
python3 -m pan_judge.report                                                 # docs/pan-judge.json
PJ_CASES=<cases_oblique> PJ_ABC=<abc_oblique.json> python3 -m pan_judge.report --root <oblique lab> --out docs/pan-judge-oblique.json
python3 -m pan_judge.fuse --strategy R3 ; python3 -m pan_judge.fuse --strategy S1 --out docs/pan-judge-fusion-s1.json
python3 -m pan_judge.audit ; python3 -m pan_judge.audit_vlm
python3 -m pan_judge.sensitivity ; python3 -m pan_judge.overlay_check 1 out.png
```
CARLA oblique re-render (integrator only, CARLA VM): `CASES=~/seer_data/cases python3 carla/rerender_oblique.py <pairs>`,
then rsync to data/cases_oblique/. This is done; j23c pairs and tbone_t10_j189a_v2_rB failed.

## 13:41 head-to-head (protocol: 13:39 note, commit 13:39; VLM file mtime 13:39:28): physics + VLM beats physics + PAN outright

Held-out overhead, the frozen 22 cases. VLM verdicts are read-only from the VLM agent's docs/vlm-baseline.json
(file of 13:39, sha256 in docs/pan-judge-vs-vlm.json). The VLMs see pre_crash.png, aftermath.png and both
statements, and are never shown truth. `python3 -m pan_judge.audit_vlm`.

| Auditor | No-call policy | Decided | Acc. on decided | Wrong verdicts (rate over 22) | Physics errors caught | Correct calls flagged | Auditor-alone pair flips |
|---|---|---|---|---|---|---|---|
| none (physics only) | - | 22/22 | 0.909 | 2 (0.091) | - | - | - |
| PAN S1 vote (chosen on tune) | accept | 22/22 (100.0%) | 0.909 | 2 (0.091) | 0/2 | 0 | 1/11 |
| PAN S1 vote (chosen on tune) | flag | 7/22 (31.8%) | 1.0 | 0 (0.0) | 2/2 | 13 | 1/11 |
| PAN S1 median-D (post-hoc) | accept | 12/22 (54.5%) | 1.0 | 0 (0.0) | 2/2 | 8 | 3/11 |
| PAN S1 median-D (post-hoc) | flag | 12/22 (54.5%) | 1.0 | 0 (0.0) | 2/2 | 8 | 3/11 |
| PAN R3 median-D (post-hoc) | accept | 19/22 (86.4%) | 0.947 | 1 (0.045) | 1/2 | 2 | 3/11 |
| PAN R3 median-D (post-hoc) | flag | 7/22 (31.8%) | 1.0 | 0 (0.0) | 2/2 | 13 | 3/11 |
| VLM astra | accept | 20/22 (90.9%) | 1.0 | 0 (0.0) | 2/2 | 0 | 11/11 |
| VLM astra | flag | 20/22 (90.9%) | 1.0 | 0 (0.0) | 2/2 | 0 | 11/11 |
| VLM carbon | accept | 20/22 (90.9%) | 1.0 | 0 (0.0) | 2/2 | 0 | 11/11 |
| VLM carbon | flag | 20/22 (90.9%) | 1.0 | 0 (0.0) | 2/2 | 0 | 11/11 |
| VLM fable | accept | 20/22 (90.9%) | 1.0 | 0 (0.0) | 2/2 | 0 | 11/11 |
| VLM fable | flag | 20/22 (90.9%) | 1.0 | 0 (0.0) | 2/2 | 0 | 11/11 |
| VLM majority3 | accept | 20/22 (90.9%) | 1.0 | 0 (0.0) | 2/2 | 0 | 11/11 |
| VLM majority3 | flag | 20/22 (90.9%) | 1.0 | 0 (0.0) | 2/2 | 0 | 11/11 |

- **Every VLM, used alone, flips 11/11 held-out pairs.** Used as auditor, each one catches both physics errors
  (the sideswipe pair) and flags 0 correct calls: 20/22 decided, 0 wrong. The 2 caught cases go to review. A
  VLM-alone verdict would get them right too.
- PAN, by the rule chosen on dev+cal (S1 vote): 0 of 2 errors caught, and 1/11 pair flips alone. Post-hoc PAN rules
  catch the 2 errors only by flagging 8 or 13 correct calls, and that catch is story bias (13:40 note).
- On this data a still-image VLM reading the aftermath does better than PAN at every role measured here: judge,
  auditor, and tie-breaker. PAN's distinct contribution is the generated video of each story, not the decision.

## 13:40 PAN as auditor (no new clips): it catches nothing it was chosen to catch; the one "catch" is bias

Physics = sim ABC eps 3 m. Full table: `python3 -m pan_judge.audit` -> docs/pan-judge-audit.json.
Tune = dev + calibration. On tune, physics makes **0 errors** (34/34 overhead, 26/26 oblique), so the rule can only
be chosen to "flag the fewest correct calls". Held-out physics has 2 errors out of 22 overhead cases (and 2 of 18
oblique). Both are the same pair: sideswipe_t10_j10_v1, the `_ty` case of rA and of rB.

| View | Auditor (no call -> accept physics) | Held-out decided | Acc. on decided | Wrong verdicts (rate over all) | Physics errors caught | Correct calls flagged |
|---|---|---|---|---|---|---|
| overhead | physics only | 22/22 (100%) | 0.909 | 2 (0.091) | - | - |
| overhead | **S1 vote (chosen on tune)** | 22/22 (100%) | 0.909 | 2 (0.091) | 0/2 | 0 |
| overhead | S1 median-D (not chosen; post-hoc) | 12/22 (55%) | 1.000 | 0 (0) | 2/2 | 8 |
| overhead | R3 median-D (not chosen; R3 clips on 6 held-out pairs) | 19/22 (86%) | 0.947 | 1 (0.045) | 1/2 | 2 |
| overhead | R3 vote | 22/22 (100%) | 0.909 | 2 (0.091) | 0/2 | 0 |
| oblique | physics only | 18/18 (100%) | 0.889 | 2 (0.111) | - | - |
| oblique | **S1 vote (chosen on tune)** | 16/18 (89%) | 0.875 | 2 (0.111) | 0/2 | 2 |
| oblique | S1 median-D | 13/18 (72%) | 0.846 | 2 (0.111) | 0/2 | 5 |

Flag variant (PAN has no call -> flag): it catches the 2 errors on every rule, but only by flagging most cases
(overhead S1 vote decides 7/22; R3 vote 2/22; oblique S1 vote 2/18). That is abstention, not auditing.

- **Chosen rule, held-out:** the S1 vote auditor changes nothing overhead and flags 2 correct calls oblique. It
  catches 0 of the 2 physics errors.
- **Why median-D "catches" both overhead errors.** On the sideswipe pair, physics picks the same story for both
  truths (rA: B, B; rB: A, A). PAN also picks one story for both truths (overhead: A, A and B, B; oblique: B, B and
  A, A). Neither flips. Overhead PAN happens to pick the other story than physics, so it "catches" the `_ty` error and
  flags the correct `_tx` call. Oblique PAN agrees with physics and catches nothing. With n = 2 errors from one pair,
  this is noise. The flagged correct calls (8) outnumber the caught errors (2).
- **Margin does not separate physics-right from physics-wrong cases.**
  - Overhead S1 vote share: right cases median 0.70 (range 0.50-1.00, n = 26); wrong cases 0.75 and 0.67.
  - Overhead S1 median-D gap: right median 2.0 m (0.1-8.6); wrong 3.8 and 11.3.
  - Oblique vote share: right median 0.62; wrong 0.67 and 0.75.
  - In every case the wrong cases sit inside the right cases' range.

**Verdict:** as an auditor of the physics verdict, PAN adds no measurable value on this data.

## 13:39 protocol (written before any auditor or VLM result was seen): PAN-as-auditor and PAN vs VLM head-to-head

- Physics verdict: sim ABC at eps 3 m, t = 0 (the tuned physics arm; sign of log((accA+1)/(accB+1)), tie = no verdict).
- Auditor rule (identical for every auditor): the physics verdict stands if the auditor's per-case call agrees.
  If the auditor disagrees, flag for human review (abstain). If the auditor has no call, accept physics (primary);
  the variant that flags instead is also reported.
- PAN auditor candidates: per view and arm (overhead S1 K=10, overhead R3 K=8, oblique O1 K=8) x (median-D, feature
  full, tracker-valid, >= 2 clips per story) or (paired-seed vote, sign p < 0.1). One rule is chosen on dev +
  calibration only: fewest wrong verdicts, then most decided. Physics makes 0 errors on the tune cases, so in effect
  the choice is "flags the fewest correct calls". It is then reported once on held-out.
- VLM auditors: each model's per-case verdict from docs/vlm-baseline.json (other agent; gpt-6.3-astra,
  gemini-4-carbon, claude-fable-5-2, and the 3-model majority). No tuning. A missing verdict counts as no call.
- Metrics on the frozen held-out 22 overhead cases (oblique 18 cases, for PAN only), with exact denominators:
  decided %, accuracy on decided, wrong verdicts (count and rate over all cases), physics errors caught, correct calls
  flagged. Also PAN-alone vs VLM-alone pair flips (of 11). Both sides are reported whichever wins.
  Physics has 2 errors on held-out, so "errors caught" is out of 2: noise-level by construction.
- Code: `python3 -m pan_judge.audit` (PAN) and `python3 -m pan_judge.audit_vlm` (head-to-head). Outputs go to
  docs/pan-judge-audit.json.

## 13:36 GO/NO-GO (the 14:00 interim table): NO-GO for PAN as the judge; physics decides, PAN does not add reliably

Split frozen at 12:50 (dev 3 / calibration 14 / held-out 11). All tuning on dev+cal; numbers below are held-out only.
Overhead = the frozen 11 held-out pairs; oblique = the 9 of them the re-render produced (never pooled). Chance per
pair = 25%.

**Physics only / PAN only / PAN + physics (held-out cases; error cap 10% on dev+cal):**

| View, PAN arm | Arm | Settings (tuned on dev+cal) | Coverage | Acc. on decided | Wrong | Pair flips |
|---|---|---|---|---|---|---|
| overhead | physics (sim ABC) eps 1.5 / 3 / 5 | t = 0 | 20/22 / 22/22 / 22/22 | 0.95 / 0.91 / 0.86 | 1 / 2 / 3 | 8 / 9 / 8 of 11 |
| overhead, S1 K=10 | PAN only | full/valid, t 1.0 | 5/22 | 1.00 | 0 | 0/11 |
| overhead, S1 K=10 | PAN + physics (grid) | eps 1.5, full/strict, w 0.5 | 22/22 | 0.955 | 1 | 10/11 |
| overhead, S1 K=10 | PAN + physics (naive Bayes, w = 1, eps 3) | t 0 | 22/22 | 0.909 | 2 | 9/11 (same as physics) |
| overhead, R3 K=8 (5-6 pairs with clips) | PAN only | full/valid, t 0 | 10/22 | 0.70 | 3 | 2/11 |
| overhead, R3 K=8 | PAN + physics (grid and naive Bayes) | eps 3 | 22/22 | 0.909 | 2 | 9/11 (same as physics) |
| oblique (9 pairs) | physics eps 1.5 / 3 / 5 | t = 0 | 16/18 / 18/18 / 18/18 | 1.00 / 0.89 / 0.83 | 0 / 2 / 3 | 7 / 7 / 6 of 9 |
| oblique, O1 K=8 | PAN only | full/strict, t 1.0 | 6/18 | 0.50 | 3 | 0/9 |
| oblique, O1 K=8 | PAN + physics (grid) | eps 1.5, full/valid, w 0.5 | 18/18 | 0.889 | 2 | 7/9 |

**Cases where PAN changed the call** (fused vs physics at the same eps): only the cases physics leaves tied.
- Overhead S1: tbone_t10_j189a_v0_rB_ty and sideswipe_t10_j10_v1_rB_ty, both tie -> right.
- Oblique: sideswipe_t10_j10_v1_rA_ty and sideswipe_t10_j10_v1_rB_ty, both tie -> **wrong**.
- R3 and naive-Bayes fusion: none.
The sideswipe pair is the one physics cannot split. PAN's call there follows its fixed story preference (A in one
view, B in the other), not the truth. So the overhead "rescue" and the oblique "un-rescue" are the same bias seen twice.

**PAN-alone tables (held-out):**

| Arm | Clips | Valid % | Strict % | Contact % | Med end err true / false (m) | Median-D pair flips (Wilson 95%) | Vote: correct flips / can't tell / cases right of called |
|---|---|---|---|---|---|---|---|
| overhead S1 K=10, valid (frozen rule) | 219 | 91.3 | 53.4 | 80.8 | 7.63 / 7.80 | 3/11 (0.10-0.57), 0 wrong | 1/11, 10, 7 of 7 |
| overhead S1, strict (post-hoc) | 219 | | | | 5.90 / 5.29 | 5/11 (0.21-0.72), 0 wrong | 0/11 |
| overhead R3 rich K=8 (complete pairs only) | 80 | 87.5 | 67.5 | 91.2 | 5.22 / 8.40 | 3/5 (0.23-0.88), 0 wrong | 0/5, 5, 2 of 2 |
| oblique O1 K=8 (9 pairs; 8 complete) | 130 | 90.0 | 67.7 | 70.0 | 9.14 / 9.11 | 1/8 (0.02-0.47), 0 wrong | 0/8, 7, **2 of 4** |

- The rich captions (R3) are the best PAN arm: end error true 5.2 m vs false 8.4 m on held-out. They only reached
  5 complete held-out pairs because R3 was stopped for the oblique arm, so n is small. Note that the R3 captions carry
  story-derived "arrive at the same spot" kinematics (prompt-lab RN ablation: contact drops to 25% without them).
- **Correction to the 13:10 note.** On the full oblique set the view does not help. The end error is the same for
  true and false (9.1 m both). Votes called 4 held-out cases, and only 2 were right. The single-pair 13:10 result
  (j532a, which also chose the view and the size gates) did not generalise.
- Tracker check on oblique: end poses drawn on 16 random clips (runs/pan_judge/oblique_track_check{1,2}.png) sit on
  the right car in 15 of 16. The miss is a clip where PAN duplicated the red car. The 33 m errors in track_check are
  on single stills, which have no static mask or continuity gate: a parked red object counts as car-sized there.

**Go bar (12:40): Wilson lower bound > 0.25 with zero wrong flips. PAN alone misses it on every view and arm.**
Fusion never does better than physics except on cases physics ties, and there PAN's tie-break is its story bias,
not evidence: right in one view and wrong in the other. **PAN is not integral to the decision.** Saying it is would
overclaim. What PAN does give reliably is the visual: on the held-out pairs it renders the story the physics picked,
with contact in 80-90% of clips. Remaining time: one top-up round (oblique to K = 12 on undecided pairs, within the
1200-clip budget), then the final table at 3:00.

## 13:06 interim: clip budget moved to the oblique arm

- Oblique re-render (integrator, VM): 22 of 25 pairs. Held-out on oblique = 9 of the frozen 11 (missing
  tbone_t10_j23c_v0_rA: no matching spec; tbone_t10_j189a_v2_rB: car hidden at every framing); calibration = 13 of 14
  (missing tbone_t10_j23c_v2_rA). Overhead results stay reported on the frozen 11; oblique on its 9; never pooled.
- Arm **O1** = S1 wording with the camera sentences changed to a pole-mounted CCTV view (`PJ_VIEW=oblique`), K = 8
  paired seeds, all 22 oblique pairs (352 clips, 4 Reactor sessions). The earlier 12 m oblique clips of
  leftturn_t10_j532a_v0_rA were made from the old start frame; moved to runs/pan_judge_oblique_old12m/ and never mixed
  (gen now refuses to reuse clips whose start frame hash changed).
- R3 (rich captions, overhead) stopped at 179 clips (about 11 pairs at K = 8) to free Reactor sessions; reported with its n.
- Sim ABC re-run on the oblique cases (they are re-simulated, rest poses differ by centimetres): runs/pan_judge/abc_oblique.json.

## 12:59 interim: oblique view looks like the strongest PAN lever; please run the oblique re-render

With car-size gates loosened for the oblique camera (`pan_judge/paths.py`; car bodies project wider on the ground
plane; same tracker otherwise; stills still 1.3 m rest error), the one oblique pair (leftturn_t10_j532a_v0_rA, 12 m,
30 deg, S1 wording adapted to "pole-mounted camera", 18 clips) scores:

| Same pair | Clips | Valid % | Strict-valid % | Contact % | End err true / false (m) | Median-D flip | Votes (truth B) | Votes (truth A) |
|---|---|---|---|---|---|---|---|---|
| Overhead S1 | 20 | 95 | 55 | 85 | 7.16 / 7.75 | correct | A-B 1-8 (wrong way) | 5-4 |
| Oblique S1 | 18 | 100 | 94 | 61 | 5.60 / 7.86 | correct | 3-5 | 7-1 (p = 0.035) |

n = 1 pair, so an anecdote, but it is the first arm where the votes move with the truth instead of sticking to one
story, and cars come to rest in frame (strict 94% vs 55%). **Request to the integrator:** run the 12:05 command on the
VM (`CASES=~/seer_data/cases python3 rerender_oblique.py <pairs>`), ideally for the 11 held-out + 14 calibration pairs,
rsync to data/cases_oblique/; I will generate and score them (budget is there).

## 12:57 interim: PAN-alone results are final (S1 arm); fusion with R3 clips in progress

**Held-out, PAN alone (S1, K = 10 paired seeds, 11 pairs, 219 clips; frozen rule):**

| Arm (held-out) | Clips | Valid % | Strict-valid % | Contact % | Med end err true / false (m) | Pair flips | Wilson 95% | no flip / wrong flip |
|---|---|---|---|---|---|---|---|---|
| S1 median-D, valid (primary, frozen 11:50) | 219 | 91.3 | 53.4 | 80.8 | 7.63 / 7.80 | 3/11 | 0.10-0.57 | 8 / 0 |
| S1 median-D, strict (post-hoc) | 219 | 91.3 | 53.4 | 80.8 | 5.90 / 5.29 | 5/11 | 0.21-0.72 | 6 / 0 |
| S1 vote, sign p < 0.1, valid | 219 | | | | | 1/11 (10 can't tell) | 0.02-0.38 | 0 / 0 |
| S1 vote, strict | 219 | | | | | 0/11 (11 can't tell) | 0.00-0.26 | 0 / 0 |
| Sim-only ABC, eps 3 m (no clips) | 0 | | | | | 9/11 | 0.52-0.95 | 2 cases wrong (both sideswipe `_ty`) |

Go bar (12:40): Wilson lower bound > 0.25 with zero wrong flips. **PAN alone misses it on every arm** (best: 0.21).
PAN never flips wrong; its failure mode is "no flip": the same story's endings sit nearer the wreck area for both truths
(e.g. tbone_t10_j189a_v0_rA: A wins 7-3 when B is true and 8-2 when A is true). Agreement does not mean correctness:
held-out cases with 80-100% vote agreement had the right majority 5/5, but a pair's two cases share one bias, so the
same strong agreement is right on one truth and wrong on the other.

Seed vs story (all S1 seed pairs, n = 118): same seed, other story: median 1.9 m between endings (39 of 118 within
1 m); same story, other seed: 5.0 m. The story text moves PAN's ending about a third as much as the seed does.

Other arms on dev (3 pairs): E4 brake-to-stop (S1stop, 36 clips): strict-valid 78% (vs 50%), but flips 1/3 with 2 wrong
cases; E5 chaining (S5chain, 41 clips; 3 orphaned specs lost to a killed process): valid 83%, flips 0/3, end error 12.5 m;
S4 loop and S0 worse than S1 (lab numbers). E3 oblique (1 pair at 12 m / 30 deg, 18 clips): PAN renders it well (large
cars, contact; frames in runs/pan_judge_oblique/leftturn_t10_j532a_v0_rA/S1/*/last_frame.png) but the overhead-tuned
colour tracker is 0% valid on it (red car missing in >80% of frames: the far red car merges with red awnings at start),
so oblique needs a tracker fix or a VLM ending reader before it can be scored. Re-render of 10 more pairs at the mast
height is ready (12:05 note).

## 12:50 plan change: decisions, not "can't tell" (split written before any calibration clip exists)

Goal now: reliable calls with PAN integral, by fusing PAN evidence with the physics sim, tuned on a calibration set.

**Split (fixed now, before generating or scoring any calibration clip):**
- Dev (3, already used for tuning): leftturn_t10_j189a_v0_rA, tbone_t10_j23b_v0_rB, tbone_t10_j23a_v0_rA.
- Calibration (14, new; tuning of features / thresholds / fusion weights): leftturn_t10_j189b_v0_rB,
  leftturn_t10_j189b_v1_rB, leftturn_t10_j23a_v0_rA, leftturn_t10_j23a_v1_rA, leftturn_t10_j23a_v1_rB,
  leftturn_t10_j532a_v1_rB, leftturn_t10_j532b_v0_rA, leftturn_t10_j532b_v1_rB, leftturn_t10_j719a_v0_rA,
  leftturn_t10_j719a_v1_rB, leftturn_t10_j719b_v0_rA, leftturn_t10_j719b_v1_rB, tbone_t10_j23a_v2_rA,
  tbone_t10_j23c_v2_rA. (Calibration is 12 left turns + 2 T-bones; no sideswipes left.)
- Held-out (11, frozen at 11:50, report only): unchanged.
- Excluded: sideswipe_t10_j10_v0_rA (separable: false).

**Arm R3** = prompt lab's `rich` raw caption (`pan_prompts/builder.py`), K = 8 paired seeds per story on all 28
pairs, then sequential top-ups of 4 paired seeds for undecided pairs up to K = 24.
**Fusion** = log LR_sim (sim ABC acceptance ratio, story text only) + w * log LR_PAN (from paired-seed votes / D),
w and the decision threshold chosen on dev + calibration for <= 10% error; reported on held-out only, as rows
physics only / PAN only / PAN + physics with coverage, accuracy on decided and wrong count, plus the cases where PAN
changed the call. Scoring runs on the Lambda VM (`pan_judge/vm_score.sh`).

## 12:40 interim: go bar written down before the last held-out pairs are scored

- **Go bar (fixed now):** PAN can be Seer's judge if, on held-out pairs with all S1 clips scored, either the S1 vote
  arm or the frozen median-D rule reaches a pair-flip Wilson 95% lower bound above 0.25 (chance for a random picker is
  25% per pair) with zero wrong flips. Otherwise no-go for PAN as the judge; PAN stays the visualiser.
- New post-hoc filter `strict` (found by looking at a clip, aftermath-blind): both cars seen in the last 5 frames and
  neither moved more than 0.5 m over the tail. Only 54% of held-out S1 clips pass it vs 92% "valid": in about 40% of
  "valid" clips at least one car is still moving or has just left the frame at the end, so the tail pose is not a rest
  pose. Reported next to the frozen rule, labelled post-hoc.
- "Cases right" is not an accuracy: every no-flip pair scores 1 of 2 by construction.
- Prompt-lab builder for the vote arm: its doc is interim with no chosen variant (rich arms 0/1-0/2 flips on dev);
  not run, scoring backlog would not clear in time.

## 12:30 interim: extra cars, robust tracker (rejected), partial vote results

- **Extra cars do not invalidate seeds in this scorer.** Over the 242 clips scored by 12:20, 42 had a second
  same-colour car-sized blob near the end (noted, not invalidating: the tracker follows the blob nearest our car's
  previous pose and ignores the rest). All 30 invalid seeds were "car not visible at the end" (30) and/or "missing
  in >30% of frames" (22): our car vanished, recoloured or left the frame.
- Tried anyway: track-by-association with a gate that grows while the car is missing (`pan_judge/robust_track.py`).
  Valid rate on the first dev pair's invalid seeds went 0/12 -> 10/12, but visual check of two rescued S1 endings
  showed the blue car had really vanished and the tracker latched onto a shop awning / a crosswalk. Rejected; not used
  in any row. Valid rate stays as measured by the frozen tracker.
- Partial vote results (S1, K up to 10, 175 of 280 clips scored): dev 0/3 called (all can't tell);
  held-out 1/7 correct flips called (leftturn_t10_j189a_v1_rA: 2-7 with B true, 7-2 with A true, p = 0.09 each),
  6/7 can't tell, 0 wrong. Cases called: 4 of 14, all 4 right. Median-D rule (no gate): 3/7 held-out flips,
  4 no-flip, 0 wrong.
- S2 held-out generation dropped (S2's flips are inherited from the sim, per the zero-clip control; CPU for scoring
  is the bottleneck). Remaining queue: S1 fill, E3 oblique (1 pair), E5 chain (dev), E4 fill (dev).

## 12:15 interim: self-consistency vote arm running (priority)

- New arm (user request): S1 at K = 10 paired seeds (seed k used for story A and story B from the same start frame) on
  3 dev + 11 held-out pairs. Each seed votes for the story whose ending is closer to the aftermath (frozen feature
  `full`, valid-only; a seed abstains if either clip is invalid). Call only if the one-sided exact sign test on the
  non-abstaining votes gives p < 0.1 (8/10 -> 0.055, 7/10 -> 0.17, 6/7 -> 0.063, 5/5 -> 0.031), else "can't tell".
  Code: `pan_judge.score.vote_decision`, table from `python3 -m pan_judge.report`.
- Early read (K = 6, partly scored): no pair called on dev (0/3, all can't tell); on held-out, cases do get called, but
  e.g. tbone_t10_j189a_v0_rA votes A 5-1 when B is true and A 6-0 when A is true: high agreement there is PAN's story bias
  (one story's endings sit nearer the wreck area whatever the truth), not evidence. Agreement vs correctness is
  tracked per case for the calibration line.
- Throughput: the laptop is at load average ~380, so clip scoring (not Reactor) is the bottleneck; scorer now runs
  10 single-threaded workers with S1 first. The concurrent-session quota (5 across all agents) refused 6 clips;
  they are requeued automatically (never charged).
- Queue after S1 K = 10: E5 chain (dev), E4 fill (dev), S2 K = 6 (held-out), E3 oblique on the one oblique pair.

## 12:05 interim: oblique re-render fix ready for the VM

`carla/rerender_oblique.py` (commit "fix(carla): rebuild oblique ...") now rebuilds each spec from
`~/seer_data/cases/<pair>_tx` (truth.json `spec` for runner/speeds, meta `junction` + the pair's speed index for the
paths), so old pair ids work; it skips a pair if the planned pre-crash poses differ from the case's by more than 2 m
(printed as `pre_mismatch_m`). Camera: CCTV mast 12/15/18/22 m, pitch -35/-40/-45/-50, aimed at the centroid of both
pre-crash cars and the contact area, up to 10 framings tried per pair. FOV stays 90 by default (`FOV=100` to widen).

```
cd <carla dir on VM>
CASES=~/seer_data/cases python3 rerender_oblique.py tbone_t10_j23b_v0_rB leftturn_t10_j189a_v0_rA tbone_t10_j23a_v0_rA \
  tbone_t10_j189a_v0_rA tbone_t10_j23c_v0_rA sideswipe_t10_j10_v1_rA leftturn_t10_j189a_v1_rA \
  leftturn_t10_j189b_v0_rA tbone_t10_j189a_v0_rB sideswipe_t10_j10_v1_rB
```
(leftturn_t10_j532a_v0_rA already exists at the old 8-12 m setting; add it to the list to overwrite it at the new
height so all oblique cases share one camera rule.)

Early finding (dev + first held-out clips): **the seed moves PAN's endings more than the story does.** Same seed,
different story: median 4.1 m between endings (S1, 21 seed pairs; 6 of 21 within 1 m); same story, different seed: 5.9 m
(`python3 -m pan_judge.sensitivity`). The story signal is under the seed noise, which is why paired-seed scoring (E6)
is tracked.

## 11:58 interim: clips running

- E2 (more seeds + physics filter): S1 then S2 at K = 6 per story on the 11 held-out pairs + third dev pair
  (288 clips, `python3 -m pan_judge.gen`), scored in parallel as they land (`python3 -m pan_judge.score_clips --watch`).
  Picker frozen on dev before held-out scoring: tracker-valid + cars meet + no per-frame jump over 3 m (24 fps).
  On dev the picker removes few clips (S1 26 -> similar), and "pick" rows did not beat plain valid on dev
  (S1 pick full 0/3 vs valid 1/3), so it is reported as a secondary row only.
- Dev zero-clip control: the S2 captions' own sim rest poses alone flip 2/2 dev pairs (end error 3.9 m true vs 8.5 m false),
  while PAN rendering those captions lands 9.3 m / 10.3 m. On dev, S2's flips are inherited from the sim.
- E4 (S1 wording + 8-10 s "both drivers brake to a stop and stay stopped"): 36 clips on the 3 dev pairs.
- E5 (chaining): Reactor's minimum clip is 5 s but time to contact is about 2.5 s, so clip 1 cannot end at contact.
  Workaround: clip 2 starts from each S1 clip's own frame 0.3 s before its cars first meet (from its own track, never the
  aftermath) with one shared contact-moment caption; about 36 clips on the 3 dev pairs.
- E3: re-render script committed; `data/cases_oblique/` not present yet. Tracker gate ready
  (`python3 -m pan_judge.track_check <dir>`; overhead set: pre 0.70 m, rest 0.41 m median error).
- E6 (declared now, before held-out results are read): seed-paired comparison, i.e. per seed the sign of
  D(story A seed s) - D(story B seed s), majority over seeds; exploratory row only.

## 11:50 interim: E1 done (zero new clips), scoring rule frozen before any held-out clip is scored

E1 (`python3 -m pan_judge.e1`, rows in `docs/pan-judge-e1.json`): the 2 dev pairs' existing clips
(S0 3 seeds, S1 6, S2 6, S4 3 per story) re-scored pairwise. About 370 feature x aggregate x filter
configurations on n = 2 pairs, so any 2/2 is expected by chance (25% per pair for random picks): hypotheses only.

| Strategy | Clips | full / median / valid | disp / median / valid | pos | head | rel (between cars) | mid |
|---|---|---|---|---|---|---|---|
| S0 | 12 | 0/2 (1 no call) | 1/2 (1 no call) | 0/2 | 0/2 | 0/2 | 1/2 |
| S1 | 24 | 1/2 (1 wrong flip) | 2/2 | 1/2 | 0/2 (2 wrong) | 0/2 | 1/2 |
| S2 (outcome caption) | 24 | 2/2 | 2/2 | 2/2 | 2/2 | 0/2 | 1/2 |
| S4 | 12 | 0/2 (1 no call) | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 |

`disp` is per-car position error divided by that car's true travel from the pre-crash pose (min 3 m):
algebraically (e - pre) - (t - pre) = e - t, so it is position error that weights the car that barely moved more.
Not a direction feature. Relative pose between the cars alone (`rel`) carries no signal on dev.
"err T/F" in the JSON is the max over the two cars (why S0 reads about 21 m vs the lab's 13.7 m mean-car figure).

**Frozen for held-out (committed before any held-out clip is scored):**
- Primary: feature `full` (playbook D), aggregate median, clips = tracker-valid only, min 2 valid per story, else no call.
- Secondary (dev-chosen): feature `disp`, median, valid only.
- Arms reported separately, never pooled: S1 (story-only physics wording: the "PAN judges" arm) and S2
  (sim-written outcome caption). S2 gets a zero-clip control: the same flip rule on the caption's own `sim_rest`;
  if that alone flips, an S2 win belongs to the sim, not PAN.
- Held-out pairs (fixed rule: the 4 in the re-render request, then next alphabetically per type):
  tbone_t10_j189a_v0_rA, leftturn_t10_j532a_v0_rA, tbone_t10_j23c_v0_rA, sideswipe_t10_j10_v1_rA,
  leftturn_t10_j189a_v1_rA, leftturn_t10_j189a_v1_rB, leftturn_t10_j189b_v0_rA, tbone_t10_j189a_v0_rB,
  tbone_t10_j189a_v2_rB, tbone_t10_j189b_v2_rA, sideswipe_t10_j10_v1_rB (11 pairs). Third dev pair:
  tbone_t10_j23a_v0_rA. `sideswipe_t10_j10_v0_rA` (separable: false) is excluded from accuracy.

## 11:55 interim: oblique re-render request (E3) is ready for the VM

`carla/rerender_oblique.py` re-runs given pairs with the same spec, spawns and X/Y variants as
`carla/build_dataset.py` (stream/carla version: it imports `plan`, `run_episode`, `check`, `write_cases`),
with only the camera changed: 9 m (then 8, 10, 12 m) above the junction, pitched 30 deg down (then 25, 35, 40),
aimed at the planned contact point, first of 8 yaws that keeps both pre-crash cars and +-6 m around the contact
point in frame; falls back to the next framing if a car is hidden or out of frame (same `check` as the dataset).
`truth.json` gets the oblique camera's `pixel_to_ground`; `meta.json` gets `camera.preset = "oblique"`.

Run on the VM (from the folder with build_dataset.py and scenarios.py):

```
cd ~/seer/carla   # wherever build_dataset.py lives on the VM
python3 rerender_oblique.py leftturn_t10_j189a_v0_rA tbone_t10_j23b_v0_rB \
    tbone_t10_j189a_v0_rA leftturn_t10_j532a_v0_rA tbone_t10_j23c_v0_rA sideswipe_t10_j10_v1_rA
# then, from the laptop:
rsync -av <vm>:~/seer_data/cases_oblique/ /Users/mns/developer/pan2-setup/data/cases_oblique/
```

First two ids are the dev pairs, the other four are held-out (2 T-bone, 1 left turn, 1 sideswipe).
Any further pairs can be appended; each pair is two CARLA episodes (about 20-40 s).
