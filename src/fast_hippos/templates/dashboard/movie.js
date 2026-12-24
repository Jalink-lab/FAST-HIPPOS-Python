// ---------------------------------------------------------------- movies of the time-lapse (the 🎞 button of the image)
// What: the image as the viewer shows it (the whole image; its outlines when asked for), the traces as the Traces panel shows them
// growing over time, or both side by side. Made frame by frame in the page and written as MP4 (H.264 by the browser's
// own encoder, WebCodecs: Edge, Chrome), GIF or a TIFF stack (RGB, for Fiji). The encoders below have no other
// dependencies: they get the RGBA pixels (or the canvas, MP4) of one frame at a time.

// ---- TIFF stack: RGB, 8 bits per channel, uncompressed; ImageJ reads it as a time series with its frame interval
function tiffStack(w, h, n, interval) {
  const desc = new TextEncoder().encode(`ImageJ=1.11a\nimages=${n}\nframes=${n}\nfinterval=${interval}\nfunit=s\nloop=false\n\0`);
  const descLen = desc.length + (desc.length % 2), size = w * h * 3, pad = size % 2;
  const parts = [], head = new DataView(new ArrayBuffer(8));
  head.setUint16(0, 0x4949, true); head.setUint16(2, 42, true); head.setUint32(4, 8, true); parts.push(head.buffer);
  let offset = 8, k = 0;
  return {
    add(rgba) {
      const first = k === 0, count = first ? 11 : 10, ifdSize = 2 + count * 12 + 4;
      const bpsOff = offset + ifdSize, descOff = bpsOff + 6, dataOff = descOff + (first ? descLen : 0);
      const next = k < n - 1 ? dataOff + size + pad : 0;
      const v = new DataView(new ArrayBuffer(ifdSize + 6 + (first ? descLen : 0))); let p = 0;
      v.setUint16(p, count, true); p += 2;
      const tag = (id, type, cnt, val) => { v.setUint16(p, id, true); v.setUint16(p + 2, type, true); v.setUint32(p + 4, cnt, true); type === 3 && cnt === 1 ? v.setUint16(p + 8, val, true) : v.setUint32(p + 8, val, true); p += 12; };
      tag(256, 4, 1, w); tag(257, 4, 1, h); tag(258, 3, 3, bpsOff); tag(259, 3, 1, 1); tag(262, 3, 1, 2);
      if (first) tag(270, 2, desc.length, descOff);
      tag(273, 4, 1, dataOff); tag(277, 3, 1, 3); tag(278, 4, 1, h); tag(279, 4, 1, size); tag(284, 3, 1, 1);
      v.setUint32(p, next, true); p += 4;
      for (let c = 0; c < 3; c++) v.setUint16(p + 2 * c, 8, true);
      if (first) new Uint8Array(v.buffer).set(desc, ifdSize + 6);
      const rgb = new Uint8Array(size + pad);
      for (let i = 0, j = 0; i < size; i += 3, j += 4) { rgb[i] = rgba[j]; rgb[i + 1] = rgba[j + 1]; rgb[i + 2] = rgba[j + 2]; }
      parts.push(v.buffer, new Blob([rgb]));
      offset = next; k++;
    },
    finish() { return new Blob(parts, { type: "image/tiff" }); },
  };
}

// ---- GIF: a palette of 256 colours per frame (median cut of its colours, 5 bits per channel), LZW, looping
function medianCut(rgba) {
  const hist = new Uint32Array(32768);
  for (let j = 0; j < rgba.length; j += 4) hist[((rgba[j] >> 3) << 10) | ((rgba[j + 1] >> 3) << 5) | (rgba[j + 2] >> 3)]++;
  const keys = []; for (let c = 0; c < 32768; c++) if (hist[c]) keys.push(c);
  const ch = (c, a) => (a === 0 ? c >> 10 : a === 1 ? (c >> 5) & 31 : c & 31);
  const boxOf = (list) => {
    let n = 0; const lo = [31, 31, 31], hi = [0, 0, 0];
    for (const c of list) { n += hist[c]; for (let a = 0; a < 3; a++) { const v = ch(c, a); if (v < lo[a]) lo[a] = v; if (v > hi[a]) hi[a] = v; } }
    const span = [hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]], axis = span.indexOf(Math.max(...span));
    return { list, n, axis, score: list.length > 1 ? span[axis] * Math.sqrt(n) : -1 };
  };
  const boxes = [boxOf(keys)];
  while (boxes.length < 256) {
    let bi = -1; for (let i = 0; i < boxes.length; i++) if (boxes[i].score > 0 && (bi < 0 || boxes[i].score > boxes[bi].score)) bi = i;
    if (bi < 0) break;
    const b = boxes[bi], list = b.list.slice().sort((p, q) => ch(p, b.axis) - ch(q, b.axis));
    let acc = 0, cut = 1; for (let i = 0; i < list.length - 1; i++) { acc += hist[list[i]]; if (acc >= b.n / 2) { cut = i + 1; break; } cut = i + 1; }
    boxes.splice(bi, 1, boxOf(list.slice(0, cut)), boxOf(list.slice(cut)));
  }
  const pal = new Uint8Array(768), map = new Uint8Array(32768);
  boxes.forEach((b, i) => {
    let r = 0, g = 0, bl = 0;
    for (const c of b.list) { const n = hist[c]; r += ch(c, 0) * n; g += ch(c, 1) * n; bl += ch(c, 2) * n; map[c] = i; }
    pal[3 * i] = Math.round(r / b.n * 8.226); pal[3 * i + 1] = Math.round(g / b.n * 8.226); pal[3 * i + 2] = Math.round(bl / b.n * 8.226);
  });
  return { pal, map };
}
let LZW_TABLE = null;  // (reused: 8 MB)
function lzw(index, out) {  // GIF LZW with 8-bit pixels: codes of 9-12 bits, packed from the lowest bit
  if (!LZW_TABLE) LZW_TABLE = { table: new Int32Array(4096 * 256), stamp: new Uint32Array(4096 * 256), gen: 0 };
  const clear = 256, eoi = 257, { table, stamp } = LZW_TABLE;
  let gen = ++LZW_TABLE.gen, size = 9, next = 258, acc = 0, nbits = 0, block = [];
  const flushBlock = () => { if (block.length) { out.push(block.length, ...block); block = []; } };
  const emit = (code) => { acc |= code << nbits; nbits += size; while (nbits >= 8) { block.push(acc & 255); if (block.length === 255) flushBlock(); acc >>>= 8; nbits -= 8; } };
  emit(clear);
  let pre = index[0];
  for (let i = 1; i < index.length; i++) {
    const k = index[i], key = (pre << 8) | k;
    if (stamp[key] === gen) { pre = table[key]; continue; }
    emit(pre);
    if (next === 4096) { emit(clear); gen = ++LZW_TABLE.gen; next = 258; size = 9; }
    else { if (next >= (1 << size)) size++; stamp[key] = gen; table[key] = next++; }
    pre = k;
  }
  emit(pre); emit(eoi);
  if (nbits > 0) block.push(acc & 255);
  flushBlock(); out.push(0);
}
function gifAnimation(w, h, fps) {
  const ascii = (s) => [...s].map(c => c.charCodeAt(0)), u16 = (v) => [v & 255, (v >> 8) & 255];
  // header, screen (no global colour table), and the NETSCAPE extension: loop for ever
  const parts = [new Uint8Array([...ascii("GIF89a"), ...u16(w), ...u16(h), 0, 0, 0, 0x21, 0xff, 11, ...ascii("NETSCAPE2.0"), 3, 1, 0, 0, 0])];
  const delay = Math.max(2, Math.round(100 / fps));
  return {
    add(rgba) {
      const { pal, map } = medianCut(rgba), index = new Uint8Array(w * h);
      for (let p = 0, j = 0; p < index.length; p++, j += 4) index[p] = map[((rgba[j] >> 3) << 10) | ((rgba[j + 1] >> 3) << 5) | (rgba[j + 2] >> 3)];
      const out = [0x21, 0xf9, 4, 0x04, ...u16(delay), 0, 0, 0x2c, 0, 0, 0, 0, ...u16(w), ...u16(h), 0x87];
      const bytes = []; lzw(index, bytes);
      parts.push(new Blob([new Uint8Array(out), pal, new Uint8Array([8]), new Uint8Array(bytes)]));
    },
    finish() { parts.push(new Uint8Array([0x3b])); return new Blob(parts, { type: "image/gif" }); },
  };
}

// ---- MP4: H.264 from the browser's encoder (WebCodecs), in an MP4 file written here (one track, one chunk)
async function mp4Video(w, h, fps) {
  if (typeof VideoEncoder === "undefined") throw new Error("This browser cannot make MP4 videos (it has no video encoder). Use Edge or Chrome, or choose GIF or TIFF stack.");
  const bitrate = Math.round(Math.min(40e6, Math.max(3e6, w * h * fps * 0.35)));
  let cfg = null;
  for (const codec of ["avc1.640034", "avc1.640033", "avc1.64002a", "avc1.640028", "avc1.4d0028", "avc1.42e01f"]) {
    const c = { codec, width: w, height: h, bitrate, framerate: fps, avc: { format: "avc" } };
    try { if ((await VideoEncoder.isConfigSupported(c)).supported) { cfg = c; break; } } catch { /* next */ }
  }
  if (!cfg) throw new Error(`This browser cannot encode a ${w} × ${h} MP4 video. Choose GIF or TIFF stack.`);
  const chunks = []; let desc = null, failed = null;
  const enc = new VideoEncoder({
    output: (chunk, meta) => {
      const b = new Uint8Array(chunk.byteLength); chunk.copyTo(b); chunks.push({ b, key: chunk.type === "key", ts: chunk.timestamp });
      const d = meta && meta.decoderConfig && meta.decoderConfig.description;
      if (d && !desc) desc = ArrayBuffer.isView(d) ? new Uint8Array(d.buffer.slice(d.byteOffset, d.byteOffset + d.byteLength)) : new Uint8Array(d.slice(0));
    },
    error: (e) => { failed = e; },
  });
  enc.configure(cfg);
  let k = 0; const gop = Math.max(1, Math.round(fps * 2));
  return {
    async add(canvas) {
      if (failed) throw failed;
      const f = new VideoFrame(canvas, { timestamp: Math.round(k * 1e6 / fps), duration: Math.round(1e6 / fps) });
      enc.encode(f, { keyFrame: k % gop === 0 }); f.close(); k++;
      while (enc.encodeQueueSize > 3) await new Promise(r => setTimeout(r, 5));
    },
    async finish() {
      await enc.flush(); enc.close(); if (failed) throw failed;
      if (!desc) throw new Error("The video encoder gave no H.264 configuration");
      return muxMp4(w, h, fps, chunks, desc);
    },
  };
}
function muxMp4(w, h, fps, chunks, desc) {
  const cat = (arrs) => { let n = 0; for (const a of arrs) n += a.length; const o = new Uint8Array(n); let p = 0; for (const a of arrs) { o.set(a, p); p += a.length; } return o; };
  const u8 = (v) => new Uint8Array([v & 255]), u16 = (v) => new Uint8Array([(v >> 8) & 255, v & 255]);
  const u32 = (v) => { const a = new Uint8Array(4); new DataView(a.buffer).setUint32(0, v >>> 0); return a; };
  const i32 = (v) => { const a = new Uint8Array(4); new DataView(a.buffer).setInt32(0, v); return a; };
  const str = (s) => new Uint8Array([...s].map(c => c.charCodeAt(0))), zeros = (n) => new Uint8Array(n);
  const box = (type, ...p) => { const body = cat(p); return cat([u32(body.length + 8), str(type), body]); };
  const full = (type, version, flags, ...p) => box(type, u8(version), new Uint8Array([(flags >> 16) & 255, (flags >> 8) & 255, flags & 255]), ...p);
  const timescale = 90000, delta = Math.round(timescale / fps), n = chunks.length, dur = n * delta, ms = Math.round(dur / timescale * 1000);
  const matrix = cat([0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000].map(u32));
  const ftyp = box("ftyp", str("isom"), u32(512), str("isom"), str("iso2"), str("avc1"), str("mp41"));
  const dataSize = chunks.reduce((s, c) => s + c.b.length, 0);
  const offset = ftyp.length + 8;
  const pts = chunks.map(c => Math.round(c.ts * timescale / 1e6)), ctts = pts.map((p, i) => p - i * delta);
  const reorder = ctts.some(v => v !== 0);
  const stbl = box("stbl",
    full("stsd", 0, 0, u32(1), box("avc1", zeros(6), u16(1), u16(0), u16(0), zeros(12), u16(w), u16(h), u32(0x480000), u32(0x480000), u32(0),
      u16(1), zeros(32), u16(0x18), u16(0xffff), box("avcC", desc))),
    full("stts", 0, 0, u32(1), u32(n), u32(delta)),
    ...(reorder ? [full("ctts", 1, 0, u32(n), ...ctts.flatMap(v => [u32(1), i32(v)]))] : []),
    full("stss", 0, 0, u32(chunks.filter(c => c.key).length), ...chunks.map((c, i) => (c.key ? u32(i + 1) : null)).filter(Boolean)),
    full("stsc", 0, 0, u32(1), u32(1), u32(n), u32(1)),
    full("stsz", 0, 0, u32(0), u32(n), ...chunks.map(c => u32(c.b.length))),
    full("stco", 0, 0, u32(1), u32(offset)));
  const moov = box("moov",
    full("mvhd", 0, 0, u32(0), u32(0), u32(1000), u32(ms), u32(0x10000), u16(0x100), zeros(10), matrix, zeros(24), u32(2)),
    box("trak",
      full("tkhd", 0, 3, u32(0), u32(0), u32(1), u32(0), u32(ms), zeros(8), u16(0), u16(0), u16(0), u16(0), matrix, u32(w * 65536), u32(h * 65536)),
      box("mdia",
        full("mdhd", 0, 0, u32(0), u32(0), u32(timescale), u32(dur), u16(0x55c4), u16(0)),
        full("hdlr", 0, 0, u32(0), str("vide"), zeros(12), str("FAST-HIPPOS\0")),
        box("minf", full("vmhd", 0, 1, zeros(8)), box("dinf", full("dref", 0, 0, u32(1), full("url ", 0, 1))), stbl))));
  return new Blob([ftyp, u32(dataSize + 8), str("mdat"), ...chunks.map(c => c.b), moov], { type: "video/mp4" });
}

// ---- the frames
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
const MOVIE_WHAT = { image: "the image", traces: "the traces, growing over time", both: "both side by side" };
async function movieImage(t) {  // the viewer at frame t, the whole image, when every part of it is loaded
  S.frame = t; LT = luts();
  for (let tries = 0; ; tries++) {
    const [x, w, h] = canvasSize(vimg); let ok = true;
    for (const pn of panes(w)) inPane(x, pn, h, () => { ok = renderImage(x, pn.w, h, view, [], pn.which) && ok; });
    if ((ok && !inflight.size) || tries > 600) break;  // (at most 15 s for a frame that cannot be loaded)
    await sleep(25);
  }
  for (let tries = 0; tries < 200; tries++) {  // the outlines and the cells filled with a value: their labels may still load
    drawViewerSel(); if (!inflight.size) break;
    await sleep(25);
  }
  drawViewerHov();
  const c = document.createElement("canvas"); c.width = vimg.width; c.height = vimg.height;
  const x = c.getContext("2d"); x.fillStyle = "#000"; x.fillRect(0, 0, c.width, c.height);
  for (const el of [vimg, vsel, vhov]) x.drawImage(el, 0, 0);
  const r = vwrap.getBoundingClientRect(), k = c.width / r.width; x.setTransform(k, 0, 0, k, 0, 0);
  for (const el of [$("vbar"), $("vbar2")]) paintDom(x, el, { x: r.left, y: r.top });
  if (MOVIE_OPTS.stamp) {
    const text = `t = ${(t * FI).toFixed(1)} s`; x.font = "600 14px system-ui, sans-serif"; const tw = x.measureText(text).width;
    x.fillStyle = "rgba(0,0,0,.55)"; x.fillRect(8, 8, tw + 14, 24); x.fillStyle = "#fff"; x.textBaseline = "middle"; x.fillText(text, 15, 20.5);
  }
  return c;
}
function movieTraces(t) {  // the traces up to frame t, as the panel shows them (without the time line)
  GROW = t; try { drawTraces(); drawTracesSel(); } finally { GROW = null; }
  const c = document.createElement("canvas"), b = $("trb"); c.width = b.width; c.height = b.height;
  const x = c.getContext("2d"); x.fillStyle = figBackground(b); x.fillRect(0, 0, c.width, c.height);
  x.drawImage(b, 0, 0); x.drawImage($("trs"), 0, 0);
  const area = MOVIE_OPTS.area && selAreaNow("traces");
  if (area) { x.save(); x.setTransform(TP.dpr, 0, 0, TP.dpr, 0, 0); TP.clip(x); strokeArea(x, area.map(([s, v]) => [TP.X(s), TP.Y(v)])); x.restore(); }
  return c;
}
const MOVIE_OPTS = { stamp: true, outlines: false, area: false, shade: true };
const OUTLINE_NAMES = { none: "of the selected cells", hits: "of the hits", all: "of all cells" };
function movieFrame(what, t) {
  return (async () => {
    const im = what !== "traces" ? await movieImage(t) : null, tr = what !== "image" ? movieTraces(t) : null;
    let w, h, place;
    if (what === "image") { w = im.width; h = im.height; place = (x) => x.drawImage(im, 0, 0); }
    else if (what === "traces") { w = tr.width; h = tr.height; place = (x) => x.drawImage(tr, 0, 0); }
    else {
      h = im.height; const tw = Math.round(tr.width * h / tr.height), gap = Math.round(h / 60); w = im.width + gap + tw;
      place = (x) => { x.fillStyle = figBackground($("trb")); x.fillRect(im.width, 0, gap + tw, h); x.drawImage(im, 0, 0); x.drawImage(tr, im.width + gap, 0, tw, h); };
    }
    const out = document.createElement("canvas"); out.width = w + (w % 2); out.height = h + (h % 2);  // (H.264: even sizes)
    const x = out.getContext("2d"); x.fillStyle = "#000"; x.fillRect(0, 0, out.width, out.height); place(x);
    return out;
  })();
}

// ---- the dialog
function movieDialog() {
  const areaIn = selAreaNow("traces") ? "traces" : selAreaNow("image") ? "image" : null;  // a drawn area, if any
  const fmt0 = fhPref("movie_format", "mp4"), d = document.createElement("dialog"); d.className = "fh-dialog movie-dlg";
  const icon = (document.querySelector('link[rel="icon"]') || {}).href;
  d.innerHTML = `<div class="fh-dlg-head">${icon ? `<img src="${esc(icon)}" alt="">` : ""}<span>FAST-HIPPOS · movie</span></div>
    <div class="fh-dlg-body"><p><b>A movie of the time-lapse</b></p>
      <div class="mrow">${Object.entries(MOVIE_WHAT).map(([k, v]) => `<label><input type="radio" name="mwhat" value="${k}"${k === "image" ? " checked" : ""}> ${v}</label>`).join("")}</div>
      <div class="mrow"><label>frames <input id="mfrom" type="number" min="0" max="${T - 1}" value="0" class="w5"></label><label>to <input id="mto" type="number" min="0" max="${T - 1}" value="${T - 1}" class="w5"></label>
        <label>speed <input id="mfps" type="number" min="1" max="60" step="1" value="${S.fps || 10}" class="w5"> frames/s</label></div>
      <div class="mrow"><span>as</span>${[["mp4", "MP4"], ["gif", "GIF"], ["tiff", "TIFF stack (Fiji)"]].map(([k, v]) => `<label><input type="radio" name="mfmt" value="${k}"${k === fmt0 ? " checked" : ""}> ${v}</label>`).join("")}</div>
      <div class="mrow"><label><input type="checkbox" id="mstamp" checked> time in the image</label>
        <label title="The outlines that the image shows now (Outlines, below the image)"><input type="checkbox" id="moutl"> cell outlines (${S.showOutl ? OUTLINE_NAMES[S.outl] : "off in the image now"})</label>
        ${areaIn ? `<label title="The dashed area that you drew to select cells"><input type="checkbox" id="marea"> selection area in the ${areaIn} (dashed)</label>` : ""}
        <label title="The colours of the baseline, response and calibration behind the traces"><input type="checkbox" id="mshade"${S.shade ? " checked" : ""}> timing colours</label></div>
      <p class="muted">The image as the viewer shows it (colours, channels, Cells), whole; the traces as the Traces panel shows them. The size is that on the screen.</p>
      <p id="mprog" class="muted"></p></div>
    <div class="fh-dlg-btns"><button type="button" id="mcancel">Cancel</button><button type="button" id="mgo" class="primary">Save movie</button></div>`;
  document.body.appendChild(d); d.showModal();
  const el = (id) => d.querySelector("#" + id), remembered = (k) => { try { return localStorage.getItem("fh-movie_" + k) === "1"; } catch { return false; } };
  el("moutl").checked = S.showOutl && remembered("outlines"); if (areaIn) el("marea").checked = remembered("area");
  const choices = () => {  // what is not in the movie has no choices
    const what = d.querySelector('input[name="mwhat"]:checked').value;
    el("mstamp").disabled = what === "traces"; el("moutl").disabled = what === "traces" || !S.showOutl; el("mshade").disabled = what === "image";
    if (areaIn) el("marea").disabled = what !== "both" && what !== areaIn;
  };
  d.querySelectorAll('input[name="mwhat"]').forEach(r => { r.onchange = choices; }); choices();
  let busy = false, stop = false;
  const close = () => { d.close(); d.remove(); };
  d.addEventListener("cancel", (e) => { e.preventDefault(); if (busy) stop = true; else close(); });
  d.querySelector("#mcancel").onclick = () => { if (busy) stop = true; else close(); };
  d.querySelector("#mgo").onclick = async () => {
    const what = d.querySelector('input[name="mwhat"]:checked').value, fmt = d.querySelector('input[name="mfmt"]:checked').value;
    const a = Math.max(0, Math.min(T - 1, Math.round(+d.querySelector("#mfrom").value))), b = Math.max(a, Math.min(T - 1, Math.round(+d.querySelector("#mto").value)));
    const fps = Math.max(1, Math.min(60, +d.querySelector("#mfps").value || 10));
    Object.assign(MOVIE_OPTS, { stamp: el("mstamp").checked, outlines: el("moutl").checked, area: !!areaIn && el("marea").checked, shade: el("mshade").checked });
    try {
      localStorage.setItem("fh-movie_format", fmt);
      if (S.showOutl) localStorage.setItem("fh-movie_outlines", MOVIE_OPTS.outlines ? "1" : "0");
      if (areaIn) localStorage.setItem("fh-movie_area", MOVIE_OPTS.area ? "1" : "0");
    } catch { /* not kept */ }
    busy = true; d.querySelector("#mgo").disabled = true; d.querySelectorAll("input").forEach(i => { i.disabled = true; });
    const prog = d.querySelector("#mprog");
    try {
      const blob = await makeMovie(what, a, b, fps, fmt, (k, n) => { prog.textContent = `frame ${k} of ${n}…`; return stop; });
      if (blob) {
        const ext = fmt === "tiff" ? "tif" : fmt, link = document.createElement("a");
        link.href = URL.createObjectURL(blob); link.download = `${fileSafe(D.name || "dashboard")} movie ${what}.${ext}`; link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 10000);
      }
      close();
    } catch (e) { console.error(e); busy = false; prog.textContent = ""; close(); fhAlert("The movie could not be made: " + (e.message || e)); }
  };
}
async function makeMovie(what, a, b, fps, fmt, progress) {
  if (S.playing) togglePlay();
  const keep = { frame: S.frame, view: { ...view }, hover: S.hover };
  MOVIE = true; S.hover = -1; fitView(false);
  let enc = null;
  try {
    const n = b - a + 1;
    for (let t = a; t <= b; t++) {
      if (progress(t - a + 1, n)) return null;
      const c = await movieFrame(what, t);
      if (!enc) enc = fmt === "mp4" ? await mp4Video(c.width, c.height, fps) : fmt === "gif" ? gifAnimation(c.width, c.height, fps) : tiffStack(c.width, c.height, n, FI);
      if (fmt === "mp4") await enc.add(c);
      else enc.add(c.getContext("2d").getImageData(0, 0, c.width, c.height).data);
      if (fmt === "gif") await sleep(0);  // (the page stays responsive: Cancel)
    }
    progress(n, n);
    return await enc.finish();
  } finally {
    MOVIE = false; S.hover = keep.hover; Object.assign(view, keep.view);
    S.frame = -1; setFrame(keep.frame); imageChanged(); invalidate(...ALL());
  }
}
function initMovie() {
  const b = document.createElement("button"); b.id = "movieBtn"; b.className = "figbtn"; b.type = "button"; b.textContent = "🎞";
  b.title = "Save the time-lapse as a movie: the image, the traces growing over time, or both side by side";
  b.onclick = movieDialog;
  const head = $("vfull").parentNode; head.insertBefore(b, $("vfull"));
}
