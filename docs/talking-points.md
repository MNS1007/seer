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

## Closed-loop steering (short steps, a frontier model steering between them) did not help

- Tested the IFM "spaghetti agent" pattern on crashes: FastPAN2 renders a short step, Gemini 4 Carbon watches it,
  GPT-6.3 Astra rewrites the next caption from the cut frame; steering stops 4 m before contact.
- Dev, K = 10 paired seeds: single 8 s clip 33 / 5 correct / wrong seed votes and 3 of 4 cases decided; steered
  24 / 16 and 1 of 4. A no-LLM control with the same cuts scored like the steered arm (21 / 15), so the loss comes from
  restarting PAN mid-motion, not from the steering model.
- Why: a still frame carries no velocity, so each restart weakens the post-contact slide (where the two stories
  differ); a scene-only final clip makes PAN drive the cars through each other; scene detail fades with every restart.
- No measured gain in story adherence before contact (3.44 m single shot vs 3.43 m steered).
- What helped instead: re-rolling seeds whose clip is unreadable (16 extra clips per 100), which fixes validity only.

Source: `docs/steering.md`, `docs/steering.json`, `docs/steering.png`.
