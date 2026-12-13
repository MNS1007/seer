/* Seer Studio front end. Plain JS, no build step. One run is "loaded"; its state is the server's
   /api/runs/{case}/{run} payload, then kept fresh by the SSE stream (event / clip / verdict). */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "text") el.textContent = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v === true) el.setAttribute(k, "");
    else el.setAttribute(k, v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  return el;
}
const pretty = (x) => { if (typeof x === "string") { try { return JSON.stringify(JSON.parse(x), null, 2); } catch { return x; } } return JSON.stringify(x, null, 2); };
const pct = (p) => (p == null ? "–" : Math.round(p * 100) + "%");
const fmtS = (s) => (s == null ? "–" : s < 90 ? s.toFixed(0) + " s" : (s / 60).toFixed(1) + " min");
async function api(path, opts) {
  const r = await fetch(path, opts);
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.detail || `${r.status}`);
  return body;
}
const post = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
function notice(msg) { $("#notice").textContent = msg || ""; }
const ARMCOL = { A: "var(--A)", B: "var(--B)", neutral: "var(--neutral)", wishful: "var(--neutral)" };

// ------------------------------------------------------------------ state
const S = { runs: [], run: null, key: null, es: null, clips: new Map(), events: [], verdict: null, prior: 0.5, playing: true };

// ------------------------------------------------------------------ tabs
$$("nav.tabs button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
function showTab(name) {
  $$("nav.tabs button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === name)));
  $$(".tab").forEach((t) => t.classList.toggle("on", t.id === "tab-" + name));
  location.hash = name;
  ({ library: loadLibrary, eval: loadEval, physics: loadPhysics, atlas: loadAtlas, sim: loadSim })[name]?.();
}

// ------------------------------------------------------------------ runs
async function loadRuns(selectKey) {
  S.runs = await api("/api/runs");
  const sel = $("#runpick");
  sel.replaceChildren(...S.runs.map((r) => h("option", { value: `${r.case_id}/${r.run_id}`, text:
    `${r.fixture ? "FIXTURE · " : ""}${r.replay_of ? "replay · " : ""}${r.case_id} / ${r.run_id}${r.has_verdict ? "" : " (running)"}` })));
  const libsel = $("#libfilter");
  libsel.replaceChildren(h("option", { value: "", text: "all" }), ...S.runs.map((r) => h("option", { value: `${r.case_id}/${r.run_id}`, text: `${r.case_id}/${r.run_id}` })));
  const want = selectKey || new URLSearchParams(location.search).get("run") || S.key || (S.runs.find((r) => !r.fixture) || S.runs[0] || {}).case_id && `${(S.runs.find((r) => !r.fixture) || S.runs[0]).case_id}/${(S.runs.find((r) => !r.fixture) || S.runs[0]).run_id}`;
  if (want) { sel.value = want; if (want !== S.key) await openRun(want); }
  else notice("No runs yet. Build the fixture with: python3 studio/make_fixture.py");
}
$("#runpick").addEventListener("change", (e) => openRun(e.target.value));

async function openRun(key) {
  const [c, r] = key.split("/");
  S.key = key;
  if (S.es) S.es.close();
  const d = await api(`/api/runs/${c}/${r}`);
  S.run = d; S.clips = new Map(d.clips.map((x) => [x.name, x])); S.events = d.events; S.verdict = d.verdict;
  history.replaceState(null, "", `?run=${encodeURIComponent(key)}${location.hash}`);
  renderCase();
  const es = new EventSource(`/api/runs/${c}/${r}/stream?skip=${d.events.length}`);
  S.es = es;
  es.addEventListener("open", () => setStatus(d.verdict ? "idle" : "live", d.verdict ? "finished" : "live"));
  es.addEventListener("error", () => setStatus("error", "stream lost"));
  es.addEventListener("event", (m) => {
    const ev = JSON.parse(m.data);
    S.events.push(ev); addEventCard(ev, true); renderMeter(); renderReceipt();
    if (!S.verdict) setStatus("live", "live");
  });
  es.addEventListener("clip", (m) => {
    const ci = JSON.parse(m.data);
    const prev = S.clips.get(ci.name);
    S.clips.set(ci.name, ci);
    if (!prev) { renderFork(); renderOverlaySelect(); } else updateTile(ci, prev);
    renderMap(); renderMeter(); renderReceipt();
  });
  es.addEventListener("verdict", (m) => { S.verdict = JSON.parse(m.data); renderVerdict(); setStatus("idle", "finished"); loadRunsQuiet(); });
}
async function loadRunsQuiet() { try { S.runs = await api("/api/runs"); } catch {} }
function setStatus(state, text) { const s = $("#status"); s.dataset.state = state; s.textContent = text; }

$("#replay").addEventListener("click", async () => {
  if (!S.key) return;
  const [c, r] = S.key.split("/");
  const src = S.run.run.replay_of ? S.run.run.replay_of.split("/") : [c, r];
  try {
    const res = await post("/api/replay", { case_id: src[0], run_id: src[1], speed: +$("#speed").value });
    await new Promise((ok) => setTimeout(ok, 300));
    await loadRuns(`${res.case_id}/${res.run_id}`);
    showTab("case");
  } catch (e) { notice("Replay failed: " + e.message); }
});

// ------------------------------------------------------------------ case tab
function renderCase() {
  const d = S.run, cs = d.case || {}, rj = d.run || {};
  const fixture = d.summary.fixture;
  $("#fixture-bar").textContent = fixture ? `${(rj.label || "FIXTURE · demo data").startsWith("FIXTURE") ? "" : "FIXTURE — "}${rj.label || "FIXTURE · demo data"}. Clips are real gate-1 FastPAN2 outputs; endings, events and verdict numbers are hand-made to exercise the UI.` : "";
  notice(cs.note || "");
  $("#runlabel").textContent = `${d.summary.case_id} / ${d.summary.run_id}${rj.label ? " · " + rj.label : ""}`;
  $("#aftermath").src = cs.aftermath || ""; $("#aftermath").alt = cs.aftermath ? "aftermath" : "no aftermath image";
  $("#casenote").textContent = cs.meta?.crash_type ? `${cs.meta.crash_type}${cs.meta.map ? " · " + cs.meta.map : ""}` : "";
  $("#storyA").textContent = d.stories.A || "–";
  $("#storyB").textContent = d.stories.B || "–";
  const sf = d.start_frame || {};
  $("#startthumb").src = sf.url || ""; $("#forkstart").src = sf.url || cs.pre_crash || "";
  $("#startsha").textContent = sf.sha256 ? `sha256 ${sf.sha256.slice(0, 16)}… ${sf.sha_ok === false ? "MISMATCH" : ""} · file_id ${sf.file_id || "–"}` : "";
  $("#reveal").checked = false;
  renderFork(); renderOverlaySelect(); renderMap(); renderVerdict(); renderReceipt(); renderTimeline(); renderGroundTruth();
}
$("#startthumb").addEventListener("click", () => openInspector(null));
$("#aftermath").addEventListener("click", () => S.run?.case?.aftermath && window.open(S.run.case.aftermath));

function badgeFor(ci) {
  const e = ci.ending || {};
  if (!ci.ready) return h("span", { class: "badge", text: "generating…" });
  if (!ci.has_ending) return h("span", { class: "badge", text: "observing…" });
  if (e.valid === false) return h("span", { class: "badge bad", text: e.flag });
  if (e.match) return h("span", { class: "badge match", text: "matches wreck" });
  return h("span", { class: "badge valid", text: e.flag || "valid" });
}
function tile(ci) {
  const v = ci.video ? h("video", { src: ci.video, muted: true, loop: true, playsinline: true, autoplay: S.playing, preload: "auto", poster: ci.last_frame || null })
    : h("img", { src: ci.last_frame, alt: ci.name });
  if (v.tagName === "VIDEO") v.muted = true;
  const el = h("div", { class: "tile", "data-clip": ci.name, style: `--c:${ARMCOL[ci.arm] || "var(--line)"}`, onclick: () => openInspector(ci.name) },
    v, h("span", { class: "tag", text: `${ci.arm} · seed ${ci.seed ?? "?"}` }), badgeFor(ci));
  return el;
}
function updateTile(ci, prev) {
  const el = $(`.tile[data-clip="${CSS.escape(ci.name)}"]`);
  if (!el) return renderFork();
  if (!prev || prev.ready !== ci.ready || prev.video !== ci.video || prev.last_frame !== ci.last_frame) { el.replaceWith(tile(ci)); renderOverlaySelect(); }
  else el.querySelector(".badge")?.replaceWith(badgeFor(ci));
}
function renderFork() {
  const lanes = { A: $("#laneA"), B: $("#laneB") };
  for (const [arm, el] of Object.entries(lanes)) {
    el.replaceChildren(h("div", { class: "lane-title", text: `Story ${arm}` }));
    const cs = [...S.clips.values()].filter((c) => c.arm === arm).sort((a, b) => (a.seed ?? 0) - (b.seed ?? 0));
    el.dataset.n = cs.length <= 3 ? "few" : "many";
    if (!cs.length) el.append(h("div", { class: "lane-empty", text: "seeds land here" }));
    cs.forEach((c) => el.append(tile(c)));
  }
  const extra = [...S.clips.values()].filter((c) => c.arm !== "A" && c.arm !== "B");
  $("#laneX").replaceChildren(...extra.map((c) => tile(c)));
}
// one scrubber for every clip on the fork
$("#scrub").addEventListener("input", (e) => {
  const f = +e.target.value / 1000;
  S.playing = false; $("#playall").textContent = "Play";
  let t = 0;
  $$(".fork-panel video").forEach((v) => { v.pause(); if (v.duration) { v.currentTime = f * v.duration; t = v.currentTime; } });
  $("#scrubt").textContent = t.toFixed(1) + " s";
});
$("#playall").addEventListener("click", () => {
  S.playing = !S.playing;
  $("#playall").textContent = S.playing ? "Pause" : "Play";
  $$(".fork-panel video").forEach((v) => { if (S.playing) { v.currentTime = 0; v.play().catch(() => {}); } else v.pause(); });
});
$("#lastframes").addEventListener("click", () => {
  S.playing = false; $("#playall").textContent = "Play"; $("#scrub").value = 1000;
  $$(".fork-panel video").forEach((v) => { v.pause(); if (v.duration) v.currentTime = Math.max(0, v.duration - 0.05); });
});
setInterval(() => {
  if (!S.playing) return;
  const v = $(".fork-panel video");
  if (v && v.duration) { $("#scrub").value = Math.round((v.currentTime / v.duration) * 1000); $("#scrubt").textContent = v.currentTime.toFixed(1) + " s"; }
}, 200);

// ------------------------------------------------------------------ belief + verdict
function jeffreys(a, n) { return (a + 0.5) / (n + 1); }
function countsFromClips() {
  const c = { A: [0, 0], B: [0, 0] };
  for (const ci of S.clips.values()) {
    if (!(ci.arm in c) || !ci.has_ending || ci.ending.valid === false || ci.ending.match == null) continue;
    c[ci.arm][0] += +ci.ending.match; c[ci.arm][1] += 1;
  }
  return c;
}
function baseP() {
  // P(A) at a 50/50 prior: verdict > latest P_A an engine event reported > live count of matching seeds
  if (S.verdict?.P_A != null) return { p: S.verdict.P_A, src: "verdict" };
  for (let i = S.events.length - 1; i >= 0; i--) { const o = S.events[i].output; if (o && typeof o === "object" && o.P_A != null) return { p: o.P_A, src: "engine" }; }
  const c = countsFromClips();
  if (c.A[1] + c.B[1] === 0) return { p: null, src: "none" };
  const pa = jeffreys(...c.A), pb = jeffreys(...c.B);
  return { p: pa / (pa + pb), src: "live count" };
}
function withPrior(p, prior) { if (p == null) return null; return (prior * p) / (prior * p + (1 - prior) * (1 - p)); }
function renderMeter() {
  const { p: p0, src } = baseP();
  const p = withPrior(p0, S.prior);
  const show = p == null ? 0.5 : p;
  $("#mfill").style.width = show * 100 + "%";
  $("#mneedle").style.left = `calc(${show * 100}% - 2px)`;
  $("#pA").textContent = `A ${p == null ? "–" : pct(p)}`;
  $("#pB").textContent = `${p == null ? "–" : pct(1 - p)} B`;
  const iv = S.verdict?.interval;
  const mi = $("#mint");
  if (Array.isArray(iv) && iv.length === 2 && S.prior === 0.5) { mi.hidden = false; mi.style.left = iv[0] * 100 + "%"; mi.style.width = (iv[1] - iv[0]) * 100 + "%"; }
  else mi.hidden = true;
  if (!S.verdict) {
    $("#vbig").className = "big"; $("#vbig").textContent = p == null ? "waiting" : "thinking…";
    $("#vsub").textContent = p == null ? "clips land here as they finish" : `P(A) ${pct(p)} so far (${src})`;
  }
  return p;
}
function renderVerdict() {
  const v = S.verdict;
  $("#vcant").hidden = true; $("#vreasons").replaceChildren(); $("#vfacts").replaceChildren();
  const p = renderMeter();
  if (!v) { renderTruth(); return; }
  const cant = !!v.cant_tell;
  const big = $("#vbig");
  if (cant) { big.className = "big cant"; big.textContent = "Can't tell"; }
  else { const pick = p >= 0.5 ? "A" : "B"; big.className = "big " + pick; big.textContent = `Story ${pick}`; }
  const thin = ["A", "B"].some((a) => (v.arms?.[a]?.valid ?? 3) < 3);
  $("#vsub").textContent = cant ? (thin ? "too few valid replays to lean either way" : `leans ${p >= 0.5 ? "A" : "B"} at ${pct(Math.max(p, 1 - p))}, not enough to call`) : `the wreck supports driver ${p >= 0.5 ? "A" : "B"} · ${pct(Math.max(p, 1 - p))}`;
  if (cant) { $("#vcant").hidden = false; $("#vcant").textContent = "CAN'T TELL — " + (v.reasons?.[0] || "rule triggered"); }
  $("#vreasons").replaceChildren(...(v.reasons || []).map((r) => h("li", { text: r })));
  const arms = v.arms || {};
  const facts = [];
  for (const a of ["A", "B", "neutral", "wishful"]) if (arms[a] && (arms[a].n || arms[a].valid)) facts.push([`arm ${a}`, `${arms[a].a} of ${arms[a].n} match · ${arms[a].valid} valid`]);
  if (v.divergence_p != null) facts.push(["divergence p", (+v.divergence_p).toFixed(2) + (v.divergence_p > 0.1 ? " (stories not separated)" : "")]);
  if (v.physics_judge && Object.keys(v.physics_judge).length) facts.push(["physics judge", v.physics_judge.line || v.physics_judge.summary || (v.physics_judge.supports ? "supports " + v.physics_judge.supports : null) || JSON.stringify(v.physics_judge)]);
  for (const [k, j] of Object.entries(v.blind_judges || {})) facts.push([`blind judge ${k}`, typeof j === "object" ? (j.pick || j.vote || j.answer || JSON.stringify(j)) : j]);
  if (S.prior !== 0.5) facts.push(["prior", `P(A) ${pct(S.prior)} (verdict number shown at 50/50 is ${pct(v.P_A)})`]);
  $("#vfacts").replaceChildren(...facts.flatMap(([k, val]) => [h("dt", { text: k }), h("dd", { text: val })]));
  renderTruth();
}
$("#prior").addEventListener("input", (e) => { S.prior = +e.target.value / 100; $("#priorv").textContent = e.target.value + "%"; renderVerdict(); });
$("#reveal").addEventListener("change", renderTruth);
function renderTruth() {
  const t = S.run?.case?.meta?.true_story;
  const box = $("#truthchip");
  box.hidden = !$("#reveal").checked;
  box.replaceChildren(t ? h("span", { class: "chip truth truth-chip", text: `ground truth: story ${t}` })
    : h("span", { class: "chip warn", text: "no ground-truth story for this case" }));
}
function renderReceipt() {
  const n = [...S.clips.values()].filter((c) => c.ready).length;
  const ts = S.events.map((e) => e.t).filter((t) => typeof t === "number");
  const span = ts.length > 1 ? Math.max(...ts) - Math.min(...ts) : 0;
  const cost = S.events.reduce((s, e) => s + (+e.cost_usd || 0), 0);
  $("#rclips").textContent = n; $("#rtime").textContent = fmtS(span); $("#rcost").textContent = "$" + cost.toFixed(2);
}

// ------------------------------------------------------------------ rest map
function renderMap() {
  const svg = $("#map");
  const truth = S.run?.case?.truth || {};
  const pts = [];
  for (const ci of S.clips.values()) for (const car of ["A", "B"]) { const r = ci.ending?.rest?.[car]; if (r) pts.push({ x: +r.x, y: +r.y, car, arm: ci.arm, name: ci.name, ok: ci.ending?.valid !== false }); }
  const tr = []; for (const car of ["A", "B"]) { const r = truth.rest?.[car]; if (r) tr.push({ x: +r.x, y: +r.y, car }); }
  const fr = []; for (const car of ["A", "B"]) { const r = truth.false_rest?.[car]; if (r) fr.push({ x: +r.x, y: +r.y, car }); }
  const all = [...pts, ...tr, ...fr];
  const NS = "http://www.w3.org/2000/svg";
  const s = (tag, a) => { const e = document.createElementNS(NS, tag); for (const k in a) e.setAttribute(k, a[k]); return e; };
  svg.replaceChildren();
  if (!all.length) { const t = s("text", { x: 200, y: 150, "text-anchor": "middle" }); t.textContent = "rest positions appear when endings are observed"; svg.append(t); return; }
  let [x0, x1, y0, y1] = [Math.min(...all.map((p) => p.x)), Math.max(...all.map((p) => p.x)), Math.min(...all.map((p) => p.y)), Math.max(...all.map((p) => p.y))];
  const pad = 6, span = Math.max(x1 - x0, (y1 - y0) * 4 / 3, 20) + pad * 2;
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
  const X = (x) => 200 + ((x - cx) / span) * 400, Y = (y) => 150 + ((y - cy) / (span * 0.75)) * 300;
  // 5 m grid
  const defs = s("defs", {}); const f = s("filter", { id: "blur" }); f.append(s("feGaussianBlur", { stdDeviation: 7 })); defs.append(f); svg.append(defs);
  for (let gx = Math.ceil((cx - span / 2) / 5) * 5; gx < cx + span / 2; gx += 5) svg.append(s("line", { x1: X(gx), x2: X(gx), y1: 0, y2: 300, stroke: "currentColor", "stroke-opacity": .07 }));
  for (let gy = Math.ceil((cy - span * .375) / 5) * 5; gy < cy + span * .375; gy += 5) svg.append(s("line", { y1: Y(gy), y2: Y(gy), x1: 0, x2: 400, stroke: "currentColor", "stroke-opacity": .07 }));
  const scale = s("text", { x: 8, y: 292 }); scale.textContent = "grid 5 m · ground plane (CARLA metres)"; svg.append(scale);
  const cloud = s("g", { filter: "url(#blur)", opacity: .45 });
  pts.filter((p) => p.ok).forEach((p) => cloud.append(s("circle", { cx: X(p.x), cy: Y(p.y), r: 16, fill: ARMCOL[p.arm] || "gray" })));
  svg.append(cloud);
  fr.forEach((p) => { const t = s("text", { x: X(p.x), y: Y(p.y) + 5, "text-anchor": "middle", style: "font-size:18px;fill:var(--muted)" }); t.textContent = "☆"; svg.append(t); });
  pts.forEach((p) => {
    const col = ARMCOL[p.arm] || "gray";
    const look = p.ok ? { fill: col, stroke: "white", "stroke-width": 1.5 } : { fill: "none", stroke: col, "stroke-width": 1.5, "stroke-opacity": .6, "stroke-dasharray": "2 2" };
    const el = p.car === "A" ? s("circle", { cx: X(p.x), cy: Y(p.y), r: 6, ...look })
      : s("rect", { x: X(p.x) - 5.5, y: Y(p.y) - 5.5, width: 11, height: 11, ...look });
    const ti = s("title", {}); ti.textContent = `${p.name}: car ${p.car} (${p.x.toFixed(1)}, ${p.y.toFixed(1)})${p.ok ? "" : " · invalid seed"}`; el.append(ti);
    el.style.cursor = "pointer"; el.addEventListener("click", () => openInspector(p.name));
    svg.append(el);
  });
  tr.forEach((p) => {
    const t = s("text", { x: X(p.x), y: Y(p.y) + 9, "text-anchor": "middle", style: "font-size:28px;fill:var(--truth);stroke:white;stroke-width:1" }); t.textContent = "★"; svg.append(t);
    const l = s("text", { x: X(p.x) + 13, y: Y(p.y) - 8, style: "font-size:13px;font-weight:800;fill:var(--truth)" }); l.textContent = "real " + p.car; svg.append(l);
  });
}

// ------------------------------------------------------------------ overlay
function renderOverlaySelect() {
  const sel = $("#ovclip"), cur = sel.value;
  const cs = [...S.clips.values()].filter((c) => c.last_frame);
  sel.replaceChildren(...cs.map((c) => h("option", { value: c.name, text: `${c.arm} · seed ${c.seed}` })));
  if (cs.some((c) => c.name === cur)) sel.value = cur;
  renderOverlay();
}
function renderOverlay() {
  const ci = S.clips.get($("#ovclip").value);
  $("#ovbase").src = S.run?.case?.aftermath || "";
  $("#ovtop").src = ci?.last_frame || "";
  $("#ovtop").style.opacity = +$("#ovfade").value / 100;
}
$("#ovclip").addEventListener("change", renderOverlay);
$("#ovfade").addEventListener("input", renderOverlay);

// ------------------------------------------------------------------ timeline
function renderTimeline() { $("#timeline").replaceChildren(); S.events.forEach((e) => addEventCard(e, false)); }
function addEventCard(ev, fresh) {
  const t0 = S.events.find((e) => typeof e.t === "number")?.t ?? 0;
  const card = h("details", { class: "ev" + (fresh ? " fresh" : ""), "data-stage": (ev.stage || "").toLowerCase() },
    h("summary", {},
      h("span", { class: "stage", text: ev.stage || "step" }),
      h("span", { style: "flex:1;min-width:200px", text: ev.summary || "" }),
      h("span", { class: "model", text: ev.model || "" }),
      h("span", { class: "num", text: typeof ev.t === "number" ? `+${(ev.t - t0).toFixed(1)} s` : "" }),
      h("span", { class: "num", text: ev.latency_s != null ? `${(+ev.latency_s).toFixed(1)} s` : "" }),
      h("span", { class: "num", text: ev.cost_usd != null ? `$${(+ev.cost_usd).toFixed(3)}` : "" })),
    h("div", { class: "body" },
      h("div", {}, h("h2", { text: "input / prompt" }), h("pre", { class: "json", text: ev.input == null ? "–" : pretty(ev.input) })),
      h("div", {}, h("h2", { text: "output" }), h("pre", { class: "json", text: ev.output == null ? "–" : pretty(ev.output) }))));
  $("#timeline").append(card);
  if (fresh) { const tl = $("#timeline"); tl.scrollTop = tl.scrollHeight; }  // scroll the list, never the page
}

// ------------------------------------------------------------------ ground truth
function renderGroundTruth() {
  const cs = S.run?.case || {};
  const set = (sel, u) => { const el = $(sel); if (u) { el.src = u; el.hidden = false; } else { el.removeAttribute("src"); } };
  set("#gtclip", cs.clip); $("#gtclipnote").textContent = cs.clip ? "" : "no real crash clip saved for this case";
  set("#gtafter", cs.aftermath);
  set("#gtfalse", cs.false_aftermath); $("#gtfalsenote").textContent = cs.false_aftermath ? "" : "no false-story CARLA run for this case";
  const t = cs.truth || {}, m = cs.meta || {};
  const rows = [];
  if (m.crash_type) rows.push(["crash type", m.crash_type]);
  if (m.separable != null) rows.push(["separable", String(m.separable)]);
  if (t.speeds_mps) rows.push(["speeds", `A ${(+t.speeds_mps.A || 0).toFixed(1)} m/s · B ${(+t.speeds_mps.B || 0).toFixed(1)} m/s`]);
  if (t.impact_side) rows.push(["impact side", `A ${t.impact_side.A} · B ${t.impact_side.B}`]);
  for (const car of ["A", "B"]) if (t.rest?.[car]) rows.push([`rest ${car}`, `(${(+t.rest[car].x).toFixed(1)}, ${(+t.rest[car].y).toFixed(1)}) yaw ${Math.round(+t.rest[car].yaw)}°`]);
  if (t.hit_frame != null) rows.push(["hit frame", t.hit_frame]);
  rows.push(["true story", $("#reveal").checked ? (m.true_story || "none") : "hidden until reveal"]);
  $("#gtfacts").replaceChildren(...rows.flatMap(([k, v]) => [h("dt", { text: k }), h("dd", { text: String(v) })]));
}
$("#reveal").addEventListener("change", renderGroundTruth);

// ------------------------------------------------------------------ inspector drawer
async function openInspector(name, clipObj) {
  const ci = clipObj || (name ? S.clips.get(name) : null);
  const d = S.run;
  const body = $("#dbody");
  $("#dtitle").textContent = ci ? `${ci.case_id}/${ci.run_id} · ${ci.name}` : "Input inspector · start frame";
  $("#dchips").replaceChildren(...(ci ? [h("span", { class: `chip ${ci.arm}`, text: `arm ${ci.arm}` }), " ", h("span", { class: "chip", text: `seed ${ci.seed}` }),
    ci.fixture || d?.summary.fixture ? h("span", { class: "chip fixture", text: "FIXTURE" }) : null] : []));
  // start frame: from the clip spec if it has one, else the run's
  let sf = ci?.spec?.start_frame?.path ? null : d?.start_frame;
  if (ci?.spec?.start_frame?.path) {
    try { const ins = await api("/api/inspect?path=" + encodeURIComponent(ci.spec.start_frame.path)); sf = { url: ins.url, sha256: ci.spec.start_frame.sha256, sha256_now: ins.sha256, sha_ok: ci.spec.start_frame.sha256 ? ci.spec.start_frame.sha256 === ins.sha256 : null, file_id: ci.spec.start_frame.file_id, crop: ins.crop, path: ins.path }; } catch {}
  }
  sf = sf || {};
  const caption = ci?.spec?.prompt ?? ci?.result?.caption ?? null;
  const lint = caption ? await post("/api/lint", { caption, arm: ci.arm }).catch(() => null) : null;
  const crop = sf.crop;
  const cropImg = h("div", { class: "cropwrap" }, h("img", { class: "fit", src: sf.url || "", alt: "start frame" }));
  if (crop) cropImg.append(h("div", { class: "box", style: `left:${crop.x / crop.src_w * 100}%;top:${crop.y / crop.src_h * 100}%;width:${crop.w / crop.src_w * 100}%;height:${crop.h / crop.src_h * 100}%` }));
  const kv = (k, v, cls) => [h("dt", { text: k }), h("dd", { class: cls || "", text: v ?? "–" })];
  const left = h("div", { class: "panel" }, h("h2", { text: "What did we give PAN?" }), cropImg,
    h("dl", { class: "facts" },
      ...kv("path", sf.path, "mono"), ...kv("sha256", sf.sha256 || sf.sha256_now, "mono"),
      ...kv("hash check", sf.sha_ok == null ? "not recorded" : sf.sha_ok ? "matches file on disk" : "MISMATCH with file on disk"),
      ...kv("reactor file_id", sf.file_id || "– (not recorded)", "mono"),
      ...kv("crop", crop ? (crop.exact ? "1248×704, no crop" : `${Math.round(crop.w)}×${Math.round(crop.h)} centre crop of ${crop.src_w}×${crop.src_h}`) : "–"),
      ...kv("made by", sf.made_by || d?.start_frame?.made_by),
      ...(ci ? [...kv("seed / seconds / mode", `${ci.spec?.seed ?? ci.result?.seed} · ${ci.spec?.seconds ?? ci.result?.seconds} s · ${ci.spec?.mode ?? ci.result?.prompt_mode}`),
        ...kv("rewrite_status", ci.result?.rewrite_status || "–", ci.result?.rewrite_status === "raw" ? "" : "")] : [])));
  const right = h("div", { class: "panel" });
  if (ci) {
    right.append(h("h2", { text: "PAN output" }), h("video", { class: "fit", src: ci.video, controls: true, autoplay: true, muted: true, loop: true, playsinline: true }),
      h("div", { class: "pair", style: "margin-top:8px" },
        h("div", {}, h("h2", { text: "last frame" }), h("img", { class: "fit", src: ci.last_frame })),
        h("div", {}, h("h2", { text: "real aftermath" }), d?.case?.aftermath ? h("img", { class: "fit", src: d.case.aftermath }) : h("p", { class: "hint", text: "none" }))),
      h("div", { class: "row" }, h("span", { class: "chip " + (ci.ending?.valid === false ? "bad" : "ok"), text: ci.has_ending ? `ending: ${ci.ending.flag}` : "ending not observed yet" }),
        ci.result?.rewrite_status ? h("span", { class: "chip " + (ci.result.rewrite_status === "raw" ? "ok" : "bad"), text: `rewrite_status ${ci.result.rewrite_status}` }) : null));
  } else right.append(h("h2", { text: "Captions for this run" }), h("pre", { class: "json", text: pretty(d?.captions || {}) }));
  const lower = h("div", { class: "grid two", style: "margin-top:14px" });
  if (ci) {
    lower.append(
      h("div", { class: "panel" }, h("h2", { text: "Raw caption (exact)" }),
        lint ? h("div", { class: "lintline" },
          h("span", { class: "chip " + (lint.json_ok ? "ok" : "bad"), text: lint.json_ok ? "valid JSON" : "not JSON" }),
          h("span", { class: "chip " + (lint.keys_ok ? "ok" : "bad"), text: lint.keys_ok ? "7 keys" : "missing " + lint.missing_keys.join(", ") }),
          h("span", { class: "chip " + (lint.banned_ok ? "ok" : "bad"), text: lint.banned_ok ? "no outcome words" : "outcome words: " + lint.banned_words.join(", ") }),
          h("span", { class: "chip", text: `~${lint.tokens_est} tokens` })) : null,
        h("pre", { class: "json", text: caption ? pretty(caption) : "–" })),
      h("div", { class: "panel" }, h("h2", { text: "spec.json (exact request)" }), h("pre", { class: "json", text: pretty(ci.spec || {}) }),
        h("h2", { style: "margin-top:10px", text: "ending.json" }), h("pre", { class: "json", text: pretty(ci.ending?.raw || {}) }),
        h("h2", { style: "margin-top:10px", text: "result.json (echo)" }), h("pre", { class: "json", text: pretty({ ...(ci.result || {}), caption: ci.result?.caption ? "(see raw caption)" : null }) }),
        h("div", { class: "row" }, ...clipActions(ci, $("#libdry").checked))));
  }
  body.replaceChildren(h("div", { class: "grid two" }, left, right), lower);
  const dlg = $("#drawer"); if (!dlg.open) dlg.showModal();
}
$("#dclose").addEventListener("click", () => { $("#drawer").close(); });
$("#drawer").addEventListener("close", () => $$("#drawer video").forEach((v) => v.pause()));

// ------------------------------------------------------------------ clip actions (library + drawer)
function clipActions(ci, dryDefault) {
  const out = h("pre", { class: "json", style: "display:none;width:100%" });
  const show = (x) => { out.style.display = "block"; out.textContent = pretty(x); };
  const run = async (path, body) => {
    const dry = $("#libdry").checked;
    try {
      const res = await post(path, { ...body, dry_run: dry });
      show(res);
      if (!res.dry_run) { notice(`Submitted: runs/studio/${res.run_id}. It shows up under the run picker and in the library.`); await loadRuns(); }
      return res;
    } catch (e) { show({ error: e.message }); }
  };
  const recreate = h("button", { class: "small", text: "Recreate", title: "resubmit the identical spec", onclick: () => run("/api/clip/recreate", { clip: ci.id, start_frame: ci.spec?.start_frame?.path ? null : S.run?.start_frame?.path }) });
  const fork = h("button", { class: "small", text: "Fork", onclick: () => openForkEditor(ci, out) });
  const cont = h("button", { class: "small", text: "Continue", title: "chain a next clip from this last frame", onclick: () => {
    const p = prompt("Prompt for the next clip (starts from this clip's last frame). Leave empty to reuse the parent caption:", "");
    if (p === null) return;
    run("/api/clip/continue", { clip: ci.id, prompt: p || null });
  } });
  return [recreate, fork, cont, out];
}
function openForkEditor(ci, out) {
  const ta = h("textarea", {}); ta.value = pretty(ci.spec?.prompt ?? ci.result?.caption ?? "");
  const seed = h("input", { type: "number", value: ci.spec?.seed ?? ci.seed ?? 1, style: "width:6em" });
  const secs = h("input", { type: "number", value: ci.spec?.seconds ?? 5, min: 5, max: 20, style: "width:5em" });
  const lintBox = h("div", { class: "lintline" });
  const relint = async () => { const l = await post("/api/lint", { caption: ta.value, arm: ci.arm }).catch(() => null); if (l) lintBox.replaceChildren(h("span", { class: "chip " + (l.json_ok ? "ok" : "bad"), text: l.json_ok ? "valid JSON" : "not JSON" }), h("span", { class: "chip " + (l.banned_ok ? "ok" : "warn"), text: l.banned_ok ? "no outcome words" : "outcome words: " + l.banned_words.join(", ") })); };
  ta.addEventListener("input", relint); relint();
  const parentCard = h("div", { class: "card" }, h("h3", { text: "parent" }), h("video", { src: ci.video, muted: true, loop: true, autoplay: true, playsinline: true }), h("div", { class: "meta", text: `${ci.arm} · seed ${ci.seed}` }));
  const childCard = h("div", { class: "card child" }, h("h3", { text: "fork" }), h("p", { class: "hint", text: "edit the caption, seed or length, then submit" }), ta, lintBox,
    h("div", { class: "row" }, h("label", {}, "seed ", seed), h("label", {}, "seconds ", secs),
      h("button", { class: "primary", text: "Submit fork", onclick: async () => {
        let promptVal = ta.value; try { promptVal = JSON.stringify(JSON.parse(ta.value)); } catch {}
        const res = await post("/api/clip/fork", { clip: ci.id, edits: { prompt: promptVal, seed: +seed.value, seconds: +secs.value }, start_frame: ci.spec?.start_frame?.path ? null : S.run?.start_frame?.path, dry_run: $("#libdry").checked }).catch((e) => ({ error: e.message }));
        out.style.display = "block"; out.textContent = pretty(res);
        if (res.run_id) { await loadRuns(); watchStudioRun(res.run_id, childCard); }
      } })));
  $("#dtitle").textContent = `Fork · ${ci.id}`;
  $("#dbody").replaceChildren(h("div", { class: "pair" }, parentCard, childCard), out);
  const dlg = $("#drawer"); if (!dlg.open) dlg.showModal();
}
function watchStudioRun(runId, intoEl) {
  const es = new EventSource(`/api/runs/studio/${runId}/stream`);
  es.addEventListener("clip", (m) => { const ci = JSON.parse(m.data); intoEl.append(h("video", { src: ci.video, muted: true, loop: true, autoplay: true, playsinline: true }), h("div", { class: "meta", text: `${ci.name} · ${ci.ending?.flag || ""}` })); });
  es.addEventListener("event", (m) => { const ev = JSON.parse(m.data); intoEl.append(h("div", { class: "meta", text: ev.summary })); if (/done|failed/.test(ev.summary || "")) setTimeout(() => es.close(), 3000); });
}

// ------------------------------------------------------------------ library
async function loadLibrary() {
  const all = await api("/api/clips");
  const f = $("#libfilter").value;
  const cs = f ? all.filter((c) => `${c.case_id}/${c.run_id}` === f) : all;
  const byId = new Map(all.map((c) => [c.id, c]));
  $("#library").replaceChildren(...cs.map((ci) => {
    const parent = ci.spec?.parent ? byId.get(ci.spec.parent) : null;
    const lint = ci.spec?.lint;
    return h("div", { class: "card" + (parent ? " child" : "") },
      parent ? h("div", { class: "pair" }, h("div", {}, h("div", { class: "meta", text: `parent · ${ci.spec.op}` }), h("img", { src: parent.last_frame })), h("div", {}, h("div", { class: "meta", text: "this clip" }), h("img", { src: ci.last_frame }))) : null,
      h("video", { src: ci.video, muted: true, loop: true, playsinline: true, preload: "metadata", poster: ci.last_frame, onmouseenter: (e) => e.target.play().catch(() => {}), onmouseleave: (e) => e.target.pause() }),
      h("div", {}, h("span", { class: `chip ${ci.arm}`, text: ci.arm }), " ", h("span", { class: "chip", text: `seed ${ci.seed}` }), " ",
        ci.fixture ? h("span", { class: "chip fixture", text: "FIXTURE" }) : null, " ",
        h("span", { class: "chip " + (ci.ending?.valid === false ? "bad" : ci.has_ending ? "ok" : ""), text: ci.has_ending ? ci.ending.flag : "no ending" }),
        lint && !lint.banned_ok ? h("span", { class: "chip bad", text: "outcome words" }) : null),
      h("div", { class: "meta mono", text: `${ci.case_id}/${ci.run_id}/${ci.name} · ${ci.spec?.seconds ?? ci.result?.seconds ?? "?"} s · ${ci.spec?.mode ?? ci.result?.prompt_mode ?? "?"} · rewrite ${ci.result?.rewrite_status ?? "–"}` }),
      h("div", { class: "row", style: "margin:0" }, h("button", { class: "small", text: "Inspect", onclick: () => openInspector(null, ci) }), ...clipActions(ci)));
  }));
  if (!cs.length) $("#library").append(h("p", { class: "hint", text: "no clips yet" }));
}
$("#libfilter").addEventListener("change", loadLibrary);

// ------------------------------------------------------------------ eval
async function loadEval() {
  const d = await api("/api/eval?include_fixtures=" + $("#evalfix").checked);
  const s = d.summary;
  const big = (v, l) => h("div", {}, h("b", { text: v }), h("span", { text: l }));
  $("#evalnums").replaceChildren(
    big(s.accuracy_decided == null ? "–" : pct(s.accuracy_decided), `accuracy (decided, n=${s.decided})`),
    big(s.wilson95 ? `${pct(s.wilson95[0])}–${pct(s.wilson95[1])}` : "–", "95% Wilson interval"),
    big(String(s.wrong), "wrong verdicts"),
    big(`${s.abstain_separable}/${s.separable}`, "abstained on separable"),
    big(`${s.correct_abstain}/${s.inseparable}`, "correct can't-tell"),
    big(String(s.cases), "cases with a verdict"));
  const head = h("tr", {}, ...["case", "type", "separable", "truth", "P(A)", "verdict", "outcome", "divergence p", "reason"].map((x) => h("th", { text: x })));
  $("#evaltable").replaceChildren(head, ...d.latest.map((r) => h("tr", {},
    h("td", { class: "mono", text: `${r.case_id}${r.fixture ? " (fixture)" : ""}` }), h("td", { text: r.crash_type || "–" }), h("td", { text: r.separable == null ? "–" : String(r.separable) }),
    h("td", {}, r.true_story ? h("span", { class: "chip truth", text: r.true_story }) : "–"), h("td", { text: pct(r.P_A) }),
    h("td", {}, r.cant_tell ? h("span", { class: "chip warn", text: "can't tell" }) : r.pick ? h("span", { class: "chip " + r.pick, text: r.pick }) : "–"),
    h("td", {}, h("span", { class: "chip " + (r.outcome === "correct" ? "ok" : r.outcome === "wrong" ? "bad" : ""), text: r.outcome })),
    h("td", { text: r.divergence_p == null ? "–" : (+r.divergence_p).toFixed(2) }), h("td", { class: "hint", text: (r.reasons || [])[0] || "" }))));
  if (!d.latest.length) $("#evaltable").append(h("tr", {}, h("td", { colspan: 9, class: "hint", text: "no scored runs yet (fixtures are excluded unless ticked)" })));
}
$("#evalfix").addEventListener("change", loadEval);

// ------------------------------------------------------------------ physics lab
async function loadPhysics() {
  const d = await api("/api/physics");
  const box = $("#physics");
  if (!d.found) { box.replaceChildren(h("h2", { text: "Physics lab" }), h("p", { class: "hint", text: "No docs/physics-lab.json yet. Expected shape: {strategies:[..], metrics:[..], table:{strategy:{metric:value}}, best:{strategy:clip_id}, worst:{strategy:clip_id}} or {rows:[{strategy, metric...}]}." })); return; }
  const data = d.data;
  const kids = [h("h2", { text: "Physics lab · strategy × metric" }), h("p", { class: "hint mono", text: d.path })];
  let rows = data.rows;
  if (!rows && data.table) rows = Object.entries(data.table).map(([k, v]) => ({ strategy: k, ...v }));
  if (Array.isArray(rows) && rows.length) {
    const cols = data.metrics ? ["strategy", ...data.metrics] : Object.keys(rows[0]);
    kids.push(h("table", { class: "t" }, h("tr", {}, ...cols.map((c) => h("th", { text: c }))),
      ...rows.map((r) => h("tr", {}, ...cols.map((c) => h("td", { text: typeof r[c] === "number" ? (+r[c]).toFixed(3) : r[c] ?? "–" }))))));
  }
  const clipCell = async (id) => { if (!id) return h("span", { class: "hint", text: "–" }); const p = id.split("/"); return h("video", { src: `/files/runs/${p[0]}/${p[1]}/clips/${p[2]}/output.mp4`, muted: true, loop: true, autoplay: true, playsinline: true, class: "fit" }); };
  if (data.best || data.worst) {
    const strategies = [...new Set([...Object.keys(data.best || {}), ...Object.keys(data.worst || {})])];
    const grid = h("div", { class: "cards", style: "margin-top:14px" });
    for (const st of strategies) grid.append(h("div", { class: "card" }, h("h3", { text: st }), h("div", { class: "pair" },
      h("div", {}, h("div", { class: "meta", text: "best" }), await clipCell(data.best?.[st])), h("div", {}, h("div", { class: "meta", text: "worst" }), await clipCell(data.worst?.[st])))));
    kids.push(grid);
  }
  kids.push(h("details", {}, h("summary", { text: "raw JSON" }), h("pre", { class: "json", text: pretty(data) })));
  box.replaceChildren(...kids);
}

// ------------------------------------------------------------------ failure atlas
async function loadAtlas() {
  const all = await api("/api/clips");
  const groups = new Map();
  const total = all.length;
  for (const c of all) {
    const flag = !c.has_ending ? "not observed" : c.ending.flag || "unknown";
    if (flag === "valid" || flag === "scorable") continue;
    if (!groups.has(flag)) groups.set(flag, []);
    groups.get(flag).push(c);
  }
  const sorted = [...groups.entries()].sort((a, b) => b[1].length - a[1].length);
  $("#atlas").replaceChildren(...sorted.map(([flag, cs]) => h("div", { class: "panel group" },
    h("h3", {}, flag, h("span", { class: "chip", text: `${cs.length} of ${total} clips (${pct(cs.length / Math.max(total, 1))})` }),
      cs.some((c) => c.fixture) ? h("span", { class: "chip fixture", text: "includes FIXTURE" }) : null),
    h("div", { class: "cards" }, ...cs.slice(0, 24).map((c) => h("div", { class: "card" },
      h("video", { src: c.video, muted: true, loop: true, playsinline: true, preload: "metadata", poster: c.last_frame, onmouseenter: (e) => e.target.play().catch(() => {}), onmouseleave: (e) => e.target.pause() }),
      h("div", { class: "meta mono", text: `${c.case_id}/${c.run_id}/${c.name}` }),
      h("div", { class: "meta", text: c.ending?.raw?.note || c.ending?.raw?.error || "" }),
      h("button", { class: "small", text: "Inspect", onclick: () => openInspector(null, c) })))))));
  if (!sorted.length) $("#atlas").append(h("p", { class: "hint", text: "no flagged clips" }));
}

// ------------------------------------------------------------------ sim lab
async function loadSim() {
  const st = await api("/api/sim/status").catch(() => ({ up: false }));
  const img = $("#mjpeg");
  if (st.up) { $("#simstatus").textContent = `CARLA live view at ${st.url}`; img.hidden = false; if (!img.src) img.src = st.stream || st.url.replace(/\/$/, "") + "/stream"; }
  else { $("#simstatus").textContent = `CARLA view not reachable at ${st.url || "localhost:8080"}. Start carla/live_view.py on the VM, then: ssh -L 8080:localhost:8080 <vm>`; img.hidden = true; }
  const health = await api("/api/health").catch(() => ({}));
  $("#gbudget").textContent = `Reactor key ${health.keys?.REACTOR_API_KEY ? "present" : "MISSING"} · client ${health.reactor_client} · studio budget ${health.clips_spent}/${health.clip_budget} clips this session`;
  // frames: case pre-crash frames + run start frames
  const cases = await api("/api/cases").catch(() => []);
  const opts = [];
  for (const c of cases) if (c.pre_crash) opts.push([c.pre_crash.replace("/files/", ""), `case ${c.case_id} · pre_crash`]);
  if (S.run?.start_frame?.path) opts.push([S.run.start_frame.path, `run ${S.key} · start frame`]);
  for (const ci of S.clips.values()) if (ci.last_frame) opts.push([ci.last_frame.replace("/files/", ""), `${ci.name} · last frame`]);
  const sel = $("#gframe"); const cur = sel.value;
  sel.replaceChildren(...opts.map(([v, t]) => h("option", { value: v, text: t })));
  if (cur) sel.value = cur; else if (opts.length) sel.value = opts[0][0];
  showFrame();
}
function framePath() { return $("#gframepath").value.trim() || $("#gframe").value; }
async function showFrame() {
  const p = framePath(); const wrap = $("#gframeimg").parentElement;
  wrap.querySelector(".box")?.remove();
  if (!p) { $("#gframeimg").removeAttribute("src"); return; }
  try {
    const ins = await api("/api/inspect?path=" + encodeURIComponent(p));
    $("#gframeimg").src = ins.url;
    const c = ins.crop;
    if (c && !c.exact) wrap.append(h("div", { class: "box", style: `left:${c.x / c.src_w * 100}%;top:${c.y / c.src_h * 100}%;width:${c.w / c.src_w * 100}%;height:${c.h / c.src_h * 100}%` }));
  } catch (e) { notice("Start frame: " + e.message); }
}
$("#gframe").addEventListener("change", showFrame);
$("#gframepath").addEventListener("change", showFrame);
let lintTimer;
$("#gprompt").addEventListener("input", () => { clearTimeout(lintTimer); lintTimer = setTimeout(async () => {
  const raw = document.querySelector('input[name="gmode"]:checked').value === "raw";
  const l = await post("/api/lint", { caption: $("#gprompt").value, arm: "studio" }).catch(() => null);
  if (!l) return;
  $("#glint").replaceChildren(raw ? h("span", { class: "chip " + (l.json_ok ? "ok" : "bad"), text: l.json_ok ? "valid JSON" : "not JSON" }) : null,
    raw ? h("span", { class: "chip " + (l.keys_ok ? "ok" : "bad"), text: l.keys_ok ? "7 keys" : "missing keys" }) : null,
    h("span", { class: "chip " + (l.banned_ok ? "ok" : "warn"), text: l.banned_ok ? "no outcome words" : "outcome words: " + l.banned_words.join(", ") }),
    h("span", { class: "chip", text: `~${l.tokens_est} tokens` }));
}, 300); });
$("#ggo").addEventListener("click", async () => {
  const raw = document.querySelector('input[name="gmode"]:checked').value === "raw";
  const seeds = $("#gseeds").value.split(/[\s,]+/).filter(Boolean).map(Number);
  const body = { start_frame: framePath() || null, seconds: +$("#gsec").value, seeds, dry_run: $("#gdry").checked, label: "sim lab" };
  if (raw) { body.caption = $("#gprompt").value; body.mode = "raw"; } else { body.prompt = $("#gprompt").value; body.write_caption = $("#gwrite").checked; }
  if (!body.dry_run && !confirm(`Submit ${seeds.length} FastPAN2 clip(s) to Reactor?`)) return;
  $("#ggo").disabled = true; $("#gout").textContent = "working…";
  try {
    const res = await post("/api/generate", body);
    $("#gout").textContent = pretty(res);
    if (!res.dry_run) { $("#gclips").replaceChildren(); watchStudioRun(res.run_id, $("#gclips")); loadSim(); loadRunsQuiet(); }
  } catch (e) { $("#gout").textContent = "error: " + e.message; }
  finally { $("#ggo").disabled = false; }
});
$$("button[data-sc]").forEach((b) => b.addEventListener("click", async () => {
  $("#scout").textContent = "running…";
  const r = await fetch("/api/sim/scenario", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ prompt: $("#scprompt").value, action: b.dataset.sc }) });
  $("#scout").textContent = pretty(await r.json().catch(() => ({ status: r.status })));
}));

setInterval(async () => {
  try {
    const runs = await api("/api/runs");
    const sel = $("#runpick");
    if (runs.length !== sel.options.length || runs.some((r, i) => sel.options[i]?.value !== `${r.case_id}/${r.run_id}`)) {
      const cur = sel.value; S.runs = runs;
      sel.replaceChildren(...runs.map((r) => h("option", { value: `${r.case_id}/${r.run_id}`, text:
        `${r.fixture ? "FIXTURE · " : ""}${r.replay_of ? "replay · " : ""}${r.case_id} / ${r.run_id}${r.has_verdict ? "" : " (running)"}` })));
      sel.value = cur;
    }
  } catch {}
}, 5000);

// ------------------------------------------------------------------ boot
(async () => {
  try { await loadRuns(); } catch (e) { notice("Could not load runs: " + e.message); setStatus("error", "server?"); }
  const tab = location.hash.slice(1);
  if (tab && $("#tab-" + tab)) showTab(tab);
})();
