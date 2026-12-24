// ---------------------------------------------------------------- data and shared state
const D = JSON.parse(document.getElementById("fh-data").textContent);
useNames(D.names);  // readable names of the cell values (pages of before 0.1.0b3: the keys)
const N = D.n_cells, T = D.n_frames, FI = D.frame_interval;
const C = D.cells;

const KR = b64f32(D.kymo), KA = b64f32(D.additional), KOTHER = D.partner ? b64f32(D.partner.kymo) : null;  // KOTHER: the other FLIM readout
// Several FLIM readouts of one image: each has a page like this one, with its own values; they share the cells, the
// timing (unless a readout has frames of its own) and the hits. In the settings and tables a value of a readout is
// '<readout>.<value>'; on its own page the prefix is left out.
const SEVERAL = !!D.shared, READOUT = D.readout ? D.readout.name : "", OWN_VALUES_OF = new Set(D.readout_metrics || []);
const ownKey = (k) => (READOUT && k && k.startsWith(READOUT + ".") ? k.slice(READOUT.length + 1) : k);
const fullKey = (k) => (SEVERAL && OWN_VALUES_OF.has(k) ? `${READOUT}.${k}` : k);
const FILE_NAME = SEVERAL ? `${D.image}_${READOUT}` : D.name, IMAGE_NAME = D.image || D.name;
for (const k of Object.keys(C)) if (k.includes(".")) C[k] = C[k].map(v => v === null ? NaN : v);  // metrics of another readout: no value never passes
const LUTS = {}; for (const [k, v] of Object.entries(D.luts)) LUTS[k] = b64bytes(v);
Object.keys(C).filter(k => k.startsWith("pass_")).forEach(k => delete C[k]);  // recomputed live
const HAS_ABS = (C["stage_x_(m)"] || []).some(v => v !== null);
const POSX = Float64Array.from(C["position_x_(px)"], v => v ?? NaN), POSY = Float64Array.from(C["position_y_(px)"], v => v ?? NaN);

// screening state (recomputed in the browser by FHScreen = templates/screening.js, identical to Python)
const SCR = {
  events: structuredClone(D.screen.events), params: structuredClone(D.screen.params),
  // hits chosen by hand in the run: the page starts with those, not with the hits of the criteria
  mode: D.screening.manual ? "selection" : "criteria", manual: new Set(D.screening.manual ? C.hit.flatMap((h, i) => (h ? [i] : [])) : []),
  all: C.valid || [],  // the cells that are valid in every readout (recompute)
  pass: {}, route: null, routeBusy: false,
  on: !!D.screening.enabled,  // screening for hits: off = no hits at all (switched on in the pane: try criteria)
};
// several readouts: whether this one has frames / quality gates of its own, and the same of the other one (its values are
// computed here too: the hits depend on them). shared: the timing of the readouts, while this one has its own
SCR.ownFrames = SEVERAL && Object.keys(D.own_frames).length > 0; SCR.ownGates = SEVERAL && D.own_gates;
SCR.shared = SEVERAL ? structuredClone(D.shared.events) : null; SCR.sharedTouched = false;
SCR.other = SEVERAL ? { ownFrames: Object.keys(D.partner.own_frames).length > 0, events: structuredClone(D.partner.events), touched: false,
  ownGates: D.partner.own_gates, gates: structuredClone(D.partner.gates) } : null;
const ownKeys = (c) => ({ ...c, metric: ownKey(c.metric), ...(c.metric2 ? { metric2: ownKey(c.metric2) } : {}) });
SCR.params.criteria = SCR.params.criteria.map(ownKeys); SCR.params.sort_by = ownKey(SCR.params.sort_by);
SCR.params.smooth_mode = SCR.params.smooth_mode || "box";  // dashboards of before the choice: a plain moving mean
SCR.params.criteria.forEach(c => { c.logic = (c.logic || SCR.params.logic || "OR").toUpperCase(); });
const screenState = () => JSON.stringify({ events: SCR.events, params: SCR.params, mode: SCR.mode, on: SCR.on, ownFrames: SCR.ownFrames, ownGates: SCR.ownGates, shared: SCR.shared, other: SCR.other });
const SCR0 = screenState();
const manualKey = () => [...SCR.manual].sort((a, b) => a - b).join(","), MANUAL0 = manualKey();
// cells excluded by hand (died or left during the time-lapse): never valid, so no hit, and out of the statistics; kept
// in the files with excluded = 1 (Save to results writes them, in excluded_cells.tsv of the image)
SCR.excluded = new Set((C.excluded || []).flatMap((v, i) => (+v ? [i] : [])));
const excludedKey = () => [...SCR.excluded].sort((a, b) => a - b).join(","), EXCLUDED0 = excludedKey();
// they are gone from every plot, table and outline, except while the list of excluded cells is open (Rows: excluded):
// then they are the rows of the table and outlined in the image, to look at them and take them back
const gone = (i) => S.rows !== "excl" && SCR.excluded.has(i);
const kept = (a) => (SCR.excluded.size ? Array.from(a || []).filter((_, i) => !SCR.excluded.has(i)) : a || []);  // values without theirs
const POPMED = FHScreen.populationMedian(KR, T, N);  // for the steps at S and C (time smoothing)
const POPMED2 = KOTHER && SEVERAL ? FHScreen.populationMedian(KOTHER, T, N) : null;
let KS = KR, HIT = C.hit.map(Boolean), ORDER = D.order, EV = D.events;

const S = {
  frame: 0, hover: -1, sel: new Set(), lastClicked: -1, playing: false,
  lut: D.display.lut === "gray" ? "turbo" : D.display.lut, dmin: D.display.min, dmax: D.display.max, bright: Math.pow(10, 0.2), fps: 10,
  isrc: "movie", layer: "lifetime", outl: "all", tsrc: SCR.params.smooth_traces > 0 ? "smoothed" : "raw",
  show: "all", tcol: "cell", tmode: ["bands", "density"].includes(D.display.traces) ? D.display.traces : "lines",  // default: a line per cell
  tbins: 50,  // lifetime bins of the density view
  ksort: "@response", kdesc: false, kzoom: 1, kstart: 0, rows: "all", sortCol: null, sortDir: 1, sx: D.display.sx || "mean_intensity", sy: D.display.sy || "@value", slogx: !!D.display.slogx, slogy: !!D.display.slogy, sclass: false, hlog: false,
  cllog: true,  // the histogram of the additional channel (classification) on a log axis: intensities are about log-normal
  tool: "rect", shade: true, showRoute: false, fillMetric: "", showOutl: true,
  smoothxy: Math.max(0, Math.min(3, Math.round(D.display.smooth_xy ?? 1))),  // spatial smoothing of the lifetime colours
  // the second channel of the image (viewer.js): which one, its colours (per kind), lifetime range and brightness
  ch2: D.partner && D.partner.viewer && !D.viewer.additional ? "partner" : "additional", lutAdd: "gray", lutPartner: D.display.lut,
  dmin2: D.partner ? D.partner.min : 0, dmax2: D.partner ? D.partner.max : 1, bright2: Math.pow(10, 0.2),
};
const K = () => (S.tsrc === "smoothed" ? KS : KR);
const val = (t, i) => K()[t * N + i];
function cellColor(i, alpha = 1) { const h = (i * 137.508) % 360; return `hsla(${h.toFixed(1)},72%,58%,${alpha})`; }
function visible(i) { return !SCR.excluded.has(i) && (S.show === "all" || (S.show === "hits" ? HIT[i] : S.sel.has(i))); }
const nHits = () => HIT.reduce((s, h) => s + (h ? 1 : 0), 0);

// groups of layers per kind of change
const ON = {
  frame: ["viewer", "tracesHov", "kymoOvl", "hist", "tableRows", "cell", "timeline"],
  hover: ["viewerHov", "tracesHov", "kymoOvl", "scatterHov", "tableHov", "cell"],
  selection: ["viewerSel", "viewerHov", "tracesSel", "kymoOvl", "scatterSel", "hist", "tableRows", "cell", "screenSel"],
  hits: ["viewerSel", "viewerHov", "traces", "tracesSel", "kymo", "kymoOvl", "hist", "scatter", "scatterSel", "table", "cell"],
  display: ["viewer", "traces", "tracesSel", "tracesHov", "kymo", "kymoOvl", "hist", "scatter", "scatterSel", "scatterHov", "cell"],
};

// ---------------------------------------------------------------- frame, hover, selection
function setFrame(t) {
  t = Math.max(0, Math.min(T - 1, Math.round(t)));
  if (t === S.frame) return;
  S.frame = t; $("frame").value = t; updateTimeLabel();
  invalidate(...ON.frame);
  if (S.sy === "@value" || S.sx === "@value" || S.sx === "@additional" || S.sy === "@additional") invalidate("scatter", "scatterSel", "scatterHov");
}
function setHover(i, ev) {
  if (i !== S.hover) { S.hover = i; invalidate(...ON.hover); }
  showTip(i, ev);
}
function select(i, ev) {
  if (i < 0) { if (!(ev && (ev.ctrlKey || ev.metaKey))) S.sel.clear(); }
  else if (ev && (ev.ctrlKey || ev.metaKey)) { S.sel.has(i) ? S.sel.delete(i) : S.sel.add(i); }
  else S.sel = new Set([i]);
  S.lastClicked = i;
  selectionChanged();
}
function selectMany(list, add) { if (!add) S.sel.clear(); list.forEach(i => { if (!gone(i)) S.sel.add(i); }); selectionChanged(); }
// the area that made the selection (image: image pixels; traces: time and value), drawn dashed while the selection is
// still the one it made
let SEL_AREA = null;
let MOVIE = false;  // a movie is being made (movie.js): the image without outlines, hover, route or drawn area
const selSig = () => `${S.sel.size}:${[...S.sel].slice(0, 8).join(",")}`;
function setSelArea(where, pts) { SEL_AREA = { where, pts, sig: selSig() }; invalidate("viewerHov", "tracesHov"); }
const selAreaNow = (where) => (SEL_AREA && SEL_AREA.where === where && SEL_AREA.sig === selSig() ? SEL_AREA.pts : null);
function strokeArea(ctx, pts) {  // dashed, light on a dark edge: visible on any background
  ctx.save(); ctx.setLineDash([6, 4]);
  for (const [col, lw] of [["rgba(0,0,0,.65)", 3], ["#fff", 1.4]]) {
    ctx.strokeStyle = col; ctx.lineWidth = lw; ctx.beginPath(); pts.forEach(([x, y], k) => (k ? ctx.lineTo(x, y) : ctx.moveTo(x, y))); ctx.closePath(); ctx.stroke();
  }
  ctx.restore();
}
// the traces of the cells that are not selected: dim grey (lines and density view; in the bands view the selection is
// a band of its own, next to the others)
const dimOthers = () => S.sel.size > 1 && S.tmode !== "bands";
let othersDimmed = false;
function selectionChanged() {
  outlinesChanged();
  invalidate(...ON.selection);
  if (othersDimmed !== dimOthers()) { othersDimmed = dimOthers(); invalidate("traces"); }
  if (S.show === "sel") invalidate("traces", "hist", "scatter", "kymo");
  if (S.rows === "sel") invalidate("table");
  updateChips();
  if (typeof excludedUI === "function" && $("exclsel")) excludedUI();
}

const tip = $("tip");
function showTip(i, ev) {
  if (i < 0 || !ev) { tip.style.display = "none"; return; }
  const v = val(S.frame, i);
  tip.innerHTML = `<b>Cell ${C.cell[i]}</b> · ${fmt(v)} ${D.is_lifetime ? "ns" : ""}` + (HIT[i] ? ` · <span class="h">hit</span>` : "") +
    (C.peak_response ? `<br><span class="muted">${nameOf("peak_response").toLowerCase()} ${fmt(C.peak_response[i])} · baseline ${fmt(C.baseline[i])}</span>` : "");
  tip.style.display = "block";
  tip.style.left = Math.min(ev.clientX + 14, innerWidth - tip.offsetWidth - 8) + "px";
  tip.style.top = Math.min(ev.clientY + 14, innerHeight - tip.offsetHeight - 8) + "px";
}

// ---------------------------------------------------------------- LUT helpers
function lutRGB(v, out = [0, 0, 0]) {
  const L = LUTS[S.lut]; let x = (v - S.dmin) / (S.dmax - S.dmin); x = x < 0 ? 0 : x > 1 ? 1 : x;
  const j = Math.round(x * 255) * 3; out[0] = L[j]; out[1] = L[j + 1]; out[2] = L[j + 2]; return out;
}
// baseline / response / timed window / calibration as in the Timing panel: frame f covers (f - 1/2 .. f + 1/2) x interval
// the response window, when it is only part of the response (a 'frames' window): shown a little darker
const partWindow = (ev) => ev.timed_window && ev.response && (ev.timed_window[0] !== ev.response[0] || ev.timed_window[1] !== ev.response[1]);
function shadeWindows(ctx, P) {
  if (!(MOVIE ? MOVIE_OPTS.shade : S.shade)) return;  // (timing colours, below the traces; a movie has its own choice)
  const ev = EV, block = (w, col) => {
    if (!w || !(w[1] > w[0])) return;
    const x0 = P.X((w[0] - 0.5) * FI), x1 = P.X((w[1] - 0.5) * FI);
    ctx.fillStyle = col; ctx.fillRect(x0, P.m.t, x1 - x0, P.ph);
  };
  block(ev.baseline, css("--base-win"));
  block(ev.response, withAlpha(css("--resp-solid"), 0.1));  // as in the overview
  if (partWindow(ev)) block(ev.timed_window, withAlpha(css("--resp-solid"), 0.08));
  block(ev.calibration_window, css("--cal-win"));
}
const eventX = (f) => (f - 0.5) * FI;  // time of the transition into frame f (the S / C markers of the Timing panel)

// ---------------------------------------------------------------- shift-drag selection shapes (rectangle or lasso)
// attachSelector(element, onDone(polygon in element px, additive)); draws the shape in an SVG overlay
function attachSelector(el, svg, onDone, opts = {}) {
  let drag = null;
  const pt = (e) => { const r = el.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  el.addEventListener("pointerdown", (e) => {
    if (!(e.shiftKey || (opts.draw && opts.draw())) || e.button !== 0) return;
    e.preventDefault(); e.stopPropagation(); el.setPointerCapture(e.pointerId);
    const p = pt(e); drag = { pts: [p], tool: opts.rangeOnly ? "range" : S.tool };
  }, true);
  el.addEventListener("pointermove", (e) => {
    if (!drag) return; e.stopPropagation();
    const p = pt(e); drag.tool === "lasso" ? drag.pts.push(p) : (drag.pts[1] = p);
    drawShape(svg, drag, el);
  }, true);
  el.addEventListener("pointerup", (e) => {
    if (!drag) return; e.stopPropagation();
    const d = drag; drag = null; svg.innerHTML = "";
    let poly = d.pts;
    if (d.tool !== "lasso" && d.pts.length > 1) {
      const [a, b] = d.pts, h = el.getBoundingClientRect().height;
      poly = d.tool === "range" ? [[a[0], 0], [b[0], 0], [b[0], h], [a[0], h]] : [a, [b[0], a[1]], b, [a[0], b[1]]];
    }
    if (poly.length > 2) onDone(poly, e.ctrlKey || e.metaKey);
    else if (opts.draw && opts.draw() && opts.cancel) opts.cancel();
  }, true);
}
function drawShape(svg, d, el) {
  const h = el.getBoundingClientRect().height;
  let pts = d.pts;
  if (d.tool !== "lasso" && pts.length > 1) { const [a, b] = pts; pts = d.tool === "range" ? [[a[0], 0], [b[0], 0], [b[0], h], [a[0], h]] : [a, [b[0], a[1]], b, [a[0], b[1]]]; }
  svg.innerHTML = `<polygon points="${pts.map(p => p.join(",")).join(" ")}" class="selshape"/>`;
}
function inPolygon(x, y, poly) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i], [xj, yj] = poly[j];
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}
