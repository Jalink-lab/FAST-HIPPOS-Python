# The FAST-HIPPOS window

FAST-HIPPOS runs on your own computer: nothing leaves it. Start it with the desktop shortcut. It opens in a window of
its own (Edge or Chrome without tabs or address bar), as high as the screen; without Edge or Chrome, or when you
prefer it (see [Preferences](preferences.md#the-window)), in a tab of your web browser. If it is already running, the
shortcut opens the running window again; the old one closes itself, so that there is always one.

<figure markdown>
![The FAST-HIPPOS window](../images/gui.png){ .shot }
</figure>

The settings are on the left, in cards that follow the steps of the analysis: **Input data**, **Cell segmentation**,
**Stimulation and calibration**, **Screening** and **Display and output**. The **Run** card on the right checks the
settings, starts the analysis, shows its progress and opens the results.

## Finding your way

**Everything in one window.** The bar at the top switches between the pages of FAST-HIPPOS:

- **←** goes back to the page shown before (also ++alt+left++);
- **Analysis settings**: the settings and the Run card (this page);
- **Experiment overview**: the [overview of the experiment](overview.md), which compares all analyzed series
  ([A screen of many images](screen.md#the-experiment-overview));
- **Dashboard**: the [dashboard](dashboard.md) of the **current series**, the one marked in the Series table. The menu
  next to it switches to another analyzed series. The dashboards of the last two series stay open, so that you can
  switch back at once;
- **Export**: an Excel workbook and TIFF images of the analyzed series, and the format of figures and movies (see
  [Export](export.md));
- **Preferences**: the settings of this computer rather than of an analysis: which Cellpose is used and the graphics
  card, the window, updates, and a problem report (see [Preferences](preferences.md)).

On the right are *? Help*, ◐ (light or dark) and *Quit*. The **status bar** at the bottom says on every page whether
an analysis runs, with its progress and *■ Stop*, and shows the version of FAST-HIPPOS. When an analysis ends while
the window is not in front, FAST-HIPPOS gives a notice of the system and a short tone. It asks whether you want this at
the first analysis; after a yes, the browser asks for permission in a box of its own, which names the address of
FAST-HIPPOS on this computer (`http://127.0.0.1:…`): choose *Allow*. [Preferences](preferences.md#the-window) changes
your answer.

The buttons of the bar stay in the same place on every page. Below it, on the Analysis settings page, is **the experiment** you
work in; see [The experiment](#the-experiment).

Links in the overviews (a series, a cell) open the page in the window, and **←** goes back. ↗ opens the page shown in a tab of its own, for instance to see two pages side by side; ++ctrl++ + click on a
link does the same. The pages themselves stay single files in the experiment folder, which open in any browser.

**The ? explains it.** The **?** next to a setting explains what it does and when to change it, and names it as it is
written in settings files (under a setting only warnings about the series in the list are written); *More in the manual* opens the part of this manual about it. The same texts are collected
in [All settings](../reference/settings.md). Pointing at a button says in a few words what it does.

**The manual in the window.** *? Help* opens this manual in a panel on the right. The page gets narrower, so that the
panel covers nothing, and the panel stays open while you work, until you close it (✕, ++esc++ or *? Help*). The **?**
behind the title of a card opens the part about that card; ++question++ or ++f1++ opens the part about the card under
the mouse. The dashboards and the overviews have the same help.

**Basic and advanced settings.** Each card shows the settings that a typical run needs. All others are under
*Advanced settings* at the bottom of the card, grouped under subheadings. When advanced settings differ from the
defaults, the card says so (*Advanced settings · 1 changed*) and they are marked, and the line at the top of the
window counts all changed settings that are hidden. *Show all advanced settings* opens them all at once.

<figure markdown>
![Advanced settings of the cell segmentation](../images/gui_advanced.png){ .shot width="560" }
<figcaption>The advanced settings of Cell segmentation, opened.</figcaption>
</figure>

**Greyed-out settings** have no effect with the current choices; pointing at one says why. For instance the
stimulation frames when *Baseline only* is ticked, or the screening settings when *Screen for hits* is off.

**Folding.** Click the title of a card to fold it; *Fold all* folds all cards. FAST-HIPPOS remembers which cards are
folded, and also the light or dark look (◐).

## The experiment

Everything you analyze belongs to an experiment: a folder with one folder per image, and an overview that compares
them. The bar *Experiment folder* at the top of the Analysis settings page shows the open experiment:

- the **menu** lists your recent experiments, and switches between them; **✕** takes the open experiment off the list
  (its folder and results stay; *Open…* brings it back);
- **New…** starts one in an empty folder, **Open…** opens an existing one, **Show folder** shows it in the file explorer;
- **🔒 Lock…** locks a finished experiment; see below.

**Just one or a few images?** You do not have to create anything first. Click **Add images…**; with no experiment
open, the window proposes a folder *FAST-HIPPOS* next to the images. Press *Use this folder* and **▶ Run analysis**. Screening is
off by default. With a single image, its dashboard opens when the analysis is done.

An experiment remembers its images, also those not analyzed yet, so the Series table is complete when you open it
again. Experiments made with an earlier version open as they are. What to put in one experiment, and how to add
older results: see [Organising experiments](experiments.md).

### Locking a finished experiment { #locking }

When an experiment is finished, **🔒 Lock…** makes it read-only. Type your name: the microscope computer often has
one shared account, so the name is not taken from the login. The bar then shows who locked it and when. A locked
experiment can be opened, and its dashboards and overview viewed and exported, but nothing changes its results: *Run
analysis*, the re-analyze buttons, labels, changes to the Series table and *Save to results* in the dashboards are off.
(The lock is a file `fast_hippos_lock.json` in the experiment folder.)

- **Unlock…** shows who locked it, and unlocks it after you confirm.
- **Save as a copy…** copies the experiment to a new, empty folder, not locked, and opens the copy: to try other
  settings without touching the finished results.

## The cards

### Input data

The series to analyze and where the results go. A **series** is one time-lapse: a `.tif`, one series of a `.lif`, one
scene of a `.czi`, or a stitched tile folder. Every series is analyzed in a run of its own, with the settings of the
window, and gets its own folder, hit list and `.rgn` files in the experiment folder. With one series you have an
experiment of one series.

- **Add images…**: time-lapse `.tif` files (ImageJ hyperstacks), OME-TIFF, Leica `.lif` or Zeiss `.czi` files (see
  [Image formats](formats.md)). Every series or scene of a file gets a row of its own, with a tick box:
  untick the ones you want to leave out. *select all*, *unselect all* and *select all new* (only the series without
  results) above the table tick or untick them all at once.
- **Add tile folder…**: a folder of tiles exported from LAS X, which FAST-HIPPOS stitches by their stage positions into
  one image; see [Back to the microscope](microscope.md#tile-scans).
- **The Series table** has one row for every series of the experiment: a **tick box**, its name (also the name of its
  folder), what was read from the file (size, frames, channels, pixel size, frame interval, stage positions), an
  optional **label**, e.g. the condition, its **status** (*new*, *✓ analyzed*, *⚠ other settings*, *run again*)
  and its hits. **Open** shows its dashboard. Clicking an analyzed row makes it the **current series**, which *Re-analyze
  this series* redoes.
- New images are ticked; analyzed images are not. Tick an analyzed image to analyze it again, which replaces its
  results. **▶ Run analysis** first says which series are new and which are analyzed again (their results are
  replaced), then analyzes the ticked rows one after the other and updates the overview, so when you add one new
  series and run, only that series is analyzed. A label can be changed at any time, also of an
  analyzed image, without analyzing it again. **✕** removes an image that has no results from the experiment; *remove unticked new* removes all unticked series without results at once, e.g. the series of another experiment in the same `.lif`.
- **FLIM readouts**: for a `.lif` with a LAS X fit, one row per FLIM channel, e.g. cAMP and calcium, measured in the
  same cells; the lifetimes are read from the file. The readouts share the stimulation and calibration frames, unless a
  frame is filled in here. See [Several FLIM readouts](formats.md#flim-readouts).
- **Data type**: what the pixel values mean, and so how the value per cell is computed: two-component TCSPC fits
  (with τ₁ and τ₂ side by side), Fast FLIM, TauContrast, frequency-domain FLIM, ratio imaging, or intensity only.
  Types that do not fit the series in the list (e.g. ratio imaging with one channel) are greyed out, with the reason.
- **Additional channel**: optionally a channel whose intensity is measured per cell, e.g. a transfection marker.
  The cells can then be split into positive and negative cells.
- A last frame that is incomplete, because the acquisition was stopped while it was being scanned, is left out by
  itself: its bottom lines are empty. The log says so. The advanced setting *Always remove the last frame* leaves out
  the last frame of every series.

### Cell segmentation

How the cells are found, in a projection of the time-lapse:

- **Cellpose** with a model: `cyto3` or `nuclei` (Cellpose 3), `cpsam` (Cellpose 4, Cellpose-SAM), or a model of your
  own. A button under the model shows the Cellpose version and whether the GPU is used, or what is wrong; it opens
  [Preferences → Cellpose on this computer](preferences.md#cellpose-on-this-computer).
- **Existing label image**: a segmentation made elsewhere, e.g. in Fiji, with one number per cell.
- **Threshold + watershed**: a classical segmentation, without Cellpose. It uses an automatic (Otsu) threshold on
  the projection and the *Cell diameter* to split touching cells (0 = 20 px). Dim cells next to bright ones can be
  missed: then set *Gamma before segmentation* (advanced) to e.g. 0.5.

*Cell diameter* 0 lets Cellpose estimate it. The advanced settings remove small objects (*Minimum cell diameter*, in
µm: objects with a smaller area than a circle of this diameter), filter on circularity and intensity, and choose which
frames are projected. With several FLIM readouts, *Find cells in* chooses between all readouts together (the
default) and one readout; *Segmentation channel* uses another channel instead, e.g. the additional channel or a
nuclear stain. Settings files of before version 0.1.0b9 gave the smallest cell as an area in pixels; such a
file shows and uses *Minimum cell area (px, older settings)* as well.

Which Cellpose installation is used, and whether it runs on the graphics card, is a setting of the computer: see
[Preferences → Cellpose on this computer](preferences.md#cellpose-on-this-computer).

### Stimulation and calibration

When the stimulus and the calibration happened. Leave the frames empty and FAST-HIPPOS detects them in the average
trace of all cells; or fill in the first frame with the stimulus (counting from 0). When you set only one of them,
the other is still detected (the calibration after the stimulation, or the stimulation before the calibration).
A detected stimulation frame is the frame where the rise starts: when a response builds up over a few frames, the
frame is moved back to the first of them, so that the baseline holds no part of the rise.

- **No calibration**: for experiments without a calibration, e.g. a transient response. Only the stimulation is
  looked for (or set), and the response lasts until the end of the movie. Without it, the decay of a transient can
  be taken for a calibration.
- **Baseline only**: for movies without stimulation. When no stimulation is found in a movie, it is analysed as
  baseline only as well (the log says so, and the overview flags it).

Below the frames, the card lists the images that have [settings of their own](own-settings.md), for instance another
stimulation frame.

### Screening

Tick **Screen for hits** and add the hit criteria: a cell value, *<* or *>*, and a threshold. Several criteria can be
required together (AND), or be alternatives of which one is enough (OR). The thresholds are easiest to set in the
dashboard, after the analysis; see [Choosing the hits](choosing-hits.md). *Classify cells on the additional channel*
splits the cells on the marker intensity. Without screening there are no hits anywhere: the dashboards show no hit
counter or hit colours, and the overviews no hit columns, maps or exports.

The advanced settings hold the response window, the quality gates, the sorting of the hit list, and everything about
stage positions and `.rgn` files.

### Display and output

The colour scale of the lifetime images, the size of the dashboards, and which files are saved. The defaults suit
most runs, and colours and ranges can also be changed in the dashboard.

## The Run card

<figure markdown>
![The Run card](../images/gui_run.png){ .shot width="560" }
</figure>

**Checks.** The top of the card checks the settings against the images, all the time. Red problems would stop the
analysis and disable *Run analysis*: no images, frames beyond the end of the movie, a calibration before the
stimulation, Cellpose not found. Orange warnings point out surprises: images without stage positions get no `.rgn`
files, an image already has results (it will be replaced), Cellpose will run without GPU.

**▶ Run analysis** analyzes the ticked series, one after the other: segmentation, traces, stimulation detection,
screening, dashboards; then it updates the experiment overview. It first says which series are new and which are
analyzed again (their results are replaced).

**↻ Re-analyze this series** redoes only the part after the segmentation and the traces (stimulation detection,
screening, hit lists, `.rgn` files, dashboards) for the current series (marked in the Series table),
with the current settings. It takes seconds instead of minutes. (Up to version 0.1.0b9 it was called *Re-apply*.) Use it after changing screening settings. Settings
that only a new analysis uses (the segmentation, the input) are not used by a re-analysis: when such a setting differs
from that of the series, the question before the re-analysis names it.

**■ Stop** stops a running analysis; the results of the previous run are then kept.

The card also warns when some images of the [experiment](screen.md) were analyzed with other settings than those
in the window. **↻ Re-analyze all series** uses the settings of the window for every series of the experiment.
[Own settings of single images](own-settings.md) are kept only for the images of the experiment and for the
current image.

The **log** shows the progress. When the analysis is done, the buttons below it open the *Dashboard* of the image(s)
(*Dashboard: <image>*), the folder of the image (*Open its folder*) and the *Experiment overview*, all in the
window (as the top bar does) or in the file explorer.

## Settings files

FAST-HIPPOS remembers the settings of the window (after every change, and the settings applied from a
dashboard), and starts with them next time. Every run also saves its settings in the
folder of the series (`fast_hippos_settings.toml`). The line **Analysis settings** at the top of that page has
three buttons: **Open settings file…** loads such a file, **Save settings file…** saves the current settings, and
**Defaults** goes back to the
default settings (the images and the experiment folder stay). Next to them it says where the settings came from. The
[Preferences](preferences.md) are not part of a settings file: they stay as they are when you open a file or go back
to the defaults. Settings files can also be used on the [command line](../reference/command-line.md).

## Updates

**Check for updates now**, on the [Preferences](preferences.md#updates) page, shows whether a newer version is
available, what is new in it, and installs it. FAST-HIPPOS also checks once a day by itself and then shows a bar at
the top. See [Installation → Updates](../start/install.md#updates).

## Quitting

**Quit** stops FAST-HIPPOS, and a running analysis, after asking. Closing the window also stops FAST-HIPPOS, about a
minute later (a reload of the window, ++f5++, comes back in time). A running analysis is never stopped that way: it
finishes and writes its results first.
