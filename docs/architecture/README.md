# Seer architecture figure

![Seer architecture](architecture-1920x1080.png)

**Figure 1.** (a) Claude compiles each driver's statement into a 7-key caption. FastPAN2 rolls each caption forward from a shared start frame s₀ for K seeds per story, plus neutral and wishful control arms. The endings are observed (pose tracker, Gemini) and scored against the aftermath photo I* with a rejection kernel on D and a Jeffreys Beta per arm, then cross-checked by a physics judge (impulse-momentum sim, ABC likelihood ratio) and two blind VLM judges. The result is P(A | e) or "can't tell"; in the grey zone the probe proposes the most discriminating extra rollout. (b) Caption strategies compared in the physics lab. (c) CARLA ground truth, used only to score the verdicts.

## Files

- `architecture.svg`, `architecture.html`: light version for slides (frost background). The SVG embeds its fonts, so it renders the same as an `<img>` or in Keynote.
- `architecture-dark.svg`, `architecture-dark.html`: dark version (fjord background).
- `architecture-1920x1080.png`, `architecture-3840x2160.png` and the `-dark` pairs: 16:9 exports at 1x and 2x.
- `build.py`: the single source for both SVGs and both HTML pages.

## Rebuild

`build.py` needs a folder of woff2 files: Barlow 400, 400 italic, 500 and 600 plus Grenze 700 (latin subsets from Google Fonts), and Fira Sans 400, 400 italic and 500 (greek subset). Barlow has no Greek glyphs, so the Fira Sans files cover σ, θ, λ and δ only.

```sh
python3 build.py /path/to/fonts
CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
"$CHROME" --headless=new --hide-scrollbars --window-size=1920,1080 \
  --virtual-time-budget=5000 --screenshot=architecture-1920x1080.png "file://$PWD/architecture.html"
"$CHROME" --headless=new --hide-scrollbars --window-size=1920,1080 --force-device-scale-factor=2 \
  --virtual-time-budget=5000 --screenshot=architecture-3840x2160.png "file://$PWD/architecture.html"
```
