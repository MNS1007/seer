"""Through the driver's eyes: 1920x1080 comparison per driver.

python3 pov/reel.py [--pair leftturn_t10_j189a_v1_rA] [--views blue,red] [--pick blue_A=r1_s2,...] [--out runs/pov]
                    [--sheet pov/stills/seeds_x.jpg] [--still 3.2:pov/stills/x.jpg]

Left: story A replayed by FastPAN2 from that driver's seat. Middle: story B, same frame. Right: the real CARLA
driver-seat clip of the true run. Same ffmpeg overlay approach as tools/teaser.py.
"""
import argparse
import json
import math
import subprocess
import sys
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from seer import env  # noqa: E402

PAIR = "leftturn_t10_j189a_v1_rA"
# clip-dir prefix (see pov/gen.py) and output name per pair
PAIRS = {PAIR: ("", "pov_{view}"), "tbone_t10_j189a_v0_rA": ("tbone_", "pov_tbone_{view}")}
CLIPS = env.RUNS / "pov" / "clips"
FONTS = ROOT / "studio/web/public/fonts"
FROST, INK, SOFT = "#E6E7E1", "#263238", "#4E5B5E"
COL = {"A": "#2F5D8C", "B": "#A2401F", "T": "#5F7B3B"}

W, H, M = 1920, 1080, 32
TW, TH, GAP = 600, 338, 28
TOP = 320
CLIP_S, HOLD_S = 8, 2
TRUTH_DELAY_S = 0.75   # real contact at 2.15 s; replays meet at about 2.5-3 s

# most legible seed per view and story (from looking at the clips; see docs/pov.md)
TELLER = {"A": "blue", "B": "red"}
PICKS = {PAIR: {"blue_A": "r1_s1", "blue_B": "r1_s3", "red_A": "r1_s2", "red_B": "r1_s2"},
         "tbone_t10_j189a_v0_rA": {"red_A": "r1_s2", "red_B": "r1_s2"}}


def paths(pair):
    return env.DATA / "cases" / f"{pair}_tx", env.DATA / "pov" / pair


def font(name, size):
    return ImageFont.truetype(str(FONTS / name), size)


def star(d, cx, cy, r, fill):
    pts = [(cx + (r if i % 2 == 0 else r * 0.45) * math.sin(i * math.pi / 5),
            cy - (r if i % 2 == 0 else r * 0.45) * math.cos(i * math.pi / 5)) for i in range(10)]
    d.polygon(pts, fill=fill)


def marker(d, key, x, y):
    """Square for A, diamond for B, star for truth; (x, y) is the centre."""
    if key == "A":
        d.rectangle([x - 7, y - 7, x + 7, y + 7], fill=COL["A"])
    elif key == "B":
        d.polygon([(x, y - 9), (x + 9, y), (x, y + 9), (x - 9, y)], fill=COL["B"])
    else:
        star(d, x, y, 11, COL["T"])


def true_run(pair):
    case, pov = paths(pair)
    meta = json.loads((pov / "meta.json").read_text())
    truth = json.loads((case / "truth.json").read_text())
    for run, r in meta["runs"].items():
        if r["hit_frame"] == truth["hit_frame"]:
            return run, r["true_story_if_this_run"], r["n_frames"] / truth["fps"]
    raise SystemExit("cannot match truth.json to a POV run")


def tile_x(i):
    return (W - 3 * TW - 2 * GAP) // 2 + i * (TW + GAP)


def background(pair, view, true_story, real_s, out):
    case, _ = paths(pair)
    im = Image.new("RGB", (W, H), FROST)
    d = ImageDraw.Draw(im)
    d.text((M, 34), f"Through the {view} driver's eyes", font=font("grenze-700.woff2", 56), fill=INK)
    d.text((M, 106), f"FastPAN2 replays each driver's statement from the {view} car's driver seat, "
                     "next to what that driver really saw.", font=font("barlow-400.woff2", 28), fill=SOFT)
    head = font("barlow-600.woff2", 25)
    q = font("barlow-400.woff2", 21)
    cols = [("A", "If the blue driver is right (story A)", (case / "story_A.txt").read_text().strip()),
            ("B", "If the red driver is right (story B)", (case / "story_B.txt").read_text().strip()),
            ("T", f"What the {view} driver really saw",
             f"CARLA ground truth from the same seat. The {TELLER[true_story]} driver (story {true_story}) was telling the truth. The real clip is {real_s:.1f} s and holds on its last frame.")]
    for i, (k, title, body) in enumerate(cols):
        x = tile_x(i)
        marker(d, k, x + 9, TOP - 40)
        d.text((x + 26, TOP - 55), title, font=head, fill=COL[k])
        d.rectangle([x - 3, TOP - 3, x + TW + 2, TOP + TH + 2], outline=COL[k], width=3)
        lines = textwrap.wrap(f"“{body}”" if k != "T" else body, 56)[:5]
        for j, line in enumerate(lines):
            d.text((x, TOP + TH + 22 + j * 27), line, font=q, fill=INK)
    fy = H - 112
    d.text((M, fy), "FastPAN2 renderings of each statement, not footage.", font=font("barlow-500.woff2", 26), fill=INK)
    d.text((M, fy + 42), "CARLA ground truth  ·  FastPAN2 by IFM via Reactor  ·  #PAN2",
           font=font("barlow-400.woff2", 20), fill=SOFT)
    d.text((W - M, fy + 36), "Seer", anchor="ra", font=font("grenze-700.woff2", 38), fill=INK)
    im.save(out)


def build(pair, view, pick, out_dir):
    run, true_story, real_s = true_run(pair)
    _, pov = paths(pair)
    prefix, name = PAIRS[pair]
    out = out_dir / f"{name.format(view=view)}.mp4"
    bg = out_dir / f"{name.format(view=view)}.bg.png"
    background(pair, view, true_story, real_s, bg)
    total = CLIP_S + HOLD_S
    srcs = [CLIPS / f"{prefix}{view}_{k}_{pick[f'{view}_{k}']}" for k in "AB"]
    inputs = ["-loop", "1", "-t", str(total), "-i", str(bg)]
    for s in srcs:
        inputs += ["-i", str(s / "output.mp4")]
    inputs += ["-i", str(pov / f"{view}_{run}.mp4")]
    f = []
    for i in range(3):
        lead = f"tpad=start_mode=clone:start_duration={TRUTH_DELAY_S}," if i == 2 else ""
        f.append(f"[{i + 1}:v]scale={TW}:{TH},fps=24,{lead}tpad=stop_mode=clone:stop_duration={total},"
                 f"trim=0:{total},setpts=PTS-STARTPTS[v{i}]")
    cur = "[0:v]"
    for i in range(3):
        nxt = "[outv]" if i == 2 else f"[b{i}]"
        f.append(f"{cur}[v{i}]overlay={tile_x(i)}:{TOP}:shortest=0{nxt}")
        cur = nxt
    cmd = ["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(f),
           "-map", "[outv]", "-t", str(total), "-r", "24", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-crf", "18", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)
    print(out)
    return out


def seeds_sheet(pair, view, out, seeds=(1, 2, 3), rev=1):
    """Rows A s1..s3, B s1..s3, then the real view; columns 0 to 5 s at 0.5 s steps (real clip shifted like the reel)."""
    run, _, _ = true_run(pair)
    _, pov = paths(pair)
    prefix, _ = PAIRS[pair]
    rows = [(f"{k} s{sd}", CLIPS / f"{prefix}{view}_{k}_r{rev}_s{sd}" / "output.mp4", 0.0) for k in "AB" for sd in seeds]
    rows.append(("real", pov / f"{view}_{run}.mp4", TRUTH_DELAY_S))
    times = [i * 0.5 for i in range(11)]
    cw, ch, lw = 240, 135, 90
    im = Image.new("RGB", (lw + cw * len(times), 30 + ch * len(rows)), FROST)
    d = ImageDraw.Draw(im)
    f = font("barlow-600.woff2", 20)
    for j, t in enumerate(times):
        d.text((lw + j * cw + 4, 4), f"{t:.1f} s", font=f, fill=INK)
    for i, (label, src, delay) in enumerate(rows):
        d.text((6, 30 + i * ch + ch // 2 - 10), label, font=f, fill=COL.get(label[0], COL["T"]))
        for j, t in enumerate(times):
            tt = max(0.0, t - delay)
            tmp = out.with_suffix(".tmp.png")
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{tt}", "-i", str(src),
                            "-frames:v", "1", "-vf", f"scale={cw}:{ch}", "-update", "1", str(tmp)], check=True)
            if not tmp.exists():   # past the end of the real clip: hold the last frame
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-sseof", "-0.1", "-i", str(src), "-frames:v", "1",
                                "-vf", f"scale={cw}:{ch}", "-update", "1", str(tmp)], check=True)
            im.paste(Image.open(tmp).convert("RGB"), (lw + j * cw, 30 + i * ch))
            tmp.unlink()
    im.save(out, quality=88)
    print(out)


def still(video, t, out):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t}", "-i", str(video), "-frames:v", "1",
                    "-q:v", "3", str(out)], check=True)
    print(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pair", default=PAIR, choices=sorted(PAIRS))
    ap.add_argument("--views", default="blue,red")
    ap.add_argument("--sheet", default="", help="also write the all-seeds sheet (one view) to this path")
    ap.add_argument("--still", default="", help="T:PATH, also write a still of the reel at T s (one view)")
    ap.add_argument("--pick", default="", help="e.g. blue_A=r1_s2,red_B=r1_s3")
    ap.add_argument("--out", default=str(env.RUNS / "pov"))
    a = ap.parse_args()
    pick = dict(PICKS[a.pair])
    for kv in filter(None, a.pick.split(",")):
        k, v = kv.split("=")
        pick[k] = v
    out_dir = Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    for v in a.views.split(","):
        reel = build(a.pair, v, pick, out_dir)
        if a.sheet:
            seeds_sheet(a.pair, v, Path(a.sheet))
        if a.still:
            t, path = a.still.split(":", 1)
            still(reel, float(t), Path(path))


if __name__ == "__main__":
    main()
