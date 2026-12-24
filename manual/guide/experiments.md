# Organising experiments

Everything FAST-HIPPOS analyzes goes into an **experiment**: a folder with one folder per series, and an
[overview](overview.md) that compares the series. How you divide your work over experiments decides what can be
compared with what. This page gives a few rules of thumb.

## What belongs in one experiment

An experiment holds the series that you want to **compare with each other**: in one table, in one plot, with the same
settings. For example:

- one screen: all plates or dishes of it, also when they are imaged on different days;
- one comparison of conditions (a dose series, knock-out and wild type, with and without a drug), with the condition
  as the **label** of each series;
- one test of a new sensor or stimulus, with its repeats.

Make a **new experiment** when the series do not belong in one comparison: another question, another sensor or
stimulation protocol that needs other settings, or a test that you do not want between the real data. An experiment
does not have to be large: one series is an experiment of one series.

A few practical points:

- Choose an experiment folder whose name says what it is (`2026-12 ADRB2 screen`), on a disk with enough space: the
  dashboards hold the images.
- Give the series names and labels that you will still understand later: the name becomes its folder, the label shows
  in the overview and the Excel export. The label can be changed at any time, also after the analysis.
- The raw data can stay where it is: the experiment remembers where each series came from. Only *analyzing again*
  and the TIFFs of the [Export page](export.md) read the raw data again; viewing, *Re-analyze* and the
  workbook need only the experiment folder.

## The same settings for all series { #same-settings }

The overview compares values of different series. That is only fair when they were analyzed with the same
settings: another baseline window, another segmentation or another smoothing changes the values. The window therefore
compares the settings of every analyzed series with those on the page:

- **⚠ other settings** in the Series table: this series was analyzed with settings that differ from those in the
  window. Pointing at it lists them.
- The Run card warns when some series of the experiment were analyzed with other settings, and the overview of the
  experiment says so too ([Are the images comparable?](screen.md#are-the-samples-comparable)).

What to do depends on the setting:

- a **stimulation, screening or display setting** (the frames, the hit criteria, the smoothing): **↻ Re-analyze all
  series** applies these settings of the window to every series, in seconds per series, from the saved results;
- a setting of the **analysis itself** (segmentation, data type, corrections): tick the series and **▶ Run
  analysis** again; this reads the raw data again.

A deliberate difference, e.g. other stimulation frames for one series because the drug was added later, belongs in
the [own settings of that series](own-settings.md): those are not counted as other settings.

Settings that do not change the values, such as where the results go, the `.rgn` options and the display, are not
compared.

## Adding older data { #adding-older-data }

Series that were analyzed before, in another experiment folder or with an earlier version of FAST-HIPPOS, can be
added in two ways:

- **Analyze them again in this experiment** (recommended): *Add images…* with the raw data, and **▶ Run analysis**.
  They then have exactly the settings of the experiment, and the newest analysis.
- **Copy their result folders** into the experiment folder. A folder that holds a complete run (with its
  `settings_used.json` and `index.html`) is a series of the experiment: it appears in the Series table and in the
  overview at the next run or re-analysis, without analyzing it again. Results of earlier versions keep working. When they
  were made with other settings, they show *⚠ other settings*; re-analyze them or run the analysis again, as above.

To take a series out of an experiment, move its folder out of the experiment folder (or, before it is analyzed,
remove its row with **✕**).

## When it is finished { #when-it-is-finished }

**🔒 Lock…** makes a finished experiment read-only, so that nobody changes its results by accident; it can still be
viewed and exported. To try other settings on finished data, use **Save as a copy…**: the copy is a new experiment,
not locked. See [Locking a finished experiment](window.md#locking).

For a paper or a colleague, the [Export page](export.md) makes an Excel workbook of the cells, hits and traces of the
experiment, and the dashboards and overviews save their plots as figures and the time-lapse as a movie. The experiment
folder itself can also be shared: the overviews and dashboards open in any browser.
