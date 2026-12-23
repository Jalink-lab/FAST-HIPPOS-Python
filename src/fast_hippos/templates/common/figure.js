// ---------------------------------------------------------------- figures: a plot as PNG or SVG (the ⤓ button of a panel)
// A plot (class Plot) draws through Plot.ctx() / clear(). For a figure the drawing functions of the plot run once more,
// into another context: a large canvas (PNG, twice the screen resolution) or SvgCtx, which writes what is drawn as SVG
// elements (lines and text stay lines and text). Other canvases (the image, the maps) are copied as pictures; labels that
// are HTML (a colour bar, a legend) are drawn from the page by paintDom. The format: the preference of the window
// (Export page; FH_GUI.prefs, given to the pages it serves), else the last one used in this browser; Shift+click: the other.
function fhPref(key, dflt) {
  const p = window.FH_GUI && window.FH_GUI.prefs;
  if (p && p[key]) return p[key];
  try { return localStorage.getItem("fh-" + key) || dflt; } catch { return dflt; }
}
const figNum = (v) => { const s = (+v).toFixed(2); return s.includes(".") ? s.replace(/\.?0+$/, "") : s; };
const xmlEsc = (s) => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
// a canvas context that writes SVG: the subset of the 2D canvas that the plots use
class SvgCtx {
  constructor(w, h) {
    this.w = w; this.h = h; this.out = []; this.defs = []; this.n = 0; this.d = []; this.has = false; this.stack = [];
    this.st = { fillStyle: "#000", strokeStyle: "#000", lineWidth: 1, font: "10px sans-serif", textAlign: "start", textBaseline: "alphabetic",
      globalAlpha: 1, lineJoin: "miter", lineCap: "butt", imageSmoothingEnabled: true, dash: [], m: [1, 0, 0, 1, 0, 0], clip: null };
    this.aux = document.createElement("canvas").getContext("2d");  // colours, text widths, image data
    this.canvas = { width: w, height: h };
  }
  // ---- state
  save() { this.stack.push({ ...this.st, dash: [...this.st.dash], m: [...this.st.m] }); }
  restore() { if (this.stack.length) this.st = this.stack.pop(); }
  setLineDash(a) { this.st.dash = [...a]; } getLineDash() { return [...this.st.dash]; }
  setTransform(a, b, c, d, e, f) { this.st.m = typeof a === "object" ? [a.a, a.b, a.c, a.d, a.e, a.f] : [a, b, c, d, e, f]; }
  resetTransform() { this.st.m = [1, 0, 0, 1, 0, 0]; }
  transform(a, b, c, d, e, f) { const m = this.st.m; this.st.m = [m[0] * a + m[2] * b, m[1] * a + m[3] * b, m[0] * c + m[2] * d, m[1] * c + m[3] * d, m[0] * e + m[2] * f + m[4], m[1] * e + m[3] * f + m[5]]; }
  translate(x, y) { this.transform(1, 0, 0, 1, x, y); }
  scale(x, y) { this.transform(x, 0, 0, y, 0, 0); }
  rotate(t) { const c = Math.cos(t), s = Math.sin(t); this.transform(c, s, -s, c, 0, 0); }
  P(x, y) { const m = this.st.m; return `${figNum(m[0] * x + m[2] * y + m[4])} ${figNum(m[1] * x + m[3] * y + m[5])}`; }
  scaleOf() { const m = this.st.m; return Math.sqrt(Math.abs(m[0] * m[3] - m[1] * m[2])) || 1; }
  // ---- paths (in the coordinates of the SVG: the transform is applied to every point)
  beginPath() { this.d = []; this.has = false; }
  moveTo(x, y) { this.d.push("M" + this.P(x, y)); this.has = true; }
  lineTo(x, y) { this.d.push((this.has ? "L" : "M") + this.P(x, y)); this.has = true; }
  closePath() { if (this.d.length) this.d.push("Z"); }
  rect(x, y, w, h) { this.moveTo(x, y); this.lineTo(x + w, y); this.lineTo(x + w, y + h); this.lineTo(x, y + h); this.closePath(); }
  arc(x, y, r, a0, a1, ccw = false) {
    let sweep = a1 - a0;
    if (!ccw && sweep < 0) sweep = sweep % (2 * Math.PI) + 2 * Math.PI; if (ccw && sweep > 0) sweep = sweep % (2 * Math.PI) - 2 * Math.PI;
    if (Math.abs(a1 - a0) >= 2 * Math.PI) sweep = ccw ? -2 * Math.PI : 2 * Math.PI;
    const n = Math.max(6, Math.ceil(Math.abs(sweep) / (Math.PI / 18)));
    for (let k = 0; k <= n; k++) { const t = a0 + sweep * k / n, px = x + r * Math.cos(t), py = y + r * Math.sin(t); k === 0 ? this.lineTo(px, py) : this.lineTo(px, py); }
  }
  roundRect(x, y, w, h, r = 0) {
    r = Math.min(Array.isArray(r) ? r[0] || 0 : r, w / 2, h / 2);
    this.moveTo(x + r, y); this.lineTo(x + w - r, y); this.arc(x + w - r, y + r, r, -Math.PI / 2, 0); this.lineTo(x + w, y + h - r);
    this.arc(x + w - r, y + h - r, r, 0, Math.PI / 2); this.lineTo(x + r, y + h); this.arc(x + r, y + h - r, r, Math.PI / 2, Math.PI);
    this.lineTo(x, y + r); this.arc(x + r, y + r, r, Math.PI, 1.5 * Math.PI); this.closePath();
  }
  // ---- painting
  colour(c) {  // the canvas's own reading of a colour: #rrggbb or rgba(r, g, b, a)
    this.aux.fillStyle = "#000"; this.aux.fillStyle = c; const s = this.aux.fillStyle;
    const m = s.match(/^rgba?\(([^)]+)\)$/); if (!m) return [s, 1];
    const p = m[1].split(",").map(v => v.trim()); return [`rgb(${p[0]},${p[1]},${p[2]})`, p.length > 3 ? +p[3] : 1];
  }
  clipAttr() { return this.st.clip ? ` clip-path="url(#${this.st.clip})"` : ""; }
  opacity(name, a) { a *= this.st.globalAlpha; return a < 0.999 ? ` ${name}="${figNum(Math.max(0, a) * 1000) / 1000}"` : ""; }
  fill() { if (!this.d.length) return; const [c, a] = this.colour(this.st.fillStyle); this.out.push(`<path d="${this.d.join("")}" fill="${c}"${this.opacity("fill-opacity", a)}${this.clipAttr()}/>`); }
  stroke() {
    if (!this.d.length) return; const [c, a] = this.colour(this.st.strokeStyle), s = this.scaleOf();
    const dash = this.st.dash.length ? ` stroke-dasharray="${this.st.dash.map(v => figNum(v * s)).join(" ")}"` : "";
    const join = this.st.lineJoin !== "miter" ? ` stroke-linejoin="${this.st.lineJoin}"` : "", cap = this.st.lineCap !== "butt" ? ` stroke-linecap="${this.st.lineCap}"` : "";
    this.out.push(`<path d="${this.d.join("")}" fill="none" stroke="${c}" stroke-width="${figNum(this.st.lineWidth * s * 100) / 100}"${this.opacity("stroke-opacity", a)}${dash}${join}${cap}${this.clipAttr()}/>`);
  }
  fillRect(x, y, w, h) { const d = this.d, has = this.has; this.beginPath(); this.rect(x, y, w, h); this.fill(); this.d = d; this.has = has; }
  strokeRect(x, y, w, h) { const d = this.d, has = this.has; this.beginPath(); this.rect(x, y, w, h); this.stroke(); this.d = d; this.has = has; }
  clearRect() { /* the figure starts empty */ }
  clip() {
    if (!this.d.length) return; const id = `c${this.n++}`, prev = this.st.clip;
    this.defs.push(`<clipPath id="${id}" clipPathUnits="userSpaceOnUse"><path d="${this.d.join("")}"${prev ? ` clip-path="url(#${prev})"` : ""}/></clipPath>`);
    this.st.clip = id;
  }
  measureText(t) { this.aux.font = this.st.font; return this.aux.measureText(t); }
  fillText(text, x, y) {
    const f = this.st.font.match(/^\s*(?:(normal|italic|oblique)\s+)?(?:(normal|bold|bolder|lighter|\d{3})\s+)?([\d.]+)px\s+(.+)$/) || [];
    const size = +(f[3] || 10), weight = f[2] && f[2] !== "normal" && f[2] !== "400" ? ` font-weight="${f[2]}"` : "", style = f[1] && f[1] !== "normal" ? ` font-style="${f[1]}"` : "";
    const mt = this.measureText(text), asc = mt.fontBoundingBoxAscent || size * 0.8, desc = mt.fontBoundingBoxDescent || size * 0.2;
    const bl = this.st.textBaseline, dy = bl === "top" || bl === "hanging" ? asc : bl === "middle" ? (asc - desc) / 2 : bl === "bottom" || bl === "ideographic" ? -desc : 0;
    const al = this.st.textAlign, anchor = al === "center" ? "middle" : al === "right" || al === "end" ? "end" : "start";
    const [c, a] = this.colour(this.st.fillStyle), m = this.st.m;
    this.out.push(`<text x="${figNum(x)}" y="${figNum(y + dy)}" transform="matrix(${m.map(figNum).join(" ")})" font-family="${xmlEsc(f[4] || "sans-serif")}" font-size="${figNum(size)}"${weight}${style}`
      + `${anchor !== "start" ? ` text-anchor="${anchor}"` : ""} fill="${c}"${this.opacity("fill-opacity", a)}${this.clipAttr()}>${xmlEsc(text)}</text>`);
  }
  strokeText() { /* not used by the plots */ }
  image(src, sx, sy, sw, sh, dx, dy, dw, dh, raw = false) {
    const c = document.createElement("canvas"); c.width = Math.max(1, Math.round(sw)); c.height = Math.max(1, Math.round(sh));
    c.getContext("2d").drawImage(src, sx, sy, sw, sh, 0, 0, c.width, c.height);
    const m = raw ? [1, 0, 0, 1, 0, 0] : this.st.m, pix = this.st.imageSmoothingEnabled ? "" : ' style="image-rendering:pixelated" image-rendering="optimizeSpeed"';
    this.out.push(`<image x="${figNum(dx)}" y="${figNum(dy)}" width="${figNum(dw)}" height="${figNum(dh)}" preserveAspectRatio="none" transform="matrix(${m.map(figNum).join(" ")})"`
      + `${pix}${this.opacity("opacity", 1)}${this.clipAttr()} xlink:href="${c.toDataURL("image/png")}"/>`);
  }
  drawImage(img, ...a) {
    const w = img.width, h = img.height;
    if (!w || !h) return;
    if (a.length === 2) this.image(img, 0, 0, w, h, a[0], a[1], w, h);
    else if (a.length === 4) this.image(img, 0, 0, w, h, a[0], a[1], a[2], a[3]);
    else this.image(img, ...a);
  }
  createImageData(w, h) { return this.aux.createImageData(w, h); }
  putImageData(data, x, y) { const c = document.createElement("canvas"); c.width = data.width; c.height = data.height; c.getContext("2d").putImageData(data, 0, 0); this.image(c, 0, 0, c.width, c.height, x, y, c.width, c.height, true); }
  getImageData(x, y, w, h) { return this.aux.createImageData(w, h); }
  toString() {
    return `<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="${this.w}" height="${this.h}" viewBox="0 0 ${this.w} ${this.h}">\n`
      + (this.defs.length ? `<defs>\n${this.defs.join("\n")}\n</defs>\n` : "") + this.out.join("\n") + "\n</svg>\n";
  }
}
for (const k of ["fillStyle", "strokeStyle", "lineWidth", "font", "textAlign", "textBaseline", "globalAlpha", "lineJoin", "lineCap", "imageSmoothingEnabled"])
  Object.defineProperty(SvgCtx.prototype, k, { get() { return this.st[k]; }, set(v) { this.st[k] = v; } });

// HTML labels over or next to a plot (a colour bar, a legend), drawn as the page shows them: backgrounds, canvases, text
function paintDom(ctx, el, o) {
  if (!el || el.hidden) return;
  const cs = getComputedStyle(el); if (cs.display === "none" || cs.visibility === "hidden" || +cs.opacity === 0) return;
  const r = el.getBoundingClientRect(); if (!r.width || !r.height) return;
  const bg = cs.backgroundColor;
  if (bg && bg !== "transparent" && !/rgba\([^)]*,\s*0\)$/.test(bg)) {
    ctx.fillStyle = bg; ctx.beginPath(); ctx.roundRect(r.left - o.x, r.top - o.y, r.width, r.height, parseFloat(cs.borderTopLeftRadius) || 0); ctx.fill();
  }
  if (el.tagName === "CANVAS") { ctx.imageSmoothingEnabled = el.width >= r.width; ctx.drawImage(el, r.left - o.x, r.top - o.y, r.width, r.height); ctx.imageSmoothingEnabled = true; return; }
  if (el.tagName === "svg" || el.tagName === "INPUT" || el.tagName === "SELECT") return;
  for (const n of el.childNodes) {
    if (n.nodeType === 1) { paintDom(ctx, n, o); continue; }
    const text = n.nodeType === 3 ? n.textContent.replace(/\s+/g, " ").trim() : ""; if (!text) continue;
    const range = document.createRange(); range.selectNodeContents(n); const b = range.getBoundingClientRect(); if (!b.width) continue;
    ctx.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`; ctx.fillStyle = cs.color; ctx.textAlign = "left"; ctx.textBaseline = "middle";
    // text that the page cuts off (overflow hidden, an ellipsis): cut off at the edge of its element too
    let t = text; const room = r.right - b.left + 1;
    if (cs.overflow !== "visible" && ctx.measureText(t).width > room) { while (t.length > 1 && ctx.measureText(t + "…").width > room) t = t.slice(0, -1); t += "…"; }
    ctx.fillText(t, b.left - o.x, b.top - o.y + b.height / 2);
  }
}
const figBackground = (el) => { for (let e = el; e && e !== document.documentElement; e = e.parentElement) { const bg = getComputedStyle(e).backgroundColor; if (bg && bg !== "transparent" && !/rgba\([^)]*,\s*0\)$/.test(bg)) return bg; } return css("--bg") || "#fff"; };
const fileSafe = (s) => String(s).replace(/ · /g, " - ").replace(/[\\/:*?"<>|·]+/g, "_").replace(/\s+/g, " ").replace(/_+/g, "_").trim();
// spec: { root: the element to save; plot + draw: a Plot and its drawing functions (else the canvases in root are copied);
//         dom: HTML labels to draw on top; name: the file name without extension }
function figureCanvas(spec, scale, ctxIn = null) {
  const r = spec.root.getBoundingClientRect(), o = { x: r.left, y: r.top }, W = Math.ceil(r.width), H = Math.ceil(r.height);
  let canvas = null, ctx = ctxIn;
  if (!ctx) { canvas = document.createElement("canvas"); canvas.width = Math.round(W * scale); canvas.height = Math.round(H * scale); ctx = canvas.getContext("2d"); }
  const base = (x, y) => [scale, 0, 0, scale, x * scale, y * scale];
  ctx.setTransform(...base(0, 0)); ctx.fillStyle = figBackground(spec.root); ctx.fillRect(0, 0, W, H);
  if (spec.plot) {
    const c = spec.plot.cs[0].getBoundingClientRect();
    spec.plot.rec = ctx; spec.plot.recBase = base(c.left - o.x, c.top - o.y);
    try { for (const f of spec.draw) { ctx.save(); f(); ctx.restore(); } } finally { spec.plot.rec = null; }
  } else {
    for (const c of spec.root.querySelectorAll("canvas")) {
      if ((spec.dom || []).some(d => d.contains(c))) continue;
      const b = c.getBoundingClientRect(); if (!b.width || c.closest("[hidden]")) continue;
      ctx.setTransform(...base(0, 0)); ctx.drawImage(c, b.left - o.x, b.top - o.y, b.width, b.height);
    }
  }
  ctx.setTransform(...base(0, 0)); for (const el of spec.dom || []) paintDom(ctx, el, o);
  return { canvas, ctx, W, H };
}
async function saveFigure(spec, fmt) {
  if (fmt === "svg") {
    const r = spec.root.getBoundingClientRect(), svg = new SvgCtx(Math.ceil(r.width), Math.ceil(r.height));
    figureCanvas(spec, 1, svg);
    download(`${fileSafe(spec.name)}.svg`, svg.toString(), "image/svg+xml");
  } else {
    const { canvas } = figureCanvas(spec, Math.max(2, window.devicePixelRatio || 1));
    const blob = await new Promise(res => canvas.toBlob(res, "image/png"));
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `${fileSafe(spec.name)}.png`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  }
}
// the ⤓ button in the title bar of a panel; spec() gives the spec at the moment of the click (sizes can change)
function figureButton(header, spec, before = null) {
  if (!header) return null;
  const b = document.createElement("button"); b.className = "figbtn"; b.type = "button"; b.textContent = "⤓";
  const title = () => { const f = fhPref("figure_format", "png"); b.title = `Save this plot as a figure: ${f.toUpperCase()} (Shift+click: ${f === "png" ? "SVG" : "PNG"})`; };
  b.addEventListener("mouseenter", title); title();
  b.onclick = async (e) => {
    let f = fhPref("figure_format", "png"); if (e.shiftKey) f = f === "png" ? "svg" : "png";
    try { await saveFigure(spec(), f); } catch (err) { console.error(err); fhAlert("The figure could not be made: " + err.message); }
  };
  header.insertBefore(b, before && before.parentNode === header ? before : null);
  return b;
}
