# Seer Studio components

The reference is `mock.html` (Case tab, mid-run) with `tokens.css`. Screenshots:
`mock.png` (frost) and `mock-dark.png` (fjord). Component CSS sits in one sectioned
`<style>` block in the mock, ready to lift into `studio/static/style.css`. Class names
reuse the main ones `studio/static/app.js` emits (`.tile .tag .badge`, `.lane.A`,
`.meter .needle .interval`, `.verdict .big`, `.ev`, `.chip.truth`, `.notice`), but
this is not a CSS-only swap. See "Changes needed in studio/" at the end.

The feel is a calm instrument: one page tone, hairline rules, a single raised plate (the
verdict), no shadows, no gradients, no card grid. Separation comes from rules and space.

## Global rules

- **Colour means role, and only role.** A is woad blue, B is madder rust, ground truth is
  lichen, in every view, legend, chart and chip. Buttons, tabs, focus rings, links and
  status dots are ink. If something is blue, it is about story A.
- **A is on the left, B is on the right**, everywhere: fork lanes, meter ends, trace, legend
  order, fact rows ("A / B").
- **Never colour alone.** Blue and rust are easy to tell apart, but rust and lichen fail
  deuteranopia (ΔE 4.3 light, 2.2 dark; checked with the dataviz validator). Every role mark
  also has a shape and a letter: A is a square, B a diamond, truth a star. Tiles carry "A1",
  "B3". Charts direct-label each cloud.
- **Text is ink**, not role colour. Role colour goes on a mark beside the text (swatch, edge,
  frame). Ink-soft for secondary text. Hairline `#9AA39E` is for rules only and never for text.
- **Three frame kinds.**
  - *Imagination* (FastPAN2 output): no border. A 3px role-colour top edge and ink corner
    ticks on hover, focus or selected.
  - *Real evidence* (CARLA aftermath, real crash): a solid 2px lichen frame.
  - *Inputs* (the start frame): a 1px ink border.
  - *Measurements* (distances, match radius, leader lines): a dashed hairline.
- **Type.** Grenze 700 for the wordmark, the case title, section heads and the verdict
  sentence only. Barlow 400/500/600 for everything else, with `font-variant-numeric:
  tabular-nums` for numbers. Monospace only for raw caption JSON in the inspector, at
  12.5px. Sentence case. No all-caps, no letter-spaced eyebrows, no middle-dot meta strings
  and no arrows on buttons.
- **Room legibility.** 16px floor for anything a judge reads; 14px only for tile tags,
  badges and timeline meta. Verdict 44px (`--fs-verdict`), meter numerals 52px (`--fs-numeral`).
- **Motion.** Only three things move by themselves: the needle settling (700ms with a slight
  overshoot), a tile fading in when its clip lands (280ms, opacity only), and the running
  timeline step's crawling dash. Everything else answers a click. Respect
  `prefers-reduced-motion`; the tokens already zero the durations.

## Layout (Case tab, 1920×1080, no scroll)

```
| Seer Studio | Case  Sim lab  Clip library  Eval  Physics lab  Failure atlas | 51 s  4 of 12  $0.48 | Days, $5k+ |
| Case 07: side-street T-bone                       Adjuster exhibit  [Change one detail] [Replay both stories] |
| Story A statement     | Start frame  | Story B statement   |  verdict plate (500px)              |
| A1 A2                 |              |              B1 B2  |   status, verdict sentence          |
| A3 A4    fan lines -> |  Real wreck  | <- fan lines B3 B4  |   belief meter, trace               |
| A5 A6                 |              |              B5 B6  |   facts                             |
|-------------------------------------------------------------|   reveal ground truth               |
| Where the cars stopped (map + readout) | Imagined vs real  |                                     |
| How Seer got here: Intake 1 | Physics check 2 | Director 3 | Simulate 4 | ... | Report 8          |
```

Page padding 32px, column gap 32px, fork column gap 56px (room for the fan lines).
Left-aligned throughout; only the B lane mirrors (statement right-aligned, role edge on the
right) so the fork reads symmetrically.

## Top bar and tabs

- 68px high, a hairline rule underneath. Wordmark "Seer" in Grenze 34px, "Studio" in Barlow
  18px ink-soft.
- Tabs are text, not pills: Barlow 500 16px, ink-soft. The active tab is ink with a 2px ink
  underline sitting on the bar's rule. Hover changes colour only.
- **Receipt ticker** on the right: value (Barlow 600 18px) over label (14px ink-soft):
  elapsed, clips landed ("4 of 12"), spent. A 1px rule, then "Days, $5k+ / reconstruction
  expert". When the run ends, the first cell reads "Verdict in 92 s". It updates in place
  with no animation.

## Buttons

| kind | look | use |
|---|---|---|
| primary | ink fill, frost text, 44px high, 4px radius, Barlow 600 | one per view: "Replay both stories" |
| secondary | 1px ink outline, transparent | "Change one detail", "Reveal ground truth" |
| quiet | underlined text, hairline underline that turns ink on hover | "Adjuster exhibit (PDF)", "Open inspector" |

Labels say what happens. While running, the primary button is disabled at 45% opacity and
reads "Replaying both stories"; when done it reads "Replay both stories". Never put a role
colour on a button.

## Statement block

The driver's words, verbatim, in curly quotes, Barlow 18px / 1.4, max 46ch. Above it,
Barlow 600 16px: swatch plus "Story A, the blue car's driver". There is a 3px role-colour
rule on the outer side (left for A, right for B). It is editable in place for "Change one
detail": the edited words get a dashed hairline underline, and the primary button becomes
"Replay with this change".

Name the cars by their paint ("blue car", "red car"), never "car A / car B". A and B mean
stories.

## Fork layout

Three columns: A lane, a 320px spine, B lane. The spine holds the real frames: the start
frame on top (1px ink border, caption "Start frame, 1.6 s before impact"), with one line of
help under it, then the real wreck at the bottom (2px lichen frame, star plus "Real wreck").
On cases with no aftermath the lower slot shows the aftermath photo the user supplied, with
the same lichen frame.

Each lane is the statement block, then a 2-column grid of seed tiles (six seeds = three
rows). Fan lines are SVG cubic curves in the lane's role colour at 55% opacity, 1.5px. They
run from the start frame's side edge to each tile row's inner edge and are redrawn on resize
(see `drawFan()` in the mock). Control arms (neutral, wishful) go in a quiet row under the
fork with ink-soft edges and the labels "Neutral control" and "Wishful control". They never
take a role colour.

## Seed tile

- 1248:704 aspect, 2px radius, the clip's last frame (`object-fit: cover`). Hover plays the
  clip in place.
- 3px top edge in role colour (`--c`), the only colour on the tile.
- **Tag**, bottom left: frost chip with swatch plus "A3" (Barlow 600 14px).
- **Distance**, top left, once observed: "2.1 m off", distance from this replay's rest
  position to the real one.
- **Validity badge**, bottom right: a pill with a frost fill, 1px currentColor border,
  Barlow 500 14px.

| state | text | colour |
|---|---|---|
| valid | "valid" | ink |
| matches the wreck (within match radius) | star + "matches wreck" | ink text, lichen double ring |
| still moving / no contact | "still moving", "no contact" | `--state-warn` ochre |
| car vanished, duplicated, blocked by guardrail | "car vanished" etc., struck through | `--state-bad` wine |
| observing | "reading ending" | ink-soft, no border |

- **Pending**: the start frame in greyscale at 22% opacity, "Rendering" or "Queued" centred
  (Barlow 500 16px, ink-soft), and a 2px progress rule at the bottom in ink over hairline.
  Queued tiles also fade their role edge to 35%.
- **Selected / hover / focus**: ink corner ticks (14px arms, 1.5px) appear 5px outside the
  tile. This is the imagination mark. The tile itself never gets a box border.
- **Landing**: the image cross-fades in over 280ms. No slide, no scale.
- Click opens the output player / overlay compare for that seed.

## Belief meter

A horizontal scale, read like an instrument:

- **Ends**: big numerals, Barlow 500 52px tabular, "31%" over "■ Story A" on the left and
  "69%" over "Story B ◆" on the right. The two always sum to 100.
- **Track**: 30px high, well tone. The A zone (0 to 35% from the left) has an A cloud tint
  and a 4px A edge. The B zone (65 to 100%) is the mirror. The can't-tell band (35 to 65%)
  is hatched at 135° in `--undecided`. The band edges are the abstain thresholds from the
  engine; read them from the run, don't hard-code them.
- **Position** = P(B) from the left, so A-certain is the far left.
  `left = (1 − P(A)) × 100%`.
- **Needle**: 3px ink bar overhanging the track by 8px. It moves with `--t-needle` and
  `--ease-needle` (a small settle) each time a clip lands.
- **Interval**: an ink H-bracket (1.5px) across the track's middle for the credible interval.
- **Scale labels** under the track, 14px ink-soft: "A certain", "can't tell", "B certain".
- **Trace** below: one row per landed clip, newest at the bottom, a 2px ink polyline through
  dots in the role colour of the clip that just landed, the can't-tell band hatched
  behind it, row labels "A1, B1…" on the left (the labels carry identity, not the colour) and "now"
  at the end. It shows how the needle got where it is.

## Verdict plate

The only raised surface: `--plate` fill, 1px rule border, 6px radius, no shadow. Top to
bottom:

1. Status line, Barlow 16px ink-soft with a pulsing 8px ink dot while running: "4 of 12 clips
   in, still replaying". When done: "Settled after 9 clips, stopped early".
2. **Verdict sentence**, Grenze 44px ink, one line at 500px: "Leaning toward story B",
   then "The wreck supports story B", or "Seer can't tell" (see the banner). Never colour it.
3. One plain sentence underneath, Barlow 18px ink-soft, saying why or what's next.
4. Belief meter and trace.
5. **Facts**: a two-column list, 16px, with hairline rules between rows. Labels are
   ink-soft, values are Barlow 600 ink. Rows: endings within the match radius ("■ 0 of 2 / ◆
   1 of 2"), stories end in different places (p), momentum check, blind judges, prior.
6. **Ground truth reveal**, pinned to the bottom above an ink rule:
   - *Hidden* (default): secondary button "Reveal ground truth", with "Ask the room to pick A
     or B first." beside it.
   - *Revealed*: the button is replaced by a pill chip with a 2px lichen border, lichen wash,
     star, and "Ground truth: story B" (Barlow 600 18px ink). Show "Seer agreed" or "Seer
     was wrong" in ink beside it. It is lichen even when the answer is B, because the chip
     is truth, not a story. It fades in over `--t-reveal`.
   - The real-rest stars on the map and the real-wreck frame are evidence, not the answer.
     They are always visible.

## Can't-tell banner and notices

- **Can't tell** is a verdict, not an error. The verdict sentence becomes "Seer can't tell".
  Above the meter goes a full-width notice in the plate: hatched `--undecided` left block
  (8px), Barlow 600 18px "Both stories end in the same place", and one line of reason in
  ink-soft: "A and B replays land within 1.2 m of each other; the wreck can't separate
  them." The needle stays in the band. No red, no warning icon.
- **Probe notice** (the engine is testing something): the same shape with an ink left block
  and the text "Unsure, testing B's speed claim: 4 more seeds". The timeline's Probe step
  turns to running.
- **General notice bar** (fixture data, Reactor down, budget hit) sits at the top of `main`.
  It has a well-tone fill, a 1px rule, 4px radius and 16px ink text that says what happened
  and what to do. Fixture runs say so plainly: "Demo data: real gate 1 clips, hand-made
  endings."

## Rest-position map (heatmap)

- A top-down ground plane in the well tone. The road surface is frost (or fjord), kerbs are
  1px hairline, the lane centre is a dashed hairline.
- Each replay's ending puts one mark per car. Shape encodes the car: circle for the blue car,
  triangle for the red car. Colour encodes the story. Marks are 7px with a 2px well-colour
  ring so overlaps stay readable.
- A soft cloud per story: an ellipse or KDE contour with a 16% role tint and a dashed role
  outline. Direct-label it "A replays" or "B replays" (16px Barlow 500, haloed).
- Real rest: a lichen star per car, haloed, labelled "Real rest" with a solid leader.
- A dashed measurement line from the A cluster to the nearest real star, labelled with the
  distance.
- **Readout** beside the map: rows "■ A median miss 9.8 m", "◆ B median miss 2.1 m", "★
  Match radius 3.0 m", with dashed rules (they are measurements), then the shape legend.
- Hover on a mark shows that seed's tag and distance, and highlights its tile in the fork.

## Overlay compare

The real aftermath under the generated last frame, split by a draggable seam (2px frost line
with a 16×28 handle). There's a 2px lichen frame because the base layer is real evidence.
Under it, at the ends: "Real wreck" left, "B1 last frame" right. A fade mode can replace
the seam, using a slider whose ends are labelled the same way. Car boxes and headings drawn
on top use dashed hairline (measurement) with ink labels.

## Reasoning timeline

- The steps run in order, so they are numbered. Each is a column: a 2px ink top rule, step
  name Barlow 600 16px plus its number in 14px ink-soft, one summary line (14px, ellipsis),
  and the model and latency in 14px ink-soft. Cost goes in the expanded view.
- States: *done* has a solid ink rule. *Running* has an ink rule with a crawling dash. *Waiting*
  has a dashed hairline rule and ink-soft text. A probe step shows what it will test before
  it runs.
- Click expands a step under the row into a full-width panel. On the left is the
  prompt/input; on the right is the output and the judge's rationale. Show latency and cost.
  Raw JSON uses the monospace at 12.5px on the well tone.
- In the adjuster-language trail, write each step as a sentence an adjuster would say:
  "Replayed each driver's account six times from the same moment."

## Input inspector ("What did we give PAN?")

- A dialog (6px radius, `--shadow-dialog`, scrim behind) or a drawer from the right, 960px.
- Left: the exact start frame with the 1248×704 centre-crop box drawn as a dashed hairline
  rectangle and labelled "Crop Reactor applies". Below it, a facts list: file hash (first 12
  characters, copy button), Reactor `file_id`, how it was made ("CARLA, 1.6 s before
  impact"), seed, seconds, mode.
- Right: "Raw caption, exactly as sent". Above the JSON go check chips: "valid JSON", "7 keys",
  "no outcome words", "about 310 tokens". A passing check is ink text with a 1px ink border.
  A failing check is wine text with a strike and the offending words listed. Then the
  `result.json` echo. `rewrite_status raw` is a passing chip; anything else fails.
- Chips are 26px pills, Barlow 500 14px. They never use role colours unless they name a
  story ("Story A").

## Tabs beyond Case (same system)

- Sim lab, clip library: the same tile component. Library tiles get quiet actions under
  them: "Recreate", "Fork", "Continue".
- Eval: a table with hairline row rules, tabular numerals, right-aligned numbers, and the
  Seer row in Barlow 600. The calibration plot uses ink for Seer and ink-soft for baselines,
  never role colours.
- Failure atlas: groups headed in Grenze 20px with a count. Tiles carry the bad-state badge.

## Changes needed in studio/ (not CSS-only)

The current `app.js` and `index.html` need these JS and markup changes on top of the new
stylesheet:

1. **Meter direction.** Today `renderMeter()` sets `#mfill` width and `#mneedle` left to
   P(A), so the needle sits toward A when A is likely. The design puts A-certain on the far
   left, so the position is `(1 − P(A)) × 100%`, and the interval maps to `[1 − hi, 1 − lo]`.
   Remove `.fillA` and `.mid`. Add the two end zones, the hatched band (from the engine's
   thresholds), the end numerals and the trace. Label `#pA`/`#pB` as "31%" over "Story A",
   not "A 31%".
2. **Badge classes.** `badgeFor()` emits only `badge`, `badge bad`, `badge match` and
   `badge valid`, and every `valid === false` clip gets `bad`, so "no contact" would render
   struck through. Map flags to classes: `still moving` and `no contact` go to `warn`;
   `car vanished`, `duplicated` and `guardrail` go to `bad`; a match goes to `match`;
   observing gets no class.
3. **Timeline grouping.** Today there is one `<details class="ev">` per event (each clip,
   each judge). Group the events into the eight stage columns (Intake, Physics check,
   Director, Simulate, Observe, Judge, Probe, Report). The column shows the latest summary,
   and the expanded panel lists that stage's events with prompt, output, latency and cost.
4. **Remove these:**
   - the uppercase, letter-spaced `.eyebrow` and `h2` styles
   - the "CAN'T TELL — " caps prefix
   - the `◀ A` / `B ▶` arrows
   - the middle dots in tile tags ("A · seed 2" becomes "A2") and in the header and
     verdict sub line
   - the "car A / car B" map legend (use blue car / red car)
   - the pill tabs and the status pill
   - the "FIXTURE —" string
   - Story B orange `#d9600a`
   - the system-ui font stack
5. **Theme.** Set `data-theme` on `<html>` explicitly for the demo. Otherwise the OS
   setting decides it.
6. **Fonts.** Self-host the Grenze 700 and Barlow 400/500/600 woff2 files in
   `studio/static` for the live demo, so a bad venue network can't drop back to Georgia.

Not specced yet, to be done when this is applied to `studio/`: form controls (select,
range, text inputs, checkbox), the clip scrub bar, the prior slider, and the ground-truth
panel's layout. They follow the same rules: ink controls, 44px targets, hairline borders,
4px radius.
