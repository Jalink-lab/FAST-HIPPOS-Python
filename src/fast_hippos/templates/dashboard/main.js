// ---------------------------------------------------------------- header, toolbar, start-up
function updateChips() {
  const ev = EV, p = SCR.params, nh = nHits();
  const ch = [
    `<span class="chip" title="Number of cells found in this image"><b>${N}</b> cells</span>`,
    `<span class="chip"><b>${T}</b> frames × ${FI.toFixed(3).replace(/\.?0+$/, "")} s</span>`,
    ev.baseline_only ? `<span class="chip">baseline only</span>` :
      `<span class="chip" title="First frames of the stimulation and the calibration in the analysis run; (auto) = detected automatically, (set) = set in the settings of all images, (this image) = set for this image only">stim <b>${ev.stimulation ?? "–"}</b> · cal <b>${ev.calibration ?? "–"}</b>${ev.detected ? " (auto)" : D.own_settings && D.own_settings.events && ("stimulation_frame" in D.own_settings.events || "calibration_frame" in D.own_settings.events) ? " (this image)" : " (set)"}</span>`,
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
function drawColorbar() {
  const fill = S.fillMetric && C[S.fillMetric];
  const c = $("vbarc"), x = c.getContext("2d"), img = x.createImageData(256, 1), L = LUTS[fill ? "viridis" : S.lut];
  for (let i = 0; i < 256; i++) { img.data[i * 4] = L[i * 3]; img.data[i * 4 + 1] = L[i * 3 + 1]; img.data[i * 4 + 2] = L[i * 3 + 2]; img.data[i * 4 + 3] = 255; }
  x.putImageData(img, 0, 0);
  if (fill) { $("vbarname").textContent = nameOf(S.fillMetric); $("vbar0").textContent = (+fillRange[0]).toPrecision(3); $("vbar1").textContent = (+fillRange[1]).toPrecision(3); return; }
  $("vbarname").textContent = D.is_lifetime ? "Lifetime (ns)" : D.unit; $("vbar0").textContent = (+S.dmin).toPrecision(3); $("vbar1").textContent = (+S.dmax).toPrecision(3);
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
  if (D.readouts) {  // the other readout of this image: its dashboard, at the same frame
    const el = $("readout"); $("readoutL").hidden = false;
    D.readouts.forEach(r => { el.add(new Option(r.name, r.href)); if (r.current) el.value = r.href; });
    el.onchange = () => { try { sessionStorage.setItem("fh-readout-frame", S.frame); } catch { /* no storage */ } location.replace(el.value); };
  }
  // the files of the run of this image (tables, .rgn files, plots, log), grouped
  const groups = [["Tables", /\.tsv$/i], ["Stage positions (.rgn)", /\.rgn$/i], ["Plots", /\.png$/i], ["Logs and settings", /\.(txt|toml)$/i]];
  $("filesMenu").innerHTML = groups.map(([g, re]) => { const fs = (D.files || []).filter(f => re.test(f)); return fs.length ? `<div class="grp">${g}</div>`
    + fs.map(f => `<a href="${encodeURI(f)}" target="_blank" title="${esc(f.startsWith("../") ? "In the folder of the run: " + f.slice(3) : "In the folder of this image: " + f)}">${esc(f.replace(/^\.\.\//, ""))}</a>`).join("") : ""; }).join("")
    || '<div class="grp">No files</div>';
  $("fps").value = String(S.fps); $("fps").onchange = () => { S.fps = +$("fps").value; };
  const lut = $("lut"); Object.keys(LUTS).forEach(k => lut.add(new Option(k, k))); lut.value = S.lut;
  lut.onchange = () => { S.lut = lut.value; imageChanged(); invalidate("kymo", "hist", "traces"); drawColorbar(); };  // (traces: the density)
  $("rangeName").textContent = D.is_lifetime ? "Lifetime (ns)" : D.unit;
  const step = D.is_lifetime ? 0.05 : Math.max(1e-3, +((S.dmax - S.dmin) / 50).toPrecision(1));
  for (const id of ["dmin", "dmax"]) { $(id).step = step; $(id).value = +S[id].toPrecision(4); $(id).oninput = () => {
    const v = parseFloat($(id).value); if (!Number.isFinite(v)) return; S[id] = v; if (S.dmax <= S.dmin) return;
    imageChanged(); invalidate(...ON.display); drawColorbar(); }; }
  $("tsrc").value = S.tsrc; $("tsrc").onchange = () => { S.tsrc = $("tsrc").value; invalidate(...ON.display, "table"); imageChanged(); };
  $("show").value = S.show; $("show").onchange = () => { S.show = $("show").value; invalidate("traces", "tracesSel", "kymo", "kymoOvl", "hist", "scatter", "scatterSel", "cell"); };
  const setTool = seg($("tool"), S.tool, (v) => { S.tool = v; });
  $("theme").onclick = () => {
    const cur = document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
    document.documentElement.dataset.theme = cur === "light" ? "dark" : "light"; hitRGB = hexToRgb(css("--hit")); outlinesChanged(); invalidate(...ALL()); updateScreenUI();
  };
  document.addEventListener("keydown", (e) => {
    const tag = e.target.tagName;
    if ((tag === "INPUT" && e.target.type !== "range" && e.target.type !== "checkbox") || tag === "SELECT" || tag === "TEXTAREA") return;
    if (e.key === " ") { e.preventDefault(); togglePlay(); }
    else if (e.key === "ArrowRight") { e.preventDefault(); setFrame(S.frame + 1); }
    else if (e.key === "ArrowLeft") { e.preventDefault(); setFrame(S.frame - 1); }
    else if (e.key === "Escape") select(-1);
    else if (e.key === "z") $("vzsel").click();
    else if (e.key === "f") fitView(true, true);
    else if (e.key === "F") $("vfull").click();
    else if (e.key === "l") { S.tool = S.tool === "lasso" ? "rect" : "lasso"; setTool(S.tool); }
    else if (e.key === "o") $("voutl").click();
    else if (e.key === "1") $("v100").click();
  });
  updateTimeLabel();
}

initControls(); initScreening(); initViewer(); initTraces(); initKymo(); initScatter(); initTable();
recompute(); routeFromRun(); restoreSession(); drawColorbar(); updateChips();
try { const f = sessionStorage.getItem("fh-readout-frame"); if (f !== null) { sessionStorage.removeItem("fh-readout-frame"); setFrame(+f); } } catch { /* no storage */ }
new ResizeObserver(() => invalidate("traces", "tracesSel", "tracesHov", "kymo", "kymoOvl", "hist", "scatter", "scatterSel", "scatterHov", "cell")).observe(document.querySelector("main"));
matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => { hitRGB = hexToRgb(css("--hit")); outlinesChanged(); invalidate(...ALL()); });
invalidate(...ALL());
request("O/lab"); request("O/p");
// #cell=<n>: open with that cell selected (from the overview; inside the window also when the page is already open)
function cellFromHash() {
  const m = location.hash.match(/cell=(\d+)/);  // (#cell=<n>&<time>: the same cell again)
  if (m) { const i = C.cell.indexOf(+m[1]); if (i >= 0) { select(i); setTimeout(() => zoomTo([i]), 200); } }
}
cellFromHash(); window.addEventListener("hashchange", cellFromHash);
// in the background, when it fits in a third of the memory budget: all overview frames, for scrubbing through the movie
if (V.frames_path && VW * VH * 2 * NVF < RAW_BUDGET / 3) setTimeout(() => { for (let i = 1; i < NVF; i++) request(frameKey({ L: null }, i), [], 50 + i); }, 300);
