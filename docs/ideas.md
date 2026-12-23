# Ideas and feedback (December 2026)

From handwritten notes (Bram, a colleague, Sra) and the discussion of 2026-12-23. Status: **done**, **agreed**,
**to check** (find out first), **later**. Remove an item when it is done and in the CHANGELOG.

## Progress (2026-12-23, working through the list; then release 0.1.0b9)
- Step 1 and 2 done (words, window clean-up, back button, docked help): 2.4 ff. Drag and drop (2.16) is not
  possible: a browser page does not get the paths of dropped files.
- Step 3 done: the stimulation frame is moved back to the start of a gradual rise (the real data: 10, 9, 10, 10, as
  before: their rise is sharp); an incomplete last frame is left out by itself; *Find cells in* (all readouts or one);
  fewer files (no weighted_lifetime/intensity_projection/kymograph TIFFs, no labels.tif per readout, one .rgn and hit
  list when there is one chunk, with the visiting order in hits.tsv).
- Step 4 done: Lock… / Unlock… / Save as a copy… (fast_hippos_lock.json; the server refuses runs, re-applies, labels,
  series changes and Save to results); ✕ takes an experiment off the recent list; *remove unticked new* series.
- Step 5 done: an unfitted FLIM series in a .lif uses LAS X's FAST FLIM images (FLIM/Intensity and FLIM/Fast Flim,
  float ns: no conversion needed; about 1 ns above the fit); the "−1 and /255" of exported FAST FLIM TIFFs is still
  **to check** (no such file here). Bidirectional scanning from ATLConfocalSettingDefinition ScanDirectionX (2 =
  bidirectional) of the image itself (not the autofocus block); corrected per tile or per image. The onset no longer
  moves the frame for a readout without a real step (found with FAST FLIM: 10 → 6).
- Step 6 done (dashboard): Cells none (intensity only) / labels (a colour per cell); no grey LUT; side by side 3:2
  wide; image controls in two rows; traces Color all cells / hits and non-hits / hits only / non-hits only; Shift+drag
  selects traces (also partly inside); the drawn area stays dashed; Timing is its own panel; ▦ Grid (all plots, also
  the overviews); Exclude / Include cells (excluded_cells.tsv in the image folder, column `excluded`); a note when the
  window opens a dashboard of another version.
- Step 7 done (export): an Export page in the window (Excel workbook of the ticked series: About, Series, Cells, Hits,
  Traces per readout, Additional channel; lifetime time-lapse, intensity projection and kymographs as TIFF, recomputed
  from the data where needed; `fast-hippos-cli export`); ⤓ on every plot of the dashboard and the overview (PNG at 2×
  or SVG, the default on the Export page, Shift+click for the other); 🎞 movie of the image, the traces growing, or both
  (MP4 via the browser's encoder, GIF, RGB TIFF stack).
- Website (6) done: "See an example"; *Get started* in three steps on the Installation page; which Cellpose; GPU or
  processor. New manual page *Organising experiments* (5.1).

## Done
- FLIM channels are equal (folders, overview rows, screening in every dashboard) — 0.1.0b9.dev0.
- Dashboard: one Readout control (was a list and a ⇄ button).
- Window: select all / unselect all; "Experiment folder".

## 1. Words (agreed)
One set of terms in window, overview, dashboard and manual:
- **Experiment folder**: analyzed time-lapses compared with each other (keep "experiment"; no "collection").
- **Series** in the window (column *Image* → *Series*); "time-lapse" in the manual. One TIFF, .lif series or .czi scene.
- **Readout**: one FLIM channel of a series.
- **Data type** instead of *Image type*.
- **Experiment overview** instead of *Overview*.
- Pages: *Analysis | Experiment overview | Preferences* (not *Data*: that page also has the settings and Run).
- Images card → **Input data**.
- Hits and selection: *Hits from: criteria | my selection* (agreed).
- "Output": say what the program writes (output folder) and what the user downloads from a dashboard.

## 2. Window (agreed)
1. Page buttons always at the same place, the current page marked.
2. **← Back** to where you came from (browser back does the same); links that open a dashboard say so (↗).
3. Help panel docked at the side: the page gets narrower instead of covered; stays open.
4. Explanations under fields → behind the field's **?**; only warnings stay.
5. Data type: all choices shown, those that do not fit the files greyed out, the reason in the tooltip.
6. τ₁ and τ₂ side by side.
7. Cellpose: the status chip is a button to Preferences → Cellpose; the text with links, the text under the model and
   the Cellpose version under advanced go.
8. Minimum cell size: under advanced, as a **diameter in µm** (as the Cellpose diameter); pixels when the pixel
   size is unknown.
9. Stimulation and calibration: a card of its own, not in Screening.
10. Run confirmation: says what happens (N series analyzed, M replaced, where); Cancel / Run.
11. Experiment menu: ✕ takes an experiment off the list (the folder stays).
12. A series can be removed from the Input data table (✕): several experiments from one .lif.
13. Ticking *Screening* unfolds its card (Sra).
14. *Rise time fraction*: move (Sra) — to the metrics part of Screening, advanced.
15. Where to load a settings file (.toml) is not found (Sra): make *Open…* findable, mention it in Getting started.
16. Adding data could be more intuitive (Sra): drag and drop of files onto Input data.
17. Changing segmentation settings and then *Re-apply*: re-apply keeps the segmentation. **Warn** when settings changed
    that only a new analysis uses (Sra).

## 3. Dashboard
1. Image controls: buttons together, in one or two rows (agreed).
2. *Apply* → **Save to results** (agreed).
3. Image display (Sra; agreed 2026-12-23). The raw data must be visible:
   - the additional ("red") channel: already possible (*Show*: channel 2, or side by side);
   - *Cells* menu gets **none** (intensity only, grey, no lifetime colours) and **labels** (each cell its own colour,
     as the Fiji version), next to *lifetime image* and the cell values;
   - no **grey LUT** for the lifetime (*LUT* menu): the brightness already shows the intensity in grey, so grey
     lifetime colours mix the two up. The grey LUT stays for channel 2 (the additional channel);
   - two FLIM readouts and an additional channel: channel 1 is always this readout, *Channel 2* chooses the other
     readout or the additional channel (two of the three at a time).
3a. Side by side: the viewer becomes wider than high (about 1.5 : 1) instead of square (Bram).
4. **Exclude cells** (agreed): cells that disappear or die during the time-lapse (re-segmenting does not help). Select
   them (e.g. an area in the traces plot) and exclude them: no hit, left out of the statistics and the overview,
   kept and marked in the files, undoable. Saved with the screening (Save to results).
5. Traces, *Color* (agreed): views for **hits**, **non-hits** and **both** (both is there now). *per cell* (all
   cells as one purple band in the *bands* view) is a confusing name; with screening off the hit choices are
   disabled. The legend names the band ("non-hits: median, 50/80 %").
6. **Movie export** (agreed), three choices:
   - the image as in the viewer (full image, without outlines or labels);
   - the traces panel as it is displayed, with the traces or bands growing over time (no moving time line);
   - both side by side.
   Format chosen in Preferences: MP4, GIF or TIFF stack (Fiji).
7. **What is saved** (Bram, 2026-12-23):
   - no longer by default: `weighted_lifetime.tif`, `intensity_projection.tif`, the kymograph TIFFs (and the
     per-readout copies of `labels.tif`); the duplicate hit list and `.rgn` when there is one chunk;
   - an **Export page** where these can still be saved, together with the movies (3.6) and:
   - an **Excel workbook** (cells, hits, traces; per readout);
   - **plots** of the dashboard and **overview figures** via a small button on each plot (the same everywhere);
     PNG or SVG chosen in Preferences (or on the Export page);
   - later possibly: ROIs for Fiji (`RoiSet.zip`), intensity traces per cell.
   Files the program reads again (traces.npz, cells_base.tsv, meta.json, viewer.npz, frames/, cells.tsv, events.json,
   run.json, settings_used.json) stay.
8. **Selecting cells** (Bram): in the image, the selected area stays visible as a dashed line; an area can also be
   drawn in the traces plot (shown too), and every trace that passes through it (partly) is selected.
9. A dashboard made by an older version says so ("re-apply to update"): the readout control looked unchanged in
   dashboards that were not made again.
10. **Grid lines** in the plots can be switched off (Bram): one setting in Preferences of the dashboards and overviews
   (remembered), for all plots.

## 4. Analysis
1. **Stimulation frame** (agreed): the timing is mostly a matter of definition, but the stimulation frame must not lie
   within the rise. After detection, step back to the last frame in the baseline band of the population mean. Per
   series, on its own trace: also with one series and no replicates; a trace without a clear stimulation stays
   baseline-only. Test: MelJuso Rep1–3 + Cos7, a single image, the synthetic data.
2. **Remove last frame** automatically: an incomplete last frame has empty lines at the bottom; drop it, say so in
   the log; the setting stays as an override (agreed).
3. **Unfitted FLIM in a .lif**: no PTU for now (Bram has the document). Use FAST FLIM (one component). Exported
   FAST FLIM needs conversion to real lifetimes ("−1 and /255"): **to check** against `modalities.fast_flim`
   (now ps × 1e-3) and against what a .lif holds for an unfitted series.
4. **Bidirectional scanning**: detect from the metadata only; if found, switch the correction on and say so in the
   window and the log. **To check**: which metadata field, and how this relates to the tile phase correction in
   `stitch.py`.
5. **Segmentation channel** (Bram): finding the cells in all readouts together is a choice, not fixed. *Find cells
   in*: all readouts together (default) | one readout (cAMP, Calcium) | the additional channel. Uses and extends
   `segmentation.channel`; the dashboards and the log say which one was used.

## 5. Ways of working
1. Manual page "How to organise experiments": what an experiment is, *⚠ other settings*, adding old data.
2. **Lock an experiment** (agreed): whoever finishes it locks it with a typed name and date (the confocal computer has
   one shared account, so no login names). Locked = read-only: view, overview, export; no run, re-apply or Save to
   results. *Save as a copy* or a deliberate *Unlock* (shows who locked it and when).

## 6. Installation and website (Sra)
1. "Try it in your browser" on the website is misleading: it is an example of the results → "See an example".
2. A clear "Get started".
3. Cellpose 3 or 4: which one, how to get it.
4. Own Python environment / GPU: say that the GPU is used when there is one (and recent enough), otherwise the CPU
   (slower).

## Order
1. Words and window clean-up (1, 2.4–2.8, 2.10, 2.13–2.15, 3.1–3.2) with the manual.
2. Back button, page buttons, docked help (2.1–2.3).
3. Stimulation frame, last frame, segmentation channel (4.1–4.2, 4.5); fewer files saved (3.7, first part).
4. Lock, remove rows/experiments, warning on re-apply (5.2, 2.11–2.12, 2.17).
5. FAST FLIM for unfitted series, bidirectional detection (4.3–4.4).
6. Dashboard: image display, selecting and excluding cells, traces colours (3.3–3.5, 3.8–3.9).
7. Export page: Excel, plot buttons, movies (3.6, 3.7); the website (6).
