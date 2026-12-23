// ---------------------------------------------------------------- downloads
const cellText = (k, i) => { const v = C[k][i]; return v === null || v === undefined || (typeof v === "number" && Number.isNaN(v)) ? "" : v; };
const columnKeys = () => Object.keys(C).filter(k => C[k] && C[k].length === N);
function exportCSV() {
  const keys = columnKeys(), lines = [["value_at_frame_" + S.frame, ...keys].join("\t")];
  for (const i of tableRows) lines.push([val(S.frame, i), ...keys.map(k => cellText(k, i))].join("\t"));
  download(`${FILE_NAME}_cells_${S.rows}.tsv`, lines.join("\n"), "text/tab-separated-values");
}
function exportHitsTSV() {
  const keys = columnKeys(), lines = [["rank", ...keys].join("\t")];
  sortedHits().forEach((i, r) => lines.push([r + 1, ...keys.map(k => cellText(k, i))].join("\t")));
  download(`${FILE_NAME}_hits.tsv`, lines.join("\n"), "text/tab-separated-values");
}
function exportRGN() {
  const ids = [...S.sel].filter(i => C["stage_x_(m)"][i] !== null); if (!ids.length) { fhAlert("Select cells first (with stage positions)."); return; }
  download(`SELECTED_${IMAGE_NAME}.rgn`, rgnXml(ids.map(i => [C["stage_x_(m)"][i], C["stage_y_(m)"][i], `Cell_${C.cell[i]}`]), "selection"), "application/xml");
}
async function exportHitsRGN() {
  if (!nHits()) { fhAlert("No hits."); return; }
  const route = SCR.route && !SCR.route.stale ? SCR.route : await computeRoute();
  let a = 1;
  route.chunks.forEach((chunk, k) => {
    const items = chunk.filter(i => C["stage_x_(m)"][i] !== null).map(i => [C["stage_x_(m)"][i], C["stage_y_(m)"][i], `Cell_${C.cell[i]}`]);
    const name = `HITS_${IMAGE_NAME}_${a}-${a + items.length - 1}.rgn`; a += items.length;
    setTimeout(() => download(name, rgnXml(items, "hits"), "application/xml"), 350 * k);
  });
}
// (several readouts: the timing that they share)
function timingSettings() {
  const e = SEVERAL ? sharedEvents() : SCR.events, run = SEVERAL ? D.shared.events : D.screen.events;
  const given = (SEVERAL ? D.shared.event_settings : D.screen.event_settings) || {};
  if (e.baseline_only) return { stimulation_frame: null, calibration_frame: null, baseline_only: true, no_calibration: false, margin: e.margin };
  const sChanged = e.stimulation !== run.stimulation || run.baseline_only, cChanged = e.calibration !== run.calibration || run.baseline_only;
  const noCal = cChanged ? e.calibration === null : !!given.no_calibration;
  return {
    stimulation_frame: sChanged ? e.stimulation : (given.stimulation_frame ?? null),
    calibration_frame: noCal ? null : cChanged ? e.calibration : (given.calibration_frame ?? null),
    baseline_only: false, no_calibration: noCal, margin: e.margin,
  };
}
const timingTouched = () => (SEVERAL ? SCR.sharedTouched : eventsTouched);
// the frames of a readout that differ from the shared ones (null: shared); settings of before this page when not touched
function ownFrames(on, e, touched, before) {
  if (!on) return { stimulation_frame: null, calibration_frame: null };
  if (!touched) return { stimulation_frame: before.stimulation_frame ?? null, calibration_frame: before.calibration_frame ?? null };
  const s = sharedEvents(), own = (k) => (e[k] === null || e[k] === s[k] ? null : e[k]);
  return { stimulation_frame: own("stimulation"), calibration_frame: own("calibration") };
}
// what every readout of the image has for itself after applying: [{name, channel, stimulation_frame, calibration_frame, gates}]
function readoutSettings() {
  return D.readouts.map(r => {
    const base = { name: r.name, channel: r.channel }, o = SCR.other;
    if (r.current) return { ...base, ...ownFrames(SCR.ownFrames, SCR.events, eventsTouched, r.own), gates: SCR.ownGates ? pick(SCR.params, GATE_KEYS) : null };
    if (r.name === D.partner.name) return { ...base, ...ownFrames(o.ownFrames, o.events, o.touched, r.own), gates: o.ownGates ? o.gates : null };
    return { ...base, ...r.own };
  });
}
const GATE_KEYS = ["baseline_calibration_diff", "max_baseline_deviation"], pick = (o, ks) => Object.fromEntries(ks.map(k => [k, o[k] ?? null]));
// 'stimulation frame 7, calibration frame automatic' etc.
function describeTiming(t) {
  if (t.baseline_only) return "baseline only";
  return `stimulation frame ${ownValue(t.stimulation_frame)}, calibration frame ${t.no_calibration ? "none" : ownValue(t.calibration_frame)}`;
}
function tomlValue(v) { return v === null || v === undefined ? '""' : typeof v === "string" ? JSON.stringify(v) : Array.isArray(v) ? `[${v.map(tomlValue).join(", ")}]` : typeof v === "boolean" ? String(v) : String(+(+v).toPrecision(10)); }
// the screening settings as a TOML override for 'fast-hippos-cli reapply' (+ the hand-picked hits in selection mode)
function screeningToml() {
  const p = SCR.params, e = SCR.events, L = [], manualFile = `${IMAGE_NAME}_manual_hits.tsv`;
  L.push(`# Screening settings from the FAST-HIPPOS dashboard of '${D.name}'.`, "# Use them for all images of the output folder with:", "#   fast-hippos-cli reapply <config.toml> --override <this file>", "");
  if (SEVERAL) for (const r of readoutSettings()) {  // frames and quality gates of a readout itself, when it has them
    L.push("[[input.readouts]]", `name = ${tomlValue(r.name)}`, `channel = ${r.channel}`);
    for (const k of ["stimulation_frame", "calibration_frame"]) if (r[k] !== null) L.push(`${k} = ${r[k]}`);
    if (r.gates) L.push(`gates = { baseline_calibration_diff = ${r.gates.baseline_calibration_diff ? tomlValue(r.gates.baseline_calibration_diff) : "[]"}, max_baseline_deviation = ${tomlValue(r.gates.max_baseline_deviation)} }`);
    L.push("");
  }
  const gates = SEVERAL ? D.shared.gates : p;
  if (timingTouched()) { const t = timingSettings(); L.push("[events]", ...Object.entries(t).map(([k, v]) => `${k} = ${tomlValue(v)}`), ""); }
  else L.push("# [events] unchanged: the automatic or manual frames of each image are kept", "");
  L.push("[display]", `smooth_traces = ${p.smooth_traces}`, `smooth_mode = ${tomlValue(p.smooth_mode)}`, "", "[screening]", `enabled = ${SCR.on}`, `logic = ${tomlValue(p.logic)}`,
    `response_window = ${tomlValue(p.response_window)}`, `response_window_anchor = ${tomlValue(p.response_window_anchor)}`, `response_window_margin = ${p.response_window_margin}`,
    `baseline_calibration_diff = ${gates.baseline_calibration_diff ? tomlValue(gates.baseline_calibration_diff) : "[]"}`,
    `max_baseline_deviation = ${tomlValue(gates.max_baseline_deviation)}`, `rise_time_fraction = ${p.rise_time_fraction}`,
    `additional_channel_metric = ${tomlValue(p.additional_channel_metric)}`, `classify_additional_channel = ${p.classify_additional_channel}`,
    `classification_threshold = ${tomlValue(p.classify_additional_channel ? p.classification_threshold : null)}`,
    `sort_by = ${tomlValue(fullKey(p.sort_by))}`, `sort_descending = ${p.sort_descending}`, `max_hits_per_rgn = ${p.max_hits_per_rgn}`, `optimize_path = ${p.optimize_path}`,
    'random_hits = ""', `manual_hits = ${SCR.mode === "selection" ? tomlValue(manualFile) : '""'}`, "criteria = [");
  p.criteria.forEach(c => L.push(FHScreen.isGate(c)
    ? `  { metric = ${tomlValue(fullKey(c.metric))}, metric2 = ${tomlValue(fullKey(c.metric2))}, op = ${tomlValue(c.op)}, logic = ${tomlValue(c.logic)}, log_x = ${!!c.log_x}, log_y = ${!!c.log_y}, polygon = [${c.polygon.map(q => tomlValue(q)).join(", ")}] },`
    : `  { metric = ${tomlValue(fullKey(c.metric))}, op = ${tomlValue(c.op)}, value = ${tomlValue(c.value)}` + (c.op === "between" ? `, value2 = ${tomlValue(c.value2)}` : "") + `, logic = ${tomlValue(c.logic)} },`));
  L.push("]", "");
  let manual = null;
  if (SCR.mode === "selection") {
    L.splice(3, 0, `# Hits were chosen by hand: put '${manualFile}' (downloaded with this file) next to it.`);
    manual = ["image\tcell", ...[...SCR.manual].sort((a, b) => a - b).map(i => `${IMAGE_NAME}\t${C.cell[i]}`)].join("\n");
  }
  return { toml: L.join("\n"), manual, manualFile };
}
function exportTOML() {
  const { toml, manual, manualFile } = screeningToml();
  if (manual) setTimeout(() => download(manualFile, manual, "text/tab-separated-values"), 400);
  download(`screening_${IMAGE_NAME}.toml`, toml, "application/toml");
}

// ---------------------------------------------------------------- apply to the run (dashboard opened from the GUI)
async function guiApi(name, body = {}) {
  const r = await fetch("/api/" + name, { method: "POST", headers: { "Content-Type": "application/json", "X-FH-Token": window.FH_GUI.token }, body: JSON.stringify(body) });
  const j = await r.json(); if (!r.ok) throw new Error(j.error || r.statusText); return j;
}
// ---------------------------------------------------------------- apply (only when opened from the FAST-HIPPOS window)
// 'Apply to all images': these screening settings for all images of the output folder. 'Apply to this image only': the
// settings that can differ per image (stimulation settings, response window) become this image's own. Either way all
// images are re-applied, because the hit list and the .rgn files cover all of them.
const OWN_KEYS = { events: ["stimulation_frame", "calibration_frame", "baseline_only", "no_calibration", "margin"], screening: ["response_window", "response_window_anchor", "response_window_margin"] };
const OWN_NAMES = { stimulation_frame: "stimulation frame", calibration_frame: "calibration frame", baseline_only: "baseline only", no_calibration: "no calibration", margin: "margin", sensitivity: "detection threshold",
  response_window: "response window", response_window_anchor: "response window anchor", response_window_margin: "response window margin" };
const OWN_VALUES = { after_stimulation: "after S", before_calibration: "before C" };
const ownValue = (v) => (v === null || v === undefined || v === "" ? "automatic" : v === true ? "yes" : v === false ? "no" : OWN_VALUES[v] || v);
const describeOwn = (own) => Object.values(own || {}).flatMap(sec => Object.entries(sec).map(([k, v]) =>
  `${OWN_NAMES[k] || k} ${k === "response_window" && !(v > 0) ? "full" : k === "calibration_frame" && v === null && own.events && own.events.no_calibration ? "none" : ownValue(v)}`));
// this image's own settings after applying: the ones it had, with the timing set here (if changed) and a response window
// that differs from the one this dashboard started with. Several readouts: {image: what they share, readout: the frames
// that only count for the one of this page}
function ownSettings() {
  const own = structuredClone((SEVERAL ? D.own_parts.image : D.own_settings) || {}), p = SCR.params, p0 = D.screen.params;
  if (timingTouched()) own.events = { ...(own.events || {}), ...timingSettings() };
  for (const k of OWN_KEYS.screening) if (p[k] !== p0[k]) own.screening = { ...(own.screening || {}), [k]: p[k] };
  if (!SEVERAL) return { image: own };
  const mine = structuredClone(D.own_parts.readout || {});
  if (eventsTouched) {
    const f = Object.fromEntries(Object.entries(ownFrames(SCR.ownFrames, SCR.events, true, {})).filter(([, v]) => v !== null));
    if (Object.keys(f).length) mine.events = f; else delete mine.events;
  }
  return { image: own, readout: mine };
}
function ownToml({ image, readout }) {
  const L = [`# Own settings of '${D.name}' from its dashboard`];
  const part = (own, name) => { for (const [sec, vals] of Object.entries(own)) { L.push("", `[image.${JSON.stringify(name)}.${sec}]`); for (const [k, v] of Object.entries(vals)) L.push(`${k} = ${tomlValue(v)}`); } };
  part(image, IMAGE_NAME); if (readout) part(readout, D.name);
  return L.join("\n") + "\n";
}
async function applyTo(scope) {
  const dashboard = decodeURIComponent(location.pathname.replace(/^\/files\//, ""));
  let info = null, lock = null;
  try { const r = await guiApi("runinfo", { dashboard }); info = r.run; lock = r.locked; } catch { /* the questions below then name no images */ }
  if (lock) { await fhAlert(`The experiment is locked (${lock.name}, ${lock.date}): its results cannot be changed.\n\nUnlock it in the FAST-HIPPOS window, or save it as a copy there, to save settings to the results.`); return; }
  const imgs = info ? info.images.map(i => i.name) : [], n = imgs.length;
  // the other images (of this run) with own settings: their own timing / response window stays theirs
  const owners = (sec) => Object.entries((info && info.image_settings) || {}).filter(([x, v]) => ![D.name, IMAGE_NAME].includes(x) && v[sec] && (!n || imgs.some(i => x === i || x.startsWith(i + " · ")))).map(([x]) => x);
  const list = imgs.slice(0, 12).map(x => "  • " + x).join("\n") + (n > 12 ? `\n  … and ${n - 12} more` : "");
  const all = n ? `all ${n} image${n === 1 ? "" : "s"}` : "all images";
  // an image analyzed in a folder of its own (the usual case since 0.1.0b2): Apply only redoes this image
  const alone = n === 1 && imgs[0] === IMAGE_NAME;
  const nh = HIT.filter(Boolean).length, hitsLine = (SCR.mode === "selection" ? `${nh} hits chosen by hand` : `${nh} hits from the criteria`)
    + (SCR.excluded.size ? `; ${SCR.excluded.size} cells excluded` : "");
  const aloneNote = "Segmentation and traces are kept, so this takes seconds; this dashboard reloads when it is done. The other images of the "
    + "experiment do not change: the FAST-HIPPOS window takes these settings over for the images analyzed next (and for Re-apply all images).";
  let toml, manual = null;
  if (scope === "image") {
    const own = ownSettings(), lines = [...describeOwn(own.image), ...describeOwn(own.readout).map(l => `${READOUT}: ${l}`)];
    if (!lines.length && !eventsTouched) { fhAlert("Nothing to apply to this image only: change its stimulation frames (Timing) or its response window first."); return; }
    if (alone) {
      if (!await fhConfirm(`Make these settings the own settings of ${IMAGE_NAME}?\n\n${lines.map(l => "  • " + l).join("\n")}\n\n`
          + `They are kept when all images are re-applied with the settings of the window. Criteria, quality gates and the other screening settings are not changed by this (use Save to results for those).\n\n${aloneNote}`, { ok: "Save as own timing" })) return;
    } else if (!await fhConfirm(`Use these settings for ${IMAGE_NAME} only?\n\n${lines.map(l => "  • " + l).join("\n")}\n\nThe other images keep their settings. `
        + `Criteria, quality gates and the other screening settings are not changed by this (use Save to results for those). `
        + `Because the hit list and the .rgn files cover all images, ${all} are re-applied (segmentation and traces are kept); this dashboard reloads when it is done.\n\nContinue?`, { ok: "Save for this series" })) return;
    toml = ownToml(own);
  } else {
    const e = SCR.events, p = SCR.params, p0 = D.screen.params, mine = (D.own_settings && D.own_settings.screening) || {}, touched = timingTouched();
    const own = SEVERAL ? readoutSettings().filter(r => r.stimulation_frame !== null || r.calibration_frame !== null || r.gates) : [];
    const ownLines = own.map(r => `\n  • only ${r.name}: ` + [r.stimulation_frame !== null ? `stimulation frame ${r.stimulation_frame}` : "", r.calibration_frame !== null ? `calibration frame ${r.calibration_frame}` : "", r.gates ? "its own quality gates" : ""].filter(Boolean).join(", ")).join("");
    const ownTiming = owners("events"), ownWindow = owners("screening");
    const timing = !touched ? "The stimulation and calibration frames of each image stay as they are (detected, set, or its own)."
      : `The timing set here (${describeTiming(timingSettings())}) is used for all images, this one included`
        + (ownTiming.length ? `, except those with their own timing: ${ownTiming.join(", ")}.` : ".");
    const kept = OWN_KEYS.screening.filter(k => k in mine && p[k] === p0[k]), replaced = OWN_KEYS.screening.filter(k => k in mine && p[k] !== p0[k]);
    const windowNote = (kept.length ? `\n${IMAGE_NAME} keeps its own ${kept.map(k => `${OWN_NAMES[k]} ${ownValue(mine[k])}`).join(", ")}.` : "")
      + (replaced.length ? `\nThe ${replaced.map(k => `${OWN_NAMES[k]} ${p[k]}`).join(", ")} set here is used for all images, ${IMAGE_NAME} included (instead of its own).` : "")
      + (ownWindow.length ? `\nImages that keep their own response window: ${ownWindow.join(", ")}.` : "");
    if (alone) {
      const t = !touched ? "The stimulation and calibration frames stay as they are." : `Timing: ${describeTiming(timingSettings())}.`;
      if (!await fhConfirm(`Save these screening settings to the results of ${IMAGE_NAME}?\n\n  • ${hitsLine}\n  • ${t}${ownLines}\n\nIts screening, hit list, .rgn files and dashboard are made again. ${aloneNote}`, { ok: "Save to results" })) return;
    } else if (!await fhConfirm(`Use these screening settings for ${all} of this output folder${info ? ` (run of ${info.started})` : ""}?` + (n ? `\n\n${list}` : "")
        + `\n\n${timing}` + (ownLines ? `\n${ownLines}` : "") + windowNote
        + "\n\nFor every image, stimulation detection, screening, hit lists, .rgn files and the dashboard are redone; segmentation and traces are kept. "
        + "This dashboard reloads when it is done.\n\nContinue?", { ok: "Save for all series" })) return;
    ({ toml, manual } = screeningToml());
  }
  const msg = $("applymsg"), btns = [$("scrapply"), $("scrapplyimg")];
  btns.forEach(b => { b.disabled = true; }); msg.textContent = "starting…";
  let run;
  // the excluded cells of this image (whatever the scope): written next to its results, or removed when none are left
  const excluded = excludedKey() === EXCLUDED0 ? null : "cell\n" + [...SCR.excluded].sort((a, b) => a - b).map(i => C.cell[i]).join("\n") + "\n";
  const excludedTsv = excluded === null ? null : SCR.excluded.size ? excluded : "";
  try { run = (await guiApi("apply", { dashboard, toml, manual_tsv: manual, image: IMAGE_NAME, readout: SEVERAL ? D.name : null, timing: eventsTouched, scope, excluded_tsv: excludedTsv })).run_id; }
  catch (err) { msg.textContent = err.message; btns.forEach(b => { b.disabled = false; }); return; }
  const poll = async () => {
    let st; try { st = await guiApi("status", { since: 0 }); } catch { setTimeout(poll, 1500); return; }
    if (st.run_id !== run) { msg.textContent = "another run started"; btns.forEach(b => { b.disabled = false; }); return; }
    const last = st.lines.filter(l => / (INFO|WARNING|ERROR) /.test(l)).pop() || "";
    if (st.state === "running") { msg.textContent = "saving… " + last.replace(/^\S+ +\S+ +/, ""); setTimeout(poll, 800); return; }
    if (st.state === "done") { msg.textContent = "done, reloading…"; location.reload(); return; }
    msg.textContent = `${st.state}: ${st.lines.slice(-1)[0] || ""}`; btns.forEach(b => { b.disabled = false; });
  };
  poll();
}
