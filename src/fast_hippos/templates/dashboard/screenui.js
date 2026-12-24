// where a gate starts when it is switched on: the lifetime defaults (ns), or for ratio and intensity data (other
// units) a range that all cells pass, to be narrowed on the histogram
function gateSeed() {
  if (D.is_lifetime) return { g1: [0.5, 1], g2: 0.2 };
  const fin = (a) => a.filter(v => typeof v === "number" && Number.isFinite(v));
  const cal = fin(C.calibration_response || []), dev = fin(C.baseline_offset_from_population || []).map(Math.abs);
  const r = (v) => +v.toPrecision(3);
  if (!cal.length) return { g1: [0, 1], g2: dev.length ? r(Math.max(...dev) * 1.02) : 1 };
  const lo = Math.min(...cal), hi = Math.max(...cal), pad = 0.02 * (hi - lo || Math.abs(hi) || 1);  // all cells pass
  return { g1: [r(lo - pad), r(hi + pad)], g2: dev.length ? r(Math.max(...dev) * 1.02) : 1 };
}
// ---------------------------------------------------------------- live screening panel
const METRIC_KEYS = Object.keys(D.screen.metrics).filter(k => k !== "additional_channel_intensity" || KA);
// what hit criteria and gates can use: those metrics, and the measures of the cells from the segmentation
const CRIT_KEYS = [...METRIC_KEYS, ...Object.keys(D.screen.measures || {}).filter(k => k in C)];
// (with several readouts a criterion names the readout it is about, also the one of this page)
const critName = (k) => nameOf(fullKey(k));
const critText = (c) => FHScreen.isGate(c) ? `${c.op} the gate on ${critName(c.metric2)} vs ${critName(c.metric)}`
  : `${critName(c.metric)} ${c.op === "between" ? "between" : c.op} ${c.value}` + (c.op === "between" ? ` and ${c.value2}` : "");
const nameOpt = (k) => { const o = new Option(nameOf(k), k); o.title = tipOf(k); return o; };
const critOpt = (k) => { const o = new Option(critName(k), k); o.title = tipOf(fullKey(k)); return o; };

// (what is listed is what counts: not e.g. a frame that was changed and changed back, or settings that are not in use)
const screeningModified = () => changeList().length > 0;
let setScreenOn = () => {};  // shows the screen-for-hits switch (set in initScreening)
let eventsTouched = ARRIVED_TOUCHED;  // (changed on the page of the other readout, just before)
SCR.version = 0;

function hitSignature() { let s = ""; for (let i = 0; i < N; i++) if (HIT[i]) s += i + ","; return s; }
// ---- several readouts: the timing and the quality gates of a readout, as the run takes them (pipeline._events_of, _measure)
const sharedEvents = () => (SCR.ownFrames ? SCR.shared : SCR.events);
const withShared = (e) => ({ ...e, stimulation: e.stimulation ?? sharedEvents().stimulation, calibration: e.calibration ?? sharedEvents().calibration, margin: sharedEvents().margin });
// the gates for all readouts (Screening) as they hold for one: without the calibration gate when its typical cell does not
// reach it while that of another readout does (the calibration is not one for this sensor; pipeline._calibration_gates)
function sharedGates(cols, others) {
  const g = structuredClone(D.shared.gates), gate = g.baseline_calibration_diff, reaches = (v) => FHScreen.medianOf(v) >= gate[0];
  if (gate && !reaches(cols.calibration_response) && others.some(reaches)) g.baseline_calibration_diff = null;
  return g;
}
// the values of the other readout, with the settings of this page: they decide about the hits as much as those of this one
// (own: the values of this readout); gives the calibration responses of all other readouts
function recomputeOther(p, own) {
  const o = SCR.other, ev = o.ownFrames ? withShared(o.events) : sharedEvents();
  const K2 = FHScreen.smooth(KOTHER, T, N, p.smooth_traces, FHScreen.segmentStarts(ev, p.smooth_mode, POPMED2));
  const m = FHScreen.metrics(K2, T, N, ev, p, null, SCR.excluded), hasCal = m.windows.calibration[1] > m.windows.calibration[0];
  const name = D.partner.name, rest = D.readouts.filter(r => !r.current && r.name !== name).map(r => C[`${r.name}.calibration_response`]);
  if (!o.ownGates) o.gates = sharedGates(m.cols, [own.calibration_response, ...rest]);
  for (const k of D.readout_metrics) if (k in m.cols) C[`${name}.${k}`] = m.cols[k];
  C[`${name}.valid`] = Array.from(FHScreen.hits(m.cols, N, { ...o.gates, criteria: [] }, hasCal).valid);
  return [m.cols.calibration_response, ...rest];
}
function recompute() {
  const p = SCR.params, ev = SCR.ownFrames ? withShared(SCR.events) : SCR.events;
  SCR.version++;
  // the image follows the smoothing (radius, mode, and the stretches it keeps apart)
  SCR.smoothStarts = FHScreen.segmentStarts(ev, p.smooth_mode, POPMED);  // (also for the image: timeNeighbour)
  const smoothKey = JSON.stringify([p.smooth_traces, SCR.smoothStarts]);
  if (recompute.smooth !== undefined && recompute.smooth !== smoothKey) imageChanged();
  recompute.smooth = smoothKey;
  KS = FHScreen.smooth(KR, T, N, p.smooth_traces, SCR.smoothStarts);
  const m = FHScreen.metrics(KS, T, N, ev, p, KA, SCR.excluded);
  Object.assign(C, m.cols);
  const hasCal = m.windows.calibration[1] > m.windows.calibration[0];
  if (SEVERAL) {
    const others = recomputeOther(p, m.cols);
    if (!SCR.ownGates) { Object.assign(p, sharedGates(m.cols, others)); fillGates(); }
  }
  const h = FHScreen.hits(C, N, p, hasCal, SCR.excluded);  // (C: also the values of the other readout)
  C.valid = Array.from(h.valid); SCR.all = h.all; SCR.pass = h.pass; SCR.hasCal = hasCal;
  if (SCR.excluded.size || C.excluded) C.excluded = Array.from({ length: N }, (_, i) => (SCR.excluded.has(i) ? 1 : 0));
  if (!SCR.on) HIT = new Array(N).fill(false);  // no screening: no hits
  else if (SCR.mode === "selection") HIT = Array.from({ length: N }, (_, i) => SCR.manual.has(i) && !SCR.excluded.has(i));
  else if (D.screening.random && screenState() === SCR0) HIT = D.cells.hit.map(Boolean);
  else HIT = Array.from(h.hit, Boolean);
  C.hit = HIT.map(Number);
  if (KA && p.classify_additional_channel && Number.isFinite(p.classification_threshold))
    C.class_additional = Array.from(C.additional_channel_intensity, v => v > p.classification_threshold ? 1 : 0);
  else delete C.class_additional;
  ORDER = FHScreen.order(KR, T, N, m.windows);
  C.response_rank = new Array(N); ORDER.forEach((c, r) => C.response_rank[c] = r);
  EV = { ...ev, baseline: m.windows.baseline, response: m.windows.response, calibration_window: m.windows.calibration, timed_window: m.timed_window };
  SCR.population_baseline = m.population_baseline;
  if (SCR.route) SCR.route.stale = SCR.route.sig !== hitSignature();
  $("tsrc").disabled = !(p.smooth_traces > 0); if (!(p.smooth_traces > 0)) { S.tsrc = "raw"; $("tsrc").value = "raw"; }
  updateChips(); updateScreenUI(); outlinesChanged(); if (S.fillMetric) fillsChanged();
  invalidate(...ON.hits, "tracesHov");
}
let recomputeTimer = null;
function scheduleRecompute(delay = 80) { clearTimeout(recomputeTimer); recomputeTimer = setTimeout(recompute, delay); }

// ---- histogram slider: distribution of a per-cell value with draggable threshold(s)
class HistSlider {
  // o.values(): array; o.mode(): 'gt'|'lt'|'between'|'abs'; o.get(): [a, b]; o.set(a, b); o.log: bool; o.passColor()
  constructor(canvas, o) {
    this.c = canvas; this.o = o; let handle = null;
    canvas.addEventListener("pointerdown", (e) => {
      canvas.setPointerCapture(e.pointerId); const v = this.valueAt(e); if (v === null) return;
      const [a, b] = this.o.get(), mode = this.o.mode();
      handle = mode === "between" && Math.abs(v - b) < Math.abs(v - a) ? 1 : 0; this.drag(v, handle);
    });
    canvas.addEventListener("pointermove", (e) => { if (handle === null) return; const v = this.valueAt(e); if (v !== null) this.drag(v, handle); });
    canvas.addEventListener("pointerup", () => { handle = null; });
  }
  valueAt(e) { const g = this.g; if (!g) return null; const r = this.c.getBoundingClientRect(); const f = (e.clientX - r.left) / r.width, u = g.lo + f * (g.hi - g.lo); return this.o.log ? Math.pow(10, u) : u; }
  drag(v, handle) {
    const [a, b] = this.o.get(), mode = this.o.mode(); v = +v.toPrecision(4);
    if (mode === "abs") v = Math.abs(v);
    handle === 1 ? this.o.set(a, Math.max(v, a)) : this.o.set(mode === "between" ? Math.min(v, b ?? v) : v, b);
  }
  draw() {
    const c = this.c, dpr = window.devicePixelRatio || 1, w = c.clientWidth || 200, h = c.clientHeight || 36;
    c.width = w * dpr; c.height = h * dpr; const x = c.getContext("2d"); x.setTransform(dpr, 0, 0, dpr, 0, 0); x.clearRect(0, 0, w, h);
    const tr = (v) => this.o.log ? Math.log10(v) : v;
    let vals = Array.from(this.o.values()).filter(v => Number.isFinite(v) && (!this.o.log || v > 0)).map(tr).sort((p, q) => p - q);
    if (!vals.length) { this.g = null; x.fillStyle = css("--muted"); x.font = "11px system-ui"; x.fillText("no values", 6, h / 2 + 4); return; }
    const mode = this.o.mode(), [a, b] = this.o.get();
    // axis: 1st-99th percentile of the data (plus a margin), not widened for the markers: a marker that lies outside
    // is drawn at the edge with an arrow, so that the bars stay put while a marker is dragged
    let lo = vals[Math.floor(vals.length * 0.01)], hi = vals[Math.min(vals.length - 1, Math.floor(vals.length * 0.99))];
    const marks = mode === "abs" ? [-a, a] : mode === "between" ? [a, b] : [a];
    if (hi <= lo) hi = lo + 1; const pad = (hi - lo) * 0.04; lo -= pad; hi += pad; this.g = { lo, hi };
    const nb = Math.max(20, Math.min(64, Math.floor(w / 5))), cnt = new Float64Array(nb);
    for (const v of vals) { const k = Math.floor((v - lo) / (hi - lo) * nb); if (k >= 0 && k < nb) cnt[k]++; }
    const mx = Math.max(...cnt) || 1, bw = w / nb, pc = this.o.passColor ? this.o.passColor() : css("--hit"), base = css("--muted");
    const passes = (u) => { const v = this.o.log ? Math.pow(10, u) : u; return mode === "lt" ? v < a : mode === "gt" ? v > a : mode === "between" ? v > a && v < b : Math.abs(v) <= a; };
    for (let k = 0; k < nb; k++) { const ok = passes(lo + (k + 0.5) / nb * (hi - lo)); x.fillStyle = ok ? pc : base; x.globalAlpha = ok ? 0.85 : 0.3; const bh = Math.sqrt(cnt[k] / mx) * (h - 3); x.fillRect(k * bw + 0.5, h - bh, Math.max(1, bw - 1), bh); }
    x.globalAlpha = 1; x.strokeStyle = css("--text"); x.lineWidth = 2;
    for (const t of marks) {
      if (!Number.isFinite(t) || (this.o.log && t <= 0)) continue;
      const px = (tr(t) - lo) / (hi - lo) * w; x.fillStyle = css("--text");
      if (px < 0 || px > w) {  // beyond the axis: an arrow at that edge
        const e = px < 0 ? 1 : w - 1, d = px < 0 ? 1 : -1;
        x.beginPath(); x.moveTo(e, h / 2); x.lineTo(e + d * 8, h / 2 - 6); x.lineTo(e + d * 8, h / 2 + 6); x.closePath(); x.fill();
        continue;
      }
      x.beginPath(); x.moveTo(px, 0); x.lineTo(px, h); x.stroke(); x.fillRect(px - 3, 0, 6, 5);
    }
  }
}

// ---- timeline: population median with windows; drag S and C
const TLP = new Plot([$("tl")], { l: 8, r: 8, t: 14, b: 16 });
let tlDrag = null;
layer("timeline", drawTimeline);
function drawTimeline() {
  TLP.resize(); const k = KS, ids = []; for (let i = 0; i < N; i++) if (!SCR.excluded.has(i)) ids.push(i);
  const st = bandStats(ids, k);
  let lo = Infinity, hi = -Infinity; for (let t = 0; t < T; t++) { if (Number.isFinite(st[1][t])) lo = Math.min(lo, st[1][t]); if (Number.isFinite(st[3][t])) hi = Math.max(hi, st[3][t]); }
  if (!Number.isFinite(lo)) { lo = 0; hi = 1; } const pad = (hi - lo) * 0.15 || 0.1;
  TLP.range(-0.5, T - 0.5, lo - pad, hi + pad);
  const x = TLP.clear(0), ev = EV, X = (f) => TLP.X(f);
  const shade = (w, col, label) => { if (w[1] > w[0]) { x.fillStyle = col; x.fillRect(X(w[0] - 0.5), TLP.m.t, X(w[1] - 0.5) - X(w[0] - 0.5), TLP.ph); if (label) { x.fillStyle = css("--muted"); x.font = "10px system-ui"; x.fillText(label, X(w[0] - 0.5) + 3, TLP.m.t - 3); } } };
  shade(ev.baseline, css("--base-win"), ev.baseline_only ? "baseline (all frames)" : "baseline");
  shade(ev.response, withAlpha(css("--resp-solid"), 0.1), "response");
  if (partWindow(ev)) shade(ev.timed_window, withAlpha(css("--resp-solid"), 0.08), "");
  shade(ev.calibration_window, css("--cal-win"), "calibration");
  x.fillStyle = withAlpha(css("--accent"), 0.2); x.beginPath(); for (let t = 0; t < T; t++) x.lineTo(X(t), TLP.Y(st[3][t])); for (let t = T - 1; t >= 0; t--) x.lineTo(X(t), TLP.Y(st[1][t])); x.fill();
  x.strokeStyle = css("--accent"); x.lineWidth = 2; x.beginPath(); for (let t = 0; t < T; t++) x.lineTo(X(t), TLP.Y(st[2][t])); x.stroke();
  const handle = (f, name, col) => { const px = X(f - 0.5); x.strokeStyle = col; x.lineWidth = 2; x.beginPath(); x.moveTo(px, TLP.m.t); x.lineTo(px, TLP.m.t + TLP.ph); x.stroke(); x.fillStyle = col; x.beginPath(); x.roundRect(px - 9, TLP.m.t + TLP.ph - 2, 18, 16, 4); x.fill(); x.fillStyle = "#fff"; x.font = "bold 11px system-ui"; x.textAlign = "center"; x.fillText(name, px, TLP.m.t + TLP.ph + 10); x.textAlign = "start"; };
  if (!SCR.events.baseline_only) { if (SCR.events.stimulation !== null) handle(SCR.events.stimulation, "S", css("--resp-solid")); if (SCR.events.calibration !== null) handle(SCR.events.calibration, "C", css("--cal-solid")); }
  const fx = X(S.frame); x.strokeStyle = withAlpha(css("--text"), 0.5); x.lineWidth = 1; x.setLineDash([2, 3]); x.beginPath(); x.moveTo(fx, TLP.m.t); x.lineTo(fx, TLP.m.t + TLP.ph); x.stroke(); x.setLineDash([]);
}
function initTimeline() {
  const c = $("tl");
  const frameAt = (e) => { const [px] = localXY(e, c); return Math.round(TLP.iX(px) + 0.5); };
  c.addEventListener("pointerdown", (e) => {
    const f = frameAt(e), ev = SCR.events; c.setPointerCapture(e.pointerId);
    const ds = ev.stimulation !== null ? Math.abs(f - ev.stimulation) : Infinity, dc = ev.calibration !== null ? Math.abs(f - ev.calibration) : Infinity;
    tlDrag = Math.min(ds, dc) <= 2 ? (ds <= dc ? "stimulation" : "calibration") : null;
    if (!tlDrag) setFrame(f);
  });
  c.addEventListener("pointermove", (e) => {
    const f = Math.max(1, Math.min(T - 1, frameAt(e))), ev = SCR.events;
    if (!tlDrag) { const near = [ev.stimulation, ev.calibration].some(v => v !== null && Math.abs(f - v) <= 2); c.style.cursor = near ? "ew-resize" : "pointer"; return; }
    if (ev[tlDrag] === f) return;
    if (tlDrag === "stimulation" && ev.calibration !== null && f >= ev.calibration) return;
    if (tlDrag === "calibration" && ev.stimulation !== null && f <= ev.stimulation) return;
    ev[tlDrag] = f; ev.detected = false; touchTiming(); fillEventInputs(); scheduleRecompute(30);
  });
  c.addEventListener("pointerup", () => { tlDrag = null; });
}

// ---- panel
const sliders = [];
function seg(el, value, onChange) {  // segmented buttons: <div class="seg"><button data-v=...>
  const set = (v) => el.querySelectorAll("button").forEach(b => b.classList.toggle("on", b.dataset.v === String(v)));
  set(value); el.querySelectorAll("button").forEach(b => b.onclick = () => { set(b.dataset.v); onChange(b.dataset.v); });
  return set;
}
function numOrNull(el) { const v = parseFloat(el.value); return Number.isFinite(v) ? v : null; }
function touchTiming() { eventsTouched = true; if (!SCR.ownFrames) SCR.sharedTouched = true; }
function fillEventInputs() { const e = SCR.events; $("evown").checked = SCR.ownFrames; $("evb").disabled = $("evm").disabled = SCR.ownFrames; $("evs").value = e.stimulation ?? ""; $("evc").value = e.calibration ?? ""; $("evm").value = e.margin; $("evb").checked = e.baseline_only; }
let setWinMode = null, setAnchor = null, setSrc = null;
function showSmoothing() {
  const v = SCR.params.smooth_traces, t = v ? `± ${v}` : "off";
  $("sm").value = v; $("smv").textContent = t;
  $("smm").checked = SCR.params.smooth_mode === "segments"; $("smm").disabled = !(v > 0);
}
function fillGates() {
  const p = SCR.params, seed = gateSeed();
  $("g1").checked = !!p.baseline_calibration_diff; [$("g1a").value, $("g1b").value] = p.baseline_calibration_diff || seed.g1;
  $("g2").checked = p.max_baseline_deviation !== null && p.max_baseline_deviation !== undefined; $("g2v").value = p.max_baseline_deviation ?? seed.g2;
}
function fillParams() {
  const p = SCR.params;
  fillEventInputs();
  const full = !(p.response_window > 0);  // empty (or -1 in older runs): the whole response
  if (full) p.response_window = null;
  setWinMode(full ? "full" : "n"); $("rw").value = full ? 3 : p.response_window; $("rwopts").hidden = full;
  setAnchor(p.response_window_anchor); $("rm").value = p.response_window_margin;
  showSmoothing();
  $("rf").value = p.rise_time_fraction; $("rfv").textContent = `${Math.round(p.rise_time_fraction * 100)} %`;
  document.querySelectorAll(".gunit").forEach(e => { e.textContent = D.is_lifetime ? "ns" : ""; });
  fillGates();
  $("am").value = p.additional_channel_metric; $("cls").checked = p.classify_additional_channel; $("clt").value = p.classification_threshold ?? "";
  const sb = $("sortby"); if (!sb.options.length) { sb.add(new Option("(cell order)", "")); METRIC_KEYS.forEach(k => sb.add(critOpt(k))); }
  sb.value = p.sort_by || ""; $("sortdir").value = p.sort_descending ? "1" : "0"; $("chunk").value = p.max_hits_per_rgn; $("optpath").checked = p.optimize_path;
  setSrc(SCR.mode);
  renderCriteria();
}
function initScreening() {
  const p = SCR.params, e = SCR.events, body = $("scrbody");
  body.classList.add("closed"); $("scrtoggle").textContent = "▸";  // folded until it is opened (or screening is switched on)
  // screening for hits on or off; off: no hits anywhere (the timing and the quality gates still apply)
  const setOn = setScreenOn = () => { $("scron").checked = SCR.on; body.classList.toggle("noscreen", !SCR.on);
    ["hitstsv", "route"].forEach(id => { $(id).disabled = !SCR.on; }); $("hitsrgn").disabled = !SCR.on || !HAS_ABS; };
  $("scron").onchange = () => { SCR.on = $("scron").checked; if (SCR.on && body.classList.contains("closed")) $("scrtoggle").click(); setOn(); recompute(); };
  setOn();
  $("scrtoggle").onclick = () => { body.classList.toggle("closed"); $("scrtoggle").textContent = body.classList.contains("closed") ? "▸" : "▾"; updateScreenUI(); };
  setWinMode = seg($("winmode"), "full", (v) => { $("rwopts").hidden = v === "full"; p.response_window = v === "full" ? null : Math.max(1, numOrNull($("rw")) ?? 3); scheduleRecompute(); });
  setAnchor = seg($("anchor"), p.response_window_anchor, (v) => { p.response_window_anchor = v; scheduleRecompute(); });
  // hits by hand start from the hits there are (those of the criteria), not from nothing
  setSrc = seg($("hitsrc"), SCR.mode, (v) => { if (v === "selection" && SCR.mode !== "selection" && !SCR.manual.size) SCR.manual = currentHits(); SCR.mode = v; $("manmsg").textContent = ""; renderCriteria(); recompute(); });
  const readEvents = () => { e.stimulation = numOrNull($("evs")); e.calibration = numOrNull($("evc")); e.margin = numOrNull($("evm")) ?? 1; e.baseline_only = $("evb").checked; e.detected = false; touchTiming(); scheduleRecompute(); };
  ["evs", "evc", "evm"].forEach(id => $(id).oninput = readEvents); $("evb").onchange = readEvents;
  $("evauto").onclick = () => { resetTiming(); fillEventInputs(); recompute(); };
  if (SEVERAL) {
    $("evownL").hidden = false; document.querySelectorAll(".thisreadout").forEach(el => { el.textContent = READOUT; });
    const start = { events: structuredClone(SCR.shared), touched: SCR.sharedTouched };  // (as this page was opened)
    // frames of its own: from the shared ones on; without: the frames on this page are those of all readouts
    $("evown").onchange = () => {
      SCR.ownFrames = $("evown").checked; eventsTouched = true;
      if (SCR.ownFrames) { SCR.shared = structuredClone(start.events); SCR.sharedTouched = start.touched; if (e.baseline_only) Object.assign(e, SCR.shared); }
      else SCR.sharedTouched = true;
      fillEventInputs(); recompute();
    };
    $("gshared").onclick = () => { SCR.ownGates = false; recompute(); };
  }
  $("rw").oninput = () => { if (p.response_window > 0) { p.response_window = Math.max(1, numOrNull($("rw")) ?? 3); scheduleRecompute(); } };
  $("rm").oninput = () => { p.response_window_margin = Math.max(0, numOrNull($("rm")) ?? 0); scheduleRecompute(); };
  // time smoothing: under the traces (the values of the cells use it too)
  $("smm").onchange = () => { p.smooth_mode = $("smm").checked ? "segments" : "box"; showSmoothing(); scheduleRecompute(); };
  $("sm").oninput = () => { p.smooth_traces = +$("sm").value; showSmoothing(); if (p.smooth_traces > 0) { S.tsrc = "smoothed"; $("tsrc").value = "smoothed"; } scheduleRecompute(); };
  $("rf").oninput = () => { p.rise_time_fraction = +$("rf").value; $("rfv").textContent = `${Math.round(p.rise_time_fraction * 100)} %`; scheduleRecompute(); };
  const readGates = () => {
    const seed = gateSeed();
    SCR.ownGates = SEVERAL; readClasses();  // (a gate set here is one of this readout)
    p.baseline_calibration_diff = $("g1").checked ? [numOrNull($("g1a")) ?? seed.g1[0], numOrNull($("g1b")) ?? seed.g1[1]] : null;
    p.max_baseline_deviation = $("g2").checked ? Math.abs(numOrNull($("g2v")) ?? seed.g2) : null;
    scheduleRecompute();
  };
  const readClasses = () => {
    p.additional_channel_metric = $("am").value; p.classify_additional_channel = $("cls").checked; p.classification_threshold = numOrNull($("clt"));
    scheduleRecompute();
  };
  ["g1a", "g1b", "g2v"].forEach(id => $(id).oninput = readGates); ["g1", "g2"].forEach(id => $(id).onchange = readGates);
  $("clt").oninput = readClasses; ["am", "cls"].forEach(id => $(id).onchange = readClasses);
  $("clotsu").onclick = () => { const t = FHScreen.otsuLog10(kept(C.additional_channel_intensity)); if (Number.isFinite(t)) { $("clt").value = +t.toPrecision(4); $("cls").checked = true; readClasses(); } };
  if (!KA) $("gate3").style.display = "none";
  sliders.push(new HistSlider($("g1h"), { values: () => kept(C.calibration_response), mode: () => "between", get: () => p.baseline_calibration_diff || [+$("g1a").value, +$("g1b").value],
    set: (a, b) => { $("g1a").value = a; $("g1b").value = b; $("g1").checked = true; readGates(); }, passColor: () => css("--ok") }));
  sliders.push(new HistSlider($("g2h"), { values: () => kept(C.baseline_offset_from_population), mode: () => "abs", get: () => [p.max_baseline_deviation ?? +$("g2v").value],
    set: (a) => { $("g2v").value = a; $("g2").checked = true; readGates(); }, passColor: () => css("--ok") }));
  if (KA) sliders.push(new HistSlider($("clh"), { values: () => kept(C.additional_channel_intensity), mode: () => "gt", get log() { return S.cllog; }, get: () => [p.classification_threshold ?? NaN],
    set: (a) => { $("clt").value = +a.toPrecision(4); $("cls").checked = true; readClasses(); }, passColor: () => css("--accent") }));
  $("cllog").checked = S.cllog; $("cllog").onchange = () => { S.cllog = $("cllog").checked; updateScreenUI(); };
  $("addcrit").onclick = () => {
    const metric = METRIC_KEYS.includes("peak_response") ? "peak_response" : METRIC_KEYS[0], s = finiteSorted(metric);
    p.criteria.push({ metric, op: ">", value: s.length ? +s[Math.floor(s.length / 2)].toPrecision(3) : 0, value2: null, logic: p.criteria.length ? "AND" : "OR" });
    renderCriteria(); recompute();
  };
  // the selection becomes hits (or stops being hits), from the hits of the criteria when hits were not chosen by hand yet.
  // The selection is cleared afterwards: it is drawn over the hits, so the new hits would not show while selected.
  const byHand = (change) => {
    if (!S.sel.size) { $("manmsg").textContent = "Select cells first: Shift+drag in the image or the scatter plot, or click them"; return; }
    const before = SCR.mode === "selection" ? SCR.manual.size : HIT.filter(Boolean).length;
    if (SCR.mode !== "selection") { SCR.manual = currentHits(); SCR.mode = "selection"; setSrc("selection"); renderCriteria(); }
    change(); selectMany([], false); recompute();
    $("manmsg").textContent = `hits ${before} → ${SCR.manual.size}`;
  };
  $("usesel").onclick = () => byHand(() => { SCR.manual = new Set(S.sel); });
  $("addsel").onclick = () => byHand(() => S.sel.forEach(i => SCR.manual.add(i)));
  $("remsel").onclick = () => byHand(() => S.sel.forEach(i => SCR.manual.delete(i)));
  $("clearmanual").onclick = () => { const n = SCR.manual.size; SCR.manual.clear(); recompute(); $("manmsg").textContent = `hits ${n} → 0`; };
  $("scrreset").onclick = async () => {  // back to the results: the settings and the excluded cells
    if (!await fhConfirm(`Undo ${unsavedChanges().length === 1 ? "this change" : "these changes"}?${changesText()}\n\nThe page then shows the saved results again.`, { ok: "Undo changes" })) return;
    restoreAll(); showScreening(); };
  const restoreAll = () => {
    SAVE_MSG = ""; const o = JSON.parse(SCR0); SCR.excluded = new Set(EXCLUDED0 ? EXCLUDED0.split(",").map(Number) : []); Object.assign(e, o.events); Object.assign(p, o.params); SCR.mode = o.mode; SCR.on = o.on; SCR.manual = new Set(MANUAL0 ? MANUAL0.split(",").map(Number) : []); resetTiming(); Object.assign(SCR, { ownGates: o.ownGates, other: o.other }); };
  // the fields of the panels after an undo: they show the settings as they now are
  const showScreening = () => { excludedUI(); setSrc(SCR.mode); renderCriteria(); $("manmsg").textContent = ""; setScreenOn(); fillParams(); recompute(); };
  // the ↺ of one line in the list of changes: that change only
  $("savepop").onclick = (ev) => {
    const b = ev.target.closest("[data-undo]"), c = b && changeList().find(x => x.text === b.dataset.undo); if (!c) return;
    c.undo(); SAVE_MSG = "";
    // a timing that is again that of the results counts as not touched (Save to results then leaves the frames as they were)
    const o = JSON.parse(SCR0), same = (x, y) => ["stimulation", "calibration", "baseline_only", "margin"].every(k => x[k] === y[k]);
    if (SCR.ownFrames === o.ownFrames && same(e, o.events)) { Object.assign(e, o.events); eventsTouched = false; }
    if (SEVERAL && same(sharedEvents(), o.ownFrames ? o.shared : o.events)) { SCR.sharedTouched = false; if (o.ownFrames === SCR.ownFrames) SCR.shared = o.shared; }
    if (SEVERAL && SCR.other.ownFrames && o.other.ownFrames && same(SCR.other.events, o.other.events)) Object.assign(SCR.other, { events: o.other.events, touched: false });
    if (!changeList().length) restoreAll();  // (the last one: exactly as the page was opened)
    showScreening();
  };
  const readOut = () => { p.sort_by = $("sortby").value || null; p.sort_descending = $("sortdir").value === "1"; p.max_hits_per_rgn = Math.max(1, numOrNull($("chunk")) ?? 1000); p.optimize_path = $("optpath").checked;
    if (SCR.route) { SCR.route.stale = true; clearTimeout(readOut.t); readOut.t = setTimeout(() => computeRoute(false), 500); }  // a new route right away
    updateScreenUI(); invalidate("viewerHov"); };
  ["sortby", "sortdir", "optpath"].forEach(id => $(id).onchange = readOut); $("chunk").oninput = readOut;
  $("route").onclick = () => computeRoute(); $("vroute2").checked = S.showRoute;
  $("vroute2").onchange = () => { S.showRoute = $("vroute2").checked; $("vroute").checked = S.showRoute; invalidate("viewerHov"); };
  $("scrtoml").onclick = exportTOML;
  $("savebar").hidden = false; $("savebar").onmouseenter = $("savebar").onfocusin = () => $("savepop").classList.toggle("atleft", $("savebar").getBoundingClientRect().right < 440);
  if (window.FH_GUI) { for (const [id, scope] of [["scrapply", "all"], ["scrapplyimg", "image"]]) { $(id).hidden = false; $(id).onclick = () => applyTo(scope); } }
  $("hitstsv").onclick = exportHitsTSV; $("hitsrgn").onclick = exportHitsRGN; $("hitsrgn").disabled = !HAS_ABS || !SCR.on;
  initTimeline(); fillParams();
  new ResizeObserver(() => updateScreenUI()).observe(body);
}
const EVENTS0 = JSON.stringify(D.screen.events), OWN_FRAMES0 = JSON.parse(SCR0).ownFrames;
const timingChanged = () => JSON.stringify(SCR.events) !== EVENTS0 || SCR.ownFrames !== OWN_FRAMES0;
function resetTiming() {  // the frames of the run
  Object.assign(SCR.events, structuredClone(D.screen.events)); eventsTouched = false; SCR.sharedTouched = false;
  if (SEVERAL) { const o = JSON.parse(SCR0); SCR.ownFrames = o.ownFrames; SCR.shared = o.shared; }
}
function finiteSorted(metric) { const a = []; for (const v of kept(C[metric])) if (v !== null && Number.isFinite(v)) a.push(v); return a.sort((x, y) => x - y); }

function renderCriteria() {
  const box = $("crits"), p = SCR.params; box.innerHTML = "";
  box.classList.toggle("disabled", SCR.mode === "selection");
  $("manlabel").textContent = SCR.mode === "selection" ? "Hits chosen by hand:" : "Change these hits by hand:";
  $("mancount").style.display = $("clearmanual").style.display = SCR.mode === "selection" ? "" : "none";
  p.criteria.forEach((c, k) => {
    if (FHScreen.isGate(c)) { box.appendChild(gateRow(c, k)); return; }
    const row = document.createElement("div"); row.className = "crit";
    row.innerHTML = `<button class="pill ${c.logic.toLowerCase()}" title="Click to switch. AND: every hit must pass this criterion. OR: a hit must pass at least one of the OR criteria">${c.logic}</button>
      <select class="m"></select>
      <div class="seg op"><button data-v="&lt;" title="Hit when the value is lower than the threshold">&lt;</button><button data-v="&gt;" title="Hit when the value is higher than the threshold">&gt;</button><button data-v="between" title="Hit when the value lies between the two values">↔</button></div>
      <span class="vals"><input class="v" type="number" step="any" title="Threshold, in the unit of the metric (e.g. ns); or drag in the histogram"><input class="v2" type="number" step="any" title="Upper limit of the range"></span>
      <canvas class="hs" title="Histogram of this value over all cells; drag to set the threshold"></canvas><span class="n" title="Number of cells that pass this criterion"></span><button class="x" title="Remove this criterion">✕</button>`;
    const ms = row.querySelector(".m"); CRIT_KEYS.forEach(m => ms.add(critOpt(m))); ms.value = c.metric; ms.title = tipOf(c.metric);
    const v1 = row.querySelector(".v"), v2 = row.querySelector(".v2");
    const showV2 = () => { v2.style.display = c.op === "between" ? "" : "none"; };
    v1.value = c.value; v2.value = c.value2 ?? ""; showV2();
    const changed = () => { c.value = numOrNull(v1) ?? 0; c.value2 = c.op === "between" ? (numOrNull(v2) ?? c.value) : null; showV2(); scheduleRecompute(40); };
    row.querySelector(".pill").onclick = (ev) => { c.logic = c.logic === "AND" ? "OR" : "AND"; ev.target.textContent = c.logic; ev.target.className = `pill ${c.logic.toLowerCase()}`; recompute(); };
    seg(row.querySelector(".op"), c.op, (v) => { c.op = v; if (v === "between" && c.value2 === null) { const s = finiteSorted(c.metric); v2.value = s.length ? +s[Math.floor(s.length * 0.9)].toPrecision(3) : c.value; } changed(); });
    ms.onchange = () => { c.metric = ms.value; ms.title = tipOf(c.metric); const s = finiteSorted(c.metric); if (s.length) { v1.value = +s[Math.floor(s.length / 2)].toPrecision(3); v2.value = +s[Math.floor(s.length * 0.9)].toPrecision(3); } changed(); };
    v1.oninput = changed; v2.oninput = changed;
    row.querySelector(".x").onclick = () => { p.criteria.splice(k, 1); renderCriteria(); recompute(); };
    row._slider = new HistSlider(row.querySelector(".hs"), { values: () => kept(C[c.metric]), mode: () => c.op === ">" ? "gt" : c.op === "<" ? "lt" : "between", get: () => [c.value, c.value2],
      set: (a, b) => { v1.value = a; if (b !== undefined && b !== null) v2.value = b; changed(); } });
    row._k = k; box.appendChild(row);
  });
  updateScreenUI();
}
// a gate (drawn in the scatter plot): inside / outside, its two metrics, and a button that shows it there
function gateRow(c, k) {
  const row = document.createElement("div"); row.className = "crit gate";
  row.innerHTML = `<button class="pill ${c.logic.toLowerCase()}" title="Click to switch. AND: every hit must pass this criterion. OR: a hit must pass at least one of the OR criteria">${c.logic}</button>
    <span class="gname" title="A region drawn in the scatter plot: cells whose two values lie inside (or outside) it pass">gate: ${esc(critName(c.metric2))} vs ${esc(critName(c.metric))}</span>
    <div class="seg op"><button data-v="inside" title="Hit when the cell lies inside the gate">inside</button><button data-v="outside" title="Hit when the cell lies outside the gate">outside</button></div>
    <span class="muted gpts">${c.polygon.length} points${c.log_x || c.log_y ? ` · drawn on log ${[c.log_x ? "x" : "", c.log_y ? "y" : ""].filter(Boolean).join(" and ")}` : ""}</span>
    <button class="small gshow" title="Show this gate in the scatter plot (sets its axes). To change it, remove it and draw a new one.">show in scatter</button>
    <span class="n" title="Number of cells that pass this criterion"></span><button class="x" title="Remove this gate">✕</button>`;
  row.querySelector(".pill").onclick = (ev) => { c.logic = c.logic === "AND" ? "OR" : "AND"; ev.target.textContent = c.logic; ev.target.className = `pill ${c.logic.toLowerCase()}`; recompute(); };
  seg(row.querySelector(".op"), c.op, (v) => { c.op = v; recompute(); invalidate("scatter"); });
  row.querySelector(".gshow").onclick = () => showGate(c);
  row.querySelector(".x").onclick = () => { SCR.params.criteria.splice(k, 1); renderCriteria(); recompute(); invalidate("scatter"); };
  row._k = k; return row;
}
// the save button in the top bar: filled, with a note, while there are changes that are not in the results. SAVE_MSG: what
// a running save says. (A page opened without the FAST-HIPPOS window cannot save: it has the note and Undo changes only)
let SAVE_MSG = "";
function saveUI(msg) {
  if (msg !== undefined) SAVE_MSG = msg;
  const changed = screeningModified();
  const list = changed ? unsavedChanges() : [], what = window.FH_GUI ? "Save to results redoes the hit list, .rgn files and dashboard with the settings of this page (seconds)."
    : "To save them, open this dashboard from the FAST-HIPPOS window.";
  $("savebar").classList.toggle("changed", changed); $("applymsg").hidden = !changed && !SAVE_MSG; $("scrreset").hidden = !changed;
  $("applymsg").textContent = SAVE_MSG || (list.length > 1 ? `${list.length} unsaved changes` : "unsaved changes"); $("applymsg").title = SAVE_MSG;
  $("scrapply").title = changed ? "" : what;  // (with changes, the list below the button says it)
  const line = (l) => `<li><span>${esc(l)}</span><button type="button" class="small" data-undo="${esc(l)}" title="Undo only this change" aria-label="Undo: ${esc(l)}">↺</button></li>`;
  $("savepop").innerHTML = changed ? `<b>Not in the results yet</b><ul>${list.map(line).join("")}</ul><span class="muted">${what}</span>` : "";
}
function updateScreenUI() {
  if (typeof tcolChoices === "function") tcolChoices();
  const nh = nHits(), nv = SCR.all.reduce((s, v) => s + v, 0), nc = N - SCR.excluded.size, p = SCR.params, sum = (a) => kept(a).reduce((s, v) => s + v, 0);
  $("evauto").hidden = !timingChanged();
  // with an optimized route the sort order only decides which hits go into which .rgn file: with one file it changes nothing
  const sortIdle = p.optimize_path && nh <= (p.max_hits_per_rgn || Infinity), sortRow = $("sortby").closest(".row");
  sortRow.classList.toggle("idle", sortIdle);
  sortRow.title = sortIdle ? `All ${nh} hits fit in one .rgn file and the route is optimized, so the sort order does not change the route ` +
    "(it only orders Hits \u2192 TSV). It decides which hits go into which file when there are more hits than fit in one file; " +
    "switch off 'optimize path' to visit the hits in this order." : "Which hits come first: they fill the .rgn files in this order";
  // funnel: cells -> pass gates -> hits
  const bar = (n, cls, label) => `<span class="fbar ${cls}" style="width:${Math.max(2, 100 * n / Math.max(1, nc))}%"></span><span class="flab">${label}</span>`;
  $("funnel").title = `All cells → valid cells (pass the quality gates${SEVERAL ? " of every readout" : ""}) → hits (valid cells that meet the criteria)`;
  if (SEVERAL) {
    const n = (k) => kept(C[k]).reduce((s, v) => s + (+v > 0 ? 1 : 0), 0);
    $("gnote").hidden = false; $("gshared").hidden = !SCR.ownGates;
    $("gnotetext").textContent = `These are the gates of ${READOUT} (${n("valid")} cells pass${SCR.ownGates ? "" : "; set for all readouts"}). ${D.partner.name} has its own, on its page (${n(D.partner.name + ".valid")} pass).`
      + (!SCR.ownGates && D.shared.gates.baseline_calibration_diff && !p.baseline_calibration_diff ? ` ${READOUT} does not respond to the calibration, so the calibration gate is off for it.` : "");
  }
  $("funnel").innerHTML = `<span class="frow">${bar(nc, "f0", `${nc} cells`)}</span><span class="frow">${bar(nv, "f1", `${nv} valid`)}</span><span class="frow">${bar(nh, "f2", `<b>${nh}</b> hits`)}</span>`;
  saveUI();
  $("g1n").textContent = p.baseline_calibration_diff && SCR.hasCal ? `${countFail(i => !(C.calibration_response[i] >= p.baseline_calibration_diff[0] && C.calibration_response[i] <= p.baseline_calibration_diff[1]))} fail` : (p.baseline_calibration_diff ? "no calibration" : "off");
  $("g2n").textContent = p.max_baseline_deviation !== null && p.max_baseline_deviation !== undefined ? `${countFail(i => !(Math.abs(C.baseline_offset_from_population[i]) <= p.max_baseline_deviation))} fail` : "off";
  if (KA) $("cln").textContent = C.class_additional ? `${sum(C.class_additional)} positive` : "off";
  $("mancount").textContent = `${[...SCR.manual].filter(i => !SCR.excluded.has(i)).length} cells`; $("usesel").textContent = `Use selection (${S.sel.size})`;
  [...$("crits").children].forEach(row => { const pass = SCR.pass[row._k]; row.querySelector(".n").textContent = pass ? `${sum(pass)} pass` : "—"; });
  const r = SCR.route;
  $("routeinfo").textContent = SCR.routeBusy ? "computing…" : r ? `${r.chunks.length} chunk${r.chunks.length > 1 ? "s" : ""} · ${r.n} positions · ${(r.length * 1e3).toFixed(1)} ${r.unit}` + (r.stale ? " · outdated" : r.fromRun ? " · from the run" : "") : (nh ? "not computed" : "no hits");
  invalidate("timeline");  // (its own panel, also when Screening is folded)
  if ($("scrbody").classList.contains("closed")) return;
  sliders.forEach(s => s.draw()); [...$("crits").children].forEach(row => row._slider && row._slider.draw());
}
function currentHits() { const s = new Set(); HIT.forEach((h, i) => { if (h) s.add(i); }); return s; }
function countFail(fn) { let n = 0; for (let i = 0; i < N; i++) if (!SCR.excluded.has(i) && fn(i)) n++; return n; }
layer("screenSel", () => { $("usesel").textContent = `Use selection (${S.sel.size})`; });

// ---- route (only when asked: it is the last step, after the hits are final)
function sortedHits() {
  const p = SCR.params, ids = HIT.map((h, i) => h ? i : -1).filter(i => i >= 0);
  if (p.sort_by && p.sort_by in C) { const k = p.sort_by, dir = p.sort_descending ? -1 : 1; ids.sort((a, b) => { const va = C[k][a], vb = C[k][b]; const na = va === null || Number.isNaN(va), nb = vb === null || Number.isNaN(vb); if (na || nb) return na - nb; return (va - vb) * dir; }); }
  return ids;
}
// the shared route optimizer (screening.js), paused every 40 ms so that the page stays responsive
async function optimizeAsync(pts, maxMs, start) {
  const g = FHScreen.routeSteps(pts, maxMs, start); let r, t = performance.now();
  while (!(r = g.next()).done) if (performance.now() - t > 40) { await new Promise(res => setTimeout(res)); t = performance.now(); }
  return r.value;
}
function routeLength(chunks) {
  const useAbs = HAS_ABS && chunks.every(ch => ch.every(i => C["stage_x_(m)"][i] !== null));
  const pt = (i) => useAbs ? [C["stage_x_(m)"][i], C["stage_y_(m)"][i]] : [POSX[i], POSY[i]];
  let length = 0;
  for (const ch of chunks) for (let j = 1; j < ch.length; j++) { const [x0, y0] = pt(ch[j - 1]), [x1, y1] = pt(ch[j]); length += Math.hypot(x1 - x0, y1 - y0); }
  return useAbs ? length : length * D.pixel_size * 1e-6;
}
// the route of the run's .rgn files (only this image's hits of each chunk); outdated as soon as the hits change
function routeFromRun() {
  if (!D.route) return;
  const chunks = D.route.filter(ch => ch.length);
  SCR.route = { chunks, sig: hitSignature(), n: chunks.reduce((s, ch) => s + ch.length, 0), length: routeLength(chunks), unit: "mm", stale: false, fromRun: true };
  updateScreenUI();
}
// show: switch the route on in the image (the button); an automatic recompute leaves that as it is
async function computeRoute(show = true) {
  if (SCR.routeBusy) { SCR.routeAgain = true; return SCR.route; }  // settings changed meanwhile: once more afterwards
  const ids = sortedHits(); if (!ids.length) { SCR.route = null; updateScreenUI(); return null; }
  SCR.routeBusy = true; updateScreenUI();
  const p = SCR.params, size = p.max_hits_per_rgn || ids.length, chunks = [];
  const useAbs = HAS_ABS && ids.every(i => C["stage_x_(m)"][i] !== null);
  const pt = (i) => useAbs ? [C["stage_x_(m)"][i], C["stage_y_(m)"][i]] : [POSX[i], POSY[i]];
  let length = 0;
  // chained as in the run: the first route starts near the first tile of the scan, every next one near the end of the previous one
  let start = useAbs && D.route_start ? D.route_start : null;
  for (let a = 0; a < ids.length; a += size) {
    let chunk = ids.slice(a, a + size);
    if (p.optimize_path && chunk.length > 2) { const o = await optimizeAsync(chunk.map(pt), 5000, start); chunk = o.map(k => chunk[k]); start = pt(chunk[chunk.length - 1]); }
    for (let j = 1; j < chunk.length; j++) { const [x0, y0] = pt(chunk[j - 1]), [x1, y1] = pt(chunk[j]); length += Math.hypot(x1 - x0, y1 - y0); }
    chunks.push(chunk);
  }
  SCR.route = { chunks, sig: hitSignature(), n: ids.length, length: useAbs ? length : length * D.pixel_size * 1e-6, unit: "mm", stale: false, fromRun: false };
  SCR.routeBusy = false;
  if (show) { S.showRoute = true; $("vroute").checked = $("vroute2").checked = true; }
  if (SCR.routeAgain) { SCR.routeAgain = false; setTimeout(() => computeRoute(show)); }
  updateScreenUI(); invalidate("viewerHov");
  return SCR.route;
}
// ---- excluding cells by hand: the selected cells leave all plots, tables and outlines. The button "3 excluded" next to
// the table lists them (Rows: excluded), outlined in the image; Include takes them back, Reset excluded all of them. Save to results keeps it
let rowsBefore = "all";  // what the table showed before the list was opened
function setRows(v) {
  if (v === "excl" && S.rows !== "excl") rowsBefore = S.rows;
  S.rows = v; $("rows").value = v; $("tbl").scrollTop = 0;
  if ([...S.sel].some(gone)) selectMany([...S.sel], false);  // (the excluded ones leave the selection with the list)
  if (gone(S.hover)) setHover(-1);
  excludedUI(); outlinesChanged(); if (S.fillMetric) fillsChanged(); invalidate("table");
}
function excludedUI() {
  const n = SCR.excluded.size, sel = [...S.sel], open = S.rows === "excl", b = $("exclview");
  if (!n && open) { setRows(rowsBefore); return; }  // (the last one is back)
  b.hidden = !n; b.textContent = open ? "← Back to the cells" : `${n} excluded`; b.classList.toggle("on", open);
  b.title = open ? "Close the list of excluded cells" : "List the excluded cells, and outline them in the image, to look at them or take them back";
  [...$("rows").options].find(o => o.value === "excl").disabled = !n;
  $("exclsel").hidden = open; $("exclsel").disabled = !sel.some(i => !SCR.excluded.has(i));
  $("inclsel").hidden = !open; $("inclall").hidden = !n; $("inclsel").disabled = !sel.some(i => SCR.excluded.has(i));
}
function initExclude() {
  const changed = () => { setHover(-1); selectMany([...S.sel], false); excludedUI(); recompute(); };
  $("exclview").onclick = () => setRows(S.rows === "excl" ? rowsBefore : "excl");
  $("exclsel").onclick = () => { for (const i of S.sel) SCR.excluded.add(i); changed(); };
  $("inclsel").onclick = () => { for (const i of S.sel) SCR.excluded.delete(i); changed(); };
  $("inclall").onclick = async () => {
    const n = SCR.excluded.size;
    if (!await fhConfirm(`Take ${n === 1 ? "the excluded cell" : `all ${n} excluded cells`} back into the analysis?`
      + (EXCLUDED0 ? "\n\nThe saved results only change after Save to results (top of the page)." : ""), { ok: "Reset excluded" })) return;
    SCR.excluded.clear(); changed();
  };
  excludedUI();
}
