"""Fork teaser: one start frame, four FastPAN2 replays per driver's story, then the real wreck.

python3 tools/teaser.py <pair> <arm> [out.mp4]
  pair: dataset pair id (uses <pair>_tx for the start frame, statements and aftermath)
  arm:  folder under runs/prompt_lab/<pair>/ holding A_s1..4 and B_s1..4 clips

Writes a 1920x1080 mp4 (and a 960 px gif next to it) for the X post and the deck.
"""
import os
import subprocess
import sys
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "studio/web/public/fonts"
FROST, INK, SOFT, HAIR = "#E6E7E1", "#263238", "#4E5B5E", "#9AA39E"
COL = {"A": "#2F5D8C", "B": "#A2401F", "T": "#5F7B3B"}

W, H, M = 1920, 1080, 32
TW, TH, GAP = 336, 190, 12           # replay tile
CW, CH = 400, 226                    # centre images
GRID_W = 2 * TW + GAP
CX = (W - CW) // 2
TOP = 340                            # replays start here
CLIP_S, HOLD_S = 8, 3


def font(name, size):
    return ImageFont.truetype(str(FONTS / name), size)


def star(d, cx, cy, r, fill):
    import math
    pts = [(cx + (r if i % 2 == 0 else r * 0.45) * math.sin(i * math.pi / 5),
            cy - (r if i % 2 == 0 else r * 0.45) * math.cos(i * math.pi / 5)) for i in range(10)]
    d.polygon(pts, fill=fill)


def tile_xy(story, k):
    col, row = k % 2, k // 2
    x0 = M if story == "A" else W - M - GRID_W
    return x0 + col * (TW + GAP), TOP + row * (TH + GAP)


def background(case, out):
    im = Image.new("RGB", (W, H), FROST)
    d = ImageDraw.Draw(im)
    d.text((M, 34), "Two drivers. Two stories. One wreck.", font=font("grenze-700.woff2", 54), fill=INK)
    d.text((M, 102), "FastPAN2 replays each driver's story from the same frame, four times each.",
           font=font("barlow-400.woff2", 28), fill=SOFT)
    q = font("barlow-400.woff2", 21)
    for s in ("A", "B"):
        x0 = M if s == "A" else W - M - GRID_W
        car = "blue" if s == "A" else "red"
        d.rectangle([x0, 168, x0 + 12, 180], fill=COL[s]) if s == "A" else \
            d.polygon([(x0 + 6, 166), (x0 + 13, 174), (x0 + 6, 182), (x0 - 1, 174)], fill=COL[s])
        d.text((x0 + 22, 160), f"Story {s}, the {car} car's driver", font=font("barlow-600.woff2", 22), fill=COL[s])
        text = (case / f"story_{s}.txt").read_text().strip()
        lines = textwrap.wrap(f"“{text}”", 64)[:4]
        for i, line in enumerate(lines):
            d.text((x0, 196 + i * 25), line, font=q, fill=INK)
        for k in range(4):
            x, y = tile_xy(s, k)
            d.rectangle([x - 2, y - 2, x + TW + 1, y + TH + 1], outline=COL[s], width=2)
    lab = font("barlow-600.woff2", 22)
    d.text((CX, TOP - 34), "Start frame", font=lab, fill=INK)
    d.text((CX + 128, TOP - 32), "sent to every replay", font=font("barlow-400.woff2", 19), fill=SOFT)
    wy = TOP + CH + 64
    star(d, CX + 9, wy - 21, 10, COL["T"])
    d.text((CX + 24, wy - 34), "Real wreck", font=lab, fill=COL["T"])
    d.text((CX + 146, wy - 32), "where the cars stopped", font=font("barlow-400.woff2", 19), fill=SOFT)
    d.rectangle([CX - 2, wy - 2, CX + CW + 1, wy + CH + 1], outline=COL["T"], width=2)
    d.rectangle([CX, wy, CX + CW - 1, wy + CH - 1], fill="#D6D8D0")
    d.text((CX + CW // 2, wy + CH // 2), "revealed after the replays", anchor="mm",
           font=font("barlow-400.woff2", 20), fill=SOFT)
    fy = H - 110
    foot = font("barlow-400.woff2", 24)
    d.text((M, fy), "Which story does the wreck support? Seer answers, or says it can't tell.", font=foot, fill=INK)
    d.text((M, fy + 40), "CARLA ground truth  ·  FastPAN2 by IFM via Reactor  ·  #PAN2", font=font("barlow-400.woff2", 20), fill=SOFT)
    d.text((W - M, fy + 40), "Seer", anchor="ra", font=font("grenze-700.woff2", 34), fill=INK)
    im.save(out)
    return wy


def main():
    pair, arm = sys.argv[1], sys.argv[2]
    out = Path(sys.argv[3]) if len(sys.argv) > 3 else ROOT / "runs/teaser" / f"{pair}_{arm}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    case = ROOT / "data/cases" / f"{pair}_tx"
    # TEASER_LAB=physics_lab reads the pan-judge clips instead of the prompt lab's
    clips = ROOT / "runs" / os.environ.get("TEASER_LAB", "prompt_lab") / pair / arm
    bg = out.with_suffix(".bg.png")
    wy = background(case, bg)

    total = CLIP_S + HOLD_S
    inputs = ["-loop", "1", "-t", str(total), "-i", str(bg),
              "-loop", "1", "-t", str(total), "-i", str(case / "pre_crash.png"),
              "-loop", "1", "-t", str(total), "-i", str(case / "aftermath.png")]
    order = [(s, k) for s in ("A", "B") for k in range(4)]
    for s, k in order:
        inputs += ["-i", str(clips / f"{s}_s{k + 1}" / "output.mp4")]

    f = [f"[1:v]scale={CW}:{CH}[pre]", f"[2:v]scale={CW}:{CH}[wreck]"]
    for i, _ in enumerate(order):
        f.append(f"[{i + 3}:v]scale={TW}:{TH},tpad=stop_mode=clone:stop_duration={HOLD_S + 1},trim=0:{total},setpts=PTS-STARTPTS[v{i}]")
    cur = "[0:v]"
    f.append(f"{cur}[pre]overlay={CX}:{TOP}[b0]")
    cur = "[b0]"
    for i, (s, k) in enumerate(order):
        x, y = tile_xy(s, k)
        f.append(f"{cur}[v{i}]overlay={x}:{y}:shortest=0[b{i + 1}]")
        cur = f"[b{i + 1}]"
    f.append(f"{cur}[wreck]overlay={CX}:{wy}:enable='gte(t,{CLIP_S})'[outv]")
    cmd = ["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(f),
           "-map", "[outv]", "-t", str(total), "-r", "24", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-crf", "18", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)
    gif = out.with_suffix(".gif")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(out), "-vf",
                    "fps=12,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse",
                    str(gif)], check=True)
    print(out, gif)


if __name__ == "__main__":
    main()
