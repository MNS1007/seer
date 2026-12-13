# Seer

Seer replays both drivers' versions of a crash. A crash with no dashcam leaves two conflicting stories and one aftermath photo.
This project turns each driver's story into a timed world-model caption, rolls it
forward with FastPAN2 from a reconstructed pre-crash frame, and compares the
simulated endings with the real aftermath to report which story the wreck
supports, or that it can't tell.

## Layout

- `pan2.py` — Reactor FastPAN2 client (upload, submit, poll, download).
- `caption.py` — plain story to structured 7-key PAN2 caption (Gemini).
- `modal_fastpan2.py` — self-hosted FastPAN2 on a Modal B200 (fallback backend).
- `carla/` — CARLA 0.9.16 scripts for ground-truth crashes on a Linux GPU VM.

## Keys

`REACTOR_API_KEY` (from `~/.reactor_key`), `GEMINI_API_KEY` (or `~/.gemini_key`).
