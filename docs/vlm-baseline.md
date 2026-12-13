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
