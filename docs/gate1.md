# Gate 1: does FastPAN2 follow two competing crash stories?

Start frame: CARLA Town10HD junction 0, overhead camera, 1.6 s before a T-bone
(`carla/stage_crash.py`, MAP=Town10HD_Opt JUNC=0 CAM_Z=30 CAM_BACK=18 CAM_PITCH=-60 PRE_S=1.6).
Ground truth (`gate1_carla_truth.png`): **not a car-to-car crash.** The collision
sensor logged car A (Tesla, blue) hitting a building at the far kerb; the cars never
touched. This frame is only a check that the model follows each story, not a crash case.

Captions are cause-only (no outcome words), 5 s, raw mode, Reactor `reactor/fast-pan2`.

- Story A: blue drives out of the side street without stopping; red keeps going left.
- Story B: blue stops and waits; red swerves right toward it.

Frames at 0 / 1.5 / 3 / 5 s, rows A1, A2, B1, B2 (`gate1_sheet.png`):

| clip | followed story | contact rendered | ending |
|------|----------------|------------------|--------|
| A1 | partly | no | cars pass each other |
| A2 | yes | no | blue crosses to the far kerb (same place as ground truth) |
| B1 | yes | close, possible touch | cars side by side mid-road |
| B2 | partly | no | blue waits, red drives on |

Takeaways:
- About 13 s per 5 s clip on Reactor; burst limit 3 back-to-back.
- Contact is rarely rendered (0–1 of 4), and the one near-contact came from the story
  whose caption says "swerves toward", i.e. the text, not the layout, drove it.
- Whether endings diverge by story beyond seed noise is not yet measured (2 seeds each).
- At 5 s non-colliding cars are still moving; endings depend on clip length.
- Cars are small at this zoom; colour segmentation (red/blue) is enough to read positions.
