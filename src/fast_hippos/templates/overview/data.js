// ---------------------------------------------------------------- data of the run and the state of the page
const D = JSON.parse($("fh-data").textContent);
useNames(D.names);  // readable names of the cell values (pages of before 0.1.0b3: the keys)
const SCREEN = D.screening;
// the overview of an experiment folder: the images of all its samples (one run each), each with its sample and label
const EXP = D.kind === "experiment", RUNS = D.runs || [], HAS_LABEL = RUNS.some(r => r.label);
// images: per-cell columns (a sample of up to max_cells per image, all hits kept) and the response bands (5 x frames)
const IM = D.images.map((im, k) => {
  const cols = {}; for (const [n, v] of Object.entries(im.cells)) cols[n] = b64f32(v);
  const nShown = im.n_shown, rowOfCell = new Map();
  if (cols.cell) for (let i = 0; i < nShown; i++) rowOfCell.set(cols.cell[i], i);
  return { ...im, k, C: cols, B: b64f32(im.bands), BH: b64f32(im.bands_hits), rowOfCell };
});
// several FLIM readouts (channels of the fit) per image: an entry for each, all equal. The page shows one readout or all
// of them (the switch in the top bar). What belongs to the image (its cells, hits and positions) counts once.
const READOUTS = [...new Set(IM.map(im => im.readout).filter(Boolean))];
for (const im of IM) im.of = im.of || im.name;
const inView = (im) => !S.readout || !im.readout || im.readout === S.readout;
const viewed = () => IM.filter(inView);
const onePerImage = (ks) => { const seen = new Set(); return ks.filter(k => !seen.has(IM[k].of) && seen.add(IM[k].of)); };
// in the plots: the readout before the name of the image (long names are cut off); with one readout shown: the image only
const plotName = (im) => (im.readout && !S.readout ? `${im.readout} · ${im.of}` : im.of);
const siblings = (k) => IM.filter(im => im.of === IM[k].of).map(im => im.k);
const nImages = (ks) => onePerImage(ks).length;
const NI = nImages(IM.map(im => im.k));
// the values of a metric for the cells of an entry; '<readout>.<metric>' (hit criteria): those of that readout of the image
function column(im, m) {
  const i = String(m).lastIndexOf("."); if (i < 0) return im.C[m];
  const other = IM.find(x => x.of === im.of && x.readout === m.slice(0, i)); return other && other.C[m.slice(i + 1)];
}
const imgColor = (k) => css(`--img-${k % 8}`);
const UNIT = D.is_lifetime ? "ns" : "";
const hasStim = IM.some(im => im.events.stimulation !== null), hasCal = IM.some(im => im.events.calibration !== null);
const hasPositions = SCREEN && IM.some(im => im.has_positions || im.hits.length);
const EXTRA_TIPS = { "area_(um2)": "Cell area in µm²", "area_(px)": "Cell area in pixels", mean_intensity: "Mean intensity of the cell", circularity: "Circularity 4πA/P² (1 = a perfect circle)" };
// the area in µm² (results of before it existed: in pixels, until they are re-analyzed)
const METRIC_KEYS = [...Object.keys(D.metrics), IM.some(im => im.C["area_(um2)"]) ? "area_(um2)" : "area_(px)", "mean_intensity", "circularity"]
  .filter(m => IM.some(im => im.C[m] && im.C[m].some(Number.isFinite)));
const metricTip = (m) => tipOf(m, D.metrics[m] || EXTRA_TIPS[m] || "");
const FLAG_LABEL = { few_cells: "few cells", low_valid: "low fraction valid", no_stimulation: "no stimulation", no_calibration: "no calibration",
  event_offset: "stimulation at another frame", no_cal_response: "no calibration response", no_positions: "no stage positions", no_hits: "no hits" };

const S = {
  readout: "",  // the readout shown ("": all)
  sel: new Set(onePerImage(IM.map(im => im.k)).slice(0, 6).flatMap(siblings)), hidden: new Set(), hover: -1, last: -1, sortCol: "index", sortDir: 1,
  metric: METRIC_KEYS.includes(D.response_metric) ? D.response_metric : (METRIC_KEYS[0] || ""), metricY: METRIC_KEYS.includes("baseline") ? "baseline" : (METRIC_KEYS[0] || ""),
  cmode: "dist", fit: "", logx: false, logy: false, align: hasStim, hitsOnly: false, sameScale: false, hitsOpen: false,
};
// the selected images, in the order of the table; 'shown' leaves out the curves switched off in the legend
function selected() { return tableOrder().filter(k => S.sel.has(k)); }
function shown() { return selected().filter(k => !S.hidden.has(k)); }
const safeName = (s) => String(s).replace(/[<>:"/\\|?*]/g, "_").trim();
const tsvCell = (v) => v === null || v === undefined || (typeof v === "number" && !Number.isFinite(v)) ? "" : String(v).replace(/[\t\n]/g, " ");

// ---------------------------------------------------------------- hover tip
const tipEl = $("tip");
function showTip(html, ev) {
  if (!html || !ev) { tipEl.style.display = "none"; return; }
  tipEl.innerHTML = html; tipEl.style.display = "block";
  tipEl.style.left = Math.min(ev.clientX + 14, innerWidth - tipEl.offsetWidth - 8) + "px";
  tipEl.style.top = Math.min(ev.clientY + 14, innerHeight - tipEl.offsetHeight - 8) + "px";
}
// a relative path as a link (folder names may hold '#', '%' or spaces)
const encPath = (p) => String(p).split("/").map(encodeURIComponent).join("/");
function openCell(im, cell) { if (im.href) openPage(`${encPath(im.href)}#cell=${cell}`); }
function setHover(k) { if (k === S.hover) return; S.hover = k; invalidate("tableHov", "resp", "metric", "maps"); }
