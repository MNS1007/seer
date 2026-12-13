# PAN-ABC: FastPAN2 as the simulator inside the physics ABC

Question: the 2D sim inside ABC (physics/abc.py) flips 9 of the 11 frozen held-out pairs; FastPAN2 with one fixed
caption per story flips 1-3 of 11. Is PAN's loss due to being sampled at one parameter setting? Test: swap the sim
for PAN inside the same ABC, sampling each story's unknowns into the caption.

## Protocol (written and committed before any held-out PAN-ABC clip is generated)

**Simulator draws.** Per pair and story: D parameter draws x 4 seeds (paired: seeds 1-4 for every draw and story).
A draw samples the story's unknowns from the prior ranges physics/abc.py uses, mapped onto what a caption can say:

| Unknown | Story | Prior (same as physics/abc.py) | Caption effect |
|---|---|---|---|
| other car's speed | both | narrated mph x U(0.85, 1.15) | km/h + mph, distances per slice, meet time |
| runner's speed | X (and sideswipe Y, where the runner holds its lane) | narrated mph x U(0.8, 1.2) | same |
| runner's creep speed | Y (left turn, T-bone) | 4 mph x U(0.5, 1.5) | same |
| onset of the steer / lane change | other car in Y; runner in sideswipe X | U(0.2, 0.8) s (abc.py uses this range only for the sideswipe X steer; in Y it steers from t = 0 with a sampled convergence distance) | discrete: the first slice says "swerves" or "keeps driving straight" depending on whether the onset falls before its midpoint |

Physics-only unknowns (friction, restitution, pose jitter, yaw rate, steer target) are left to PAN's seed.
Draw d uses the same uniforms for story A and story B (common random numbers), so shared unknowns match.
Draw uniforms are seeded by `pan-abc-<pair>-d<d>` (deterministic, no tuning).

**Caption.** `pan_prompts.builder.build_caption(story_json, start_frame_meta, "rich", 8)` (prompt lab's BEST: rich, raw,
full start frame, 8 s), with the sampled values written into the story JSON built by `pan_prompts.cases.story_from_case`
(narrated speeds + claim X/Y + start-frame poses). Same template for both stories. Never reads aftermath,
false_aftermath or rest/impact data.

**Ending.** The frozen tracker (`pan_judge.score_clips`, run on the Lambda VM via `pan_judge/vm_score.sh pan_abc`).
Contact = the scorer's physics contact flag.

**Acceptance (primary, no tuning).** A clip is accepted for a case iff it is tracker-valid, made contact, and both
cars' tracked end positions are within eps = 3 m of that case's observed rest positions (same rule as physics/abc.py).
Invalid clips count as rejections. LR is computed over (draw, seed) cells generated and scored for both stories, so
n_A = n_B as in physics/abc.py. Equal acceptance counts (including 0 and 0) are no call (amended before any held-out
clip was scored: unequal n made 0/24 vs 0/23 a spurious call). LR_A/B = ((acc_A + 1)/(n_A + 2)) /
((acc_B + 1)/(n_B + 2)), as in physics/abc.py. Pick A if LR > 1, B if LR < 1, no call if LR = 1.

**Pair flip (key metric).** A pair flips correctly if the _tx case and the _ty case (same clips, different observed
aftermath) are both called correctly. Also reported: cases decided, cases right, wrong calls.

**Secondary (labelled as such):** eps = 5 m; kernel acceptance w = contact * exp(-d^2 / (2 * 3^2)), d = max per-car
end distance, LR = (sum w_A + 1)/(n_A + 2) over (sum w_B + 1)/(n_B + 2); valid-only denominators (cells where both stories' clips are tracker-valid); the kernel arm always makes a call; fusion
log LR_fused = log LR_PAN-ABC + log LR_sim (naive Bayes, w = 1, no tuning; LR_sim from runs/pan_judge/abc_all.json,
eps 3, n = 300 per story).

**Comparisons on the same pairs:** physics ABC (9/11 at eps 3), PAN fixed caption (docs/pan-judge.md: 1-3/11).

**Runs.**
1. Dev sanity (2 dev pairs: leftturn_t10_j189a_v0_rA, tbone_t10_j23b_v0_rB), D = 4 (N = 16 per story): do tracked
   speeds move with the captioned speeds?
2. Held-out (frozen 11 from docs/pan-judge.md), D = 6 (N = 24 per story, 48 clips per pair, 528 clips), generated
   in pair order and scored as they land; partial results report which pairs are complete.

Extra-car screening: optional; if done, applied identically to both stories and reported as a secondary row.

## 14:00 dev sanity (2 dev pairs, 64 clips, all generated raw)

- **Within a story, the captioned speed moves PAN a little.** Same story, car and seed, two draws with different
  captioned speeds (±15-20%): the faster caption gives the faster tracked car (first 2 s) in 58 of 92 pairs on
  leftturn_t10_j189a_v0_rA (one-sided sign p = 0.008) and 37 of 64 on tbone_t10_j23b_v0_rB (p = 0.13).
- **PAN ignores "creeps forward slowly".** The runner's captioned speed in the Y story is about 4 mph (creep), in the
  X story 13-18 mph. Tracked median: 13.3 vs 13.5 mph (left turn, runner A), 13.2 mph against a 4.6 mph caption
  (T-bone, runner B). The between-story contrast that should separate the stories is the one PAN drops.
- Valid 100% / 84%, contact 100% / 94%. Extra-car screen not measured: the Gemini key returns 402 (credits depleted),
  so the screened row is empty, not zero.
- Dev ABC (n = 16 per story): eps 3 calls 2 of 4 cases, both right, flips 0/2. In both pairs the _ty case gets 0
  acceptances from either story (no clip ends within 3 m of that aftermath). eps 5 and kernel: 4/4 right, flips 2/2.
  Same-rule controls on dev: fixed S1 caption 1/4 right, 2 wrong; fixed R3 0/2 decided.

## 14:05 generation order changed for throughput (N rule unchanged)

Reactor latency rose to 35-105 s per clip (sessions shared with a demo run), about 4 clips/min, so 528 held-out clips
would not finish by the deadline. Generation now runs in two passes: draws 0-2 (N = 12 per story) for all 11 pairs in
pair order, then draws 3-5 (to N = 24). Draws are deterministic per (pair, draw), so pass 1 is a prefix of the protocol
sample, not a different one. Pairs are reported at whatever N they reach (matched cells), and the report states N.
Decided after scoring one held-out pair (tbone_t10_j189a_v0_rA); the change is about coverage, not the rule.

## 14:40 interim: all 11 held-out pairs at N >= 12 per story (pass 1; pass 2 to N = 24 running)

372 clips generated so far (64 dev + 308 held-out), all raw, no failures. Same pairs, same eps 3 acceptance rule:

| Arm (held-out, 11 pairs) | Clips / story | Pair flips | Cases decided | Right | Wrong |
|---|---|---|---|---|---|
| **PAN-ABC eps 3 (primary)** | 12-24 | **2/11** | 12/22 | 9 | 3 |
| PAN-ABC eps 5 (secondary) | 12-24 | 3/11 | 16/22 | 12 | 4 |
| PAN-ABC kernel 3 m (secondary, always calls) | 12-24 | 2/11 | 22/22 | 13 | 9 |
| PAN-ABC eps 3, valid-only cells | 12-24 | 2/11 | 11/22 | 10 | 1 |
| PAN fixed caption, same rule (R3 rich, K = 8) | 8 | 0/11 | 9/22 | 6 | 3 |
| PAN fixed caption, same rule (S1, K = 10) | 10 | 1/11 | 8/22 | 3 | 5 |
| Physics sim ABC (n = 300) | 300 | 9/11 | 22/22 | 20 | 2 |
| Fused: log LR_sim + log LR_PAN-ABC (w = 1) | | 9/11 | 22/22 | 20 | 2 |

Why PAN-ABC stays low: **it can reproduce the X aftermath but not the Y aftermath.** Over the 9 non-sideswipe pairs,
when the true story is X (the runner drove into the conflict) PAN-ABC calls 7 of 9 right (2 wrong); when the true story
is Y (runner crept, the other car swerved) it calls 2 of 9 right, 1 wrong, 6 no call, because no clip from either
story ends within 3 m of a Y aftermath (median end distance 5-14 m, vs 1.6-3.8 m for the matching story on X cases).
This is the dev finding at scale: PAN drives the runner at ~13 mph even when the caption says it creeps at 4 mph, so
both stories' clips look like X. The two sideswipe pairs get no calls (tracker-valid 38% / 50%; endings 6-19 m away).
Fusion never changes the sim's call on any case (PAN-ABC LR is small and mostly agrees in sign). Extra-car rate not
measured (Gemini 402).

## 15:05 final: N = 24 per story on all 11 held-out pairs (528 clips, 0 failed, all raw)

| Arm (held-out, 11 pairs, same eps 3 rule unless noted) | Clips / story | Pair flips | Cases decided | Right | Wrong |
|---|---|---|---|---|---|
| **PAN-ABC eps 3 (primary)** | 24 | **2/11** | 12/22 | 9 | 3 |
| PAN-ABC eps 5 (secondary) | 24 | 3/11 | 16/22 | 12 | 4 |
| PAN-ABC kernel 3 m (secondary, always calls) | 24 | 2/11 | 22/22 | 13 | 9 |
| PAN-ABC eps 3, valid-only cells | 24 | 2/11 | 11/22 | 10 | 1 |
| PAN fixed caption, same rule (R3 rich, K = 8) | 8 | 0/11 | 9/22 | 6 | 3 |
| PAN fixed caption, same rule (S1, K = 10) | 10 | 1/11 | 8/22 | 3 | 5 |
| PAN fixed caption, frozen median-D rule (docs/pan-judge.md) | 10 | 3/11 | | | 0 |
| Physics sim ABC (n = 300) | 300 | 9/11 | 22/22 | 20 | 2 |
| Fused: log LR_sim + log LR_PAN-ABC (w = 1, untuned) | | 9/11 | 22/22 | 20 | 2 |

Doubling N from 12 to 24 changed no call. Per pair (eps 3, acceptances A/B of 24 each, call / truth):

| Pair | Valid % | Contact % | _tx | _ty | PAN-ABC flip | Sim flip |
|---|---|---|---|---|---|---|
| tbone_t10_j189a_v0_rA | 100 | 98 | 0/7 B/B | 0/0 none/A | no | yes |
| leftturn_t10_j532a_v0_rA | 94 | 100 | 4/11 B/B | 0/0 none/A | no | yes |
| tbone_t10_j23c_v0_rA | 88 | 85 | 0/22 B/B | 2/0 A/A | **yes** | yes |
| sideswipe_t10_j10_v1_rA | 33 | 94 | 0/0 none/B | 0/0 none/A | no | no |
| leftturn_t10_j189a_v1_rA | 94 | 100 | 6/10 B/B | 0/3 **B/A** | no | yes |
| leftturn_t10_j189a_v1_rB | 98 | 90 | 17/6 A/A | 4/5 B/B | **yes** | yes |
| leftturn_t10_j189b_v0_rA | 100 | 90 | 12/14 B/B | 0/0 none/A | no | yes |
| tbone_t10_j189a_v0_rB | 94 | 100 | 3/6 **B/A** | 0/0 none/B | no | yes |
| tbone_t10_j189a_v2_rB | 71 | 81 | 1/4 **B/A** | 0/0 none/B | no | yes |
| tbone_t10_j189b_v2_rA | 100 | 100 | 4/12 B/B | 0/0 none/A | no | yes |
| sideswipe_t10_j10_v1_rB | 40 | 75 | 0/0 none/A | 0/0 none/B | no | no |

Tracker-valid 83% of held-out clips (93% excluding the two sideswipe pairs), contact 92%. All 592 clips (dev +
held-out) are rewrite_status raw per result.json. Extra cars: the Gemini screen returned 402 (credits depleted), so the
video-model screen and its screened arm are not measured. Tracker proxy (a second same-colour car-sized blob in any of
the last 24 frames, `dupes` > 1 in track.json): 47/264 story-A clips (18%) and 31/264 story-B clips (12%).

Fixed-caption controls are a snapshot at 15:05 of runs/physics_lab (another agent writes there): R3 n = 8 per story and
S1 n = 10 per story (one held-out pair n = 9/10) on all 11 pairs.

**Diagnosis.** Over the 9 non-sideswipe pairs, both stories' clips reach the X aftermath and neither reaches the Y
aftermath. X-truth cases: 7 called right, 2 wrong, but both stories get acceptances in 7 of the 9 and several are
near-ties (12 vs 14, 6 vs 10, 3 vs 6); 10 of the 12 decided calls overall are "B". Y-truth cases: 2 right, 1 wrong,
6 no call (no clip of either story ends within 3 m; median end distance 5-13 m). Tracked runner speed in the Y story
(first 2 s) is 8.6-15.7 mph against a captioned 3.4-4.8 mph creep on all 9 pairs (`--sanity --split heldout`, N = 24).
Within a story the faster caption gives the faster car in 59-72% of same-seed draw pairs on those 9 pairs (pairs
overlap, so no p-value is claimed). PAN follows speed numbers a little but does not render "the runner creeps and the
other car swerves", so both stories' clips look like the X story. Sampling parameters did not fix this: PAN-ABC 2/11 vs fixed
caption under the same rule 0-1/11, both far from the sim's 9/11. Fusion with the sim never changed a call.

Scope: the captions sampled only what a caption can say (speeds and onset); yaw rate, steer target and friction were
left to PAN's seed. At N = 24 PAN-ABC's |log10 LR| is capped near 1.4 (one-sided 24/0), against the sim's n = 300,
so untuned fusion could not have overturned the sim on these cases.

**Answer:** no. PAN cannot replace the hand-built simulator inside ABC on these pairs: sampling the story's unknowns,
as far as a caption can express them, moves PAN from 0-1/11 to 2/11 pair flips (sim 9/11), because PAN's prior
misses the Y story entirely.

Commands:
```
SEER_CLIP_BUDGET=3000 python3 -m pan_abc.gen --draws 6 --seeds 4 --workers 3 --pairs <11 held-out pairs>
pan_judge/vm_score.sh pan_abc 24            # tracker on the Lambda VM, endings synced back
python3 -m pan_abc.score --out docs/pan-abc.json
python3 -m pan_abc.score --sanity --split heldout
```
