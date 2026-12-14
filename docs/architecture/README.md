# Seer architecture figure

![Seer architecture](architecture-1920x1080.png)

**Figure 1.** (a) Each driver's statement becomes a story JSON (GPT-6.3 Astra intake; for the eval set the story comes from the case claims in code) and a raw 8 s caption built in code ("both cars reach the same spot at the same moment", outcome words banned by a lint; raw mode because PAN's rewriter adds crash words itself). FastPAN2 renders K = 8 replays per story from the same start frame s₀, plus neutral and wishful control arms; GPT-6.3 Astra screens extra cars and a tracker-invalid clip is re-rolled once. Three independent votes test each story against the aftermath photo I*: the witness (an overhead pose tracker puts each replay's rest positions in metres; the story whose replays end closer to the real wreck by median distance wins, frozen rule, at least 2 valid per story), physics (2D impulse sim, ABC with 300 sampled runs per story, accepting runs that end within 3 m of the real rest poses, giving a likelihood ratio) and a VLM (GPT-6.3 Astra reads the pre-crash still, the aftermath and both statements). If all three pick the same story that is the verdict; otherwise the case is referred to an adjuster. (b) Outputs: the Seer Studio dashboard, the "What if..." loop (change one detail, GPT-6.3 Astra rewrites, FastPAN2 renders, distance to the wreck in about 20 s), an exhibit reel video and driver's-seat (POV) replays. (c) CARLA ground truth (58 cases in 29 counterfactual pairs, 11 pairs frozen held-out), used only to score: on the held-out set Seer settles 16 of 22 cases and gets all 16 right.

## Files

- `architecture.svg`, `architecture.html`: light version (frost background). The SVG embeds its fonts; it has only been checked in Chrome, so use the PNG on slides.
- `architecture-dark.svg`, `architecture-dark.html`: dark version (fjord background).
- `architecture-1920x1080.png`, `architecture-3840x2160.png` and the `-dark` pairs: 16:9 exports at 1x and 2x.
- `build.py`: the single source for both SVGs and both HTML pages.

## Rebuild

`fonts/` holds the woff2 files `build.py` embeds (all SIL OFL, from Google Fonts): Barlow 400, 400 italic, 500 and 600 and Grenze 700 (latin subsets), a small Barlow subset for ≤, Δ and μ, and Fira Sans greek subsets. Barlow has no σ, θ, λ or δ, so those few glyphs fall back to Fira Sans.

```sh
cd docs/architecture
python3 build.py            # writes both SVGs and both HTML pages
CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
for n in architecture architecture-dark; do
  "$CHROME" --headless=new --hide-scrollbars --window-size=1920,1080 \
    --virtual-time-budget=5000 --screenshot=$n-1920x1080.png "file://$PWD/$n.html"
  "$CHROME" --headless=new --hide-scrollbars --window-size=1920,1080 --force-device-scale-factor=2 \
    --virtual-time-budget=5000 --screenshot=$n-3840x2160.png "file://$PWD/$n.html"
done
```
