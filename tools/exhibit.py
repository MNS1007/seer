"""Exhibit reel: a 45-60 s 1920x1080 mp4 per case that an adjuster can attach to an arbitration packet.

python3 tools/exhibit.py <run_dir> [out.mp4]
  run_dir: runs/<case_id>/<run_id>/ (clips/<arm>_s<seed>/, verdict.json, events.jsonl, run.json)
  out:     defaults to runs/exhibits/<case_id>_<run_id>.mp4 next to the run's case folders

Sections: case card, driver A's statement and replay, driver B's statement and replay,
rest positions side by side, corroboration card, disclaimer. Also writes <out>.sheet.png,
a 3-frame contact sheet (a replay, the side by side, the corroboration card).
"""
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONTS = Path(__file__).resolve().parents[1] / "studio/web/public/fonts"
FROST, INK, SOFT, HAIR, SHADE = "#E6E7E1", "#263238", "#4E5B5E", "#9AA39E", "#D6D8D0"
COL = {"A": "#2F5D8C", "B": "#A2401F", "T": "#5F7B3B"}
W, H, M = 1920, 1080, 72
FPS = 24
SRC_W, SRC_H = 1248, 704             # FastPAN2 / CARLA frame size; ending.json pixels live here
VW, VH = 1560, 880                   # replay size on screen
VX, VY = (W - VW) // 2, 128
FADE = 0.3
TARGET_MIN, TARGET_MAX = 46, 60


def font(name, size):
    return ImageFont.truetype(str(FONTS / name), size)


def head(size):
    return font("grenze-700.woff2", size)


def body(size, weight=400):
    return font(f"barlow-{weight}.woff2", size)


# ---------- markers ----------

def star(d, cx, cy, r, fill, outline=None):
    pts = [(cx + (r if i % 2 == 0 else r * 0.45) * math.sin(i * math.pi / 5),
            cy - (r if i % 2 == 0 else r * 0.45) * math.cos(i * math.pi / 5)) for i in range(10)]
    d.polygon(pts, fill=fill, outline=outline)


def marker(d, s, cx, cy, r, outline=None):
    """Story A: square, story B: diamond, ground truth: star."""
    if s == "A":
        d.rectangle([cx - r, cy - r, cx + r, cy + r], fill=COL["A"], outline=outline, width=2 if outline else 0)
    elif s == "B":
        d.polygon([(cx, cy - r * 1.3), (cx + r * 1.3, cy), (cx, cy + r * 1.3), (cx - r * 1.3, cy)],
                  fill=COL["B"], outline=outline)
    else:
        star(d, cx, cy, r * 1.4, COL["T"], outline)


def ellipsize(text, f, width):
    if f.getlength(text) <= width:
        return text
    while text and f.getlength(text + "…") > width:
        text = text[:-1]
    return text.rstrip(" ,.;") + "…"


def wrap_px(text, f, width):
    words, lines, cur = text.split(" "), [], ""
    for w in words:
        t = f"{cur} {w}".strip()
        if f.getlength(t) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def canvas():
    im = Image.new("RGB", (W, H), FROST)
    return im, ImageDraw.Draw(im)


def footer(d, case_id):
    d.line([(M, H - 70), (W - M, H - 70)], fill=HAIR, width=1)
    d.text((M, H - 52), f"Case {case_id}", font=body(20), fill=SOFT)
    d.text((W - M, H - 58), "Seer", anchor="ra", font=head(30), fill=INK)


# ---------- inputs ----------

def read_json(p, default=None):
    p = Path(p)
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return default


def load_run(run_dir):
    run_dir = Path(run_dir).resolve()
    run = read_json(run_dir / "run.json", {}) or {}
    case_id = run.get("case_id") or run_dir.parent.name
    run_id = run.get("run_id") or run_dir.name
    case_dir = Path((run.get("inputs") or {}).get("case_dir") or "")
    if not (case_dir / "pre_crash.png").exists():
        case_dir = run_dir.parents[2] / "data/cases" / case_id
    meta = read_json(case_dir / "meta.json", {}) or {}
    statements = {}
    for s in "AB":
        p = case_dir / f"story_{s}.txt"
        statements[s] = p.read_text().strip() if p.exists() else ((run.get("inputs") or {}).get("statements") or {}).get(s, "")
    ref = {}
    ev = run_dir / "events.jsonl"
    if ev.exists():
        for line in ev.read_text().splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("stage") == "observe_aftermath":
                ref = (e.get("output") or {}).get("ref") or {}
    colours = {s: ((meta.get("cars") or {}).get(s) or {}).get("colour") or ("blue" if s == "A" else "red") for s in "AB"}
    return {"dir": run_dir, "case_id": case_id, "run_id": run_id, "case_dir": case_dir,
            "statements": statements, "colours": colours, "ref": ref,
            "verdict": read_json(run_dir / "verdict.json", {}) or {}}


def clips_for(run, s):
    """All clips of story s, best first: valid ones by weight then rest distance, then the rest."""
    out = []
    for d in sorted((run["dir"] / "clips").glob(f"{s}_s*")):
        if not (d / "output.mp4").exists():
            continue
        e = read_json(d / "ending.json", {}) or {}
        seed = d.name.split("_s", 1)[1]
        D = e.get("D")
        found = sum(1 for c in "AB" if e.get(c))
        key = (0 if e.get("valid") else 1, -(e.get("w") or 0.0), D if D is not None else 1e9, -found, seed)
        out.append({"dir": d, "seed": seed, "ending": e, "valid": bool(e.get("valid")), "key": key})
    return sorted(out, key=lambda c: c["key"])


def pick_clips(run, s):
    allc = clips_for(run, s)
    valid = [c for c in allc if c["valid"]][:2]
    return (valid or allc[:1]), len(allc), sum(c["valid"] for c in allc)


def duration(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 6.0


# ---------- cards ----------

def fit(img_path, w, h):
    im = Image.open(img_path).convert("RGB")
    return im.resize((w, h), Image.LANCZOS)


def card_case(run, out):
    im, d = canvas()
    d.text((M, 150), "Exhibit reel", font=body(26, 500), fill=SOFT)
    d.text((M, 190), "Two drivers,", font=head(84), fill=INK)
    d.text((M, 280), "two accounts", font=head(84), fill=INK)
    y = 420
    for s in "AB":
        marker(d, s, M + 10, y + 16, 9)
        d.text((M + 32, y), f"Driver {s}, the {run['colours'][s]} car", font=body(30, 600), fill=COL[s])
        y += 50
    d.text((M, y + 30), "Each statement is replayed by FastPAN2", font=body(26), fill=SOFT)
    d.text((M, y + 64), "from the same start frame, then compared", font=body(26), fill=SOFT)
    d.text((M, y + 98), "with where the cars really stopped.", font=body(26), fill=SOFT)
    iw, ih = 1040, 587
    x0, y0 = W - M - iw, 170
    d.rectangle([x0 - 2, y0 - 2, x0 + iw + 1, y0 + ih + 1], outline=INK, width=2)
    im.paste(fit(run["case_dir"] / "pre_crash.png", iw, ih), (x0, y0))
    d.text((x0, y0 + ih + 18), "Scene start frame", font=body(24, 600), fill=INK)
    d.text((x0 + 206, y0 + ih + 20), "the moment before the crash, sent to every replay", font=body(22), fill=SOFT)
    footer(d, run["case_id"])
    im.save(out)


def card_statement(run, s, n_valid, n_total, out):
    im, d = canvas()
    marker(d, s, M + 14, 214, 13)
    d.text((M + 46, 180), f"Driver {s}'s statement", font=head(64), fill=COL[s])
    d.text((M + 46, 262), f"the {run['colours'][s]} car's driver", font=body(28), fill=SOFT)
    q = body(50)
    text = re.sub(r"(\d) (mph|km/h|kph|m)\b", "\\1\u00a0\\2", run["statements"][s])
    lines = wrap_px(f"“{text}”", q, W - 2 * M - 120)
    y = 380
    for line in lines[:7]:
        d.text((M + 46, y), line, font=q, fill=INK)
        y += 70
    note = f"Next: FastPAN2's replay of this account. Usable replays: {n_valid} of {n_total} seeds."
    d.text((M + 46, H - 150), note, font=body(26), fill=SOFT)
    footer(d, run["case_id"])
    im.save(out)


def replay_bg(run, s, clip, i, n, out):
    im, d = canvas()
    marker(d, s, M + 12, 66, 12)
    d.text((M + 42, 30), f"If driver {s} is right", font=head(56), fill=COL[s])
    tag = f"FastPAN2 replay {i + 1} of {n}  ·  seed {clip['seed']}"
    d.text((W - M, 52), tag, anchor="ra", font=body(26, 500), fill=SOFT)
    d.rectangle([VX - 3, VY - 3, VX + VW + 2, VY + VH + 2], outline=COL[s], width=3)
    cap = f"Model rendering of driver {s}'s statement, not footage."
    if not clip["valid"]:
        cap = f"No clean replay of driver {s}'s statement; closest attempt shown. Model rendering, not footage."
    d.text((VX, VY + VH + 22), cap, font=body(24), fill=INK if clip["valid"] else COL["B"])
    d.text((W - M, VY + VH + 22), f"Case {run['case_id']}", anchor="ra", font=body(20), fill=SOFT)
    im.save(out)


def draw_cars(d, x0, y0, w, h, poses, outline, crop=(0, 0, SRC_W, SRC_H)):
    """Box outline and marker for each car's rest position; poses in 1248x704 pixels, crop in the same space."""
    cx0, cy0, cx1, cy1 = crop
    sx, sy = w / (cx1 - cx0), h / (cy1 - cy0)
    tx = lambda x, y: (x0 + (x - cx0) * sx, y0 + (y - cy0) * sy)
    for c in "AB":
        p = (poses or {}).get(c)
        if not p:
            continue
        if p.get("box_px"):
            pts = [tx(bx, by) for bx, by in p["box_px"]]
            d.line(pts + pts[:1], fill=outline, width=6)
            d.line(pts + pts[:1], fill=COL[c], width=3)
        if p.get("px"):
            marker(d, c, *tx(*p["px"]), 13, outline="#FFFFFF")


def rest_crop(pose_sets, aspect, pad=90, min_w=560):
    """One crop shared by all three panels: holds every detected car with padding, at the panel aspect.
    None when it would not fit inside the frame (then panels show the whole frame)."""
    xs, ys = [], []
    for poses in pose_sets:
        for c in "AB":
            p = (poses or {}).get(c) or {}
            for x, y in p.get("box_px") or ([p["px"]] if p.get("px") else []):
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    x0, x1, y0, y1 = min(xs) - pad, max(xs) + pad, min(ys) - pad, max(ys) + pad
    w = max(x1 - x0, (y1 - y0) * aspect, min_w)
    h = w / aspect
    if w > SRC_W or h > SRC_H:
        return None
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    left = min(max(cx - w / 2, 0), SRC_W - w)
    top = min(max(cy - h / 2, 0), SRC_H - h)
    return (round(left), round(top), round(left + w), round(top + h))


def card_rest(run, best, out):
    im, d = canvas()
    d.text((M, 70), "Where the cars came to rest", font=head(64), fill=INK)
    d.text((M, 154), "Last frame of each replay beside the real wreck. Markers show each car's rest position.",
           font=body(28), fill=SOFT)
    gap = 28
    pw = (W - 2 * M - 2 * gap) // 3
    panels = [("A", best.get("A")), ("T", None), ("B", best.get("B"))]
    srcs = []
    for s, clip in panels:
        if s == "T":
            srcs.append((run["case_dir"] / "aftermath.png", run["ref"]))
        elif clip and (clip["dir"] / "last_frame.png").exists():
            srcs.append((clip["dir"] / "last_frame.png", clip["ending"]))
        else:
            srcs.append((None, None))
    ph = 520
    crop = rest_crop([p for _, p in srcs], pw / ph)
    if crop is None:
        ph, crop = round(pw * SRC_H / SRC_W), (0, 0, SRC_W, SRC_H)
    y0 = max(290, 200 + (H - 70 - 200 - (ph + 180)) // 2 + 60)
    for k, ((s, clip), (img, poses)) in enumerate(zip(panels, srcs)):
        x0 = M + k * (pw + gap)
        lab = {"A": "Driver A's replay ends", "B": "Driver B's replay ends", "T": "The real wreck"}[s]
        marker(d, s, x0 + 10, y0 - 30, 9)
        d.text((x0 + 30, y0 - 50), lab, font=body(30, 600), fill=COL[s])
        d.rectangle([x0 - 3, y0 - 3, x0 + pw + 2, y0 + ph + 2], outline=COL[s], width=3)
        if img:
            im.paste(Image.open(img).convert("RGB").crop(crop).resize((pw, ph), Image.LANCZOS), (x0, y0))
            draw_cars(d, x0, y0, pw, ph, poses, "#FFFFFF", crop)
        else:
            d.rectangle([x0, y0, x0 + pw - 1, y0 + ph - 1], fill=SHADE)
            d.text((x0 + pw // 2, y0 + ph // 2), "no replay", anchor="mm", font=body(24), fill=SOFT)
        sub = "CARLA ground truth" if s == "T" else (
            f"seed {clip['seed']}" + ("" if clip["valid"] else ", closest attempt, not a clean replay") if clip else "")
        d.text((x0, y0 + ph + 16), sub, font=body(22), fill=SOFT)
    zoom = "Same crop in all three panels. " if crop != (0, 0, SRC_W, SRC_H) else ""
    ly = y0 + ph + 80
    x = M
    for c in "AB":
        marker(d, c, x + 10, ly + 15, 9)
        t = f"{run['colours'][c].capitalize()} car (driver {c})"
        d.text((x + 32, ly), t, font=body(26), fill=INK)
        x += 32 + body(26).getlength(t) + 60
    d.text((x, ly), zoom + "Outlines are the detected car footprints.", font=body(26), fill=SOFT)
    footer(d, run["case_id"])
    im.save(out)


def pct(p):
    return f"{round(100 * p)}%"


def physics_note(phys):
    acc, n = phys.get("accepted") or {}, phys.get("n_per_story")
    if n and acc.get("A") is not None and acc.get("B") is not None:
        return (f"Simulated crashes ending near the real rest positions: story A {acc['A']} of {n}, "
                f"story B {acc['B']} of {n}.")
    return "Each account simulated many times, then compared with where the cars really stopped."


def card_corroboration(run, out):
    im, d = canvas()
    d.text((M, 70), "Corroboration", font=head(64), fill=INK)
    d.text((M, 154), "Three independent checks. Seer gives a verdict only when all three pick the same account.",
           font=body(28), fill=SOFT)
    c = (run["verdict"] or {}).get("corroboration")
    if not isinstance(c, dict):
        d.text((M, 420), "Verdict pending", font=head(96), fill=SOFT)
        d.text((M, 560), "The physics and VLM checks had not finished when this reel was made.", font=body(32), fill=INK)
        footer(d, run["case_id"])
        im.save(out)
        return
    side = lambda x: x if x in ("A", "B") else None
    x1, y = M + 320, 290
    rowf, labf, notef = body(40, 600), body(30, 600), body(26)

    def row(label, sub, pick, main, note=None):
        nonlocal y
        d.line([(M, y - 26), (W - M, y - 26)], fill=HAIR, width=1)
        d.text((M, y), label, font=labf, fill=INK)
        d.text((M, y + 42), sub, font=body(22), fill=SOFT)
        x = x1
        if pick:
            marker(d, pick, x + 12, y + 24, 12)
            x += 44
        d.text((x, y), main, font=rowf, fill=COL[pick] if pick else INK)
        if note:
            d.text((x1, y + 60), ellipsize(note, notef, W - M - x1), font=notef, fill=SOFT)
        y += 140

    wit = c.get("witness") or {}
    wpick = side(wit.get("pick_or_none"))
    md = wit.get("median_D") or {}
    if wpick and md.get("A") is not None and md.get("B") is not None:
        other = "B" if wpick == "A" else "A"
        row("Witness", "FastPAN2 replays", wpick, f"Story {wpick}",
            f"Story {wpick}'s replays end {md[wpick]:.1f} m from the wreck, story {other}'s {md[other]:.1f} m (median).")
    else:
        row("Witness", "FastPAN2 replays", wpick, f"Story {wpick}" if wpick else "No call")
    phys = c.get("physics") or {}
    pa = phys.get("P_A")
    ppick = side(phys.get("pick")) or (None if pa is None else ("A" if pa >= 0.5 else "B"))
    if pa is not None:
        row("Physics sim", "2D impulse sim", ppick, f"P(story A) {pct(pa)}   ·   P(story B) {pct(1 - pa)}",
            physics_note(phys))
    else:
        row("Physics sim", "2D impulse sim", None, "No result")
    vlm = c.get("vlm") or {}
    vpick = side(vlm.get("pick"))
    conf = vlm.get("confidence")
    main = (f"Story {vpick}" + (f", {pct(conf)} sure" if conf is not None else "")) if vpick else "No pick"
    reason = (vlm.get("reasoning") or "").strip()
    reason = re.split(r"(?<=[.!?])\s+", reason)[0] if reason else ""  # first sentence, one line
    row("VLM", vlm.get("model") or "vision-language model", vpick, main, f"“{reason}”" if reason else None)
    fin = c.get("final")
    d.line([(M, y - 26), (W - M, y - 26)], fill=INK, width=2)
    d.text((M, y), "Seer's verdict", font=labf, fill=INK)
    if side(fin):
        marker(d, fin, x1 + 16, y + 34, 16)
        d.text((x1 + 56, y - 6), f"The wreck supports driver {fin}'s account", font=head(60), fill=COL[fin])
    elif fin == "refer":
        d.text((x1, y - 6), "Refer to an adjuster", font=head(60), fill=INK)
    else:
        d.text((x1, y - 6), "Verdict pending", font=head(60), fill=SOFT)
    if side(fin):
        rule = ("The witness, the physics sim and the VLM all pick this account." if wpick == ppick == vpick == fin else
                "Verdict as recorded by Seer.")
    elif fin == "refer":
        rule = "The checks do not agree on one account, so a person should look."
    else:
        rule = ""
    if rule:
        d.text((x1, y + 76), rule, font=notef, fill=SOFT)
    footer(d, run["case_id"])
    im.save(out)


def card_close(run, out):
    im, d = canvas()
    d.text((W // 2, 400), "Generated by Seer with FastPAN2.", anchor="mm", font=head(72), fill=INK)
    d.text((W // 2, 500), "Replays are model renderings of each statement, not footage.", anchor="mm",
           font=body(40), fill=INK)
    d.text((W // 2, 620), f"Case {run['case_id']}  ·  run {run['run_id']}", anchor="mm", font=body(24), fill=SOFT)
    d.text((W // 2, 660), "Scene and ground truth simulated in CARLA  ·  FastPAN2 by IFM", anchor="mm",
           font=body(24), fill=SOFT)
    im.save(out)


# ---------- video ----------

ENC = ["-r", str(FPS), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "medium"]


def fades(t):
    return f"fade=in:st=0:d={FADE}:c={FROST},fade=out:st={t - FADE:.3f}:d={FADE}:c={FROST}"


def seg_still(png, t, out):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", str(FPS), "-t", f"{t:.3f}",
                    "-i", str(png), "-vf", f"format=yuv420p,{fades(t)}", *ENC, "-t", f"{t:.3f}", str(out)], check=True)


def seg_replay(bg, clip, hold, out):
    t = duration(clip) + hold
    f = (f"[1:v]scale={VW}:{VH}:flags=lanczos,fps={FPS},tpad=stop_mode=clone:stop_duration={hold + 1},"
         f"trim=0:{t:.3f},setpts=PTS-STARTPTS[v];[0:v][v]overlay={VX}:{VY}:shortest=0,format=yuv420p,{fades(t)}[o]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", str(FPS), "-t", f"{t:.3f}",
                    "-i", str(bg), "-i", str(clip), "-filter_complex", f, "-map", "[o]", *ENC, "-t", f"{t:.3f}",
                    str(out)], check=True)
    return t


def frame_at(mp4, t, out):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(mp4), "-frames:v", "1",
                    str(out)], check=True)


def contact_sheet(frames, out):
    tw, th, g = 960, 540, 16
    sheet = Image.new("RGB", (tw, len(frames) * (th + g) - g), "#FFFFFF")
    for i, f in enumerate(frames):
        sheet.paste(Image.open(f).convert("RGB").resize((tw, th), Image.LANCZOS), (0, i * (th + g)))
    sheet.save(out)


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    run = load_run(sys.argv[1])
    out = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else \
        run["dir"].parents[1] / "exhibits" / f"{run['case_id']}_{run['run_id']}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    if not (run["case_dir"] / "pre_crash.png").exists():
        sys.exit(f"case images not found in {run['case_dir']}")

    picks, counts = {}, {}
    for s in "AB":
        chosen, n, nv = pick_clips(run, s)
        picks[s], counts[s] = chosen, (nv, n)
        if not chosen:
            print(f"warning: no clips for story {s}", file=sys.stderr)
    dur = {c["dir"]: duration(c["dir"] / "output.mp4") for s in "AB" for c in picks[s]}
    # base timings; a second replay per story only if both stories' second replays fit under 60 s
    T = {"case": 5.0, "stmt": 4.0, "hold": 1.5, "rest": 7.0, "corr": 7.0, "close": 4.5}

    def total():
        n = sum(len(picks[s]) for s in "AB")
        clip_s = sum(dur[c["dir"]] for s in "AB" for c in picks[s])
        return T["case"] + 2 * T["stmt"] + clip_s + n * T["hold"] + T["rest"] + T["corr"] + T["close"], n

    if total()[0] > TARGET_MAX:
        T.update(case=4.0, stmt=3.5, hold=1.0, rest=6.5, corr=6.5, close=4.0)
    if total()[0] > TARGET_MAX:
        T.update(case=5.0, stmt=4.0, hold=1.5, rest=7.0, corr=7.0, close=4.5)
        picks = {s: picks[s][:1] for s in "AB"}
    t, n = total()
    if t < TARGET_MIN and n:
        T["hold"] += min((TARGET_MIN - t) / n, 1.0)
    t, n = total()
    if t < TARGET_MIN:
        for k, share in (("rest", 0.4), ("corr", 0.4), ("case", 0.2)):
            T[k] += (TARGET_MIN - t) * share

    tmp = Path(tempfile.mkdtemp(prefix="exhibit_"))
    segs, marks = [], {}
    clock = 0.0

    def add(seg, t, name=None):
        nonlocal clock
        if name:
            marks[name] = clock + t * 0.6
        segs.append(seg)
        clock += t

    p = tmp / "case.png"
    card_case(run, p)
    seg_still(p, T["case"], tmp / "s00.mp4")
    add(tmp / "s00.mp4", T["case"])
    for s in "AB":
        p = tmp / f"stmt_{s}.png"
        card_statement(run, s, *counts[s], p)
        seg_still(p, T["stmt"], tmp / f"s_{s}_0.mp4")
        add(tmp / f"s_{s}_0.mp4", T["stmt"])
        for i, c in enumerate(picks[s]):
            bg = tmp / f"replay_{s}{i}.png"
            replay_bg(run, s, c, i, len(picks[s]), bg)
            seg = tmp / f"s_{s}_{i + 1}.mp4"
            t = seg_replay(bg, c["dir"] / "output.mp4", T["hold"], seg)
            add(seg, t, "replay" if "replay" not in marks else None)
    p = tmp / "rest.png"
    card_rest(run, {s: (picks[s][0] if picks[s] else None) for s in "AB"}, p)
    seg_still(p, T["rest"], tmp / "s90.mp4")
    add(tmp / "s90.mp4", T["rest"], "rest")
    p = tmp / "corr.png"
    card_corroboration(run, p)
    seg_still(p, T["corr"], tmp / "s91.mp4")
    add(tmp / "s91.mp4", T["corr"], "corr")
    p = tmp / "close.png"
    card_close(run, p)
    seg_still(p, T["close"], tmp / "s92.mp4")
    add(tmp / "s92.mp4", T["close"])

    lst = tmp / "list.txt"
    lst.write_text("".join(f"file '{s}'\n" for s in segs))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c", "copy", "-movflags", "+faststart", str(out)], check=True)

    frames = []
    for k in ("replay", "rest", "corr"):
        if k in marks:
            f = tmp / f"frame_{k}.png"
            frame_at(out, marks[k], f)
            frames.append(f)
    sheet = out.with_suffix(".sheet.png")
    contact_sheet(frames, sheet)
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"{out}  ({duration(out):.1f} s, replays A={[c['seed'] for c in picks['A']]} "
          f"B={[c['seed'] for c in picks['B']]})")
    print(sheet)


if __name__ == "__main__":
    main()
