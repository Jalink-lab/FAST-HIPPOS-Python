# Changelog

The notes of a version (`## <version>`) are shown by FAST-HIPPOS when it offers that version as an update.

## 0.1.0b10

Excluded cells disappear from all plots and can be taken back; Save to results is always in view and lists what changed;
*Re-apply* is now called *Re-analyze*.

**Names**

- *Re-apply* is now called *Re-analyze* (*Re-analyze this series*, *Re-analyze all series*). It does the same: the timing,
  screening and dashboards again from the saved segmentation and traces. On the command line it is still `reapply`.
- The status *analyze again* of a ticked series with results is now *run again* (*Run analysis* replaces its results).

**Dashboard**

- **Excluded cells** disappear from all plots, tables, histograms and outlines. The button *… excluded* above the table
  lists them and outlines them in the image, to look at them and take them back (*Include*);
  *↺ Reset excluded* takes all of them back, also those saved earlier.
  They no longer count in the population baseline of the gate *|baseline − population|*.
- **↻ Save to results** is in the top bar, always in view, and says when there are **unsaved changes**: hover over it for
  the list. The question before saving lists them too.
- **↺ Undo changes**, next to it, goes back to the saved results, after showing what it will undo. It replaces *Reset* in
  the Screening pane. **↺** behind a change in the list undoes only that one.
- **timing colours**, below the traces, switches the coloured backgrounds of the baseline, response and calibration off,
  also in the saved figure. Movies have the same choice.
- **Timing** is next to the table instead of over the full width, with fewer fields: the time smoothing is only under
  the traces, and the rise time is with the hit criteria. *reset* is only there after a change.
- **Screening**: the quality gates, the criteria and the output are side by side, each as wide as it needs.
- **Movies** can show the cell outlines, and the area drawn to select cells (dashed).
- **C** goes through all choices of *Color*.
- Cells excluded but not saved yet stay excluded when you switch to the other readout.
- The note *Made by …* also appears on a dashboard or overview made by another build of the same version.

**Window**

- The page *Analysis* is now called **Analysis settings**.
- The series table is easier to read: the file and *＋ readout* are on a line of their own.
- FAST-HIPPOS explains **notices** itself before the browser asks for permission, and keeps your answer (Preferences).
  The window uses the same address again at the next start, so that the browser remembers its permission too, and
  the dashboards how they were last shown.

## 0.1.0b9

An Export page with an Excel workbook, figures and movies; a dashboard that shows the raw data and lets you exclude
cells; experiments that can be locked; and several FLIM readouts of an image (e.g. cAMP and calcium) that are equal.

**Export**

- **Export page** in the window: an **Excel workbook** of the chosen series (series, cells, hits, and the traces of
  every readout, a row per cell), and the lifetime time-lapse, the intensity projection and the kymographs as TIFF.
  Also from the command line: `fast-hippos-cli export`.
- **⤓ on every plot** of the dashboard and the overviews saves it as a figure: PNG, or SVG to edit in Illustrator or
  Inkscape. The default is set on the Export page; Shift+click gives the other format.
- **🎞 Movie** of the time-lapse in the dashboard: the image, the traces growing over time, or both side by side, as
  MP4, GIF or TIFF stack.
- **Fewer files** per analysis: the weighted-lifetime, intensity-projection and kymograph TIFFs are no longer written
  (the Export page makes them when needed), and there is one `.rgn` file and hit list when they fit in one, with the
  visiting order in `hits.tsv`.

**Dashboard**

- **Cells: none** shows the intensity only (the raw data, in grey), **labels** a colour per cell. The grey colour scale
  for the lifetime is gone: the brightness already shows the intensity.
- **Side by side** is wider (3 : 2); the image controls are in two rows.
- **Traces, Color**: all cells, hits and non-hits, hits only, or non-hits only.
- **Shift+drag in the traces** selects every trace that passes through the area; a drawn area stays visible, dashed.
- **Exclude cells** that die or drift out of the image: they are no hit, are left out of the statistics and the
  overview, and stay in the files, marked. *Include* undoes it.
- **Timing** is a panel of its own. **▦ Grid** switches the grid lines of all plots off and on.
- *Apply* is now **Save to results**; *Hits from: criteria | my selection*. A dashboard made by another version says so.

**Window**

- Pages **Analysis | Experiment overview | Dashboard | Export | Preferences**, with **← back**; the help is docked at
  the side and stays open.
- Clearer words: *Series*, *Input data*, *Data type* (the types that do not fit greyed out, with the reason), τ₁ and
  τ₂ side by side; explanations behind the **?**.
- **Lock…** a finished experiment (with your name): it can be viewed and exported, but its results do not change.
  *Save as a copy…* to try other settings. **✕** takes an experiment off the list; *remove unticked new* removes series
  of another experiment in the same `.lif`.
- *Run analysis* says which series are new and which are replaced; a re-apply warns about changed settings that only
  a new analysis uses.
- **Minimum cell diameter** in µm instead of a minimum area in pixels (older settings files still work).

**Analysis**

- **The stimulation frame** is the start of the rise, also when the rise takes several frames.
- **An incomplete last frame** (acquisition stopped while scanning) is left out by itself.
- **Find cells in** all readouts together or in one readout.
- **Unfitted FLIM in a `.lif`** uses the FAST FLIM images of LAS X.
- **Bidirectional scanning** is read from the metadata of a `.lif` and corrected by itself.

**Equal readouts**

Several FLIM readouts of an image are equal: no readout comes before the others.

- **The overview shows every readout**: a row per readout, and a *Readout* switch for one of them or all together.
- **Cells are found in all readouts together**, so also those that are bright in only one of them.
- **Shared timing**: the stimulation and calibration are detected over all readouts and used for each of them. A frame can
  still be set for one readout only.
- **The screening works the same in the dashboard of every readout**: criteria, gates, hits by hand and both Apply buttons.
  Changes that are not applied yet go along to the other readout.
- **Hit criteria name their readout** (*Calcium · Peak response*), also in the window, and can use a value of any readout.
- **Quality gates per readout**, and a hit is valid in every readout. A readout that does not respond to the
  calibration, while another one does (such as cAMP to ionomycin), is checked without the calibration gate.
- **A folder per readout** in the folder of the image, with the shared files (hits, `.rgn`, `cells.tsv` with the values
  of all readouts) in the image folder. Results of earlier versions keep working; *Re-apply* gives them this layout.
- The overview of an experiment is also made when its images have different readout settings.

## 0.1.0b8

Two channels in the image, two fitted TIFFs as two readouts, and a window that behaves like a program.

- **Two channels in the image** of the dashboard: the lifetime with the additional channel or with the lifetime of
  the other FLIM readout, alone, added (overlay) or side by side with the same view and a crosshair at the mouse in
  the other half. *Colour 2*, *Range 2* and *Brightness 2* for the second channel, each channel its own colour bar.
- **Single colours** (red, green, blue, cyan, magenta, yellow) next to the colour scales, for overlays.
- **⇄ Readout** (key **R**) in the dashboard of an image with two FLIM readouts switches to the other readout with
  the same frame, zoom, selection and channels.
- **Two fitted TIFFs of one image**: *＋ readout* in the image list links a second fitted TIFF (e.g. the calcium fit
  next to the cAMP fit), analyzed as a second readout on the same cells, with its own τ₁ and τ₂.
- **Ctrl+scroll** over the traces, the distribution, the cell trace and the time slider steps through the frames
  (over the image and the kymograph it still zooms).
- **A window of its own**: FAST-HIPPOS opens in a window without tabs or address bar, at its size from the start, and
  stops about a minute after you close it (never during an analysis).
- **Preferences** in the top bar: which Cellpose is used and the graphics card (no longer among the analysis
  settings or in settings files), the window, updates, and a **problem report** to send when something goes wrong.
- **A calmer top bar**: the pages as tabs, and *Analysis settings: Open… Save… Defaults* on the Setup page. A
  **status bar** shows on every page whether an analysis runs; when it ends while the window is behind others, a
  notice of the system and a short tone say so.
- **The ? explains a setting** (a click opens its explanation); pointing at a button says in one line what it does.
- The update check also works when GitHub's limit for anonymous requests is used up (as on an institute's network).

## 0.1.0b7

Keyboard shortcuts that always work, and time smoothing that respects steps of several frames.

- **Keyboard shortcuts** in the dashboard work wherever you clicked last (not while typing in a number field), and each
  key has one meaning. New: **L**, **B**, **D** for the traces view (lines, bands, density), **C** colour per cell or
  hits, **S** raw or smoothed, **A** lifetime or additional channel, **H** select the hits, **Home**/**End** first and last
  frame, **Shift+T** traces full screen. The key is shown on each control, and **⌨ Keys** in the top bar lists them all.
  The box/lasso key is gone (the buttons stay).
- **Time smoothing and steps of several frames.** The change at the stimulation and the calibration often takes two
  or three frames. With *not across S and C* those frames are now found from the median of all cells and left
  unsmoothed, so they are not averaged into the baseline or the plateaus.
- **Selected cells** are shown as the view shows the cells: as lines in the lines and density views (also when many are
  selected), as a band in the bands view, where the other cells are no longer dimmed.
- **Shift+drag in the Distribution** selects the cells in a range of lifetimes (in the current frame); with Ctrl they
  are added to the selection.
- The image area is square, and the Traces card is as tall as the Image card.

## 0.1.0b6

A dashboard that puts the image and the traces first, and time smoothing that keeps the steps sharp.

- **New layout of the dashboard.** The traces are large, next to the image, and can be shown full screen (⤢). The
  time slider is under the image (**T**, with play and speed), and the Screening pane is at the bottom, folded until
  you open it.
- **Drag the time line** in the traces to go through the time-lapse.
- **Time smoothing that keeps the steps at S and C.** By default the baseline, the response and the calibration are
  smoothed each on their own, so the steps at the stimulation and calibration stay one frame wide and the baseline,
  peak and rise time are not blurred by them. Untick *not across S and C* (dashboard) or set *Time smoothing across S
  and C* (window) for the plain moving mean of before. With time smoothing on, re-applied images can get slightly
  different values and hits; dashboards made before keep the plain mean.
- The time-smoothing slider is under the traces and under Screening → Timing (one setting).
- **Traces:** a line per cell, each in its own colour, is the start; the lines are clearer (thick for up to 50 cells,
  more opaque for more). With two or more cells selected, the other traces are dim grey.
- **Density view:** the colours of the chosen LUT, 25, 50 or 100 lifetime bins (50 by default), sharp blocks; with
  *Color: hits* the hits are drawn on top (as lines, or as their 50/80 % range when there are more than 50).
- The empty *Readout* box in the top bar of dashboards without a second readout is gone.
- **Faster traces for large images:** with 10 000 cells the traces redraw 3 to 6 times faster (also the Timing graph
  of the Screening pane), and stay fast on high-resolution screens (150-200 % scaling).
## 0.1.0b5

- **Cellpose on Intel Macs, second part.** Some packages that Cellpose needs (e.g. `llvmlite`) no longer come ready-made
  for Intel Macs, and building them failed. FAST-HIPPOS now takes the last ready-made versions there.

## 0.1.0b4

- **Cellpose on Intel Macs.** Installing Cellpose failed there, because PyTorch 2.6.0 has no version for Intel Macs.
  FAST-HIPPOS now installs PyTorch 2.2.2, the last version for Intel Macs, and Cellpose then runs on the processor.
  An Apple-silicon Mac that runs the installation under Rosetta gets a note on how to install the faster version.

## 0.1.0b3

Gates, hits by hand that behave, and readable names.

- **Gates.** Draw a region in the scatter plot of a dashboard (*✎ Gate*, then a box or lasso): cells inside it (or
  outside) are hits. A gate is a hit criterion like the others, so *Re-apply all images* uses it for every image.
- **Readable names.** Cell values are shown as *Peak response*, *Baseline*, *Area (µm²)*… with their meaning as a
  tooltip. Hit criteria and gates can also use *Mean intensity*, *Area (µm²)* and *Circularity*.
- **New column names in the tables** (`cells.tsv`, hit lists), e.g. `peak_response` (was `response_max_diff`) and
  `area_(um2)`. Settings and results of earlier versions are read with the new names; scripts of your own that read the
  tables need them too. The list is in the manual: *Reference → Cell values*.
- **Hits chosen by hand.** *Add selection* and *Remove selection* start from the hits of the criteria, show the new
  hits at once, and are kept when the dashboard is opened again.
- **Curve fits** in the scatter plot of the overview: linear, exponential, logarithmic and sigmoid, with parameters,
  standard errors and R², and an export.
- The classification of the additional channel has a logarithmic histogram (on by default).
- Questions and messages appear in a FAST-HIPPOS dialog instead of the browser's.
- *Apply* in a dashboard asks about that image only.

Known limitations of this beta:

- **Check the stage positions of hits in stitched `.lif` tile scans on real cells.** FAST-HIPPOS places 512-pixel tiles
  512 pixels apart, while LAS X measures from centre to centre (511).
- The experiment overview shows the first readout only.
- Several readouts work for `.lif` files with a LAS X fit, not yet for TIFFs.
- Cell values differ from the Fiji macro, which averages a cell in another way.

## 0.1.0b2

A simpler way of working, and FLIM directly from the `.lif`.

- **The experiment comes first.** A bar at the top shows the open experiment, with your recent experiments, *New* and
  *Open*. An experiment remembers its images, also those not analyzed yet.
- **One Images table** with every image of the experiment: tick, name, label, status, hits and *Open*.
- **A single image needs no setup.** Click *Add images…* and accept the proposed folder; the dashboard opens when it is done.
- **One folder per image.** New results are in `<experiment>\<image>`. Experiments of earlier versions keep working.
- **FLIM from the `.lif`.** FAST-HIPPOS reads the LAS X fit directly, with the lifetimes from the file: no TIFF export.
- **Several FLIM readouts**, e.g. cAMP and calcium, on the same cells, each with its own timing and dashboard. Hit criteria
  can combine them into one hit list and one set of `.rgn` files.

Known limitations of this beta:

- **Check the stage positions of hits in stitched `.lif` tile scans on real cells.** FAST-HIPPOS places 512-pixel tiles
  512 pixels apart, while LAS X measures from centre to centre (511).
- The experiment overview shows the first readout only.
- Several readouts work for `.lif` files with a LAS X fit, not yet for TIFFs.
- Cell values differ from the Fiji macro, which averages a cell in another way.

## 0.1.0b1

First release with an installer.

- **Installer.** A Windows setup that needs no administrator rights, and `install.sh` for macOS and Linux. Python and
  all packages are installed in one folder of their own.
- **Updates.** FAST-HIPPOS looks for a new version once a day. *Check for updates* in the top bar checks at any time and
  installs the update. Settings and results are not touched.
- **Cellpose setup.** The *Cell segmentation* section shows Cellpose 3 and 4 on this computer. FAST-HIPPOS looks for
  existing installations and asks whether to use one, or to install Cellpose with FAST-HIPPOS. You can also choose your
  own `python.exe`, or search all drives.
- **More image formats.** OME-TIFF and Zeiss `.czi` (beta, not yet tested on real Zeiss time-lapses), with one row per
  series or scene. Screening stays available for Leica data only.
- `.lif` files are now read with `liffile`, which replaces the deprecated `readlif` and also opens files that `readlif`
  could not read. `.lif` support is part of every installation.
