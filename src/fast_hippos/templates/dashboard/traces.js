// ---------------------------------------------------------------- traces: lines, quantile bands or density
const TP = new Plot([$("trb"), $("trs"), $("trh")], { l: 50, r: 12, t: 12, b: 32 });
const yRange = () => [S.dmin, S.dmax];
// Color: 'cell' all cells (a colour per cell in the lines view, one band of all of them); 'hit' hits and non-hits (hits
// fuchsia, the others grey, in all three views); 'hits' or 'nonhits': only that group. Without screening: all cells.
const tcolNow = () => (SCR.on ? S.tcol : "cell");
const inColor = (i) => { const c = tcolNow(); return c === "hits" ? !!HIT[i] : c === "nonhits" ? !HIT[i] : true; };
const traceShown = (i) => visible(i) && inColor(i);
function groupsForBands() {
  const vis = []; for (let i = 0; i < N; i++) if (traceShown(i)) vis.push(i);
  if (tcolNow() !== "cell") {
    const hits = vis.filter(i => HIT[i]), rest = vis.filter(i => !HIT[i]), groups = [];
    if (rest.length) groups.push({ ids: rest, color: css("--trace-gray-solid"), median: css("--mean"), name: "non-hits" });
    if (hits.length) groups.push({ ids: hits, color: css("--hit"), median: css("--hit"), name: "hits" });
    return groups;
  }
  return vis.length ? [{ ids: vis, color: css("--accent"), median: css("--mean"), name: "all cells" }] : [];
}
// per frame the 10, 25, 50, 75 and 90 % points of the cells (linear interpolation, as quantiles() in plot.js); a typed
// array sorted natively: about ten times faster than sorting a plain array, which matters for 10 000 cells
function bandStats(ids, k) {
  const q = [0.1, 0.25, 0.5, 0.75, 0.9], out = q.map(() => new Float64Array(T)), buf = new Float64Array(ids.length);
  for (let t = 0; t < T; t++) {
    let n = 0; const row = t * N;
    for (let j = 0; j < ids.length; j++) { const v = k[row + ids[j]]; if (Number.isFinite(v)) buf[n++] = v; }
    const a = buf.subarray(0, n).sort();
    for (let m = 0; m < q.length; m++) {
      if (!n) { out[m][t] = NaN; continue; }
      const p = (n - 1) * q[m], i = Math.floor(p), f = p - i;
      out[m][t] = i + 1 < n ? a[i] * (1 - f) + a[i + 1] * f : a[i];
    }
  }
  return out;
}
function drawBand(ctx, xs, stats, color, alphaOuter = 0.13, alphaInner = 0.28, lw = 2) {
  const area = (lo, hi, a) => { ctx.fillStyle = withAlpha(color, a); ctx.beginPath(); let started = false;
    for (let t = 0; t < T; t++) { if (!Number.isFinite(hi[t])) continue; const y = TP.Y(hi[t]); started ? ctx.lineTo(xs[t], y) : ctx.moveTo(xs[t], y); started = true; }
    for (let t = T - 1; t >= 0; t--) { if (!Number.isFinite(lo[t])) continue; ctx.lineTo(xs[t], TP.Y(lo[t])); } ctx.fill(); };
  area(stats[0], stats[4], alphaOuter); area(stats[1], stats[3], alphaInner);
  ctx.strokeStyle = color; ctx.lineWidth = lw; ctx.beginPath(); let pen = false;
  for (let t = 0; t < T; t++) { const v = stats[2][t]; if (!Number.isFinite(v)) { pen = false; continue; } pen ? ctx.lineTo(xs[t], TP.Y(v)) : ctx.moveTo(xs[t], TP.Y(v)); pen = true; } ctx.stroke();
}
// density: per frame a histogram of the cells over S.tbins lifetime bins (the range of the axis), scaled to the fullest
// bin of that frame (the shape of the distribution at each time point), in the colours of the LUT of the page: √(count / max), empty bins
// transparent; drawn stretched over the plot as one block per frame and bin
const densCanvas = document.createElement("canvas");
function drawDensity(ctx, ids, k) {
  const ny = S.tbins; densCanvas.width = T; densCanvas.height = ny;
  const x = densCanvas.getContext("2d"), img = x.createImageData(T, ny), L = LUTS[S.lut] || LUTS.turbo;
  for (let t = 0; t < T; t++) {
    const h = new Float64Array(ny); let mx = 0;
    for (const i of ids) { const v = k[t * N + i]; if (Number.isNaN(v)) continue; const bi = Math.floor((1 - (v - TP.y0) / (TP.y1 - TP.y0)) * ny); if (bi >= 0 && bi < ny) { h[bi]++; if (h[bi] > mx) mx = h[bi]; } }
    for (let bi = 0; bi < ny; bi++) {
      const q = (bi * T + t) * 4, j = mx ? Math.round(Math.sqrt(h[bi] / mx) * 255) * 3 : 0;
      img.data[q] = L[j]; img.data[q + 1] = L[j + 1]; img.data[q + 2] = L[j + 2]; img.data[q + 3] = h[bi] ? 235 : 0;
    }
  }
  x.putImageData(img, 0, 0);
  ctx.imageSmoothingEnabled = false;  // sharp blocks: one per frame and bin (smoothing turns empty bins into blurred holes)
  const dx = T > 1 ? (TP.X(FI) - TP.X(0)) / 2 : 0;
  ctx.drawImage(densCanvas, TP.m.l - dx, TP.m.t, TP.pw + 2 * dx, TP.ph);
}
// width and opacity of the lines of the 'lines' view: thick and clear for a few cells, thinner and lighter for many
// Many lines must be hairlines: at most one screen pixel wide (1 / devicePixelRatio). The graphics card draws those
// directly, but a wider line as a filled shape: on a high-resolution screen (150-200 %) about 3 ms per line and
// redraw, so 10 000 lines froze the page for a minute at every click that redraws the traces (deselecting, switching
// tabs). Up to 50 lines may be thick; more are hairlines, made visible by their opacity instead.
const MANY_LINES = 50;
const hairline = () => 1 / (window.devicePixelRatio || 1);
function lineLook(n) { return n <= MANY_LINES ? [2, 0.95] : n <= 200 ? [hairline(), 0.9] : n <= 1000 ? [hairline(), 0.65] : [hairline(), 0.3]; }
const HIT_LINES_MAX = 50;  // density view, Color: hits: up to this many hits as lines, more as their 50/80 % band
function addTrace(ctx, xs, k, i) { let pen = false; for (let t = 0; t < T; t++) { const v = k[t * N + i]; if (Number.isNaN(v)) { pen = false; continue; } const y = TP.Y(v); pen ? ctx.lineTo(xs[t], y) : ctx.moveTo(xs[t], y); pen = true; } }
function polyline(ctx, xs, k, i) { ctx.beginPath(); addTrace(ctx, xs, k, i); ctx.stroke(); }
// many traces of one colour as one path: one stroke instead of one per cell, much faster for thousands of cells; in
// one path overlapping lines do not darken each other, which is fine for the dimmed traces behind a selection only
function polylines(ctx, xs, k, ids) { ctx.beginPath(); for (const i of ids) addTrace(ctx, xs, k, i); ctx.stroke(); }
// the hits over the density: thin pink lines (a few hits), or the outlines of their 50 % (solid) and 80 % (dashed) range
function drawHitsOverDensity(ctx, xs, k) {
  const hits = []; for (let i = 0; i < N; i++) if (traceShown(i) && HIT[i]) hits.push(i);
  if (!hits.length) return;
  const hit = css("--hit"), bg = css("--bg");
  if (hits.length <= HIT_LINES_MAX) {
    const edge = hits.length <= 10;  // (at most 50 hits: few enough for lines wider than a pixel)
    for (const [col, w] of edge ? [[bg, 2.6], [hit, 1.3]] : [[hit, 1.3]]) { ctx.strokeStyle = col; ctx.lineWidth = w; for (const i of hits) polyline(ctx, xs, k, i); }
    return;
  }
  const st = bandStats(hits, k), edge = (q, dash) => {
    ctx.setLineDash(dash); ctx.beginPath(); let pen = false;
    for (let t = 0; t < T; t++) { const v = st[q][t]; if (!Number.isFinite(v)) { pen = false; continue; } pen ? ctx.lineTo(xs[t], TP.Y(v)) : ctx.moveTo(xs[t], TP.Y(v)); pen = true; }
    ctx.stroke();
  };
  for (const [col, w] of [[bg, 3.4], [hit, 1.6]]) { ctx.strokeStyle = col; ctx.lineWidth = w; edge(1, []); edge(3, []); edge(0, [6, 4]); edge(4, [6, 4]); }
  ctx.setLineDash([]);
}
function drawTraces() {
  TP.resize(); TP.range(0, Math.max(1, T - 1) * FI, ...yRange());
  const ctx = TP.clear(0); TP.axes(ctx, "time (s)", D.is_lifetime ? "lifetime (ns)" : D.unit);
  ctx.save(); TP.clip(ctx);
  const ev = EV, xs = new Float32Array(T); for (let t = 0; t < T; t++) xs[t] = TP.X(t * FI);
  shadeWindows(ctx, TP);
  ctx.save(); growClip(ctx);
  const k = K(); let nvis = 0; for (let i = 0; i < N; i++) if (traceShown(i)) nvis++;
  // with two or more cells selected, everything else is dim grey, so that the selected traces (layer tracesSel) stand
  // out; one selected cell (e.g. a click) keeps the others as they are
  const dim = dimOthers(); if (dim) ctx.globalAlpha = 0.35;
  if (S.tmode === "lines" && dim) {
    ctx.globalAlpha = 0.75; ctx.strokeStyle = css("--trace-gray"); ctx.lineWidth = hairline();
    const rest = []; for (let i = 0; i < N; i++) if (traceShown(i) && !S.sel.has(i)) rest.push(i);
    polylines(ctx, xs, k, rest);
  } else if (S.tmode === "lines") {
    const [lw, alpha] = lineLook(nvis); ctx.lineWidth = lw;
    const drawOne = (i) => polyline(ctx, xs, k, i);
    const gray = css("--trace-gray"), hit = css("--hit");
    if (tcolNow() !== "cell") { ctx.strokeStyle = gray; for (let i = 0; i < N; i++) if (traceShown(i) && !HIT[i]) drawOne(i); ctx.strokeStyle = hit; ctx.globalAlpha = 0.85; for (let i = 0; i < N; i++) if (traceShown(i) && HIT[i]) drawOne(i); ctx.globalAlpha = 1; }
    else for (let i = 0; i < N; i++) if (traceShown(i)) { ctx.strokeStyle = cellColor(i, alpha); drawOne(i); }
    for (const g of groupsForBands()) drawBand(ctx, xs, bandStats(g.ids, k), g.median, 0, 0, 1.6);
  } else if (S.tmode === "bands") {
    for (const g of groupsForBands()) if (g.ids.length) drawBand(ctx, xs, bandStats(g.ids, k), g.color);
  } else {
    // one density of all cells shown (the LUT of the page); the medians of the groups (hits / non-hits) on top
    const groups = groupsForBands(), all = []; for (let i = 0; i < N; i++) if (traceShown(i)) all.push(i);
    drawDensity(ctx, all, k);
    if (tcolNow() !== "cell") drawHitsOverDensity(ctx, xs, k);
    for (const g of groups) { const st = bandStats(g.ids, k); drawBand(ctx, xs, st, css("--bg"), 0, 0, 3.6); drawBand(ctx, xs, st, g.median, 0, 0, 1.6); }
  }
  ctx.restore(); ctx.globalAlpha = 1;
  ctx.setLineDash([4, 4]); ctx.strokeStyle = css("--muted"); ctx.lineWidth = 1; ctx.font = "11px system-ui"; ctx.fillStyle = css("--muted");
  for (const [f, name] of [[ev.stimulation, "stim"], [ev.calibration, "cal"]]) if (f !== null && f !== undefined && !ev.baseline_only) { const x = TP.X(eventX(f)); ctx.beginPath(); ctx.moveTo(x, TP.m.t); ctx.lineTo(x, TP.m.t + TP.ph); ctx.stroke(); ctx.fillText(name, x + 3, TP.m.t + 10); }
  ctx.restore();
  const nh = S.tmode === "density" && tcolNow() !== "cell" ? HIT.filter((h, i) => h && traceShown(i)).length : 0;
  const stat = S.tmode === "bands" ? "median, 50/80 %" : "median", names = groupsForBands().map(g => g.name);
  const what = (S.tmode === "density" ? "density · " : "") + (names.length ? names.map(n => `${n}: ${stat}`).join(" · ") : stat)
    + (S.tmode === "density" && nh ? (nh <= HIT_LINES_MAX ? " · hits as lines" : " · hits: 50 % (solid), 80 % (dashed)") : "");
  $("trinfo").textContent = `${nvis} cells · ${what}` + (S.tsrc === "smoothed" ? ` · time smoothing ± ${SCR.params.smooth_traces} frames` : "");
}
function traceLine(ctx, i, col, w) {
  const k = K(); ctx.strokeStyle = col; ctx.lineWidth = w; ctx.beginPath(); let pen = false;
  for (let t = 0; t < T; t++) { const v = k[t * N + i]; if (Number.isNaN(v)) { pen = false; continue; } const x = TP.X(t * FI), y = TP.Y(v); pen ? ctx.lineTo(x, y) : ctx.moveTo(x, y); pen = true; }
  ctx.stroke();
}
// a movie of the traces (movie.js): they grow over time, up to frame GROW (null: all frames)
let GROW = null;
function growClip(ctx) { if (GROW === null) return; ctx.beginPath(); ctx.rect(TP.m.l, TP.m.t - 2, TP.X(GROW * FI) - TP.m.l + 1, TP.ph + 4); ctx.clip(); }
function drawTracesSel() {
  const ctx = TP.clear(1); ctx.save(); TP.clip(ctx); growClip(ctx); const n = S.sel.size;
  if (S.tmode === "bands" && n > 1) {  // the selection as the view shows the cells: lines, or (bands view) a band
    const xs = new Float32Array(T); for (let t = 0; t < T; t++) xs[t] = TP.X(t * FI);
    drawBand(ctx, xs, bandStats([...S.sel], K()), css("--sel"), 0.12, 0.25, 2);
  } else {
    // thicker than the other traces; more than MANY_LINES selected: hairlines (see lineLook), fully opaque
    const w = n <= 10 ? 3.2 : n <= MANY_LINES ? 2.4 : hairline(), a = n <= MANY_LINES ? 1 : 0.85;
    for (const i of S.sel) { if (n <= 10) traceLine(ctx, i, css("--bg"), w + 1.5); ctx.globalAlpha = a; traceLine(ctx, i, S.tcol === "cell" ? cellColor(i) : css("--sel"), w); ctx.globalAlpha = 1; }
  }
  ctx.restore();
}
function drawTracesHov() {
  const ctx = TP.clear(2); ctx.save(); TP.clip(ctx);
  // the current frame: a line with a handle at the top, to drag along the time axis
  const x = TP.X(S.frame * FI), ac = css("--accent"); ctx.strokeStyle = ac; ctx.lineWidth = tDrag ? 2.5 : 1.5; ctx.beginPath(); ctx.moveTo(x, TP.m.t); ctx.lineTo(x, TP.m.t + TP.ph); ctx.stroke();
  ctx.restore(); ctx.fillStyle = ac; ctx.beginPath(); ctx.moveTo(x - 6, TP.m.t - 8); ctx.lineTo(x + 6, TP.m.t - 8); ctx.lineTo(x, TP.m.t); ctx.closePath(); ctx.fill();
  ctx.save(); TP.clip(ctx);
  if (S.hover >= 0) { traceLine(ctx, S.hover, css("--bg"), 5); traceLine(ctx, S.hover, css("--hover"), 2.5); }
  const area = selAreaNow("traces"); if (area) strokeArea(ctx, area.map(([t, v]) => [TP.X(t), TP.Y(v)]));
  ctx.restore();
}
// Shift+drag in the traces: a box or lasso (Select in the top bar); every shown trace that passes through it, also
// partly, is selected (its points at the frames and half-way between them)
function selectTracesIn(poly, add) {
  const k = K(), list = [];
  for (let i = 0; i < N; i++) {
    if (!traceShown(i)) continue;
    let prev = null;
    for (let t = 0; t < T; t++) {
      const v = k[t * N + i]; if (!Number.isFinite(v)) { prev = null; continue; }
      const p = [TP.X(t * FI), TP.Y(v)];
      if (inPolygon(p[0], p[1], poly) || (prev && inPolygon((p[0] + prev[0]) / 2, (p[1] + prev[1]) / 2, poly))) { list.push(i); break; }
      prev = p;
    }
  }
  selectMany(list, add); setSelArea("traces", poly.map(([px, py]) => [TP.iX(px), TP.iY(py)]));
}
layer("traces", drawTraces); layer("tracesSel", drawTracesSel); layer("tracesHov", drawTracesHov);
let tDrag = false;  // dragging the time line
function initTraces() {
  const c = $("trh"), frameAt = (px) => TP.iX(px) / FI, nearLine = (px) => Math.abs(px - TP.X(S.frame * FI)) <= 6;
  // drag the time line (or press beside the traces and drag): the frame follows; a click on a trace selects its cell
  c.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || e.shiftKey) return;  // (Shift+drag: an area, see selectTracesIn)
    const [px, py] = localXY(e, c); if (px < TP.m.l || px > TP.m.l + TP.pw || py < TP.m.t - 10 || py > TP.m.t + TP.ph) return;
    if (!nearLine(px) && S.hover >= 0) return;
    e.preventDefault(); c.setPointerCapture(e.pointerId); tDrag = true; c.dataset.dragged = ""; setHover(-1);
    setFrame(frameAt(px)); invalidate("tracesHov");
  });
  c.addEventListener("pointerup", () => { if (tDrag) { tDrag = false; invalidate("tracesHov"); } });
  c.addEventListener("pointermove", (e) => {
    const [px, py] = localXY(e, c);
    if (tDrag) { setFrame(frameAt(px)); return; }
    c.style.cursor = nearLine(px) && py >= TP.m.t - 10 && py <= TP.m.t + TP.ph ? "ew-resize" : "";
    if (!TP.inside(px, py)) { setHover(-1); return; }
    const t = Math.max(0, Math.min(T - 1, Math.round(TP.iX(px) / FI))), y = TP.iY(py), k = K();
    let best = -1, bd = Infinity;
    const cand = S.tmode === "lines" ? null : S.sel;  // in band/density mode only the drawn (selected) lines are pickable
    for (let i = 0; i < N; i++) { if (cand ? !cand.has(i) : !visible(i)) continue; const d = Math.abs(k[t * N + i] - y); if (d < bd) { bd = d; best = i; } }
    setHover(best >= 0 && Math.abs(TP.Y(k[t * N + best]) - py) < 10 ? best : -1, e);
  });
  c.addEventListener("pointerleave", () => { if (!tDrag) setHover(-1); });
  attachSelector(c, $("tsvg"), selectTracesIn);
  c.addEventListener("click", (e) => { if (e.shiftKey) return; if ("dragged" in c.dataset) { delete c.dataset.dragged; return; } if (S.hover >= 0) select(S.hover, e); });
  // full screen
  const panel = c.closest(".panel");
  $("tfull").onclick = () => document.fullscreenElement ? document.exitFullscreen() : panel.requestFullscreen().catch(() => {});
  document.addEventListener("fullscreenchange", () => {
    const full = document.fullscreenElement === panel;
    $("tfull").textContent = full ? "⤡" : "⤢"; $("tfull").title = full ? "Leave full screen (Esc)" : "Full screen (Esc to leave)";
  });
  const showBins = () => { $("tbinsL").hidden = S.tmode !== "density"; };
  $("tmode").value = S.tmode; $("tmode").onchange = () => { S.tmode = $("tmode").value; showBins(); othersDimmed = dimOthers(); invalidate("traces", "tracesSel"); };
  if (![25, 50, 100].includes(S.tbins)) S.tbins = 50;
  $("tbins").value = String(S.tbins); $("tbins").onchange = () => { S.tbins = +$("tbins").value; invalidate("traces"); }; showBins();
  $("tshade").checked = S.shade; $("tshade").onchange = () => { S.shade = $("tshade").checked; invalidate("traces", "tracesSel", "cell"); };
  $("tcol").value = S.tcol; $("tcol").onchange = () => { S.tcol = $("tcol").value; invalidate("traces", "tracesSel"); outlinesChanged(); };
  tcolChoices();
}
// the choices that need hits are off without screening (the traces then show all cells)
function tcolChoices() {
  const sel = $("tcol"); if (!sel) return;
  for (const o of sel.options) o.disabled = o.value !== "cell" && !SCR.on;
  sel.value = SCR.on ? S.tcol : "cell";
  sel.title = SCR.on ? "Colour the traces per cell, or show the hits and the non-hits (or one of them)" : "Screening is off: there are no hits, so the traces show all cells";
}
