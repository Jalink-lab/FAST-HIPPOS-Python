// ---------------------------------------------------------------- remember the display settings of this dashboard
// Display choices are kept per dashboard (localStorage: also when it is opened again later); the view (frame, zoom,
// selection, scroll position) only across a reload of the tab, e.g. after 'Apply to run' (sessionStorage).
const PERSIST_KEY = "fast-hippos:" + location.pathname;
const DISPLAY_KEYS = ["lut", "dmin", "dmax", "bright", "isrc", "outl", "tsrc", "show", "tcol", "tmode", "tbins", "ksort", "kdesc", "rows",
  "sortCol", "sortDir", "sx", "sy", "slogx", "slogy", "sclass", "hlog", "cllog", "tool", "showRoute", "fillMetric", "showOutl", "smoothxy", "fps", "layer", "shade",
  "ch2", "lutAdd", "lutPartner", "dmin2", "dmax2", "bright2"];
function readStore(store) { try { return JSON.parse(store.getItem(PERSIST_KEY) || "null"); } catch { return null; } }
function writeStore(store, value) { try { store.setItem(PERSIST_KEY, JSON.stringify(value)); } catch { /* storage unavailable */ } }

// applied before the panels are built, so that they start with the remembered values
(function restoreDisplay() {
  const saved = readStore(localStorage); if (!saved) return;
  for (const k of DISPLAY_KEYS) if (k in saved && typeof saved[k] === typeof S[k]) S[k] = saved[k];
  if (!(S.dmax > S.dmin)) { S.dmin = D.display.min; S.dmax = D.display.max; }
  if (!(S.dmax2 > S.dmin2) && D.partner) { S.dmin2 = D.partner.min; S.dmax2 = D.partner.max; }
  for (const k of ["lut", "lutAdd", "lutPartner"]) if (!(S[k] in D.luts)) S[k] = k === "lutAdd" ? "gray" : D.display.lut;
  if (S.fillMetric && !(S.fillMetric in C) && !["__none", "__labels"].includes(S.fillMetric)) S.fillMetric = "";
  if (S.rows === "excl") S.rows = "all";  // (the list of excluded cells is opened when needed)
  if (S.lut === "gray") S.lut = "turbo";  // (no grey for the lifetime any more: Cells → none)
  if (!["hit", "cell", "hits", "nonhits"].includes(S.tcol)) S.tcol = "cell";  // (gray no longer exists)
  if (saved.theme) document.documentElement.dataset.theme = saved.theme;
})();

// ---- switching to the other FLIM readout of the image (Readout in the top bar, or R): the view goes along. The
// settings of the Screening panel that were not applied yet go along too: they are about the image, not about one readout. The
// image keeps showing the same: what was the second channel (the other readout) is now the first, and the other way
// round, each with its own colours, range and brightness; frame, zoom and selection stay.
const CARRY_KEY = "fh-readout-carry";
const CARRY_DISPLAY = ["shade", "isrc", "outl", "showOutl", "smoothxy", "show", "tool", "tmode", "tcol", "tsrc", "fps", "lutAdd", "ch2", "layer"];
function nextReadout() {  // R: the dashboard of the next readout (with two: the other one)
  const i = D.readouts.findIndex(r => r.current);
  carryToReadout(D.readouts[(i + 1) % D.readouts.length].href);
}

function carryToReadout(href) {
  const partner = S.ch2 === "partner", display = {};
  for (const k of CARRY_DISPLAY) display[k] = S[k];
  if (partner) {  // the two lifetimes swap places
    Object.assign(display, { lut: S.lutPartner, lutPartner: S.lut, dmin: S.dmin2, dmax: S.dmax2, dmin2: S.dmin, dmax2: S.dmax,
      bright: S.bright2, bright2: S.bright });
    if (S.layer === "ch2") display.layer = "lifetime";  // the other readout alone: that is the first channel there
  } else display.bright = S.bright;
  try {
    sessionStorage.setItem(CARRY_KEY, JSON.stringify({ from: location.pathname, display, screen: screeningModified() ? screenToCarry() : null, theme: document.documentElement.dataset.theme || "",
      frame: S.frame, sel: [...S.sel], view: { s: view.s, tx: view.tx, ty: view.ty, auto: view.auto } }));
  } catch { /* no storage: only the page changes */ }
  saveState(); if (SHELL && SHELL.moved) SHELL.moved(window, href);  // (the window: its list of images follows)
  location.replace(href);
}
function screenToCarry() {
  const p = structuredClone(SCR.params), own = { ownFrames: SCR.ownFrames, events: SCR.events, touched: SCR.ownFrames && eventsTouched, ownGates: SCR.ownGates, gates: pick(p, GATE_KEYS) };
  for (const k of GATE_KEYS) delete p[k];
  p.criteria.forEach(c => { c.metric = fullKey(c.metric); if (c.metric2) c.metric2 = fullKey(c.metric2); }); p.sort_by = fullKey(p.sort_by);
  return { image: D.image, params: p, mode: SCR.mode, on: SCR.on, manual: [...SCR.manual], excluded: [...SCR.excluded], shared: sharedEvents(), sharedTouched: SCR.sharedTouched,
    readouts: { [READOUT]: own, [D.partner.name]: SCR.other } };
}
function screenFromCarry(c) {
  const mine = c.readouts[READOUT], other = c.readouts[D.partner.name]; if (c.image !== D.image || !mine || !other) return;
  Object.assign(SCR.params, c.params, mine.gates); SCR.params.criteria = c.params.criteria.map(ownKeys); SCR.params.sort_by = ownKey(c.params.sort_by);
  Object.assign(SCR, { mode: c.mode, on: c.on, manual: new Set(c.manual), excluded: new Set(c.excluded || []), shared: c.shared, sharedTouched: c.sharedTouched, other, ownFrames: mine.ownFrames, ownGates: mine.ownGates });
  SCR.events = structuredClone(mine.ownFrames ? mine.events : c.shared); ARRIVED_TOUCHED = mine.touched || c.sharedTouched;
}
let CARRY = null, ARRIVED_TOUCHED = false;
(function arriveFromReadout() {
  try { CARRY = JSON.parse(sessionStorage.getItem(CARRY_KEY) || "null"); sessionStorage.removeItem(CARRY_KEY); } catch { CARRY = null; }
  if (!CARRY || CARRY.from === location.pathname) { CARRY = null; return; }
  for (const [k, v] of Object.entries(CARRY.display || {})) if (k in S && typeof v === typeof S[k]) S[k] = v;
  if (!(S.dmax > S.dmin)) { S.dmin = D.display.min; S.dmax = D.display.max; }
  if (CARRY.theme) document.documentElement.dataset.theme = CARRY.theme;
  if (CARRY.screen && SEVERAL) screenFromCarry(CARRY.screen);
})();
function restoreCarried() {  // after the panels are built: frame, selection and zoom of the other readout's page
  if (!CARRY) return;
  if (Number.isInteger(CARRY.frame)) setFrame(CARRY.frame);
  if (Array.isArray(CARRY.sel)) selectMany(CARRY.sel.filter(i => Number.isInteger(i) && i >= 0 && i < N), false);
  const v = CARRY.view; if (v && !v.auto) { Object.assign(view, { s: v.s, tx: v.tx, ty: v.ty, auto: false, fitted: true }); invalidate("viewer"); }
}

function saveState() {
  const display = { theme: document.documentElement.dataset.theme || "" };
  for (const k of DISPLAY_KEYS) display[k] = S[k];
  writeStore(localStorage, display);
  writeStore(sessionStorage, { frame: S.frame, sel: [...S.sel], view: { s: view.s, tx: view.tx, ty: view.ty, auto: view.auto },
    kzoom: S.kzoom, kstart: S.kstart, scroll: window.scrollY, screenClosed: $("scrbody").classList.contains("closed") });
}
addEventListener("pagehide", saveState);
addEventListener("beforeunload", saveState);
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") saveState(); });

// after the panels are built: controls that do not read their value from S, and the view of a reloaded tab
function restoreSession() {
  const setIf = (id, prop, v) => { const el = $(id); if (el) el[prop] = v; };
  for (const id of ["sx", "sy"]) {  // an axis that no longer exists falls back to the default
    if (![...$(id).options].some(o => o.value === S[id])) S[id] = id === "sx" ? "mean_intensity" : "@value";
    $(id).value = S[id];
  }
  setIf("slogx", "checked", S.slogx); setIf("slogy", "checked", S.slogy); setIf("sclass", "checked", !!S.sclass); setIf("hlog", "checked", S.hlog); setIf("cllog", "checked", S.cllog);
  setIf("isrc", "value", S.isrc); setIf("bright", "value", Math.log10(S.bright)); setIf("vfill", "value", S.fillMetric);
  if (![...$("ksort").options].some(o => o.value === S.ksort)) S.ksort = "@response";  // a value that no longer exists
  setIf("ksort", "value", S.ksort); setIf("kdir", "value", S.kdesc ? "1" : "0");
  setIf("vroute", "checked", S.showRoute); setIf("vroute2", "checked", S.showRoute);
  setIf("vsmooth", "value", String(S.smoothxy));
  setIf("voutl", "checked", S.showOutl); setIf("outl", "disabled", !S.showOutl);
  setIf("dmin", "value", +(+S.dmin).toPrecision(4)); setIf("dmax", "value", +(+S.dmax).toPrecision(4));
  hitRGB = hexToRgb(css("--hit"));
  if (S.fillMetric) fillsChanged();
  const s = readStore(sessionStorage); if (!s) return;
  if (Number.isInteger(s.frame)) setFrame(s.frame);
  if (s.kzoom >= 1) { S.kzoom = s.kzoom; S.kstart = s.kstart || 0; syncKymoZoom(); invalidate("kymo", "kymoOvl"); }
  if (Array.isArray(s.sel)) selectMany(s.sel.filter(i => Number.isInteger(i) && i >= 0 && i < N), false);
  if (s.view && !s.view.auto) { Object.assign(view, { s: s.view.s, tx: s.view.tx, ty: s.view.ty, auto: false, fitted: true }); invalidate("viewer"); }
  if (typeof s.screenClosed === "boolean" && s.screenClosed !== $("scrbody").classList.contains("closed")) $("scrtoggle").click();
  if (s.scroll) requestAnimationFrame(() => requestAnimationFrame(() => scrollTo(0, s.scroll)));
}
