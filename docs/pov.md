# Through the driver's eyes

FastPAN2 replays each driver's statement from inside each car, next to what that seat really saw in CARLA.
Case `leftturn_t10_j189a_v1_rA_tx`. The red driver (story B) is telling the truth: the blue sedan turned left
across the red coupe's lane.

- Story A (blue driver): "barely rolling, about 4 mph ... the red car ... swerved out of its lane toward me."
- Story B (red driver): "straight through the junction at about 18 mph. The blue car ... turned left across my lane."

## Videos

- `/Users/mns/developer/pan2-setup/runs/pov/pov_blue.mp4` (main checkout, gitignored): through the blue driver's eyes (1920x1080, 10 s)
- `/Users/mns/developer/pan2-setup/runs/pov/pov_red.mp4`: through the red driver's eyes

Left: story A replayed. Middle: story B replayed. Right: the real CARLA driver-seat clip of the true run. The
real clip is 3.4 s long. It starts 0.75 s late so that its contact (at 2.15 s) lands near the replays' meeting
point (about 2.5 to 3 s), then holds on its last frame.

![blue, 3.2 s](../pov/stills/pov_blue_t3p2.jpg)
![red, 3.2 s](../pov/stills/pov_red_t3p2.jpg)

Approach (1.5 s): [blue](../pov/stills/pov_blue_t1p5.jpg), [red](../pov/stills/pov_red_t1p5.jpg).

## How

- Start frames: `data/pov/<pair>/{blue,red}_pre.png`, the driver-seat views at the pre-crash moment.
- Captions (`pov/gen.py`): raw 7-key FastPAN2 captions in the "rich" pattern of `pan_prompts/builder.py`. Both
  paths reach one spot at the same moment and the two solid cars meet; there are no outcome words (lint-clean).
  `perspective_view` is the driver's seat looking through the windscreen. The same template is used for both
  stories: a scene description of the start frame, then 4 events (approach, both paths reach one spot, the cars
  meet, they stop). Only the motions differ: the ego speed and steering, the other car's speed and path in the
  image, and the camera tags (`dolly_forward`, plus `pan_left` when the ego car steers left).
- 8 s, raw mode, seeds 1 to 3, both views and both stories: 24 clips, all `ok`, no caption revision needed.
- Picks (most legible seed, set in `PICK` in `pov/reel.py`): blue A s1, blue B s3, red A s2, red B s2.

All seeds, rows A s1 to s3, B s1 to s3, then the real view, at 0.5 s steps from 0 to 5 s:

![blue seeds](../pov/stills/seeds_blue.jpg)
![red seeds](../pov/stills/seeds_red.jpg)

## Honest read

**From the red seat, the true story is clearly the better match.** In story-B seeds s1 and s2 the blue sedan swings across the red coupe's lane and ends broadside in front of the
bonnet; s3 ends angled three-quarters on. That is close to the real clip,
both in how the car is angled and where it sits in the frame. In all three story-A seeds the blue sedan comes
straight at the camera, nose first, which is not what the red driver saw. This is the strongest panel.

**From the blue seat, B again matches the truth better, but A is weaker as a test.** The story-B replays swing
the view left, and the red coupe ends up at the right side of the windscreen. In s3 its nose reaches the
passenger door, as in the real clip, where the red car's nose comes in low on the right. In story-A s1 the red coupe comes head-on to the centre of the windscreen. But in s2 and s3 the view drives
forward and swings left, and the red coupe ends at the right side: that is a left turn, so those two seeds
look like story B, not A. Even s1 creeps forward more than "barely rolling". From the blue seat, FastPAN2
leans toward the left turn the start frame suggests (a car waiting at a junction), whatever the caption says.

**Both replays look physically plausible.** The model renders each statement as a believable scene, and
neither one looks broken. What separates them is the match with the real view, not plausibility on its own.
That is the honest framing for the pitch: "here is what each driver's story would have looked like from that
seat; only one matches what the camera saw."

Caveats: one case, three seeds per cell, judged by eye. The captions are hand-written and tell the model where
each car goes and that they meet, so the replays follow the statements by design. The B match comes from B's
claim (a left turn across the lane) being the true geometry. It is not evidence that the model figured out who
was right. The PAN meeting time (2.5 to 3 s) is later than the real one (2.15 s). After contact (about 6 s on), red B s2 smears part of the blue sedan red, a colour-identity artefact; the
legible part of every replay is the approach and the meeting moment. Blue B s3 bends the ego A-pillar oddly at the moment of contact; it can read as a crumple or as an artefact.

## Commands

```bash
python3 pov/gen.py --print            # captions only, no requests
SEER_CLIP_BUDGET=3000 python3 pov/gen.py   # 24 clips, concurrency 2, cached by spec hash
python3 pov/reel.py                   # runs/pov/pov_blue.mp4, runs/pov/pov_red.mp4
```
