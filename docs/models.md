# Seer model picks (bake-off 2026-12-13)

Tags: **[live]** = I sent this exact parameter shape today and it worked. **[docs]** = taken from the official docs and not exercised. **[inferred]** = my own reading, not stated anywhere.
Raw responses and latencies: `results/*.json`. Answer keys: `ANSWER_KEYS.md`. Most of it was written before any model ran. Three things were settled afterwards: the T1 contact verdict, which I revised to a near miss after the 6x measurement (the first draft said light contact); the T2 pair B key; and waiving two T3 banned-word flags ("sidewalk" appeared as scenery and "without braking" describes motion before the crash). Scripts: `t1.py` to `t4.py` (venv in this folder).
Each configuration ran once, except in T1, where Opus and Fable ran twice and Carbon at medium ran three times. These are small-sample signals, not benchmarks.

## Picks

| Task | Pick (+ fallback) | Params | Latency | Evidence |
|---|---|---|---|---|
| T1 video observer | **Split by question.** Contact, striker and impact parts: **gpt-6.3-astra** using `video_read`, effort `high`. Anomalies (vanishing, spawning, morphing) and end positions: **gemini-4-carbon**, thinking `medium`, video inline at fps 8. Fallback for anomalies: **claude-opus-5-5** given 21 timestamped frames, effort `high`. | below [live] | Astra video: 39.9 s (upload 1.4 s, inference 37.0 s). Carbon medium: 18.8, 17.1 and 30.3 s (165 s at high, 7 s at low). Opus: 30 and 47 s. | **Contact truth, measured:** I zoomed frames 38–48 to 6x with nearest-neighbour scaling. A strip of road, about 4–8 px at native resolution, stays visible between the red car's nose and the blue car's rear the whole time. Only the shadows meet. So it is a near miss, and the nearest part of the blue car is its rear-left corner. Astra (video and frames) and Fable (2 of 2) said no or unsure. Carbon said "yes, red front-left hit blue rear" in **5 of 5 runs** across settings (3 of 3 at medium), Neon in 3 of 4, and Opus in 1 of 2. Gemini over-calls contact. **Anomaly:** a third car enters the side street and morphs from grey into a blue body with a red roof, a blend of the two subjects. Carbon medium flagged it in **3 of 3** runs and Opus in 2 of 2. Astra (0 of 2) and Fable (0 of 2) called it a normal entry. Neon caught it only at high thinking. All 15 T1 runs got the end positions right (both cars west of the junction, blue ahead in the lower lane). No single model got every question right. |
| T2 blind visual judge | **gpt-6.3-astra**, effort `high`, Responses API, two `input_image` parts (detail high). Fallback: **gemini-4-neon**, thinking `high`. | below [live] | Astra: 9.4 s and 16.0 s. Neon: 15.3 s and 21.8 s. | Pair A: the generated frame has neither incident car. All 6 models answered no to all 4 questions and noticed the red car was missing. Astra, Fable, Opus and Neon all said the blue incident car was also missing (most of them mentioned the distant teal car). Carbon and Terra took the teal car to be the blue car. Pair B (extra, per-car questions; correct answers red yes/yes, blue no/no, Q3 no, Q4 no): all 6 got it fully right. Accuracy was effectively tied, so latency decided between Astra and Neon. Opus 5.5 described the red car's nose as pointing east in both pairs; it points west. Avoid Opus as the judge. Carbon is accurate but took 78 to 100 s. |
| T3 statement to JSON + 7-key caption | **gpt-6.3-astra**, effort `high`, `text.format` json_schema strict. Fallback: **gemini-4-neon**, thinking `high`, `responseJsonSchema`. | below [live] | Astra: 16.5 s. Neon: 49.6 s. | All 7 outputs parsed and matched the schema. Both picks passed the checks: key order, 0 to 5 s covered with no gaps, valid camera tags, subject-ID placement, speeds 10 and 45, impact on A's left side, and direction (red enters from frame left). Astra set `striking_part` to "unknown" (the statement never names it, so that is defensible) and wrote "without braking" in the caption (a claim about before the crash, not an outcome). Neon had zero flags. Sol said the red car came from the frame right, which is wrong. **gemini-pro-latest is gemini-3.1-pro-preview** (from `modelVersion`) [live]. It is `caption.py`'s default, and it broke the subject-ID rule 3 times and got the red car's direction wrong. Opus took 41 s and Fable 53 s; both were correct. Carbon was clean but took 142 s. |
| T4 image edit | **gemini-nano-banana-3**, `generateContent`, `responseModalities: ["TEXT","IMAGE"]`, prompt only. Fallback: **gpt-image-2.6-sunburst** via `images.edit`, then composite only the car region back onto the original. | below [live] | Nano Banana 3: 11.3 s. GPT Image: 30 to 33 s. Nano Banana Pro: 12.8 s. | Nano Banana 3 kept the original size (1248x704) and changed only 0.02% of pixels outside the car region (mean abs diff 3.5). The damage is on the correct side (driver side, facing the bottom of the frame), with glass on the road, and the car did not move. gpt-image-2.6-sunburst re-rendered the whole frame at 1670x942 (mean abs diff 13 everywhere), and with the mask it also enlarged the car. Nano Banana Pro (gemini-3-pro-image) enlarged the car and changed the size to 1361x768. Its damage looks the most dramatic, but it failed "don't move anything". Collateral: Nano Banana 3 also turned the windshield and rear glass into a shattered look (`t4/nb3_zoom.png`). It looks plausible but goes beyond "left side only". The masked call changed 361 px outside the mask box, mostly the glass debris I asked for, so the mask is **not hard-enforced**. Compositing the Sunburst output back is **untested**: its size differs and the car was enlarged. Outputs and side-by-side crops: `t4_*.png`, `t4/crops_grid.png`, `t4/diff_grid.png`. |

"Car B" is the red car, worked out from `ground_truth.json`. B's yaw is -90, which is image-left, and the camera has yaw 0, so +x points up the frame. B's left side is therefore the side facing the bottom of the image [inferred, then checked visually].

## Snippets (all [live] unless noted)

```python
# Gemini (REST v1beta generateContent): video inline (file is 1 MB; docs say use the Files API above about 20 MB)
body = {"contents":[{"parts":[
          {"inline_data":{"mime_type":"video/mp4","data":B64}, "video_metadata":{"fps":8}},
          {"text":PROMPT}]}],
        "generationConfig":{"thinkingConfig":{"thinkingLevel":"medium"},          # carbon: low|medium|high (default medium); neon: low..xhigh (default high)
                            "responseMimeType":"application/json", "responseJsonSchema":SCHEMA}}  # T3 only
POST https://generativelanguage.googleapis.com/v1beta/models/gemini-4-carbon:generateContent  (header x-goog-api-key)
# skip parts where part.get("thought") is true; the response carries modelVersion
# Default fps is 1 (static mode) [docs], which would give about 5 frames for this clip. Set fps.
# Evidence fps took effect on generateContent: Gemini timestamps fell on a 0.125 s grid at fps 8 and a 0.25 s grid at fps 4 [live].
# (The docs put fps under `processing` on the Interactions API instead.)
# [docs only] the newer Interactions API (client.interactions.create, input=[{"type":"video","uri":...}]) and "processing":"agentic" were not tested.

# Nano Banana 3 edit
parts=[{"text":PROMPT},{"inline_data":{"mime_type":"image/png","data":B64_RGB}}]
generationConfig={"responseModalities":["TEXT","IMAGE"]}   # image comes back in parts[*].inlineData
# Mask variant: image_metadata.reference_type "BASE_IMAGE"/"MASK" on the two parts was accepted without error,
# but the result matched the prompt-only one, so whether the mask had any effect is UNVERIFIED (as is which colour marks the editable area).

# OpenAI gpt-6.3-astra video (Responses API; only gpt-6.3-astra supports video_read)
f = client.files.create(file=open(mp4,"rb"), purpose="user_data")
client.responses.create(model="gpt-6.3-astra", reasoning={"effort":"high"},
    tools=[{"type":"video_read","execution":"server"}],
    input=[{"role":"user","content":[{"type":"input_video_reference","execution":"server","file_id":f.id},
                                     {"type":"input_text","text":PROMPT}]}])
# effort: low|medium|high|xhigh|max [docs]. Strict JSON: text={"format":{"type":"json_schema","name":"seer","strict":True,"schema":SCHEMA}}
# images: {"type":"input_image","image_url":"data:image/png;base64,...","detail":"high"}
# image edit: client.images.edit(model="gpt-image-2.6-sunburst", image=open(png,"rb"), prompt=..., size="auto")  # output size changes

# Claude (no video input on any model; images only)
client.messages.create(model="claude-opus-5-5", max_tokens=16000,
    output_config={"effort":"high", "format":{"type":"json_schema","schema":SCHEMA}},   # format only for T3
    messages=[{"role":"user","content":[{"type":"image","source":{"type":"base64","media_type":"image/jpeg","data":B64}}, ...]}])
# Opus 5.5 and Fable 5.2 always think: don't send thinking disabled or budget_tokens (400). Effort defaults: Opus medium, Fable high [docs].
# Docs recommend server-side refusal fallbacks (betas=["server-side-fallback-2026-07-01"], fallbacks="default") for production [docs, not used here].
```

Strict schema note: OpenAI strict mode, Claude `output_config.format` and Gemini `responseJsonSchema` all accepted the same schema, which uses `additionalProperties:false`, every field required, `"type":["number","null"]`, `"type":"null"` and enums [live].

## What the names mean

- **OpenAI** ([models page](https://developers.openai.com/api/docs/models); platform.openai.com/docs/models redirects there). The docs don't define the suffixes. From the descriptions and prices, I read them as tiers [inferred]:
  - **Astra** = flagship ("flagship model for your hardest projects", $8/$40).
  - **Sol** = everyday workhorse ($2/$10).
  - **Terra** = fast and efficient, pitched for visual reasoning and computer use ($1/$5).
  - **Luna** = cheapest, high-volume ($0.10/$0.50).
  - Only gpt-6.3-astra takes video, through the `video_read` tool ([guide](https://developers.openai.com/api/docs/guides/tools-video-understanding), [model page](https://developers.openai.com/api/docs/models/gpt-6.3-astra)). Its other inputs are text, image and audio, and it works on both Responses and Chat Completions.
  - Image editing uses separate models: gpt-image-2.6 **Sunburst** (detailed) and **Flare** (fast). Both were on the key today but not on your list.
- **Google** ([models page](https://aistudio.google.com/docs/models); ai.google.dev/gemini-api/docs/models redirects there). The element names aren't defined either [inferred]:
  - **Carbon** = "our strongest reasoning model" ([page](https://aistudio.google.com/docs/models/gemini-4-carbon), thinking low/medium/high).
  - **Neon** = "frontier-level intelligence with fast end-to-end task completion" (thinking up to xhigh, [page](https://aistudio.google.com/docs/models/gemini-4-neon)).
  - **Hydrogen** = speed and efficiency for everyday work.
  - **Argon** is deprecated: requests route to Carbon at Carbon prices, and it can't be selected in AI Studio after Dec 15, 2026.
  - All of Carbon, Neon and Hydrogen take video, are stable, and support structured output.
  - Thinking parameter `thinking_level` ([thinking doc](https://aistudio.google.com/docs/thinking)); video options ([video doc](https://aistudio.google.com/docs/video-understanding)).
  - Image models: Nano Banana 3 (`gemini-nano-banana-3`, stable, mask editing and segmentation, [page](https://aistudio.google.com/docs/models/gemini-nano-banana-3)), Nano Banana 2.1, Nano Banana Pro (`gemini-3-pro-image`).
  - `gemini-pro-latest` points to gemini-3.1-pro-preview, which is an older line than Gemini 4 [live].
- **Anthropic** ([models overview](https://platform.claude.com/docs/en/about-claude/models/overview)):
  - **Fable 5.2** = "for demanding reasoning and long-horizon agentic work" (the top tier, $8/$40).
  - **Opus 5.5** = the recommended default, "long-running agentic coding and knowledge work" ($4/$20).
  - Sonnet 5.5 = speed and intelligence balanced. Haiku 5.5 = fastest.
  - All take text and image input only, with no video. Thinking is adaptive and always on for Fable and Opus.
  - Source for parameters: the claude-api skill.

WebFetch returns summaries, so the quoted phrases above are close paraphrases of the pages, not guaranteed verbatim.

## Caveats and unverified items
- T1 has one clip and T2 has two image pairs. T2 pair A could be passed by a model that always answers "no", which is why I added pair B.
- T1 contact: Gemini 4 (Carbon and Neon) consistently reported contact in a near miss with a visible gap. Use Astra `video_read` for contact, or require agreement between Astra and Carbon.
- Gemini latency swings a lot with thinking level: Carbon took 7 s at low, 19 s at medium and 165 s at high for the same clip. Low missed the artifact.
- The Claude T1 rows saw frames, not video.
- Not tested: gemini-4-hydrogen, gemini-3.8-flash, gemini-robotics-er-2-preview, gemini-omni-1.2-flash, nano-banana-2.1, gpt-6.2-astra, Luna, Sonnet and Haiku, Gemini agentic video mode, OpenAI client-side `video_read` with an fps setting.
- T2 is a yes/no judgment step. Your notes prefer TypeSafe Jev for those. I did not test or call it.
