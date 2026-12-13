# Seer: pitch script, demo storyboard, X post

Colours:
- Story A is blue: the blue car in CARLA, blue in the UI.
- Story B is orange in the UI, but the car itself is **red** in CARLA. Say "the red car" when pointing at the image and "story B" when pointing at a chart.

Fill every `[TBD]` from the eval run before speaking. Don't round up.

## 1. Live demo script (about 2:30, about 360 words)

**[0:00 · aftermath photo on screen]**
Two cars, one intersection, no dashcam. The blue driver says: "I'd stopped. He swerved into me." The red driver says: "She pulled out right in front of me." Hands up if you believe blue. Now red.

**[0:20 · problem]**
That's a normal day for an insurance adjuster. There were six million police-reported crashes in the US in 2023, and only about three in ten drivers have a dashcam. So the evidence is two stories and some photos. When the two insurers disagree, it goes to arbitration, and insurers file over a million arbitration disputes a year, across all claim types. The expensive fallback is a reconstruction expert billing hundreds of dollars an hour.

**[0:40 · press Replay]**
Seer doesn't ask a chatbot who's lying. It asks a world model what each story would *produce*. We take the shared frame from three seconds before impact. We turn each driver's account into driving actions only: who pulled out, who swerved, how fast. Then FastPAN2 rolls each story forward, many times, from that same frame.

**[1:00 · tiles streaming in, belief meter moving]**
Blue tiles are story A's futures, orange tiles are story B's. As each clip lands, we read where the two cars stopped and compare it with the real wreck. Watch the meter: that's the probability that the wreck supports story A.

**[1:25 · heatmap + verdict]**
Here's the top-down view. The blue cloud is where A's replays ended, the orange cloud is B's, and the green star is where the cars actually stopped. Verdict: `[TBD: story X, P = ...]`. Ground truth for this case was staged in CARLA, so let's reveal it. `[TBD: correct / wrong]`.

**[1:45 · ambiguous case]**
Now the case that matters most. Here both stories end in roughly the same place. Seer says: can't tell. It doesn't guess. That's the case you'd send to a human expert.

**[2:00 · honesty + numbers]**
The world model has limits, and we measured them. In our first test, it drew contact in at most one clip out of four. `[TBD from docs/physics-lab.md: other failure rates]` `[confirm with engine]` Seer throws out the broken clips and abstains when what's left can't separate the stories. On `[TBD]` held-out staged crashes, Seer was right `[TBD]`% of the time it answered, with a wrong-verdict rate of `[TBD]`%, against `[TBD]`% for a vision-language model reading the same photo and stories.

**[2:20 · close]**
Seer doesn't replace the adjuster. It gives them a reason instead of a guess, and it tells them when to call an expert. Seer: the wreck already knows.

*(Word count about 360. Rehearse once with a timer and cut the problem paragraph first if over.)*

## 2. Recorded demo storyboard (about 90 s)

| # | Time | Shot | On-screen text / VO |
|---|---|---|---|
| 1 | 0–6 s | Cold open: real aftermath frame, slow push-in | VO: "Two drivers. Two stories. No dashcam." |
| 2 | 6–14 s | Two quote cards slide in, blue left and red right | "I'd stopped. He swerved into me." / "She pulled out in front of me." |
| 3 | 14–18 s | Black card | "Who's telling the truth?" |
| 4 | 18–28 s | The pre-crash frame splits into the fork: 6 blue futures left, 6 orange right, all playing | VO: "Seer asks a world model, FastPAN2, to replay each story many times from the same moment." |
| 5 | 28–38 s | Studio Case tab: tiles stream in, belief meter needle moves | Caption: "every clip read automatically: where did the cars stop?" |
| 6 | 38–48 s | Overlay compare: generated last frame fading into the real aftermath, then the heatmap with blue cloud, orange cloud and green star | VO: "Which story's endings match the real wreck?" |
| 7 | 48–55 s | Verdict card plus the ground-truth chip reveal | "Verdict: story `[TBD]`. Ground truth: `[TBD]`." |
| 8 | 55–63 s | Ambiguous case: "CAN'T TELL" banner | VO: "When the wreck can't separate them, Seer says so." |
| 9 | 63–73 s | Eval chart: Seer vs VLM baseline vs coin flip (accuracy and wrong-verdict rate) | Numbers `[TBD]`, n = `[TBD]` held-out CARLA crashes |
| 10 | 73–82 s | Failure atlas grid: whatever failure types the physics lab actually logged `[TBD]` | VO: "And here's exactly where the world model breaks. We measure it, and Seer abstains there." |
| 11 | 82–90 s | Logo, tagline, repo URL, @IFM_AI | "Seer: the wreck already knows." |

Capture notes:
- Record at 1080p from Studio, with `studio/replay.py` driving a cached run so there's no live risk.
- The fork shot (4) doubles as the X post image or video.

## 3. X post (main post, under 280 characters)

> Two drivers. Two stories. No dashcam.
>
> Seer replays each driver's account many times with @IFM_AI's FastPAN2 world model from the same pre-crash frame, then checks which story's endings match the real wreck. Or says "can't tell."
>
> Built at IFM PAN 2 build day.

Attach: the fork clip (shot 4) or the heatmap with the verdict. The post is about 265 characters, so a link won't fit. The repo link goes in reply 5.

## 4. Thread (replies)

1. **How:** an LLM turns each statement into driving actions only (no outcome words). FastPAN2 imagines K futures per story from a real frame. Computer vision reads where the cars stopped. The math scores the match against the aftermath.
2. **Ground truth:** we staged crashes in CARLA where we know who's lying. We simulated the lie too, so we know what the false story's wreck would have looked like.
3. **Results:** on `[TBD]` held-out crashes, `[TBD]`% correct when it answers, a `[TBD]`% wrong-verdict rate, vs `[TBD]`% for a VLM reading the same photo and stories.
4. **Honesty:** in our first test the world model drew contact in at most 1 of 4 clips `[TBD: failure rates from physics lab]`. Broken clips get thrown out, and that's where Seer abstains `[confirm with engine]`. Failure atlas in the repo.
5. **Prior art:** Monte Carlo over competing crash scenarios goes back to Kimbrough (2004) and the NFI's MC-Crash, and USAA, State Farm and Assured hold patents nearby. Our bit: a general world model, many seeds, scored against the real wreck. Repo: `[link]`

Before posting, check each reply's length:
```
python3 -c "import sys;print(len(sys.stdin.read().strip()))" <<'EOF'
<paste reply>
EOF
```
