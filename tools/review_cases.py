"""Manual review of the CARLA dataset, one case per screen.

    python3 tools/review_cases.py            # then open http://localhost:8790
    python3 tools/review_cases.py --port 8790

Keys: j / k or arrow keys move between cases, a = approve, r = reject, n = note.
Decisions go to data/review.json; only approved cases should enter the eval.
"""
from __future__ import annotations

import argparse
import json
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CASES = DATA / "cases"
REVIEW = DATA / "review.json"


def load_review() -> dict:
    return json.loads(REVIEW.read_text()) if REVIEW.exists() else {}


def case_summary(d: Path) -> dict:
    meta = json.loads((d / "meta.json").read_text())
    truth = json.loads((d / "truth.json").read_text()) if (d / "truth.json").exists() else {}
    files = {p.name for p in d.iterdir()}
    return {
        "id": d.name,
        "meta": meta,
        "truth": {k: truth.get(k) for k in ("hit_frame", "impact_side", "speeds_mps", "rest", "false_rest")},
        "story_A": (d / "story_A.txt").read_text() if "story_A.txt" in files else "",
        "story_B": (d / "story_B.txt").read_text() if "story_B.txt" in files else "",
        "has": sorted(files),
    }


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *a):  # keep the terminal quiet
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if path == "/":
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/api/cases":
            cases = [case_summary(d) for d in sorted(CASES.iterdir()) if (d / "meta.json").exists()]
            self._json({"cases": cases, "review": load_review()})
        elif path.startswith("/cases/"):
            f = (CASES / path[len("/cases/"):]).resolve()
            if CASES.resolve() not in f.parents or not f.is_file():
                return self._json({"error": "not found"}, 404)
            ctype = {".png": "image/png", ".mp4": "video/mp4", ".json": "application/json"}.get(f.suffix, "text/plain")
            data = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        if urlparse(self.path).path != "/api/review":
            return self._json({"error": "not found"}, 404)
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        review = load_review()
        review[body["id"]] = {"verdict": body.get("verdict"), "note": body.get("note", ""), "t": time.strftime("%H:%M:%S")}
        REVIEW.write_text(json.dumps(review, indent=1))
        self._json({"ok": True, "review": review})


PAGE = r"""<!doctype html><html><head><meta charset="utf-8"><title>Seer dataset review</title>
<link href="https://fonts.googleapis.com/css2?family=Barlow:wght@400;500;600&family=Grenze:wght@700&display=swap" rel="stylesheet">
<style>
:root{--bg:#E6E7E1;--ink:#263238;--soft:#4E5B5E;--line:#9AA39E;--a:#2F5D8C;--b:#A2401F;--t:#5F7B3B;--panel:#F2F3EE}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 Barlow,sans-serif}
header{display:flex;align-items:baseline;gap:18px;padding:14px 22px;border-bottom:1px solid var(--line)}
h1{font:700 26px Grenze,serif;margin:0}#pos{color:var(--soft)}#bar{flex:1;display:flex;gap:2px;align-self:center}
#bar span{flex:1;height:8px;border-radius:2px;background:#cfd2ca;cursor:pointer}#bar span.ok{background:var(--t)}#bar span.no{background:var(--b)}#bar span.cur{outline:2px solid var(--ink)}
main{padding:16px 22px;display:grid;grid-template-columns:1fr 1fr 1fr;gap:14px}
figure{margin:0;background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:8px}
figure img,figure video{width:100%;display:block;border-radius:6px}figcaption{font-weight:600;margin:4px 2px 6px}
.wide{grid-column:span 3;display:grid;grid-template-columns:1fr 1fr 1fr;gap:14px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.card h3{margin:0 0 6px;font-weight:600}.A h3{color:var(--a)}.B h3{color:var(--b)}
.true{outline:3px solid var(--t)}.tag{display:inline-block;padding:1px 8px;border-radius:999px;border:1px solid var(--line);margin-right:6px;font-size:13px}
dl{display:grid;grid-template-columns:auto 1fr;gap:2px 12px;margin:0}dt{color:var(--soft)}dd{margin:0}
#status{font-weight:600}#status.ok{color:var(--t)}#status.no{color:var(--b)}
kbd{border:1px solid var(--line);border-radius:4px;padding:0 5px;font:13px Barlow}
</style></head><body>
<header><h1>Seer dataset review</h1><span id="pos"></span><div id="bar"></div><span id="status"></span>
<span><kbd>a</kbd> approve <kbd>r</kbd> reject <kbd>n</kbd> note <kbd>j</kbd>/<kbd>k</kbd> move</span></header>
<main id="m"></main>
<script>
let C=[],R={},i=0;
const $=s=>document.querySelector(s);
async function load(){const d=await (await fetch('/api/cases')).json();C=d.cases;R=d.review;
 const first=C.findIndex(c=>!R[c.id]);i=first<0?0:first;draw()}
function fmt(o){return o==null?'—':typeof o==='object'?Object.entries(o).map(([k,v])=>k+': '+(typeof v==='object'&&v?Object.entries(v).map(([a,b])=>a+' '+(typeof b==='number'?b.toFixed(1):b)).join(', '):(typeof v==='number'?v.toFixed(1):v))).join(' · '):o}
function draw(){const c=C[i],m=c.meta,r=R[c.id],u=f=>'/cases/'+c.id+'/'+f;
 $('#pos').textContent=(i+1)+' / '+C.length+'  ·  '+c.id;
 $('#bar').innerHTML=C.map((x,k)=>`<span class="${R[x.id]?.verdict==='approve'?'ok':R[x.id]?.verdict==='reject'?'no':''} ${k===i?'cur':''}" onclick="i=${k};draw()"></span>`).join('');
 $('#status').className=r?.verdict==='approve'?'ok':r?.verdict==='reject'?'no':'';
 $('#status').textContent=r?(r.verdict+(r.note?' — '+r.note:'')):'not reviewed';
 const has=f=>c.has.includes(f);
 $('#m').innerHTML=`
 <figure><figcaption>Pre-crash (what PAN would start from)</figcaption><img src="${u('pre_crash.png')}"></figure>
 <figure class="true"><figcaption style="color:var(--t)">True aftermath (story ${m.true_story})</figcaption><img src="${u('aftermath.png')}"></figure>
 <figure><figcaption>False story's aftermath</figcaption>${has('false_aftermath.png')?`<img src="${u('false_aftermath.png')}">`:'missing'}</figure>
 <div class="wide">
  <figure><figcaption>Real crash clip</figcaption>${has('clip.mp4')?`<video src="${u('clip.mp4')}" controls loop autoplay muted></video>`:'no clip'}</figure>
  <div class="card A ${m.true_story==='A'?'true':''}"><h3>Story A · blue car${m.true_story==='A'?' · TRUE':''}</h3>${c.story_A}</div>
  <div class="card B ${m.true_story==='B'?'true':''}"><h3>Story B · red car${m.true_story==='B'?' · TRUE':''}</h3>${c.story_B}</div>
 </div>
 <div class="card" style="grid-column:span 3"><span class="tag">${m.crash_type}</span><span class="tag">${m.split||''}</span><span class="tag">separable: ${m.separable}</span><span class="tag">${m.map} j${m.junction}</span>
 <dl style="margin-top:8px"><dt>Impact sides</dt><dd>${fmt(c.truth.impact_side)}</dd><dt>Speeds (m/s)</dt><dd>${fmt(c.truth.speeds_mps)}</dd>
 <dt>True rest</dt><dd>${fmt(c.truth.rest)}</dd><dt>False rest</dt><dd>${fmt(c.truth.false_rest)}</dd><dt>Rest shift (m)</dt><dd>${fmt(m.rest_shift_m)}</dd></dl></div>`}
async function mark(v,note){const c=C[i];const d=await (await fetch('/api/review',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:c.id,verdict:v,note:note??R[c.id]?.note??''})})).json();R=d.review;if(i<C.length-1)i++;draw()}
addEventListener('keydown',e=>{if(e.target.tagName==='INPUT')return;
 if(e.key==='j'||e.key==='ArrowRight'){i=Math.min(C.length-1,i+1);draw()}
 else if(e.key==='k'||e.key==='ArrowLeft'){i=Math.max(0,i-1);draw()}
 else if(e.key==='a')mark('approve');else if(e.key==='r')mark('reject');
 else if(e.key==='n'){const n=prompt('Note for '+C[i].id,R[C[i].id]?.note||'');if(n!==null)mark(R[C[i].id]?.verdict||'note',n)}});
load();setInterval(async()=>{const d=await (await fetch('/api/cases')).json();if(d.cases.length!==C.length){C=d.cases;draw()}},15000);
</script></body></html>"""


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8790)
    port = ap.parse_args().port
    print(f"review at http://localhost:{port}  ({len(list(CASES.glob('*/meta.json')))} cases)")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
