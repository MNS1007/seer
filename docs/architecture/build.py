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
    cols = dict(inp=(64, 170), comp=(290, 250), img=(610, 230), obs=(916, 250), jud=(1236, 410), rep=(1676, 180))
    names = dict(comp="Compile", img="Imagine", obs="Observe", jud="Judge", rep="Report")
    for k, nm in names.items():
        x, w = cols[k]
        f.text(x + w / 2, 180, nm, "stage", anchor="middle")
    TOP = 270

    # inputs
    f.text(64, 212, "Aftermath photo *I*^{*}", "strong")
    f.text(64, 244, "Start frame *s*_{0}", "strong")
    f.text(64, 330, "Statement A", "strong c-a")
    f.text(64, 356, "driver A's account", "small")
    f.text(64, 420, "Statement B", "strong c-b")
    f.text(64, 446, "driver B's account", "small")

    # compile
    cx, cw = cols["comp"]
    f.box(cx, TOP, cw, 191, "model", "Intake, director", "GPT-6.3 Astra",
          ["story JSON: cars, speeds,", "timed actions", "7-key caption per story", "neutral, wishful controls"],
          tag_below=True)
    f.box(cx + 50, 490, 200, 140, "code", "Pre-filter", None,
          ["decel ≤ μg, timing", "closes, else", "impossible as told"])
    f.path(f"M236,324 H{cx-2}", "a")
    f.path(f"M236,414 H{cx-2}", "b")
    f.path(f"M{cx+150},463 V488", "ink")
    f.path(f"M{cx+150},632 V656 H{cols['jud'][0]-2}", "ink", "story JSON A, B", 760, 648)

    # imagine
    ix, iw = cols["img"]
    f.box(ix, TOP, iw, 200, "world", "FastPAN2", "Reactor",
          ["*x* ~ *p*(*x* | *s*_{0}, *c*, seed)", "K seeds per arm", "5–20 s clip from *s*_{0}"])
    f.path(f"M{cx+cw+2},312 H{ix-2}", "a", "*c*_{A}", (cx + cw + ix) / 2, 302)
    f.path(f"M{cx+cw+2},372 H{ix-2}", "b", "*c*_{B}", (cx + cw + ix) / 2, 362)
    f.path(f"M{cx+cw+2},432 H{ix-2}", "soft", "*c*_{0}, *c*_{W}", (cx + cw + ix) / 2 - 4, 420)
    # conditioning lines from the top
    f.path(f"M236,238 H{ix+iw/2} V{TOP-2}", "ink")

    # observe
    ox, ow = cols["obs"]
    f.box(ox, TOP, ow, 137, "model", "Video observer", "Gemini 4 Carbon",
          ["anomalies, end positions", "contact: GPT-6.3 Astra"], tag_below=True)
    f.box(ox, 426, ow, 140, "code", "Pose tracker", None,
          ["colour masks, homography", "(*x*, *y*, *θ*) per car at rest", "validity flags"])
    rx = ix + iw + 40  # rail between imagine and observe
    f.path(f"M{ix+iw+2},312 H{rx}", "a", head=False)
    f.path(f"M{ix+iw+2},372 H{rx}", "b", head=False)
    f.path(f"M{ix+iw+2},432 H{rx}", "soft", head=False)
    f.add(f'<path d="M{rx},304 V500" class="rail"/>')
    f.path(f"M{rx},338 H{ox-2}", "ink")
    f.path(f"M{rx},496 H{ox-2}", "ink")

    # judge
    jx, jw = cols["jud"]
    f.box(jx, TOP, jw, 236, "code", "Story scoring", None, divider_after=2, lines=[
          "*D* = Σ[(Δpos/*σ*)^{2} + (Δ*θ*/*σ*_{*θ*})^{2}] + *λ*·side",
           "*w* = 1[*D* ≤ *δ*],  *p*_{*s*} ~ Beta(*a*_{*s*}+½, *n*_{*s*}−*a*_{*s*}+½)",
           "P(*p*_{A} > *p*_{B}), permutation test",
           "!Paired vote, K = 10 shared seeds",
           "seed *k* votes A if *D*(*x*^{*k*}_{A}, *I*^{*}) < *D*(*x*^{*k*}_{B}, *I*^{*})",
           "majority, one-sided sign test"])
    f.box(jx, 518, jw, 84, "model", "Blind judges", "GPT-6.3 Astra, Gemini 4 Neon",
          ["ending vs *I*^{*}, stories hidden"])
    f.box(jx, 614, jw, 84, "code", "Physics judge", None,
          ["2D impulse sim + ABC: 22/24 held-out"])
    r2 = ox + ow + 34
    f.path(f"M{ox+ow+2},338 H{r2}", "ink", head=False)
    f.path(f"M{ox+ow+2},490 H{r2}", "ink", head=False)
    f.add(f'<path d="M{r2},330 V560" class="rail"/>')
    f.path(f"M{r2},332 H{jx-2}", "a")
    f.path(f"M{r2},368 H{jx-2}", "b")
    f.path(f"M{r2},404 H{jx-2}", "soft")
    f.path(f"M{r2},558 H{jx-2}", "ink")
    # aftermath photo to judges, from the top
    f.path(f"M236,206 H{jx+jw-40} V{TOP-2}", "ink")

    # report
    px, pw = cols["rep"]
    f.box(px, TOP, pw, 428, "model", "Verdict", "Claude Fable 5.2",
          ["P(A | *e*)", "or can't tell", "", "can't-tell rules", "fixed in code", "", "evidence trail", "for the adjuster"],
          tag_below=True)
    for y in (388, 560, 656):
        f.path(f"M{jx+jw+2},{y} H{px-2}", "ink")

    # probe loop
    f.path(f"M{px+pw/2},{TOP+430} V720 H{cx+25} V{463}", "ink")
    f.box(560, 690, 640, 60, "model", "Probe", "Claude Fable 5.2", [], gid="probe")
    f.text(650, 724, "grey zone: next most discriminating rollout", "bbody")

    # ---------------- panels (b) and (c)
    f.add(f'<path d="M64,776 H1856" class="rule"/>')
    f.text(64, 810, "(b) Physics lab: caption and start-frame strategies", "panel")
    rows = [("S0", "plain story caption"), ("S1", "physics-explicit: contact, side, slide"),
            ("S2", "sim-written: sim decides, caption describes"),
            ("S3", "S2 + best-of-K by physics checks only"),
            ("S4", "S1 + critique: Gemini flags, Claude rewrites"),
            ("Ref.", "sim-only ABC, no video")]
    for i, (k, v) in enumerate(rows):
        c, r = divmod(i, 3)
        x = 64 + c * 480
        y = 848 + r * 32
        f.text(x, y, k, "strong")
        f.text(x + 52, y, v, "body")
    f.text(64, 944, "*s*_{0}", "strong")
    f.text(116, 944, "start-frame variants: oblique CCTV view, photoreal restyle (Nano Banana 3)", "body")

    gx = 1060
    f.text(gx, 810, "(c) Evaluation only: CARLA ground truth", "panel")
    f.box(gx, 832, 170, 96, "code", "CARLA", "", ["both stories"], gid="carla")
    f.path(f"M{gx+172},858 H{gx+226}", "gt")
    f.path(f"M{gx+172},904 H{gx+226}", "gt")
    f.text(gx + 236, 864, "true run: start frame *s*_{0} and aftermath *I*^{*} for (a)", "body c-gt")
    f.text(gx + 236, 910, "held out: true label, false-story aftermath", "body c-gt")
    f.text(gx + 236, 950, "used only to score verdicts and S0–S4", "small")

    # ---------------- caption
    cap = [
        ("Figure 1. ", "(a) Each driver's statement is compiled into a 7-key caption; FastPAN2 rolls it forward from a shared start frame *s*_{0} for K seeds per story, plus neutral and wishful"),
        ("", "control arms. Endings are scored against the aftermath photo *I*^{*} (rejection kernel on D, Jeffreys Beta per arm, paired sign test over shared seeds), cross-checked by a physics"),
        ("", "judge and two blind VLM judges; in the grey zone the probe proposes the most discriminating extra rollout. (b) Strategies under test. (c) Ground truth, used only to score."),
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
