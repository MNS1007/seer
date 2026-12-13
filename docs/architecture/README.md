# Seer architecture figure

![Seer architecture](architecture-1920x1080.png)

**Figure 1.** (a) Each driver's statement is compiled into a 7-key caption, and FastPAN2 rolls it forward from a shared start frame s₀ for K seeds per story, plus neutral and wishful control arms. The endings are scored against the aftermath photo I* (rejection kernel on D, Jeffreys Beta per arm, and a paired sign-test vote over K = 10 shared seeds), cross-checked by a physics judge and two blind VLM judges (GPT-6.3 Astra, Gemini 4 Neon), and reported as P(A | e) or "can't tell"; in the grey zone the probe proposes the most discriminating extra rollout. (b) Caption and start-frame strategies under test in the physics lab and (c) CARLA ground truth, which is used only to score.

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
