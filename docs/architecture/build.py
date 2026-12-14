"""Build the Seer architecture figure (SVG + HTML) from one source.

Usage: python3 build.py [FONT_DIR]   (default: ./fonts next to this file)
FONT_DIR holds the latin woff2 files for Barlow (400, 400 italic, 500, 600)
and Grenze 700, plus Fira Sans greek woff2 used only as the Greek fallback
for Barlow (Barlow has no Greek glyphs). Fonts are embedded as base64 so the
standalone SVG renders the same anywhere.
"""
import base64
import html
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1920, 1080

PALETTES = {
    "light": dict(bg="#E6E7E1", ink="#263238", soft="#4E5B5E", hair="#9AA39E",
                  a="#2F5D8C", b="#A2401F", gt="#5F7B3B", fillink="#263238", filltext="#E6E7E1"),
    "dark": dict(bg="#1C2A30", ink="#E6E7E1", soft="#B4BDB8", hair="#6E7A76",
                 a="#8FB3D9", b="#E88A63", gt="#9DB872", fillink="#E6E7E1", filltext="#1C2A30"),
}

FONTS = [
    ("Barlow", "normal", 400, "Barlow-normal-400-latin.woff2", None),
    ("Barlow", "italic", 400, "Barlow-italic-400-latin.woff2", None),
    ("Barlow", "normal", 500, "Barlow-normal-500-latin.woff2", None),
    ("Barlow", "normal", 600, "Barlow-normal-600-latin.woff2", None),
    ("Grenze", "normal", 700, "Grenze-normal-700-latin.woff2", None),
    ("Barlow", "normal", 400, "FiraSans-normal-400-greek.woff2", "U+0370-03FF"),
    ("Barlow", "italic", 400, "FiraSans-italic-400-greek.woff2", "U+0370-03FF"),
    ("Barlow", "normal", 500, "FiraSans-normal-500-greek.woff2", "U+0370-03FF"),
    ("Barlow", "normal", 600, "FiraSans-normal-500-greek.woff2", "U+0370-03FF"),
    # Barlow's own glyphs for these, declared last so they win over the Greek fallback
    ("Barlow", "normal", 400, "Barlow-normal-400-symbols.woff2", "U+394,U+3BC,U+2264"),
]


def font_css(font_dir):
    out = []
    for fam, style, weight, fn, urange in FONTS:
        data = base64.b64encode(open(os.path.join(font_dir, fn), "rb").read()).decode()
        ur = f"unicode-range:{urange};" if urange else ""
        out.append(f"@font-face{{font-family:'{fam}';font-style:{style};font-weight:{weight};"
                   f"src:url(data:font/woff2;base64,{data}) format('woff2');{ur}}}")
    return "\n".join(out)


# ---------------------------------------------------------------- text markup
# _{..} subscript, ^{..} superscript, *..* italic (math variables)
TOKEN = re.compile(r"(_\{[^}]*\}|\^\{[^}]*\}|\*[^*]+\*)")


def rich(s):
    parts, shift = [], 0
    for tok in TOKEN.split(s):
        if not tok:
            continue
        if tok.startswith("_{") or tok.startswith("^{"):
            target = 5 if tok[0] == "_" else -8
            inner = tok[2:-1]
            ital = len(inner) > 2 and inner.startswith("*") and inner.endswith("*")
            if ital:
                inner = inner[1:-1]
            st = ' font-style="italic"' if ital else ""
            parts.append(f'<tspan dy="{target - shift}" font-size="72%"{st}>{html.escape(inner)}</tspan>')
            shift = target
        else:
            dy = f' dy="{-shift}"' if shift else ""
            shift = 0
            if tok.startswith("*"):
                parts.append(f'<tspan{dy} font-style="italic">{html.escape(tok[1:-1])}</tspan>')
            else:
                parts.append(f"<tspan{dy}>{html.escape(tok)}</tspan>")
    return "".join(parts)


class Fig:
    def __init__(self):
        self.els = []

    def add(self, s):
        self.els.append(s)

    def text(self, x, y, s, cls="body", anchor="start", extra=""):
        self.add(f'<text x="{x}" y="{y}" class="{cls}" text-anchor="{anchor}"{extra}>{rich(s)}</text>')

    def box(self, x, y, w, h, kind, title, tag=None, lines=(), lh=27, gid=None,
            tag_below=False, divider_after=None):
        """kind: model (ink outline), world (filled), code (dashed hairline)."""
        cls = {"model": "bx-model", "world": "bx-world", "code": "bx-code"}[kind]
        tcls = "on-fill" if kind == "world" else ""
        g = [f'<g class="box" data-id="{gid or title}">',
             f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" class="{cls}"/>']
        self.add("\n".join(g))
        ty = y + 34
        self.text(x + 18, ty, title, f"btitle {tcls}")
        base = ty + 32
        if tag and tag_below:
            self.text(x + 18, ty + 26, tag, f"btag {tcls}")
            base += 26
        elif tag:
            self.text(x + w - 16, ty, tag, f"btag {tcls}", anchor="end")
        off = 0
        for i, ln in enumerate(lines):
            cls = "bbody"
            if ln.startswith("!"):  # bold sub-heading line
                ln, cls = ln[1:], "bsub"
            self.text(x + 18, base + i * lh + off, ln, f"{cls} {tcls}")
            if divider_after is not None and i == divider_after:
                yy = base + i * lh + 13
                self.add(f'<path d="M{x+18},{yy} H{x+w-18}" class="rule"/>')
                off = 14
        self.add("</g>")

    def path(self, d, color, label=None, lx=0, ly=0, anchor="middle", dash=False, head=True, lcls="alabel"):
        da = ' stroke-dasharray="7 6"' if dash else ""
        mk = f' marker-end="url(#ah-{color})"' if head else ""
        self.add(f'<path d="{d}" class="ln ln-{color}"{da}{mk}/>')
        if label:
            self.text(lx, ly, label, f"{lcls} c-{color}", anchor=anchor)

    def dot(self, x, y, color="soft"):
        self.add(f'<circle cx="{x}" cy="{y}" r="4" class="dot-{color}"/>')


def style(p, fonts):
    return f"""
{fonts}
.bg{{fill:{p['bg']}}}
text{{font-family:'Barlow',sans-serif;fill:{p['ink']}}}
.title{{font-family:'Grenze',serif;font-weight:700;font-size:40px}}
.stage{{font-family:'Grenze',serif;font-weight:700;font-size:27px}}
.panel{{font-weight:600;font-size:21px}}
.btitle{{font-weight:600;font-size:22px}}
.btag{{font-weight:500;font-size:18px;fill:{p['soft']}}}
.bbody{{font-weight:400;font-size:19px}}
.bsub{{font-weight:600;font-size:19px}}
.on-fill{{fill:{p['filltext']}}}
.alabel{{font-weight:500;font-size:19px}}
.small{{font-weight:400;font-size:19px;fill:{p['soft']}}}
.body{{font-weight:400;font-size:19px}}
.strong{{font-weight:600;font-size:19px}}
.legend{{font-weight:400;font-size:18px;fill:{p['soft']}}}
.caption{{font-weight:400;font-size:19px;fill:{p['soft']}}}
.capbold{{font-weight:600;font-size:19px;fill:{p['ink']}}}
.c-a{{fill:{p['a']}}} .c-b{{fill:{p['b']}}} .c-gt{{fill:{p['gt']}}}
.c-soft{{fill:{p['soft']}}} .c-ink{{fill:{p['ink']}}}
.bx-model{{fill:{p['bg']};stroke:{p['ink']};stroke-width:1.8}}
.bx-world{{fill:{p['fillink']};stroke:{p['fillink']};stroke-width:1.8}}
.bx-code{{fill:{p['bg']};stroke:{p['hair']};stroke-width:1.8;stroke-dasharray:6 5}}
.ln{{fill:none;stroke-width:2.4;stroke-linejoin:round}}
.ln-a{{stroke:{p['a']}}} .ln-b{{stroke:{p['b']}}} .ln-gt{{stroke:{p['gt']}}}
.ln-soft{{stroke:{p['soft']}}} .ln-ink{{stroke:{p['ink']}}}
.rail{{stroke:{p['ink']};stroke-width:2.4}}
.rule{{stroke:{p['hair']};stroke-width:1.2}}
.dot-soft{{fill:{p['soft']}}}
"""


def markers(p):
    out = []
    for name, col in [("a", p["a"]), ("b", p["b"]), ("gt", p["gt"]), ("soft", p["soft"]), ("ink", p["ink"])]:
        out.append(f'<marker id="ah-{name}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
                   f'markerHeight="7" orient="auto-start-reverse"><path d="M0,1 L10,5 L0,9 z" fill="{col}"/></marker>')
    return "\n".join(out)


def build(p, fonts):
    f = Fig()
    f.add(f'<rect class="bg" x="0" y="0" width="{W}" height="{H}"/>')

    # ---------------- title + legend
    f.text(64, 78, "Seer: which story does the wreck support?", "title")
    lx, ly = 1010, 70
    f.add(f'<rect x="{lx}" y="{ly-14}" width="34" height="20" rx="3" class="bx-world"/>')
    f.text(lx + 44, ly + 2, "world model", "legend"); lx += 160
    f.add(f'<rect x="{lx}" y="{ly-14}" width="34" height="20" rx="3" class="bx-model"/>')
    f.text(lx + 44, ly + 2, "frontier model", "legend"); lx += 180
    f.add(f'<rect x="{lx}" y="{ly-14}" width="34" height="20" rx="3" class="bx-code"/>')
    f.text(lx + 44, ly + 2, "code", "legend"); lx += 104
    for col, lab, step in [("a", "story A", 120), ("b", "story B", 120), ("soft", "controls", 130)]:
        f.add(f'<path d="M{lx},{ly-4} h30" class="ln ln-{col}"/>')
        f.text(lx + 38, ly + 2, lab, "legend"); lx += step
    # lichen key sits below, aligned with panel (c) usage; keep top legend short

    # ---------------- panel (a)
    f.text(64, 134, "(a) Inference on one case", "panel")
    cols = dict(comp=(290, 290), img=(650, 310), vote=(1040, 500), ver=(1590, 266))
    names = dict(comp="Compile", img="Imagine", vote="Three votes", ver="Verdict")
    for k, nm in names.items():
        x, w = cols[k]
        f.text(x + w / 2, 180, nm, "stage", anchor="middle")
    TOP = 270

    # inputs
    f.text(64, 212, "Aftermath photo *I*^{*}", "strong")
    f.text(64, 244, "Start frame *s*_{0}", "strong")
    f.text(64, 330, "Statement A", "strong c-a")
    f.text(64, 356, "driver A's account", "small")
    f.text(64, 390, "Statement B", "strong c-b")
    f.text(64, 416, "driver B's account", "small")
    f.text(64, 470, "*I*^{*}: where the", "small")
    f.text(64, 496, "cars stopped", "small")
    f.text(64, 530, "*s*_{0}: pre-crash", "small")
    f.text(64, 556, "scene", "small")

    # compile
    cx, cw = cols["comp"]
    f.box(cx, TOP, cw, 150, "model", "Intake", "GPT-6.3 Astra",
          ["statement to story JSON", "eval set: from case claims", "(code)"])
    f.box(cx, 450, cw, 222, "code", "Caption builder", None,
          ["story JSON to raw caption, 8 s", "“both cars reach the same", "spot at the same moment”",
           "lint bans outcome words", "raw mode: PAN's rewriter", "adds crash words itself"])
    f.path(f"M236,324 H{cx-2}", "a")
    f.path(f"M236,384 H{cx-2}", "b")
    f.path(f"M{cx+cw/2},422 V448", "ink")

    # imagine
    ix, iw = cols["img"]
    f.box(ix, 400, iw, 240, "world", "FastPAN2", "Reactor", divider_after=2, lines=[
          "K = 8 replays per story", "from the same *s*_{0}", "+ neutral, wishful arms",
          "!Hygiene", "extra cars: GPT-6.3 Astra", "tracker-invalid: re-roll once"])
    gap = (cx + cw + ix) / 2
    f.path(f"M{cx+cw+2},490 H{ix-2}", "a", "*c*_{A}", gap, 480)
    f.path(f"M{cx+cw+2},550 H{ix-2}", "b", "*c*_{B}", gap, 540)
    f.path(f"M{cx+cw+2},610 H{ix-2}", "soft", "*c*_{0}, *c*_{W}", gap, 600)
    f.path(f"M236,238 H{ix+iw/2} V398", "ink")

    # votes
    vx, vw = cols["vote"]
    f.box(vx, TOP, vw, 172, "world", "Witness", "FastPAN2",
          ["overhead pose tracker: rest positions in metres",
           "median end distance to the real wreck, per story",
           "the story whose replays end closer wins",
           "frozen rule, at least 2 valid replays per story"])
    f.box(vx, 462, vw, 142, "code", "Physics", None,
          ["2D impulse sim, ABC: 300 sampled runs per story",
           "accept runs ending within 3 m of the real",
           "rest poses: likelihood ratio"])
    f.box(vx, 624, vw, 115, "model", "VLM", "GPT-6.3 Astra",
          ["reads the pre-crash still, the aftermath, both statements"])
    rx = ix + iw + 26
    f.path(f"M{ix+iw+2},490 H{rx}", "a", head=False)
    f.path(f"M{ix+iw+2},550 H{rx}", "b", head=False)
    f.path(f"M{ix+iw+2},610 H{rx}", "soft", head=False)
    f.add(f'<path d="M{rx},344 V612" class="rail"/>')
    f.path(f"M{rx},346 H{vx-2}", "a")
    f.path(f"M{rx},390 H{vx-2}", "b")
    # aftermath photo into all three votes (witness from the top)
    f.path(f"M236,206 H{vx+vw-60} V{TOP-2}", "ink")
    # story JSON + statements to physics and VLM
    sx = vx - 24
    f.path(f"M{cx+cw/2},674 V712 H{vx-2}", "ink", "story JSON A, B and both statements", 760, 702)
    f.path(f"M{sx},712 V533 H{vx-2}", "ink")
    f.dot(sx, 712, "soft")

    # verdict rule
    px, pw = cols["ver"]
    f.box(px, TOP, pw, 469, "code", "Verdict rule", None,
          ["all three pick", "the same story:", "verdict", "", "otherwise:", "“refer to an", "adjuster”"])
    for y in (356, 533, 681):
        f.path(f"M{vx+vw+2},{y} H{px-2}", "ink")

    # ---------------- panels (b) and (c)
    f.add(f'<path d="M64,776 H1856" class="rule"/>')
    f.text(64, 810, "(b) Outputs", "panel")
    rows = [("Seer Studio", "dashboard: replays side by side, real wreck, three votes, verdict"),
            ("“What if...”", "change one detail of a story: GPT-6.3 Astra rewrites, FastPAN2 renders,"),
            ("", "distance to the wreck, about 20 s"),
            ("Exhibit reel", "video, plus driver's-seat (POV) replays")]
    for i, (k, v) in enumerate(rows):
        y = 848 + i * 32
        if k:
            f.text(64, y, k, "strong")
        f.text(210, y, v, "body")

    gx = 1060
    f.text(gx, 810, "(c) Evaluation only: CARLA ground truth", "panel")
    f.box(gx, 832, 240, 100, "code", "CARLA", None, ["58 cases in 29", "counterfactual pairs"], gid="carla")
    f.path(f"M{gx+242},858 H{gx+286}", "gt")
    f.path(f"M{gx+242},904 H{gx+286}", "gt")
    f.text(gx + 296, 864, "start frame *s*_{0} and aftermath *I*^{*} for (a)", "body c-gt")
    f.text(gx + 296, 910, "11 pairs frozen held-out, used only to score", "body c-gt")
    f.text(gx, 962, "Held-out: Seer settles 16 of 22 cases, 16 of 16 right", "strong c-gt")

    # ---------------- caption
    cap = [
        ("Figure 1. ", "(a) Each driver's statement becomes a story JSON and a raw 8 s caption; FastPAN2 renders K = 8 replays per story from the same start frame *s*_{0}, plus neutral"),
        ("", "and wishful control arms. Three independent votes test each story against the aftermath photo *I*^{*}: where the replays come to rest (witness), a 2D impulse sim with ABC"),
        ("", "(physics) and a VLM. If all three agree the case gets a verdict, otherwise it goes to an adjuster. (b) Outputs. (c) CARLA ground truth, used only to score."),
    ]
    for i, (b, t) in enumerate(cap):
        y = 1000 + i * 27
        if b:
            f.add(f'<text x="64" y="{y}" class="caption"><tspan class="capbold">{b}</tspan>{rich(t)}</text>')
        else:
            f.add(f'<text x="64" y="{y}" class="caption">{rich(t)}</text>')

    body = "\n".join(f.els)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
            f'role="img" aria-labelledby="fig-title">\n<title id="fig-title">Seer architecture</title>\n'
            f'<style>{style(p, fonts)}</style>\n<defs>{markers(p)}</defs>\n{body}\n</svg>\n')


HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Seer architecture</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Barlow:ital,wght@0,400;0,500;0,600;1,400&family=Grenze:wght@700&display=swap" rel="stylesheet">
<style>
html,body{{margin:0;background:{bg}}}
svg{{display:block;width:100vw;height:auto;max-width:100%}}
</style>
</head>
<body>
{svg}</body>
</html>
"""


def main():
    font_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "fonts")
    fonts = font_css(font_dir)
    for name, p in PALETTES.items():
        svg = build(p, fonts)
        suffix = "" if name == "light" else "-dark"
        open(os.path.join(HERE, f"architecture{suffix}.svg"), "w").write(svg)
        open(os.path.join(HERE, f"architecture{suffix}.html"), "w").write(HTML.format(bg=p["bg"], svg=svg))


if __name__ == "__main__":
    main()
