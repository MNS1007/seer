# Seer-Crash

A counterfactual crash-testimony benchmark for world models: 29 CARLA crash pairs (58 cases). Each pair
shares two driver statements and nearly the same start frame; only the aftermath differs, and the false story's real
aftermath is included.

Full description, splits, metrics, leaderboard and scoring commands: [`docs/benchmark.md`](../docs/benchmark.md).

Quick start (from the repo root, with the dataset in `data/cases/`; `data/` is not in git):

```
python3 -m pan_judge.score_clips --root <your clips>   # track and validate rollouts
python3 -m pan_judge.report --root <your clips> --out <out.json>
```

Report pair flips on the 11 held-out pairs, with Wilson 95% intervals, wrong flips and wrong cases.
