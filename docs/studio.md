# Seer Studio

One FastAPI app (`studio/server.py`) and one page (`studio/static/`). The server reads cases from
`data/cases/` and runs from `runs/`, following the data contract. It streams a run's `events.jsonl`,
new clip dirs and `verdict.json` over SSE, and the page redraws as they arrive. The live view and a
replay therefore go through the same code path.

## Run it

```bash
python3 -m pip install --user fastapi uvicorn pillow    # requests is already installed
cd /Users/mns/developer/pan2-setup                       # or a worktree; data is read from SEER_ROOT
python3 -m uvicorn studio.server:app --port 8765
open http://localhost:8765/                              # ?run=<case_id>/<run_id> opens a run
```

Environment (all optional):

| var | default | what |
|---|---|---|
| `SEER_ROOT` | `/Users/mns/developer/pan2-setup` | where `data/cases`, `runs`, `.env` live |
| `STUDIO_CLIP_BUDGET` | 24 | real Reactor clips the Studio may submit per server process |
| `SEER_SIM_CMD` | unset | command the Sim lab scenario box runs (prompt on stdin and in `$SEER_PROMPT`, action in `$SEER_ACTION`: truth / false / save) |
| `SEER_SIM_TIMEOUT` | 600 | seconds before that command is killed |
| `SEER_SIM_VIEW` | `http://localhost:8080` | CARLA MJPEG base; the page embeds `<base>/stream` (`carla/live_view.py` on the VM, then `ssh -L 8080:localhost:8080 <vm>`) |

Keys come from `.env` through a small loader. Their values are never printed; `/api/health` shows only
whether each key is set. Reactor calls go through `seer.reactor.generate()` when `seer/` is
importable, otherwise through `pan2.py`. The import is lazy, so the server starts without a key.
Until `seer/` is merged, put the engine worktree on `PYTHONPATH` to use it. An unedited Fork of an
engine clip hits the engine's clip cache and costs nothing. Studio's own budget counter still counts
that as one clip.

## Demo fallback: replay

```bash
python3 studio/replay.py <case_id> <run_id> --speed 2      # or the Replay button in the header
```

This copies the run into `runs/<case_id>/replay-<time>-<run_id>/` and appends its events using the
original gaps between `t` values, divided by the speed and capped at `--max-gap` seconds. A clip dir
appears when its done event appears, its `ending.json` when its observe event appears, and
`verdict.json` last. The page then shows the replay exactly as it showed the live run.
Replay runs carry `"replay_of"` in `run.json` and `verdict.json`, and Studio's Eval skips them.

## Fixture

```bash
python3 studio/make_fixture.py     # writes runs/demo_gate1/fixture-canttell and fixture-decided
```

The fixture uses the four real gate-1 clips. The endings, events and verdict numbers are hand-made,
and the UI labels them with "fixture": true and a purple FIXTURE bar. `fixture-decided` uses
made-up numbers only to show the decided-verdict layout. Studio's Eval skips fixtures unless
"include fixtures" is ticked.

## Tabs

- **Case:** contains these parts:
  - Aftermath and the two statements.
  - **The fork:** the start frame in the centre, A seeds on the left, B seeds on the right, with
    neutral and wishful seeds below. Each tile has a validity badge, and one scrubber controls all
    clips.
  - Rest map: dots for each seed, blue for A and orange for B, hollow if the seed is invalid. Car A
    is a circle and car B a square. A green star marks the real rest position, and a hollow star the
    false story's CARLA rest position.
  - Fade slider: the last frame against the real aftermath.
  - Verdict card:
    - Large type and a can't-tell banner.
    - P(A) meter with its interval.
    - Prior slider, which applies Bayes odds to the 50/50 P(A).
    - Reasons, arm counts, divergence p and the judges.
    - Ground-truth reveal toggle.
    - Receipt: clips, time and $.
  - Reasoning timeline: event cards with the model, prompt and output (collapsed), latency and cost.
  - Ground-truth panel: real clip, aftermath, false aftermath and facts.

  Clicking a tile opens the **input inspector**. It shows:
  - The start frame with the Reactor crop box.
  - The recorded sha256, checked against the file on disk.
  - The Reactor file_id, from `gen.json`.
  - The raw caption with lint results: JSON, the 7 keys and outcome words.
  - `spec.json`, `ending.json`, and the `result.json` echo with `rewrite_status`.
  - Player, last frame, and Recreate / Fork / Continue.
- **Sim lab:** has two panels.
  - CARLA MJPEG with a scenario prompt box that runs `$SEER_SIM_CMD`.
  - FastPAN2 panel: pick a start frame (case pre-crash frames, the run's start frame, any last
    frame, or a typed path), choose a plain prompt (optionally captioned by Gemini through
    `caption.py`) or a raw caption, set seconds and seeds, then Generate or dry-run.
- **Clip library:** every clip with its spec.
  - Recreate resubmits the identical spec (`force=True`, bypassing the engine's cache).
  - Fork lets you edit the caption, seed or length; the fork is shown next to its parent.
  - Continue chains a new clip from the parent's `last_frame.png`.
  - The "dry run" box is ticked by default: it returns the exact request without calling Reactor.
- **Eval:** uses the latest non-replay, non-fixture `verdict.json` per case together with
  `meta.true_story`. It shows accuracy on decided separable cases (with a Wilson interval), wrong
  verdicts, abstentions and correct can't-tells.
- **Physics lab:** renders `docs/physics-lab.json` in either shape:
  `{strategies, metrics, table:{strategy:{metric:v}}, best:{strategy:clip_id}, worst:{...}}` or
  `{rows:[...]}`. Clip ids are `case/run/clip`.
- **Failure atlas:** every clip whose ending bucket is not `valid`/`scorable`, grouped by bucket,
  with rates.

Studio generations go to `runs/studio/<time>/` and use the engine's `spec.json` shape
(`caption, frame_path, frame_sha256, seed, seconds, prompt_mode`, plus `arm/parent/op`). Story arms A
and B are refused if the caption contains outcome words.

## API

`GET /api/health · /api/cases · /api/cases/{case} · /api/runs · /api/runs/{case}/{run} ·
/api/runs/{case}/{run}/stream?skip=N (SSE: run, event, clip, verdict) · /api/clips · /api/eval ·
/api/physics · /api/inspect?path= · /api/sim/status · /files/<path under root>` (range requests
work, so videos can seek; `.env` and `.git` are refused).
`POST /api/lint · /api/generate · /api/clip/recreate · /api/clip/fork · /api/clip/continue ·
/api/replay · /api/sim/scenario`. Every generation endpoint accepts `"dry_run": true`.
