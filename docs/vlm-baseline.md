# VLM-only baseline: can a frontier vision-language model pick the true story without a video model?

Status: protocol fixed before any call (13:45). Results below are filled in after the run.

## Protocol (frozen before running)

- **Input per case** (what a human adjuster has): `pre_crash.png` labelled "3 s before the crash",
  `aftermath.png` labelled "where the cars stopped", both statements (A and B, verbatim), each car's colour
  (from `meta.json` `cars.*.colour` only), and the note "fixed overhead camera, same view in both images".
  Never shown: `truth.json`, `false_aftermath.png`, `clip.mp4`, or any other `meta.json` field.
- **Prompt**: identical for every model and case. It says exactly one statement is true, asks the model to compare
  where each story would leave the cars with where they actually stopped, and allows abstaining.
  Output JSON `{verdict: "A"|"B"|"cant_tell", confidence: 0-1, reasoning: <=80 words}`.
- **Models**: gpt-6.3-astra (reasoning effort high), gemini-4-carbon (default thinking, medium),
  claude-fable-5-2 (effort high). One call per case per model, plus one retry only on an API error or unparseable
  JSON. No fallback to another provider (a failed case is scored `cant_tell` and listed).
  A 3-model majority row: a verdict needs at least 2 of 3 models to agree on A or B, else `cant_tell`.
- **Sets**: held-out = the frozen 11 pairs (22 cases, `_tx` and `_ty`) from the pan-judge doc; secondary row = all
  58 cases in `data/cases`.
- **Metrics per model**: accuracy on decided (correct / decided), decided %, wrong-verdict rate (wrong / all cases),
  abstain %, A/B bias (share of decided verdicts that are A, vs share of cases whose truth is A), and **pair flips**:
  a pair counts as a correct flip only if both `_tx` and `_ty` are called correctly. `_tx` and `_ty` share the
  start frame and statements and differ only in the aftermath, so a model that ignores the wreck scores 0 flips.
  Wrong flip = both called wrong; otherwise "no flip". Wilson 95% intervals on accuracy-on-decided, wrong rate
  and pair flips.
- **Positional bias check**: Astra re-run once on held-out with the statements swapped (the text under label A
  becomes B and vice versa, colours swapped with them); the swapped verdict is mapped back and compared with the
  first run (consistency = same underlying story picked, or both abstain).
- **Cost**: from returned token counts at list prices (Astra $8/$40, Fable $8/$40 per 1M in/out; Carbon at the
  repo's default estimate $2.5/$10 since its price is not in docs/models.md).

## Results (run 13:50-14:05; raw per-case verdicts in `docs/vlm-baseline.json`, `per_model_cases`)

No API failures, no parse failures, no retries used. Every model decided every case.

**Held-out (frozen 11 pairs, 22 cases):**

| Model | Acc. on decided (Wilson 95%) | Decided % | Wrong / all | Abstain % | Pair flips (Wilson 95%) | Wrong flips | A share of decided (truth) |
|---|---|---|---|---|---|---|---|
| gpt-6.3-astra (high) | 22/22 = 1.00 (0.85-1.00) | 100 | 0/22 (0.00-0.15) | 0 | 11/11 (0.74-1.00) | 0 | 0.50 (0.50) |
| gemini-4-carbon | 22/22 = 1.00 (0.85-1.00) | 100 | 0/22 | 0 | 11/11 (0.74-1.00) | 0 | 0.50 (0.50) |
| claude-fable-5-2 (high) | 22/22 = 1.00 (0.85-1.00) | 100 | 0/22 | 0 | 11/11 (0.74-1.00) | 0 | 0.50 (0.50) |
| 3-model majority | 22/22 = 1.00 | 100 | 0/22 | 0 | 11/11 | 0 | 0.50 (0.50) |

**All 58 cases (29 pairs, includes dev cases):** every model, and the majority, 58/58 correct (0.94-1.00),
0 wrong, 0 abstain, 29/29 pair flips (0.88-1.00).

**Position-bias check:** Astra re-run on held-out with statements (and colours) swapped between labels A and B:
22/22 consistent after mapping back, still 22/22 correct.

**Cost:** main run $7.09 (Astra $1.59, Carbon $0.45 [lower bound, see below], Fable $5.06), swap check $0.63,
ablations $2.17; total about $9.89. Latency about 10-60 s per call.

## Deviation found after the run: the start frames are not shared

The protocol assumed `_tx` and `_ty` share the start frame. They don't. Statements are byte-identical, but
`pre_crash.png` differs (0.03-0.24% of pixels; the cars sit in different places 3 s before impact, because the
true story's speeds put them there). So a perfect pair flip doesn't by itself prove the model read the wreck.
I added two **post-hoc** single-image ablations on held-out, same prompt with the evidence lines adjusted
(`python3 -m baseline.vlm ablate`):

| Ablation (held-out, 22 cases) | Correct | Wrong | Abstain % | Pair flips | No-flip pairs that picked the same story for both |
|---|---|---|---|---|---|
| Astra, pre-crash only | 6 | 7 | 41 | 0/11 | 5 |
| Carbon, pre-crash only | 7 | 6 | 41 | 0/11 | 6 |
| Astra, aftermath only | 11 | 3 | 36 | 2/11 | 3 |
| Carbon, aftermath only | 19 | 3 | 0 | 8/11 | 3 |
| Any model, both images (main run) | 22 | 0 | 0 | 11/11 | 0 |

Read: the pre-crash still alone is at chance (0 flips), and the aftermath alone is partly informative. The
22/22 comes from combining the two: the reasoning texts compare how far each car got between the two frames
against the statement's speeds and stop/no-stop claims (for example, "3 s before impact the blue car was still
more than a car length short of its stop line, yet it ended deep inside the yellow box"). This is the same
evidence an adjuster with these two stills would use. A real adjuster usually has only the aftermath, and there
the best model gets 8/11 flips with 3 wrong cases.

## Caveats

- n = 11 held-out pairs. The all-58 row is not like-for-like with PAN, because PAN's rule was tuned on the dev cases.
- The synthetic false stories here move the rest position by about 8 m (`meta.json` `rest_shift_m`), and the pre-crash
  frame is taken from the true clip. So the task may be easier than real claims.
- Carbon's cost is a lower bound: `seer/llm.py` `_gemini` counts only `candidatesTokenCount` (thinking tokens are
  probably excluded) and uses the repo's default price.
- Astra ran through Chat Completions with default image detail (not Responses with detail high as in models.md T2).
  Carbon ran with default thinking (no thinkingConfig sent).

## Comparison with PAN (docs/pan-judge.md on `stream/pan-judge`)

On the same frozen 11 held-out pairs, PAN alone with plain S1 captions got 3/11 pair flips (0.10-0.57; strict post-hoc 5/11, 0.21-0.72)
with 0 wrong flips and missed the go bar. With the rich R3 captions it later got 6/11 (0.28-0.79), 0 wrong, which passes the bar
(see the FINAL section of docs/pan-judge.md for the leakage caveat and the zero-PAN control). The S1 result (Wilson lower bound > 0.25, zero wrong flips). Sim-only ABC got 9/11
with 2 wrong cases. Each frontier VLM given the same two stills gets 11/11 (0.74-1.00) with 0 wrong and clears
the bar easily. On this dataset a single VLM call beats the video-model judge. Even the aftermath-only Carbon
ablation (8/11) beats PAN, though it has 3 wrong cases.
