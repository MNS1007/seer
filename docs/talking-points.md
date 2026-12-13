# Talking points

Findings worth saying out loud, each with its source and number.

## PAN's prompt rewriter adds outcome words on its own

- In rewrite mode, FastPAN2 rewrites our plain prompt into its own caption before rendering.
- In 17 of 48 held-out rewrites (35%), the rewriter added outcome words such as "collides", "impact" and "rest".
  Our prompts never contain them.
- For a forensic tool this matters: the rewriter writes the ending into the prompt, so the clip shows
  what the rewriter assumed, not what follows from the driver's story.
- Seer therefore runs FastPAN2 in raw mode with its own caption builder, and lints the caption PAN actually used
  (`result.json` → `data.clip.caption`) for outcome words before any clip is scored.
- Sending PAN's own rewrite back in raw mode (arm R2) did worse than our builder: 67% valid / 58% contact against
  94% / 88% for the rich raw caption (dev pairs).
- Also observed: rewrite mode is a rewrite followed by a raw render (same seed gives a pixel-identical clip), and the
  rewriter reads the start frame.

Source: `docs/prompt-lab.md`, `docs/prompt-lab.json`.

## One sentence makes PAN render contact

- The rich caption states that both drivers' paths reach one spot at the same moment and the two cars meet.
- Removing only that sentence (arm RN) drops contact from 88% to 19% on dev pairs.
- Layout detail, masses, speeds, finer timing and nose directions add little on top.
- Plain prompts: 27% valid / 27% contact. Rich raw caption: 94% / 88% dev, 81% / 83% held-out.

Source: `docs/prompt-lab.md`.

## Extra cars come from PAN's city-traffic prior, not our wording

- 31–56% of clips gain a vehicle that is not in the start frame, whatever the wording about other traffic.
- Screening fixes it: a video model (Gemini 4 Carbon) flags clips with an extra car and the same rule drops them for
  both stories. About 62% of seeds survive, and 97% of those have valid tracks.

Source: `docs/prompt-lab.md`, `pan_prompts/extras.py`.

## Photoreal start frames did not help

- Restyling the CARLA frame to look like real CCTV (cars kept within 0.2 m) gave no gain: valid 90% → 75–83%,
  contact 85% → 65–73%, same end error, pair flips 1/5 in every arm.
- Product point that does hold: PAN runs from a photo-like frame with no loss of end-position accuracy.

Source: `docs/photoreal.md`.
