// ---------------------------------------------------------------- image viewer: embedded overview + lazily loaded tile pyramid
const V = D.viewer, W0 = D.image_size[0], H0 = D.image_size[1], F0 = V.factor, NVF = V.frames.length;
const VW = V.size[0], VH = V.size[1];
const TLEVELS = (V.tiles && V.tiles.levels) || [];   // finer levels (factor 1, 2, ...), loaded on demand
const TSIZE = (V.tiles && V.tiles.tile) || 512;
const vwrap = $("vwrap"), vimg = $("vimg"), vsel = $("vsel"), vhov = $("vhov"), vsvg = $("vsvg");
const view = { s: 1, tx: 0, ty: 0, fitted: false, auto: true };  // s = screen px per full-resolution px; auto = keep fitting
let renderVersion = 0, outlineVersion = 0;

// ---- caches (Map keeps insertion order -> simple LRU)
function lru(max) {
  const m = new Map();
  return { get(k) { const v = m.get(k); if (v !== undefined) { m.delete(k); m.set(k, v); } return v; },
    set(k, v) { m.set(k, v); while (m.size > max) m.delete(m.keys().next().value); }, has: (k) => m.has(k), clear: () => m.clear() };
}
// the decoded frames and tiles: limited by memory (bytes), not by number, so that a whole movie at full screen can stay
// loaded (a 512² tile is 0.5 MB: its lifetime codes and intensities); about an eighth of the computer's memory, 0.5-1.5 GB
const RAW_BUDGET = Math.min(1.5e9, Math.max(0.5e9, ((navigator.deviceMemory || 8) * 1e9) / 8));
function lruBytes(max, size) {
  const m = new Map(); let total = 0;
  return { get(k) { const v = m.get(k); if (v !== undefined) { m.delete(k); m.set(k, v); } return v; },
    set(k, v) { if (m.has(k)) total -= size(m.get(k)); m.set(k, v); total += size(v);
      while (total > max && m.size > 1) { const [k0, v0] = m.entries().next().value; m.delete(k0); total -= size(v0); } },
    has: (k) => m.has(k), clear: () => { m.clear(); total = 0; }, bytes: () => total };
}
const rawCache = lruBytes(RAW_BUDGET, (e) => e.c.length * (e.b ? 3 : 2)), labCache = lru(120), compCache = lru(100), outCache = lru(100), fillCache = lru(60), lastComp = new Map();
let fillVersion = 0, fillRange = [0, 1];
// inflight: key -> { prio (0 = needed on screen now), then: layers to redraw when it arrives (of every requester) }
const inflight = new Map(); let active = 0; const queue = [];
const FAILED = new Map();  // key -> time: a frame or tile that could not be loaded (not asked for again for 10 s)

// Decoding the PNGs (lifetime code in R, intensity in G; labels as R + 256 G + 65536 B) in background workers, so
// that playing and panning stay smooth while frames load; in the page itself where workers are not available.
const WORKER_SRC = `self.onmessage = async (e) => {
  const { id, url, lab, ab } = e.data;
  try {
    const bmp = await createImageBitmap(await (await fetch(url)).blob(), { colorSpaceConversion: "none", premultiplyAlpha: "none" });
    const w = bmp.width, h = bmp.height, c = new OffscreenCanvas(w, h), x = c.getContext("2d", { willReadFrequently: true });
    x.drawImage(bmp, 0, 0); bmp.close(); const d = x.getImageData(0, 0, w, h).data;
    if (lab) { self.postMessage({ id, w, h, rgba: d.buffer }, [d.buffer]); return; }
    const n = w * h, cc = new Uint8Array(n), g = new Uint8Array(n), b = ab ? new Uint8Array(n) : null;
    for (let p = 0, q = 0; p < n; p++, q += 4) { cc[p] = d[q]; g[p] = d[q + 1]; if (b) b[p] = d[q + 2]; }
    self.postMessage({ id, w, h, c: cc.buffer, g: g.buffer, b: b && b.buffer }, b ? [cc.buffer, g.buffer, b.buffer] : [cc.buffer, g.buffer]);
  } catch (err) { self.postMessage({ id, error: String(err) }); }
};`;
const DECODERS = (() => {
  try {
    if (typeof OffscreenCanvas === "undefined" || typeof createImageBitmap === "undefined") return [];
    const url = URL.createObjectURL(new Blob([WORKER_SRC], { type: "text/javascript" }));
    return Array.from({ length: Math.max(2, Math.min(6, (navigator.hardwareConcurrency || 4) - 1)) }, () => new Worker(url));
  } catch { return []; }  // e.g. a browser that does not allow workers for pages opened from disk
})();
const decodeWaiters = new Map(); let decodeId = 0, decodeNext = 0;
DECODERS.forEach(w => {
  w.onmessage = (e) => { const r = decodeWaiters.get(e.data.id); decodeWaiters.delete(e.data.id); if (r) r(e.data); };
  w.onerror = () => {  // a worker that does not run: decode in the page instead (also what it was waiting for)
    DECODERS.splice(DECODERS.indexOf(w), 1);
    for (const [id, r] of decodeWaiters) { decodeWaiters.delete(id); r({ error: "worker" }); }
  };
});
function splitRGBA(d, w, h) {  // the channels that are used: lifetime code (R), intensity (G), additional channel (B)
  const n = w * h, c = new Uint8Array(n), g = new Uint8Array(n), b = V.additional ? new Uint8Array(n) : null;
  for (let p = 0, q = 0; p < n; p++, q += 4) { c[p] = d[q]; g[p] = d[q + 1]; if (b) b[p] = d[q + 2]; }
  return { c, g, b, w, h };
}
function decodeInPage(url) {
  return new Promise((res, rej) => { const im = new Image(); im.onload = () => {
    const c = document.createElement("canvas"); c.width = im.width; c.height = im.height;
    const x = c.getContext("2d", { willReadFrequently: true }); x.drawImage(im, 0, 0);
    res({ data: x.getImageData(0, 0, im.width, im.height).data, w: im.width, h: im.height }); }; im.onerror = rej; im.src = url; });
}
// a decoded image: { c, g, w, h } (frames, tiles, projection) or { data, w, h } with RGBA (labels, for labelEntry)
async function decodeURL(url, isLab) {
  if (DECODERS.length) {
    const r = await new Promise((res) => { const id = ++decodeId; decodeWaiters.set(id, res);
      DECODERS[decodeNext++ % DECODERS.length].postMessage({ id, url, lab: isLab, ab: !!V.additional }); });
    if (!r.error) return isLab ? { data: new Uint8ClampedArray(r.rgba), w: r.w, h: r.h }
      : { c: new Uint8Array(r.c), g: new Uint8Array(r.g), b: r.b ? new Uint8Array(r.b) : null, w: r.w, h: r.h };
  }
  const img = await decodeInPage(url);  // no workers, or the worker could not decode it
  return isLab ? img : splitRGBA(img.data, img.w, img.h);
}
// tiles and frames are .js files calling FHTile(key, dataURL): works from file:// where fetch() is blocked
const tileWaiters = new Map();
window.FHTile = (key, url) => { const r = tileWaiters.get(key); if (r) { tileWaiters.delete(key); r(url); } };
function loadScriptURL(key, src) {
  return new Promise((resolve) => {
    tileWaiters.set(key, resolve);
    const s = document.createElement("script"); s.src = src;
    s.onload = () => s.remove(); s.onerror = () => { s.remove(); tileWaiters.delete(key); resolve(null); };
    document.head.appendChild(s);
  });
}
function sourceURL(key) {
  if (key === "O/lab") return Promise.resolve(V.labels);
  if (key === "O/p") return Promise.resolve(V.projection);
  if (key.startsWith("O/t")) {  // overview frames: in the page (older dashboards: all; now the first), else frames/t<i>.js
    const i = +key.slice(3);
    return V.images[i] ? Promise.resolve(V.images[i]) : V.frames_path ? loadScriptURL(key, `${V.frames_path}/t${i}.js`) : Promise.resolve(null);
  }
  return loadScriptURL(key, `${V.tiles.path}/${key}.js`);
}
// request(key, then, prio): cached entry, or null (and starts loading); `then` layers are redrawn when it arrives.
// prio: 0 = needed on screen now; k = needed k frames from now (playing); higher = loaded in the background
function request(key, then = ["viewer", "viewerSel", "cell"], prio = 0) {
  const isLab = key.endsWith("lab") || key.includes("/lab_");
  const hit = (isLab ? labCache : rawCache).get(key);
  if (hit) return hit;
  if (performance.now() - (FAILED.get(key) ?? -1e9) < 10000) return null;  // missing: not again right away
  const was = inflight.get(key);
  if (!was) { inflight.set(key, { prio, then: new Set(then) }); queue.push({ key, isLab, prio }); pump(); }
  else {
    then.forEach(l => was.then.add(l));
    if (prio < was.prio) { was.prio = prio; const q = queue.find(e => e.key === key); if (q) q.prio = prio; }  // needed sooner
  }
  return null;
}
const MAX_ACTIVE = 8;
function pump() {
  while (active < MAX_ACTIVE && queue.length) {
    let bi = 0; for (let i = 1; i < queue.length; i++) if (queue[i].prio < queue[bi].prio || (queue[i].prio === queue[bi].prio && i > bi)) bi = i;
    const { key, isLab } = queue.splice(bi, 1)[0];  // the most urgent; among equals the newest (on screen now)
    active++;
    sourceURL(key).then(url => url ? decodeURL(url, isLab) : null).then(img => {
      if (img) (isLab ? labCache : rawCache).set(key, isLab ? labelEntry(img) : img); else FAILED.set(key, performance.now());
    }).catch(() => FAILED.set(key, performance.now())).finally(() => {
      const e = inflight.get(key); active--; inflight.delete(key); invalidate(...(e ? e.then : [])); pump();
    });
  }
  const n = [...inflight.values()].filter(e => e.prio <= 1).length;  // what is (almost) on screen; the look-ahead is silent
  $("loading").textContent = BUFFERING ? "buffering…" : n ? `loading ${n} tile${n > 1 ? "s" : ""}…` : "";
}
let BUFFERING = false;  // playing waits for the next frame to be complete (set by the play loop in main.js)
function labelEntry(img) {
  const { data, w, h } = img, lab = new Int32Array(w * h), bnd = [];
  for (let p = 0; p < w * h; p++) lab[p] = data[4 * p] + 256 * data[4 * p + 1] + 65536 * data[4 * p + 2];
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const p = y * w + x, l = lab[p]; if (!l) continue;
    if ((x > 0 && lab[p - 1] !== l) || (x < w - 1 && lab[p + 1] !== l) || (y > 0 && lab[p - w] !== l) || (y < h - 1 && lab[p + w] !== l)) bnd.push(p);
  }
  // per-label index into bnd (sorted by label) for fast single-cell outlines
  const b = Int32Array.from(bnd).sort((p, q) => lab[p] - lab[q]), first = new Map();
  for (let k = b.length - 1; k >= 0; k--) first.set(lab[b[k]], k);
  return { lab, bnd: b, first, w, h };
}

// ---- levels and tiles
function vfIndex(t) { let lo = 0; for (let i = 0; i < NVF; i++) if (V.frames[i] <= t) lo = i; return lo; }
const OVERVIEW = { f: F0, overview: true };
function chooseLevel(s) {
  // coarsest level that still has at least ~1 level pixel per screen pixel
  const want = 1 / s; let best = OVERVIEW;
  if (F0 <= Math.max(1, want) || !TLEVELS.length) return OVERVIEW;
  for (const L of TLEVELS) if (L.factor <= Math.max(1, want)) best = L;
  return best === OVERVIEW ? TLEVELS[0] : best;
}
function tilesInView(L, cw, ch, vw) {
  const f = L.factor, x0 = Math.max(0, -vw.tx / vw.s / f), y0 = Math.max(0, -vw.ty / vw.s / f);
  const x1 = Math.min(L.width, (cw - vw.tx) / vw.s / f), y1 = Math.min(L.height, (ch - vw.ty) / vw.s / f);
  const out = [];
  for (let ty = Math.floor(y0 / TSIZE); ty <= Math.min(L.ny - 1, Math.floor((y1 - 1) / TSIZE)); ty++)
    for (let tx = Math.floor(x0 / TSIZE); tx <= Math.min(L.nx - 1, Math.floor((x1 - 1) / TSIZE)); tx++)
      out.push({ L, tx, ty, x: tx * TSIZE, y: ty * TSIZE, f, pos: `L${L.level}/${ty}_${tx}` });
  return out;
}
const frameKey = (t, vf) => t.L ? `L${t.L.level}/t${vf}_${t.ty}_${t.tx}` : `O/t${vf}`;
const projKey = (t) => t.L ? `L${t.L.level}/p_${t.ty}_${t.tx}` : "O/p";
const labKey = (t) => t.L ? `L${t.L.level}/lab_${t.ty}_${t.tx}` : "O/lab";

// ---- compositing: lifetime code (R) through the LUT, times intensity (G or projection)
function luts() {
  const tauIdx = new Int16Array(256); tauIdx[0] = -1;
  for (let r = 1; r < 256; r++) { const v = V.lo + (r - 1) / 254 * (V.hi - V.lo); let x = (v - S.dmin) / (S.dmax - S.dmin); x = x < 0 ? 0 : x > 1 ? 1 : x; tauIdx[r] = Math.round(x * 255) * 3; }
  const gain = new Float32Array(256); for (let g = 0; g < 256; g++) gain[g] = Math.min(1, g / 255 * S.bright);
  return { tauIdx, gain, L: LUTS[S.lut] };
}
let LT = null;
// the lifetime codes (R; 0 = no value) as the NaN-aware mean over a (2r+1)² square of pixels and over the frames
// `frs` (the frame itself and its neighbours), as viewer_data._nan_box did: no value where less than 20 % of the
// box has one (or 50 % at a pixel without a value of its own; `own` = the index of the frame itself in frs)
function smoothCodes(frs, r, own = 0) {
  const { w, h } = frs[0], n = w * h, data = frs[own].c, sum = new Float32Array(n), cnt = new Float32Array(n);
  const hs = new Float32Array(n), hc = new Float32Array(n), out = new Uint8Array(n);
  for (const fr of frs) { const d = fr.c; for (let p = 0; p < n; p++) { const v = d[p]; if (v) { sum[p] += v; cnt[p]++; } } }
  for (let y = 0; y < h; y++) {  // running sums along x, then y (edges: the nearest pixel, as mode="nearest")
    const o = y * w; let s = 0, c = 0;
    for (let i = -r - 1; i < r; i++) { const p = o + Math.min(w - 1, Math.max(0, i)); s += sum[p]; c += cnt[p]; }
    for (let x = 0; x < w; x++) {
      const a = o + Math.min(w - 1, x + r), b = o + Math.max(0, x - r - 1);
      s += sum[a] - sum[b]; c += cnt[a] - cnt[b]; hs[o + x] = s; hc[o + x] = c;
    }
  }
  const area = (2 * r + 1) * (2 * r + 1) * frs.length;
  for (let x = 0; x < w; x++) {
    let s = 0, c = 0;
    for (let i = -r - 1; i < r; i++) { const p = Math.min(h - 1, Math.max(0, i)) * w + x; s += hs[p]; c += hc[p]; }
    for (let y = 0; y < h; y++) {
      const a = Math.min(h - 1, y + r) * w + x, b = Math.max(0, y - r - 1) * w + x;
      s += hs[a] - hs[b]; c += hc[a] - hc[b];
      const p = y * w + x, frac = c / area;
      out[p] = frac <= 0.2 || (!data[p] && frac <= 0.5) ? 0 : Math.round(s / c);
    }
  }
  return out;
}
// radius in pixels of a level with this down-sampling factor (a coarser level is already averaged over f × f)
const INTENSITY_ONLY = !D.is_lifetime && !String(D.unit).startsWith("Ratio");  // the colour is the intensity itself
const smoothRadius = (f) => (V.smoothed_xy === null || V.smoothed_xy === undefined || INTENSITY_ONLY ? 0 : Math.floor(S.smoothxy / f + 0.25));
// time smoothing of the image: the smoothing of the traces (Timing in the screening pane), when the traces show it;
// as a radius in viewer frames (a long movie may keep every k-th frame only)
const VSTRIDE = NVF > 1 ? V.frames[1] - V.frames[0] : 1;
const timeRadius = () => (V.smoothed_xy === null || V.smoothed_xy === undefined || S.tsrc !== "smoothed" ? 0
  : Math.round(Math.floor(SCR.params.smooth_traces || 0) / VSTRIDE));
// viewer frame vf + k, kept within the movie and (smoothing in segments) within the stretch of vf: baseline,
// response or calibration; beyond its edge the edge frame is repeated, as for the traces
function timeNeighbour(vf, k) {
  let lo = 0, hi = NVF - 1;
  const starts = FHScreen.segmentStarts(SCR.events, SCR.params.smooth_mode), f0 = V.frames[vf];
  for (const s of starts) { if (s <= f0) { while (lo < NVF - 1 && V.frames[lo] < s) lo++; } else { while (hi > 0 && V.frames[hi] >= s) hi--; } }
  return Math.min(hi, Math.max(lo, vf + k));
}
function composite(frs, pr, f = 1, own = 0) {
  const fr = frs[own], c = document.createElement("canvas"); c.width = fr.w; c.height = fr.h;
  const x = c.getContext("2d"), img = x.createImageData(fr.w, fr.h), out = img.data, dc = fr.c, dg = fr.g, { tauIdx, gain, L } = LT;
  if (S.layer === "additional" && fr.b) {  // the additional channel, in grey (brightness as the intensity)
    const ab = fr.b; for (let q = 0, p = 0; q < out.length; q += 4, p++) { out[q] = out[q + 1] = out[q + 2] = gain[ab[p]] * 255; out[q + 3] = 255; }
    x.putImageData(img, 0, 0); return c;
  }
  const useProj = !!pr, r = smoothRadius(f), sm = r > 0 || frs.length > 1 ? smoothCodes(frs, r, own) : null;
  for (let q = 0, p = 0; q < out.length; q += 4, p++) {
    const k = tauIdx[sm ? sm[p] : dc[p]], g = gain[useProj ? pr.c[p] : dg[p]];
    if (k < 0) { const v = g * 140; out[q] = out[q + 1] = out[q + 2] = v; }
    else { out[q] = L[k] * g; out[q + 1] = L[k + 1] * g; out[q + 2] = L[k + 2] * g; }
    out[q + 3] = 255;
  }
  x.putImageData(img, 0, 0); return c;
}
function tileImage(t, vf, then) {
  const fk = frameKey(t, vf), key = `${fk}|${S.isrc}|${S.layer}|${renderVersion}`;
  let c = compCache.get(key); if (c) return c;
  const rt = timeRadius(), frs = [];  // the frame and its neighbours (the edge frame repeated, as for the traces)
  for (let k = -rt; k <= rt; k++) frs.push(request(frameKey(t, timeNeighbour(vf, k)), then));
  const pr = S.isrc === "projection" ? request(projKey(t), then) : null;
  if (frs.some(fr => !fr) || (S.isrc === "projection" && !pr)) return null;
  c = composite(frs, pr, t.L ? t.L.factor : F0, rt); compCache.set(key, c); return c;
}
let hitRGB = [255, 79, 176], selRGB = [255, 255, 255];
const cellRGBCache = new Map();
function cellRGB(i) {  // the colour of cellColor(i) (hsl), as [r, g, b]
  let c = cellRGBCache.get(i); if (c) return c;
  const h = ((i * 137.508) % 360) / 360, s = 0.72, l = 0.58, q = l + s - l * s, p = 2 * l - q;
  const f = (t) => { t = (t + 1) % 1; return Math.round(255 * (t < 1 / 6 ? p + (q - p) * 6 * t : t < 1 / 2 ? q : t < 2 / 3 ? p + (q - p) * (2 / 3 - t) * 6 : p)); };
  c = [f(h + 1 / 3), f(h), f(h - 1 / 3)]; cellRGBCache.set(i, c); return c;
}
function outlineImage(t) {
  const lk = labKey(t), key = `${lk}|${outlineVersion}`;
  let c = outCache.get(key); if (c) return c;
  const le = request(lk); if (!le) return null;
  c = document.createElement("canvas"); c.width = le.w; c.height = le.h;
  const x = c.getContext("2d"), img = x.createImageData(le.w, le.h), d = img.data, mode = S.outl, perCell = S.tcol === "cell";
  for (const p of le.bnd) {
    const i = le.lab[p] - 1; if (i < 0 || i >= N) continue;
    let rgb = null, a = 255;
    if (S.sel.has(i)) rgb = perCell ? cellRGB(i) : selRGB;  // the selection is always shown, whatever the mode
    else if ((mode === "hits" || mode === "all") && HIT[i]) rgb = hitRGB;
    else if (mode === "all") { rgb = [200, 200, 200]; a = 110; }
    if (!rgb) continue;
    const q = p * 4; d[q] = rgb[0]; d[q + 1] = rgb[1]; d[q + 2] = rgb[2]; d[q + 3] = a;
  }
  x.putImageData(img, 0, 0); outCache.set(key, c); return c;
}

// cells filled with the colour of a per-cell metric (spatial pattern of responses / hits)
function fillImage(t) {
  const lk = labKey(t), key = `${lk}|${fillVersion}`;
  let c = fillCache.get(key); if (c) return c;
  const le = request(lk); if (!le) return null;
  c = document.createElement("canvas"); c.width = le.w; c.height = le.h;
  const x = c.getContext("2d"), img = x.createImageData(le.w, le.h), d = img.data, vals = C[S.fillMetric], Lv = LUTS.viridis;
  const [lo, hi] = fillRange, cache = new Map();
  for (let p = 0; p < le.lab.length; p++) {
    const l = le.lab[p]; if (!l || l > N) continue;
    let k = cache.get(l);
    if (k === undefined) { const v = vals[l - 1]; k = v === null || !Number.isFinite(v) ? -1 : Math.round(Math.max(0, Math.min(1, (v - lo) / (hi - lo || 1))) * 255) * 3; cache.set(l, k); }
    if (k < 0) continue;
    const q = p * 4; d[q] = Lv[k]; d[q + 1] = Lv[k + 1]; d[q + 2] = Lv[k + 2]; d[q + 3] = 200;
  }
  x.putImageData(img, 0, 0); fillCache.set(key, c); return c;
}
function fillsChanged() {
  if (S.fillMetric) { const q = quantiles(Array.from(C[S.fillMetric], v => v ?? NaN), [0.02, 0.98]); fillRange = Number.isFinite(q[0]) ? q : [0, 1]; }
  fillVersion++; invalidate("viewerSel"); drawColorbar();
}

// generic renderer (used for the main view and for the cell card crop)
function renderImage(ctx, cw, ch, vw, then) {
  const vf = vfIndex(S.frame), L = chooseLevel(vw.s);
  const drawOverview = () => {
    ctx.imageSmoothingEnabled = vw.s * F0 < 1;
    const ov = tileImage({ L: null }, vf, then);
    if (ov) ctx.drawImage(ov, vw.tx, vw.ty, VW * F0 * vw.s, VH * F0 * vw.s);
  };
  if (L === OVERVIEW) { drawOverview(); return; }
  // the tiles of this frame; the overview underneath only where a tile is missing (it costs as much as several tiles)
  const tiles = tilesInView(L, cw, ch, vw).map(t => [t, tileImage(t, vf, then)]);
  if (tiles.some(([, c]) => !c)) drawOverview();
  ctx.imageSmoothingEnabled = vw.s * L.factor < 1;
  for (const [t, c0] of tiles) {
    let c = c0;
    if (c) lastComp.set(t.pos, c); else c = lastComp.get(t.pos);  // previous frame while loading
    if (c) ctx.drawImage(c, vw.tx + t.x * t.f * vw.s, vw.ty + t.y * t.f * vw.s, c.width * t.f * vw.s, c.height * t.f * vw.s);
  }
}
function renderOutlines(ctx, cw, ch, vw, make = outlineImage) {
  const L = chooseLevel(vw.s); ctx.imageSmoothingEnabled = false;
  const tiles = L === OVERVIEW ? [{ L: null, x: 0, y: 0, f: F0 }] : tilesInView(L, cw, ch, vw);
  let fallback = false;
  for (const t of tiles) {
    const c = make(t);
    if (!c && t.L && !fallback) { const ov = make({ L: null }); if (ov) ctx.drawImage(ov, vw.tx, vw.ty, VW * F0 * vw.s, VH * F0 * vw.s); fallback = true; continue; }
    if (c) ctx.drawImage(c, vw.tx + t.x * t.f * vw.s, vw.ty + t.y * t.f * vw.s, c.width * t.f * vw.s, c.height * t.f * vw.s);
  }
}
// boundary pixels of one cell in screen coordinates (for the hover outline)
function cellBoundary(i, cw, ch, vw) {
  const L = chooseLevel(vw.s), out = [];
  const tiles = L === OVERVIEW ? [{ L: null, x: 0, y: 0, f: F0 }] : tilesInView(L, cw, ch, vw);
  for (const t of tiles) {
    const le = labCache.get(labKey(t)); if (!le) continue;
    const k0 = le.first.get(i + 1); if (k0 === undefined) continue;
    for (let k = k0; k < le.bnd.length && le.lab[le.bnd[k]] === i + 1; k++) { const p = le.bnd[k]; out.push([vw.tx + (t.x + p % le.w) * t.f * vw.s, vw.ty + (t.y + Math.floor(p / le.w)) * t.f * vw.s, t.f * vw.s]); }
  }
  return out;
}

// ---- layers
function canvasSize(c) { const r = vwrap.getBoundingClientRect(), dpr = window.devicePixelRatio || 1; const W = Math.round(r.width * dpr), H = Math.round(r.height * dpr); if (c.width !== W || c.height !== H) { c.width = W; c.height = H; } const x = c.getContext("2d"); x.setTransform(dpr, 0, 0, dpr, 0, 0); x.clearRect(0, 0, r.width, r.height); return [x, r.width, r.height]; }
function drawViewer() {
  if (!view.fitted) fitView(false);
  LT = luts();
  const [x, w, h] = canvasSize(vimg); renderImage(x, w, h, view);
  if (S.playing) prefetch();
  const L = chooseLevel(view.s);
  const z = view.s * 100; $("vzoom").textContent = `${z < 10 ? z.toFixed(1) : Math.round(z)} %`;
  $("vinfo").textContent = `${W0}×${H0} px · ${L === OVERVIEW ? (F0 > 1 ? `overview 1:${F0}` : "full resolution") : (L.factor > 1 ? `tiles 1:${L.factor}` : "full resolution")}` + (NVF < T ? ` · ${NVF} of ${T} frames` : "");
  invalidate("viewerSel", "viewerHov");
}
// the decoded frames that the view needs for viewer frame vf: the tiles (or the overview) in view, with the neighbouring
// frames of the time smoothing
function viewKeys(vf) {
  const L = chooseLevel(view.s), r = vwrap.getBoundingClientRect(), rt = timeRadius(), keys = [];
  const tiles = L === OVERVIEW ? [{ L: null }] : tilesInView(L, r.width, r.height, view);
  for (const t of tiles) for (let k = -rt; k <= rt; k++) keys.push(frameKey(t, timeNeighbour(vf, k)));
  return keys;
}
const frameReady = (vf) => viewKeys(vf).every(k => rawCache.has(k) || FAILED.has(k));  // (a missing file: play on)
// playing: the frames ahead in the current view are loaded in advance, the nearest first, as many as fit in half the
// memory budget (all of them for most movies, so that the second loop plays from memory)
function prefetch(from = S.frame) {
  const cur = vfIndex(from), keys = viewKeys(cur), L = chooseLevel(view.s);
  const bytes = keys.length * 2 * (L === OVERVIEW ? VW * VH : TSIZE * TSIZE);
  const ahead = Math.max(2, Math.min(NVF - 1, Math.floor(RAW_BUDGET / 2 / Math.max(1, bytes))));
  for (let k = 1; k <= ahead; k++) for (const key of viewKeys((cur + k) % NVF)) request(key, [], k);
}
function drawViewerSel() {
  const [x, w, h] = canvasSize(vsel);
  if (S.fillMetric && C[S.fillMetric]) renderOutlines(x, w, h, view, fillImage);
  if (S.showOutl) renderOutlines(x, w, h, view);
}
function drawViewerHov() {
  const [x, w, h] = canvasSize(vhov);
  if (S.hover >= 0) { x.fillStyle = css("--hover"); for (const [px, py, sz] of cellBoundary(S.hover, w, h, view)) x.fillRect(px, py, Math.max(1, sz), Math.max(1, sz)); }
  if (S.showRoute && SCR.route) drawRoute(x);
  if (D.pixel_size) drawScaleBar(x, w, h);  // always
  drawLocator(x, w, h);
  drawTimeNote(x, w, h);
}
// the image is smoothed over time with the traces (Timing, far from the image): say so in the image
function drawTimeNote(x, w, h) {
  const r = Math.floor(SCR.params.smooth_traces || 0);
  if (!(r > 0) || S.tsrc !== "smoothed" || V.smoothed_xy === null || V.smoothed_xy === undefined) return;
  const t = `time smoothing ± ${r} frame${r === 1 ? "" : "s"}`;
  x.font = "11px system-ui"; const tw = x.measureText(t).width;
  x.fillStyle = "rgba(0,0,0,.45)"; x.fillRect(w - tw - 18, h - 24, tw + 10, 17);
  x.fillStyle = "rgba(255,255,255,.8)"; x.textAlign = "right"; x.fillText(t, w - 13, h - 12); x.textAlign = "start";
}
// where the view is in the image, when zoomed in: the whole image as a small frame, the visible part inside it
function drawLocator(x, w, h) {
  const iw = W0 * view.s, ih = H0 * view.s;
  const x0 = Math.max(0, -view.tx), y0 = Math.max(0, -view.ty), x1 = Math.min(iw, w - view.tx), y1 = Math.min(ih, h - view.ty);
  if (x1 <= x0 || y1 <= y0 || ((x1 - x0) * (y1 - y0)) / (iw * ih) > 0.97) return;  // (almost) all of the image is visible
  const k = Math.min(110 / W0, 110 / H0), mw = W0 * k, mh = H0 * k, mx = 12, my = 12, f = k / view.s;
  x.fillStyle = "rgba(0,0,0,.35)"; x.fillRect(mx, my, mw, mh);
  x.strokeStyle = "rgba(255,255,255,.55)"; x.lineWidth = 1; x.strokeRect(mx + 0.5, my + 0.5, mw - 1, mh - 1);
  const rx = mx + x0 * f, ry = my + y0 * f, rw = Math.max(3, (x1 - x0) * f), rh = Math.max(3, (y1 - y0) * f);
  x.fillStyle = "rgba(255,255,255,.22)"; x.fillRect(rx, ry, rw, rh);
  x.strokeStyle = "rgba(255,255,255,.9)"; x.lineWidth = 1.5; x.strokeRect(rx, ry, rw, rh);
}
function drawRoute(x) {
  const colors = ["#4da3ff", "#ffb347", "#7bd389", "#c792ea", "#ff6b6b", "#5ad1d1"];
  const sx = (i) => view.tx + POSX[i] * view.s, sy = (i) => view.ty + POSY[i] * view.s;
  SCR.route.chunks.forEach((chunk, k) => {
    if (chunk.length < 2) return;
    x.strokeStyle = colors[k % colors.length]; x.lineWidth = 1.5; x.globalAlpha = SCR.route.stale ? 0.35 : 0.9;
    x.beginPath(); chunk.forEach((i, j) => j ? x.lineTo(sx(i), sy(i)) : x.moveTo(sx(i), sy(i))); x.stroke();
    x.fillStyle = x.strokeStyle; x.beginPath(); x.arc(sx(chunk[0]), sy(chunk[0]), 5, 0, 7); x.fill();
    if (view.s > 0.6 * F0 && chunk.length < 400) { x.font = "10px system-ui"; x.fillStyle = "#fff"; chunk.forEach((i, j) => x.fillText(j + 1, sx(i) + 4, sy(i) - 4)); }
  });
  x.globalAlpha = 1;
}
function drawScaleBar(x, w, h) {
  const pxPerUm = view.s / D.pixel_size, target = 110 / pxPerUm, e = Math.pow(10, Math.floor(Math.log10(target)));
  const um = [1, 2, 5, 10].map(m => m * e).filter(v => v <= target * 1.4).pop() || e, len = um * pxPerUm;
  const x0 = 14, y0 = h - 16;
  x.fillStyle = "rgba(0,0,0,.5)"; x.fillRect(x0 - 6, y0 - 22, len + 12, 30);
  x.fillStyle = "#fff"; x.fillRect(x0, y0, len, 4);
  x.font = "12px system-ui"; x.textAlign = "center"; x.fillText(um >= 1000 ? `${um / 1000} mm` : `${um} µm`, x0 + len / 2, y0 - 6); x.textAlign = "start";
}
layer("viewer", drawViewer); layer("viewerSel", drawViewerSel); layer("viewerHov", drawViewerHov);
function outlinesChanged() { outlineVersion++; invalidate("viewerSel", "viewerHov", "cell"); }
function imageChanged() { renderVersion++; lastComp.clear(); invalidate("viewer", "cell"); }

// ---- navigation
// the scale at which the whole image fits in the panel: zooming out stops there
function fitScale() { const r = vwrap.getBoundingClientRect(); return r.width ? Math.min(r.width / W0, r.height / H0) : 0; }
function fitView(redraw = true, smooth = false) {  // smooth: glide there (the Fit button); else at once (start, resizing)
  const r = vwrap.getBoundingClientRect(); if (!r.width) return;
  const s = fitScale(), tx = (r.width - W0 * s) / 2, ty = (r.height - H0 * s) / 2;
  view.fitted = true; view.auto = true;
  if (smooth) { glideTo(s, tx, ty); return; }
  glide = null; view.s = s; view.tx = tx; view.ty = ty;
  if (redraw) invalidate("viewer");
}
// Zooming glides to the new view instead of jumping. Every animation frame the view moves a fixed fraction of the
// way to its target (exponential approach: 95 % after GLIDE_MS), so a new wheel notch only
// moves the target and the motion stays continuous, also when scrolling fast (restarting an ease-out at every notch
// made the motion stutter). Between the current and the target view there is one image point that stays at the same
// screen spot (the cursor when zooming with the wheel); the scale changes logarithmically around that point.
const GLIDE_MS = 100, WHEEL_STEP = 1.33;  // glide time; zoom factor per wheel notch (3 notches = 2.35x)
let glide = null;
const viewTarget = () => glide || view;
function glideTo(s, tx, ty) {
  const running = !!glide; glide = { s, tx, ty, last: glide ? glide.last : performance.now() };
  if (running) return;
  const step = (now) => {
    const g = glide; if (!g) return;
    const k = 1 - Math.exp(-3 * Math.max(1, now - g.last) / GLIDE_MS); g.last = now;  // e^-3 = 5 % left after GLIDE_MS
    if (Math.abs(Math.log(g.s / view.s)) < 1e-4 && Math.abs(g.tx - view.tx) < 0.2 && Math.abs(g.ty - view.ty) < 0.2) {
      view.s = g.s; view.tx = g.tx; view.ty = g.ty; glide = null; invalidate("viewer"); return;
    }
    const s0 = view.s, s1 = s0 * Math.pow(g.s / s0, k);
    if (Math.abs(g.s - s0) > 1e-9 * s0) {  // around the point that the current and the target view share
      view.tx += (s0 - s1) * (g.tx - view.tx) / (s0 - g.s); view.ty += (s0 - s1) * (g.ty - view.ty) / (s0 - g.s);
    } else { view.tx += (g.tx - view.tx) * k; view.ty += (g.ty - view.ty) * k; }
    view.s = s1; invalidate("viewer"); requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
function zoomAt(mx, my, f) {
  const t = viewTarget(), fit = fitScale();
  if (fit && t.s * f <= fit * 1.0001) { fitView(true, true); return; }  // not smaller than Fit: the whole image, centred
  view.auto = false; const s = Math.min(32, t.s * f);
  glideTo(s, mx - (mx - t.tx) * s / t.s, my - (my - t.ty) * s / t.s);
}
function cellBox(i) {
  if (C.bbox_x0 && C.bbox_x0[i] !== null) return [C.bbox_x0[i], C.bbox_y0[i], C.bbox_x1[i], C.bbox_y1[i]];
  const r = Math.sqrt((C["area_(px)"][i] || 100) / Math.PI) * 1.2; return [POSX[i] - r, POSY[i] - r, POSX[i] + r, POSY[i] + r];
}
function zoomTo(ids) {
  if (!ids.length) return;
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const i of ids) { const b = cellBox(i); x0 = Math.min(x0, b[0]); y0 = Math.min(y0, b[1]); x1 = Math.max(x1, b[2]); y1 = Math.max(y1, b[3]); }
  const pad = Math.max(20, 0.15 * Math.max(x1 - x0, y1 - y0)); x0 -= pad; y0 -= pad; x1 += pad; y1 += pad;
  const r = vwrap.getBoundingClientRect(); view.auto = false;
  const s = Math.min(32, Math.min(r.width / (x1 - x0), r.height / (y1 - y0)));
  if (s <= fitScale() * 1.0001) { fitView(true, true); return; }  // cells all over the image: the whole image
  glideTo(s, r.width / 2 - (x0 + x1) / 2 * s, r.height / 2 - (y0 + y1) / 2 * s);
}
function imgCoords(ev) { const r = vwrap.getBoundingClientRect(); return [(ev.clientX - r.left - view.tx) / view.s, (ev.clientY - r.top - view.ty) / view.s]; }
function labelAt(x, y) {
  if (x < 0 || y < 0 || x >= W0 || y >= H0) return -1;
  const L = chooseLevel(view.s);
  for (const lv of (L === OVERVIEW ? [] : [L, ...TLEVELS.filter(l => l.factor > L.factor)]).concat([OVERVIEW])) {
    const f = lv.factor ?? F0, lx = Math.floor(x / f), ly = Math.floor(y / f);
    const t = lv === OVERVIEW ? { L: null, x: 0, y: 0 } : { L: lv, tx: Math.floor(lx / TSIZE), ty: Math.floor(ly / TSIZE), x: Math.floor(lx / TSIZE) * TSIZE, y: Math.floor(ly / TSIZE) * TSIZE };
    const le = labCache.get(labKey(t)); if (!le) continue;
    const px = lx - t.x, py = ly - t.y; if (px < 0 || py < 0 || px >= le.w || py >= le.h) continue;
    const l = le.lab[py * le.w + px]; return l > 0 && l <= N ? l - 1 : -1;
  }
  return -1;
}
function initViewer() {
  let drag = null;
  vwrap.addEventListener("wheel", (e) => { if (!(e.ctrlKey || e.metaKey)) return; e.preventDefault(); const r = vwrap.getBoundingClientRect(); zoomAt(e.clientX - r.left, e.clientY - r.top, Math.pow(WHEEL_STEP, -e.deltaY / 100)); }, { passive: false });
  vwrap.addEventListener("pointerdown", (e) => { if (e.shiftKey) return; glide = null; vwrap.setPointerCapture(e.pointerId); drag = { x: e.clientX, y: e.clientY, tx: view.tx, ty: view.ty, moved: false }; });
  vwrap.addEventListener("pointermove", (e) => {
    if (drag) { const dx = e.clientX - drag.x, dy = e.clientY - drag.y; if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true; if (drag.moved) { view.auto = false; view.tx = drag.tx + dx; view.ty = drag.ty + dy; invalidate("viewer"); } return; }
    const [x, y] = imgCoords(e); setHover(labelAt(x, y), e);
  });
  vwrap.addEventListener("pointerup", (e) => { const d = drag; drag = null; if (d && !d.moved) { const [x, y] = imgCoords(e); select(labelAt(x, y), e); } });
  vwrap.addEventListener("dblclick", (e) => { const [x, y] = imgCoords(e); const i = labelAt(x, y); if (i >= 0) zoomTo([i]); });
  vwrap.addEventListener("pointerleave", () => setHover(-1));
  attachSelector(vwrap, vsvg, (poly, add) => {
    const r = vwrap.getBoundingClientRect(), list = [];
    const img = poly.map(([px, py]) => [(px - view.tx) / view.s, (py - view.ty) / view.s]);
    for (let i = 0; i < N; i++) if (inPolygon(POSX[i], POSY[i], img)) list.push(i);
    selectMany(list, add);
  });
  const zc = (f) => { const r = vwrap.getBoundingClientRect(); zoomAt(r.width / 2, r.height / 2, f); };
  $("vzin").onclick = () => zc(1.4); $("vzout").onclick = () => zc(1 / 1.4); $("vfit").onclick = () => fitView(true, true);
  $("vzsel").onclick = () => zoomTo(S.sel.size ? [...S.sel] : HIT.map((h, i) => h ? i : -1).filter(i => i >= 0));
  $("outl").value = S.outl; $("outl").onchange = () => { S.outl = $("outl").value; outlinesChanged(); };
  $("voutl").checked = S.showOutl; $("outl").disabled = !S.showOutl;
  $("voutl").onchange = () => { S.showOutl = $("voutl").checked; $("outl").disabled = !S.showOutl; invalidate("viewerSel"); };
  $("isrc").onchange = () => { S.isrc = $("isrc").value; imageChanged(); };
  // lifetime or the additional channel (when the image has one, in a run of this version)
  if (!V.additional) { $("layerL").hidden = true; S.layer = "lifetime"; }
  $("layer").value = S.layer; $("vbar").style.visibility = S.layer === "additional" ? "hidden" : "";
  $("layer").onchange = () => { S.layer = $("layer").value; $("vbar").style.visibility = S.layer === "additional" ? "hidden" : ""; imageChanged(); };
  $("vsmooth").value = String(S.smoothxy);
  $("vsmoothl").textContent = D.is_lifetime ? "Lifetime" : String(D.unit).startsWith("Ratio") ? "Ratio" : "Intensity";
  $("vsmooth").onchange = () => { S.smoothxy = +$("vsmooth").value; imageChanged(); };
  if (INTENSITY_ONLY) {
    $("vsmooth").disabled = true; $("vsmooth").closest("label").title = "Not for intensity images: their colours are the intensity "
      + "itself, so there is nothing of its own to smooth (the time smoothing under Timing still applies).";
  } else if (V.smoothed_xy === null || V.smoothed_xy === undefined) {  // an older run: the smoothing is in the data
    $("vsmooth").disabled = true; $("vsmooth").closest("label").title = "This dashboard was made by an older version, with the smoothing of the run "
      + "(Overlay smoothing xy) in the image itself. Run the analysis again to choose the smoothing here.";
  }
  $("bright").oninput = () => { S.bright = Math.pow(10, +$("bright").value); imageChanged(); };
  $("vroute").checked = S.showRoute; $("vroute").onchange = () => { S.showRoute = $("vroute").checked; invalidate("viewerHov"); };
  const fm = $("vfill"); fm.add(new Option(`${$("vsmoothl").textContent.toLowerCase()} image`, "")); METRIC_KEYS.forEach(k => fm.add(nameOpt(k)));
  fm.onchange = () => { S.fillMetric = fm.value; fillsChanged(); };
  $("v100").onclick = () => { const r = vwrap.getBoundingClientRect(); zoomAt(r.width / 2, r.height / 2, 1 / viewTarget().s); };
  hitRGB = hexToRgb(css("--hit"));
  // when the size changes (window, full screen): refit, or keep the same spot in the middle when zoomed in
  let lastSize = null;
  new ResizeObserver(() => {
    const r = vwrap.getBoundingClientRect();
    if (!view.fitted || view.auto) fitView(false);
    else if (lastSize) { view.tx += (r.width - lastSize[0]) / 2; view.ty += (r.height - lastSize[1]) / 2; }
    lastSize = [r.width, r.height]; invalidate("viewer");
  }).observe(vwrap);
  // full screen (the time slider is part of the panel, so it comes along)
  const panel = vwrap.closest(".panel");
  $("vfull").onclick = () => document.fullscreenElement ? document.exitFullscreen() : panel.requestFullscreen().catch(() => {});
  document.addEventListener("fullscreenchange", () => {
    const full = document.fullscreenElement === panel;
    $("vfull").textContent = full ? "⤡" : "⤢"; $("vfull").title = full ? "Leave full screen (Esc)" : "Full screen (Shift+F; Esc to leave)";
  });
}
