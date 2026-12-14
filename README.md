# Seer

**Seer replays both drivers' stories of a crash with PAN 2 and shows which one the wreck supports.**

A crash with no dashcam leaves an insurer with two conflicting statements and some photos. Today an adjuster
makes a judgment call, or the claim waits for a reconstruction expert at $250–600 an hour. Seer asks a world model
the question directly: *if each driver were telling the truth, what would have happened?*

Built solo in one day at the IFM World Model Build Day (Dec 13, 2026) on FastPAN2.

![Through the red driver's eyes: FastPAN2 replays each driver's story next to what the driver really saw](pov/stills/pov_red_t3p2.jpg)

## How it works

1. **Compile.** Each driver's statement becomes a story and then a raw FastPAN2 caption. Raw mode matters: PAN's
   own rewriter adds crash words to about a third of prompts by itself. One sentence ("both cars reach the same spot
   at the same moment") takes contact from 19% of replays to 88%.
2. **Imagine.** FastPAN2 replays each story 8 times from the same pre-crash frame, plus neutral and wishful controls.
   Clips with extra cars or lost tracks are screened out and re-rolled once.
3. **Three independent votes** against the real wreck:
   - **Witness (FastPAN2):** an overhead tracker finds where each replay's cars come to rest, in metres. The story
     whose replays end closer to the real wreck wins.
   - **Physics:** a 2D impulse simulation runs each story 300 times (ABC) and counts runs that end at the real rest
     positions.
   - **Vision model** (GPT-6.3 Astra): reads the pre-crash still, the aftermath and both statements.
4. **Verdict.** All three pick the same story: Seer names it. Otherwise the claim goes to a person.

![Seer architecture](docs/architecture/architecture-1920x1080.png)

## Seer Studio

![Seer Studio case page](docs/images/dashboard.png)

- **Case page:** both stories' replays side by side, the start frame and the real wreck, the three votes and the verdict.
- **Change the wreck:** same moment, same statements, a different real ending. The verdict flips with the evidence.
- **What if…:** edit one detail of a story ("what if the blue car had stopped?"). FastPAN2 renders it in about 20
  seconds and Seer measures it against the real wreck.
- **Exhibit reel** (`tools/exhibit.py`) and **driver's-seat replays** (`pov/`): a shareable video per case.

![What if the blue car had come to a full stop?](docs/images/whatif.png)

## Results

58 crashes built in CARLA as counterfactual pairs: the same moment and the same two statements, with one real
ending per story. 11 pairs were frozen before any tuning and scored once.

| Held-out (11 pairs, 22 cases) | |
|---|---|
| Cases Seer settles on its own | **73%** (16 of 22) |
| Right when it does | **100%** (16 of 16) |

On the tuning crashes the same rule settled 9 of 12, right on 9 of 9. Details: `docs/pan-judge.md`,
`docs/vlm-baseline.md`, `docs/benchmark.md`.

## What I learned about PAN 2

- **What works:** the one-sentence meeting cue; raw captions beat rewrite mode (81–94% usable clips vs 27–77%); PAN
  reads the scene (with a parked van in the way it piled the cars against it in the story that leads there); the same
  story replays from any viewpoint.
- **Where it breaks:** the rewriter writes the ending into the prompt; it can't go slow (ask for 4 mph, it drives at
  9–16); city traffic leaks in (31–56% of clips gain a car); chaining clips from the last frame loses momentum.

Full write-ups: `docs/prompt-lab.md`, `docs/pan-abc.md`, `docs/steering.md`, `docs/photoreal.md`, `docs/obstacles.md`,
`docs/vlm-pan.md`, `docs/pov.md`, `docs/talking-points.md`.

## Run it

Keys go in a gitignored `.env` at the repo root (`REACTOR_API_KEY`, `OPENAI_API_KEY`, and optionally
`ANTHROPIC_API_KEY`, `GEMINI_API_KEY`).

```sh
# one case end to end (FastPAN2 replays, witness, physics, VLM, verdict)
python3 -m seer.cli run data/cases/<case_id> --k 8

# the dashboard
cd studio/web && npm install && npm run build && cd ../..
STUDIO_PORT=8777 python3 -m studio.server        # http://localhost:8777

# exhibit reel for a finished run
python3 tools/exhibit.py runs/<case_id>/<run_id>
```

## Layout

| Path | What |
|---|---|
| `seer/` | Engine: intake, captions, FastPAN2 client and cache, observer, witness, corroboration, verdict |
| `studio/` | Seer Studio: FastAPI server and React dashboard |
| `pan_prompts/` | Caption builder and the prompt lab |
| `physics/` | 2D impulse sim, ABC, overhead tracker |
| `pan_judge/` | The witness rule, frozen before held-out scoring |
| `carla/` | CARLA 0.9.16 scenario and dataset builder |
| `baseline/`, `vlm_pan/`, `pan_abc/`, `steer/`, `photoreal/` | Experiments, each written up in `docs/` |
| `pov/`, `tools/` | Driver's-seat replays, exhibit reel, teaser |
| `docs/` | Write-ups, architecture figure, benchmark card |

## Data

The Seer-Crash dataset (58 labelled CARLA cases with the false story's real outcome included) is not in the repo.
It is available on request. `docs/benchmark.md` describes it.

Replays are FastPAN2 renderings of each statement, not footage. Scenes and ground truth are simulated in CARLA.
