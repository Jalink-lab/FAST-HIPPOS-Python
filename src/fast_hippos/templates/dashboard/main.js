// ---------------------------------------------------------------- header, toolbar, start-up
function updateChips() {
  const ev = EV, p = SCR.params, nh = nHits();
  const ch = [
    `<span class="chip" title="Number of cells found in this image${D.cells_found_in ? ", in " + esc(D.cells_found_in) : ""}"><b>${N - SCR.excluded.size}</b> cells${SCR.excluded.size ? ` (+ ${SCR.excluded.size} excluded)` : ""}</span>`,
    `<span class="chip"><b>${T}</b> frames × ${FI.toFixed(3).replace(/\.?0+$/, "")} s</span>`,
    ev.baseline_only ? `<span class="chip">baseline only</span>` :
      `<span class="chip" title="Stimulation and calibration frames: (auto) detected, (set) set for all images, (this image) set for this image only">stim <b>${ev.stimulation ?? "–"}</b> · cal <b>${ev.calibration ?? "–"}</b>${ev.detected ? " (auto)" : D.own_settings && D.own_settings.events && ("stimulation_frame" in D.own_settings.events || "calibration_frame" in D.own_settings.events) ? " (this image)" : " (set)"}</span>`,
  ];
  if (SCR.on) ch.push(`<span class="chip hit" title="${SCR.mode === "selection" ? "hits chosen by hand" : p.criteria.map(c => `${c.logic} ${critText(c)}`).join("\n")}"><b>${nh}</b> hits${SCR.mode === "selection" ? " (manual)" : ""}</span>`);
  if (S.sel.size) ch.push(`<span class="chip"><b>${S.sel.size}</b> selected</span>`);
  if (D.own_settings) ch.push(`<span class="chip own" title="This image has its own settings, different from the other images: ${describeOwn(D.own_settings).join(", ")}. Remove them in the FAST-HIPPOS window (Stimulation and calibration).">own settings</span>`);
  $("chips").innerHTML = ch.join("");
}
function updateTimeLabel() { $("tlabel").textContent = `${S.frame} / ${T - 1} · ${(S.frame * FI).toFixed(1)} s`; }
let playTimer = null;
function togglePlay() {
  S.playing = !S.playing; $("play").textContent = S.playing ? "❚❚" : "▶"; $("play").setAttribute("aria-label", S.playing ? "Pause" : "Play");
  clearTimeout(playTimer); BUFFERING = false;
  if (!S.playing) { pump(); return; }
  // the next frame is shown only when it is complete: playing waits ("buffering…") instead of showing half a frame;
  // frames are due at fixed times (the drawing time is not added on top), unless playing falls behind
  let due = performance.now();
  const step = () => {
    if (!S.playing) return;
    const next = S.frame >= T - 1 ? 0 : S.frame + 1, vf = vfIndex(next);
    if (vf !== vfIndex(S.frame) && !frameReady(vf)) {
      if (!BUFFERING) { BUFFERING = true; pump(); }
      prefetch(S.frame); playTimer = setTimeout(step, 25); return;
    }
    if (BUFFERING) { BUFFERING = false; pump(); }
    setFrame(next);
    const now = performance.now(), dt = 1000 / S.fps; due = Math.max(due + dt, now - dt / 2);
    playTimer = setTimeout(step, Math.max(0, due - now));
  };
  step();
}
function paintBar(id, L) {
  const x = $(id).getContext("2d"), img = x.createImageData(256, 1);
  for (let i = 0; i < 256; i++) { img.data[i * 4] = L[i * 3]; img.data[i * 4 + 1] = L[i * 3 + 1]; img.data[i * 4 + 2] = L[i * 3 + 2]; img.data[i * 4 + 3] = 255; }
  x.putImageData(img, 0, 0);
}
function drawColorbar() {
  const fill = S.fillMetric && C[S.fillMetric], grey = greyImage();
  paintBar("vbarc", LUTS[grey ? "gray" : fill ? "viridis" : S.lut]);
  // the second channel of the image, when it is shown (not with cells filled by a value)
  const two = !fill && S.layer !== "lifetime" && !$("layerL").hidden;
  $("vbar").hidden = !fill && S.layer === "ch2"; $("vbar2").hidden = !two;
  if (two) {
    paintBar("vbar2c", LUTS[lut2()] || LUTS.gray);
    const partner = S.ch2 === "partner";
    $("vbar2name").textContent = partner ? `${D.partner.name}: lifetime (ns)` : "Additional channel";
    $("vbar20").textContent = partner ? (+S.dmin2).toPrecision(3) : "low"; $("vbar21").textContent = partner ? (+S.dmax2).toPrecision(3) : "high";
    // on top of each other below the first bar; side by side each in its own half
    $("vbar2").style.top = S.layer === "overlay" ? `${$("vbar").offsetTop + $("vbar").offsetHeight + 6}px` : "";
  }
  if (grey) { $("vbarname").textContent = S.fillMetric === FILL_LABELS ? "Intensity · a colour per cell" : "Intensity"; $("vbar0").textContent = "low"; $("vbar1").textContent = "high"; return; }
  if (fill) { $("vbarname").textContent = nameOf(S.fillMetric); $("vbar0").textContent = (+fillRange[0]).toPrecision(3); $("vbar1").textContent = (+fillRange[1]).toPrecision(3); return; }
  const name = D.is_lifetime ? "Lifetime (ns)" : D.unit;
  $("vbarname").textContent = two && D.readout ? `${D.readout.name}: ${name.toLowerCase()}` : name;
  $("vbar0").textContent = (+S.dmin).toPrecision(3); $("vbar1").textContent = (+S.dmax).toPrecision(3);
}
// ---------------------------------------------------------------- keyboard shortcuts
// One table for the handling and for the list under "Keys" in the top bar (and the badges on the controls): every
// key has one meaning and works wherever the focus is, except while typing in a text or number field. A focused
// dropdown no longer picks options by letter (the browser's type-to-select made "a" or "l" mean something else after
// a click in a dropdown).
const setSelect = (id, v) => { const el = $(id); if (el.disabled || el.value === v) return; el.value = v; if (el.onchange) el.onchange(); };
const nextSelect = (id) => { const el = $(id), o = [...el.options].filter(x => !x.disabled); setSelect(id, o[(o.findIndex(x => x.value === el.value) + 1) % o.length].value); };  // (the choices that are off: skipped)
const toggleSelect = (id, a, b) => setSelect(id, $(id).value === a ? b : a);
const KEYS = [
  { group: "Time", keys: [" "], show: ["Space"], what: "play / pause", act: () => togglePlay() },
  { group: "Time", keys: ["ArrowLeft", "ArrowRight"], show: ["←", "→"], what: "previous / next frame", act: (e) => setFrame(S.frame + (e.key === "ArrowLeft" ? -1 : 1)) },
  { group: "Time", keys: ["Home", "End"], show: ["Home", "End"], what: "first / last frame", act: (e) => setFrame(e.key === "Home" ? 0 : T - 1) },
  { group: "Image", keys: ["f"], show: ["F"], what: "fit the whole image", act: () => fitView(true, true) },
  { group: "Image", keys: ["1"], show: ["1"], what: "100 % (one image pixel per screen pixel)", act: () => $("v100").click() },
  { group: "Image", keys: ["z"], show: ["Z"], what: "zoom to the selection (or the hits)", act: () => $("vzsel").click() },
  { group: "Image", keys: ["o"], show: ["O"], what: "outlines on / off", act: () => $("voutl").click() },
  { group: "Image", keys: ["a"], show: ["A"], what: "show: lifetime / channel 2 / overlay / side by side", when: () => !$("layerL").hidden,
    act: () => { const el = $("layer"); setSelect("layer", el.options[(el.selectedIndex + 1) % el.options.length].value); } },
  { group: "Image", keys: ["F"], show: ["Shift", "F"], what: "image full screen", act: () => $("vfull").click() },
  { group: "Image", keys: ["r"], show: ["R"], what: "switch to the other FLIM readout (same view and settings)", when: () => !!D.readouts, act: () => nextReadout() },
  { group: "Traces", keys: ["l"], show: ["L"], what: "view: lines", act: () => setSelect("tmode", "lines") },
  { group: "Traces", keys: ["b"], show: ["B"], what: "view: bands", act: () => setSelect("tmode", "bands") },
  { group: "Traces", keys: ["d"], show: ["D"], what: "view: density", act: () => setSelect("tmode", "density") },
  { group: "Traces", keys: ["c"], show: ["C"], what: "color: all cells / hits and non-hits / hits only / non-hits only", act: () => nextSelect("tcol") },
  { group: "Traces", keys: ["s"], show: ["S"], what: "raw / smoothed (with time smoothing on)", when: () => !$("tsrc").disabled, act: () => toggleSelect("tsrc", "raw", "smoothed") },
  { group: "Traces", keys: ["T"], show: ["Shift", "T"], what: "traces full screen", act: () => $("tfull").click() },
  { group: "Cells", keys: ["h"], show: ["H"], what: "select the hits", act: () => $("selhits").click() },
  { group: "Cells", keys: ["Escape"], show: ["Esc"], what: "clear the selection", act: () => select(-1) },
  { group: "Help", keys: [], show: ["?"], what: "the manual for the panel under the mouse (also F1)" },
];
function initKeys() {
  // the menus of the top bar (Files, Keys) close on a click elsewhere and on Esc
  const closeMenus = (except) => document.querySelectorAll("details.menu[open]").forEach(d => { if (d !== except) d.open = false; });
  document.addEventListener("click", (e) => closeMenus(e.target.closest("details.menu")));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMenus(null); });
  const typing = (t) => t.isContentEditable || t.tagName === "TEXTAREA" || (t.tagName === "INPUT" && !["range", "checkbox", "radio", "button"].includes(t.type));
  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.altKey || e.metaKey || typing(e.target)) return;
    const key = e.key.length === 1 && !e.shiftKey ? e.key.toLowerCase() : e.key;
    const k = KEYS.find(x => x.keys.includes(key));
    if (!k) { if (e.target.tagName === "SELECT" && e.key.length === 1) e.preventDefault(); return; }  // no type-to-select
    if (key !== "Escape") e.preventDefault();
    if (!k.when || k.when()) k.act(e);
  }, true);
  // the list under "Keys" in the top bar
  const groups = [...new Set(KEYS.map(k => k.group))];
  $("keysMenu").innerHTML = groups.map(g => `<div class="grp">${g}</div>` + KEYS.filter(k => k.group === g).map(k =>
    `<div class="krow"><span class="kk">${k.show.map(s => `<kbd>${esc(s)}</kbd>`).join(k.show.length > 1 && k.show[0] === "Shift" ? "+" : " ")}</span><span>${esc(k.what)}</span></div>`).join("")).join("")
    + '<div class="grp">Mouse</div><div class="krow"><span class="kk"><kbd>Ctrl</kbd>+click</span><span>add / remove a cell</span></div>'
    + '<div class="krow"><span class="kk"><kbd>Shift</kbd>+drag</span><span>select a box or lasso (image, traces, scatter) or a range (kymograph, distribution)</span></div>'
    + '<div class="krow"><span class="kk"><kbd>Ctrl</kbd>+scroll</span><span>zoom (image, kymograph)</span></div>'
    + '<div class="krow"><span class="kk"><kbd>Ctrl</kbd>+scroll</span><span>previous / next frame (traces, distribution, cell trace, time slider)</span></div>';
}
function initControls() {
  $("title").textContent = D.name; document.title = `${D.name} · FAST-HIPPOS`; $("ver").textContent = `fast-hippos ${D.version}`;
  const fr = $("frame"); fr.max = T - 1; fr.oninput = () => setFrame(+fr.value);
  // the thumb of the time slider is one frame wide (at least 14 px)
  new ResizeObserver(() => { if (fr.clientWidth) fr.style.setProperty("--thumb", `${Math.max(14, fr.clientWidth / T)}px`); }).observe(fr);
  // only the full-screen element is shown: the tooltip moves into it meanwhile
  document.addEventListener("fullscreenchange", () => (document.fullscreenElement || document.body).appendChild($("tip")));
  $("play").onclick = togglePlay;
  if (D.overview_href) $("ovlink").href = D.overview_href;
  if (D.readouts) {  // the readouts of this image: a click (or R) opens the dashboard of another one, the view the same
    const el = $("readout"); $("readoutL").hidden = false;
    D.readouts.forEach(r => { const b = document.createElement("button"); b.textContent = r.name; b.classList.toggle("on", !!r.current);
      b.title = r.current ? `This page: ${r.name}` : `The dashboard of ${r.name} (R): same cells, frame, zoom and selection`;
      if (!r.current) b.onclick = () => carryToReadout(r.href); el.append(b); });
  }
  // the files of the run of this image (tables, .rgn files, plots, log), grouped
  const groups = [["Tables", /\.tsv$/i], ["Stage positions (.rgn)", /\.rgn$/i], ["Plots", /\.png$/i], ["Logs and settings", /\.(txt|toml)$/i]];
  $("filesMenu").innerHTML = groups.map(([g, re]) => { const fs = (D.files || []).filter(f => re.test(f)); return fs.length ? `<div class="grp">${g}</div>`
    + fs.map(f => `<a href="${encodeURI(f)}" target="_blank" title="${esc(f.startsWith("../") ? "In the folder of the run: " + f.slice(3) : "In the folder of this image: " + f)}">${esc(f.replace(/^\.\.\//, ""))}</a>`).join("") : ""; }).join("")
    || '<div class="grp">No files</div>';
  $("fps").value = String(S.fps); $("fps").onchange = () => { S.fps = +$("fps").value; };
  // (no grey for the lifetime: the brightness is the intensity in grey already; Cells → none shows that alone)
  const lut = $("lut"); Object.keys(LUTS).filter(k => k !== "gray").forEach(k => lut.add(new Option(k, k))); lut.value = S.lut;
  lut.onchange = () => { S.lut = lut.value; imageChanged(); invalidate("kymo", "hist", "traces"); drawColorbar(); };  // (traces: the density)
  $("rangeName").textContent = D.is_lifetime ? "Lifetime (ns)" : D.unit;
  const step = D.is_lifetime ? 0.05 : Math.max(1e-3, +((S.dmax - S.dmin) / 50).toPrecision(1));
  for (const id of ["dmin", "dmax"]) { $(id).step = step; $(id).value = +S[id].toPrecision(4); $(id).oninput = () => {
    const v = parseFloat($(id).value); if (!Number.isFinite(v)) return; S[id] = v; if (S.dmax <= S.dmin) return;
    imageChanged(); invalidate(...ON.display); drawColorbar(); }; }
  $("tsrc").value = S.tsrc; $("tsrc").onchange = () => { S.tsrc = $("tsrc").value; invalidate(...ON.display, "table"); imageChanged(); };
  $("show").value = S.show; $("show").onchange = () => { S.show = $("show").value; invalidate("traces", "tracesSel", "kymo", "kymoOvl", "hist", "scatter", "scatterSel", "cell"); };
  seg($("tool"), S.tool, (v) => { S.tool = v; });
  gridButton($("gridBtn"), () => invalidate(...ALL()));
  $("theme").onclick = () => {
    const cur = document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
    document.documentElement.dataset.theme = cur === "light" ? "dark" : "light"; hitRGB = hexToRgb(css("--hit")); outlinesChanged(); invalidate(...ALL()); updateScreenUI();
  };
  initKeys();
  updateTimeLabel();
}

// Ctrl+scroll over a graph with a time (the traces, the distribution of the current frame, the trace of the cell panel)
// and over the time slider: one frame per notch, down = later. The image and the kymograph keep Ctrl+scroll for zooming.
function initTimeWheel() {
  let acc = 0;  // (a touchpad sends many small steps: a frame per 100, as one notch of a wheel)
  const onWheel = (e) => {
    if (!(e.ctrlKey || e.metaKey)) return;
    e.preventDefault();  // (also the zoom of the browser page)
    acc += e.deltaMode === 1 ? e.deltaY * 33 : e.deltaY;
    const n = Math.trunc(acc / 100);
    if (n) { acc -= n * 100; setFrame(S.frame + n); }
  };
  for (const el of [document.querySelector(".panel.traces"), document.querySelector(".panel.dist"), $("cctr"), $("frame")])
    if (el) el.addEventListener("wheel", onWheel, { passive: false });
}

// ⤓ on the plots (figure.js): the plot as a figure, as it is shown now
function initFigures() {
  const head = (id) => $(id).closest("section").querySelector(".panel-h"), nm = (part) => `${D.name || "dashboard"} ${part}`;
  figureButton(head("vwrap"), () => ({ root: $("vwrap"), dom: [$("vbar"), $("vbar2")], name: nm(`image t${S.frame}`) }), $("vfull"));
  figureButton(head("trb"), () => ({ root: $("trb").parentElement, plot: TP, draw: [drawTraces, drawTracesSel], name: nm("traces") }), $("tfull"));
  figureButton(head("kyb"), () => ({ root: $("kyb").parentElement, plot: KP, draw: [drawKymo], name: nm("kymograph") }));
  figureButton(head("hib"), () => ({ root: $("hib").parentElement, plot: HP, draw: [drawHist], name: nm(`distribution t${S.frame}`) }));
  figureButton(head("scb"), () => ({ root: $("scb").parentElement, plot: SP, draw: [drawScatter, drawScatterSel], name: nm("scatter") }));
  figureButton(head("tl"), () => ({ root: $("tl"), plot: TLP, draw: [drawTimeline], name: nm("timing") }));
}
initControls(); initScreening(); initViewer(); initTraces(); initKymo(); initScatter(); initTable(); initExclude(); initTimeWheel();
initFigures(); initMovie();
recompute(); routeFromRun(); restoreSession(); drawColorbar(); updateChips();
restoreCarried();  // (arrived from the other readout of the image: its frame, zoom and selection)
new ResizeObserver(() => invalidate("traces", "tracesSel", "tracesHov", "kymo", "kymoOvl", "hist", "scatter", "scatterSel", "scatterHov", "cell", "timeline")).observe(document.querySelector("main"));
matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => { hitRGB = hexToRgb(css("--hit")); outlinesChanged(); invalidate(...ALL()); });
invalidate(...ALL());
request("O/lab"); request("O/p");
// #cell=<n>: open with that cell selected (from the overview; inside the window also when the page is already open)
function cellFromHash() {
  const m = location.hash.match(/cell=(\d+)/);  // (#cell=<n>&<time>: the same cell again)
  if (m) { const i = C.cell.indexOf(+m[1]); if (i >= 0) { if (gone(i)) setRows("excl"); select(i); setTimeout(() => zoomTo([i]), 200); } }
}
cellFromHash(); window.addEventListener("hashchange", cellFromHash);
// in the background, when it fits in a third of the memory budget: all overview frames, for scrubbing through the movie
if (V.frames_path && VW * VH * 2 * NVF < RAW_BUDGET / 3) setTimeout(() => { for (let i = 1; i < NVF; i++) request(frameKey({ L: null }, i), [], 50 + i); }, 300);
