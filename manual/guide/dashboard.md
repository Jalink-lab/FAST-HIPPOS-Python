# The dashboard

Every image gets a dashboard: one page with the image, the traces of all cells, their values and the screening, all
linked. It is a single file, `dashboard.html` in the folder of the image inside the experiment folder (its frames are files
of their own next to it, in `frames/`). In the FAST-HIPPOS window, **Dashboard** in the top bar opens it (its menu chooses
the image). It needs no internet, no server and no FAST-HIPPOS: open it in any browser, or send the folder of the
image (with `frames/` and `tiles/`) to a colleague.

[See it: the dashboard of the example :material-arrow-right:](../start/demo.md){ .md-button }

<figure markdown>
![The dashboard](../images/dashboard_views.png){ .shot }
</figure>

## The top bar

The name of the image, the number of cells and frames, the stimulation and calibration frames (*auto* = detected,
*set* = from the settings, *this image* = [set for this image only](own-settings.md)) and the number of hits (not when
screening is off). Below it: the lookup table (colour scales, and single colours from black to red, green, blue,
cyan, magenta or yellow, for an [overlay](#image)) and the lifetime range of the images, which cells are shown, and how
to select (box or lasso). **↻ Save to results** saves the timing, the screening settings and the excluded cells to the
results; it is filled, with the number of *unsaved changes*, when there is something to save. Hover over it for the list
of changes, or click *unsaved changes*; **↺** behind a change takes only
that one back, **↺ Undo changes** all of them (see
[Save to results](choosing-hits.md#save-to-results)). *Files ▾* lists the files of the image and its run: tables, `.rgn`
files, plots and the log. *⌨ Keys* lists all keyboard shortcuts (see [Keys](#keys)). *↑ Overview* goes to the
overview of the experiment, *▦ Grid* shows or hides the grid lines of the plots (in all dashboards and overviews),
◐ switches between light and dark.

An image with two [FLIM readouts](formats.md#flim-readouts) has *Readout* in the top bar, with the names of both
(*cAMP | Calcium*); the one of this page is marked. A click on the other one (or ++r++) switches to the dashboard of
that readout with the same frame, zoom and selected cells, and with the changes in the [Screening pane](choosing-hits.md) that you did not apply yet. A second channel in the image stays: what was the second channel (the other readout) is then
the first, each with its own colours, range and brightness, so that the image shows the same. The names are those of
the FLIM readouts table in the window. Both dashboards show the same cells and hits.

The time-lapse is played with the **T** slider under the image (see [Image](#image)).

## Everything is linked

**Hover** over a cell in the image, a trace, a kymograph column, a point in the scatter plot or a row in the table:
the cell is highlighted (yellow, or orange in the light theme) everywhere, and the *Cell* card shows it in detail.

**Select** cells by clicking; ++ctrl++ + click adds or removes a cell. ++shift++ + drag selects a box or a free-hand
lasso in the image, the traces and the scatter plot (*Select* in the top bar chooses which), a range of columns in
the kymograph, or a range of lifetimes in the distribution; with ++ctrl++ the cells are added to the selection. The
selection is outlined in all views, and with two or more cells selected the other traces turn dim grey. The box or
lasso drawn in the image or the traces stays as a dashed line until the selection changes. ++esc++ clears it.

In the traces, every trace that passes through the box or lasso, also partly, is selected: for instance all cells
that are still high after the calibration, or the outliers in the first frames.

## The panels

### Screening

The pane at the bottom of the page shows how the hits are chosen, and lets you change it: the quality gates, the
classification on the additional channel, the hit criteria and the output. The timing, which the hits depend on as
well, has a panel of its own, next to the table of cells (see [Timing](#timing)). Every change takes effect at once in all
views. The **screen for hits** switch in the title bar of the pane turns the screening on or off. Off means no hits:
no hit counter, no hit colours, and the hit exports are disabled; the cells, traces and values are all still there.
Switching it on tries the criteria that are set. *↻ Save to results* then saves the screening as on. This has its own page: [Choosing the hits](choosing-hits.md). The pane starts folded: open it with ▸ (switching
the screening on also opens it).

### Image

<figure markdown>
![The image panel](../images/dash_image.png){ .shot width="600" }
</figure>

The lifetime image of the current frame: colour shows the lifetime, brightness the intensity. The image area is
square, so that a square image fills it; the Traces panel next to it is as tall. *Outlines* (below the image) shows
the outlines of all cells, of the hits, or of the selection only; untick it (or press ++o++) to see the image without
any outlines.

- The **T** slider under the image goes through the frames (or ++left++ / ++right++); ▶ (++space++) plays the
  time-lapse, at 2, 5, 10 or 20 frames per second (the selector on the right). Playing waits for every frame to be
  loaded (the image then says *buffering…*) instead of showing half-loaded frames.
- ++ctrl++ + scroll zooms, dragging pans, double-click zooms in on a cell, ++f++ (or *Fit*) shows the whole image;
  zooming out stops there. *Zoom to selection* (++z++) zooms to the selected cells, or to the hits.
- The percentage above the image is the current zoom; *1:1* (++1++) shows the image at 100 %, one image pixel per
  screen pixel. When zoomed in, a small frame at the top left shows where you are in the image.
- *Lifetime spatial smoothing* (*Ratio spatial smoothing* for ratio images) averages the colours over 3 × 3
  pixels (or 5 × 5, 7 × 7, or off), which makes them less noisy; the brightness stays sharp. Over time the image is
  smoothed as the traces are (*Time smoothing* under the traces, while they show the smoothed values); the image
  then says so at the bottom right. Neither changes the values of the cells. For
  intensity images the spatial smoothing is greyed out: their colours are the intensity itself. The window sets how both start
  (*Display and output → Advanced settings → Smoothing*).
- *Cells* chooses what the cells show:
    - **lifetime image** (the start): the lifetime in the colours of the *LUT*, as described above;
    - **none: intensity only**: the intensity in grey, without any lifetime colours, to see the raw data;
    - **labels: a colour per cell**: every cell its own colour over the grey intensity, to check the segmentation;
    - a value of the cells, for instance their response, so that you see where the responders are.

    *Intensity* plays the intensity as a movie, or shows its projection.
- *Show* (++a++ goes through the choices) shows a second channel next to the lifetime: the additional channel, or
  the lifetime of the other [FLIM readout](formats.md#flim-readouts) of the image. The choices are the lifetime, the
  second channel, **overlay** and **side by side**:
    - **overlay** adds both channels in one image. It works best with single colours: choose for instance *green* as
      the *LUT* in the top bar and *magenta* as *Colour 2*, so that places where both are bright show white.
    - **side by side** shows each channel in its own half, with the same view: zooming, panning, outlines and the
      selection go together, and a crosshair in the other half shows the point under the mouse. The image panel is
      then 1.5 times as wide as it is high, and the Traces panel next to it narrower.
    - Under the image, *Channel 2* chooses the second channel (when there are both), *Colour 2* its colours,
      *Range 2* the lifetime range of the other readout, and *Brightness 2* its brightness.
    - In a single colour, a lifetime goes from black (the minimum) to the full colour (the maximum), times the
      intensity, as with the other lookup tables.
    - The lifetime of the other readout is there for images analyzed or re-analyzed with version 0.1.0b8 or later.
- *route* shows the visiting order of the hits in the `.rgn` files.
- ⤢ (++shift+f++) shows the image full-screen.

Large images (longer than 1024 pixels) are shown as an overview; zooming in loads the full resolution for the visible
part.

### Traces

<figure markdown>
![The traces panel](../images/dash_traces.png){ .shot width="600" }
</figure>

The lifetime over time, next to the image. *View* chooses how: every cell its own line (**lines**, ++l++, the start),
the median of each group with bands that hold 50 % and 80 % of the cells (**bands**, ++b++), or a density map
(**density**, ++d++). *Color* (++c++ goes through the choices) chooses which traces are drawn, and how:

- **all cells** (the start): every cell its own colour;
- **hits and non-hits**: the hits pink and the other cells grey (in the bands view: a band for each);
- **hits only** or **non-hits only**: only that group.

The choices with hits are greyed out when screening is off. The text next to the title names the bands of the
bands view. The coloured backgrounds mark the baseline (blue), the response (orange) and the calibration (green);
untick **timing colours** for a plain background, also in the saved figure.

- **lines**: with many cells the lines are thin and partly transparent, so that the bundle stays readable and the
  page stays fast.
- **density**: for every frame a histogram of the cells over the lifetime axis, in the colours of the *LUT* of the
  top bar; each frame is scaled to its own fullest bin, so that it shows the shape of the distribution at that time.
  *Bins* sets the number of lifetime bins (25, 50 or 100): fewer bins give a smoother picture. With *Color: hits and
  non-hits* the hits are drawn on top in pink: as lines when there are at most 50, otherwise as the outlines of their 50 %
  (solid) and 80 % (dashed) range.
- Selected cells are drawn as the view draws the cells: as lines in the lines and density views (the other traces
  then turn dim grey), as a band of their own in the bands view.

- The vertical line is the current frame: drag it (or press beside the traces and drag) to go through the time-lapse.
  Clicking a trace selects its cell; ++shift++ + drag selects all traces in a box or lasso (see
  [Everything is linked](#everything-is-linked)).
- **Time smoothing** averages the traces over ± this number of frames, for noisy data; *Show* (++s++) switches
  between the raw and the smoothed traces. The smoothing is also used for the values of the cells, and so for the hits,
  and for the image (see [Image](#image)).
- **not across S and C** (on by default) smooths the baseline, the response and the calibration each on their own,
  so that the steps at the stimulation and the calibration stay sharp. A step often takes two or three frames: those
  frames are found from the median of all cells (until it has made 95 % of the step) and are not smoothed at all.
  Untick it for a plain moving mean over all frames.
- ⤢ (++shift+t++) shows the traces full-screen.

### Timing

The time line of the experiment, next to the table of cells: the median of all cells, with the baseline, the response
and the calibration. Drag the *S* (stimulation) and *C* (calibration) markers to change those frames, or click to go
to a frame. The fields under it set the frames and the response window; every change takes effect
at once in all views and in the hits. See [Choosing the hits → Timing](choosing-hits.md#timing).

### Kymograph

<figure markdown>
![The kymograph](../images/dash_kymograph.png){ .shot width="600" }
</figure>

All cells side by side, time running down, colour = lifetime. *sort on* orders the cells, for instance on their mean
response, lowest first: the weak responders are then on the left. The pink ticks at the top mark the hits.

### Distribution and Scatter

<div class="grid" markdown>

![The distribution](../images/dash_distribution.png){ .shot }

![The scatter plot](../images/dash_scatter.png){ .shot }

</div>

The **distribution** of the lifetimes in the current frame, with the hits and the selection outlined. *log*
makes the count axis logarithmic, so that a few cells in a tail stay visible next to a high peak, for instance the
low responders of a screen. ++shift++ + drag selects the cells in a range of lifetimes (in the current frame), for
instance that tail. The **scatter plot** shows
any two values against each other, optionally on log axes, with the cells that are positive for the additional
channel outlined. A lasso in the scatter plot (++shift++ + drag) selects a population, for instance all cells with
a low baseline and a high response. **✎ Gate** draws such a region as a hit criterion instead, which then works for
every image: see [Gates](choosing-hits.md#gates).

### Cell

<figure markdown>
![The cell card](../images/dash_cell.png){ .shot }
</figure>

The cell under the mouse, or the last cell clicked: a crop that plays along with the time-lapse, its trace (in
colour) against the average of all cells (grey), its baseline (dotted), and for every quality gate and criterion its
value and whether it passes (✓). This is the place to see *why* a cell is, or is not, a hit.

### Cells

<figure markdown>
![The table of cells](../images/dash_cells.png){ .shot }
</figure>

All cells with all their values, by their names (hover a header for its meaning and its column in `cells.tsv`; all of them are listed in [Cell values](../reference/metrics.md)). Click a column header to sort. *Rows* shows all cells, the hits, the selection or
the valid cells. *Select hits* (++h++) selects the hits.

**Exclude** takes the selected cells out, for instance cells that died, moved out of the image or were badly
segmented: they disappear from all plots, tables and outlines, and are not hits. The button **… excluded**, which
appears then, lists them (also *Rows: excluded*) and outlines them in orange in the image; **Include** takes the selected
ones back. **↺ Reset excluded**, next to that button, takes all of them back, also those saved earlier. *↻ Save to results* (in the
top bar) keeps them: they are written to `excluded_cells.tsv` in the folder of the image, and a re-analysis of the
image keeps them out (see [The output folder](output-folder.md)).

## Exports

**⤓** in the title bar of a plot (the image, the traces, the kymograph, the distribution, the scatter plot, the timing)
saves it as a figure, PNG or SVG; **🎞** in the title bar of the image saves the time-lapse as a movie: the image, the
traces growing over time, or both side by side. See [Export → Figures and movies](export.md#figures-and-movies).

| Button | Gives |
|---|---|
| *Rows → TSV* | the table as shown (a tab-separated text file; opens in Excel) |
| *Selection → .rgn* | the stage positions of the selected cells, for LAS X |
| *Hits → .rgn*, *Hits → TSV* (Screening pane) | the current hits (disabled when screening is off) |
| *Settings → TOML* (Screening pane) | the screening settings, as a settings file |
| *Files ▾* (top bar) | the tables, `.rgn` files, plots and log that the run wrote for this image |
| ⤓ on a plot, 🎞 on the image | a figure (PNG or SVG), a movie (MP4, GIF or TIFF stack) |

## The dashboard remembers

Each dashboard remembers its display settings: colours, ranges, plot choices, scatter axes. After a reload, for
instance when new results arrive after *↻ Save to results*, it also keeps the frame, zoom and selection.

A dashboard holds the code of the version of FAST-HIPPOS that made it. When the FAST-HIPPOS window opens a dashboard
made by another version (or by an earlier state of a development version), a note at the top says so: re-analyze the image (*↻ Re-analyze this series* in the window) to see
it as the current version makes it.

## Keys

The keys work wherever you clicked last, except while typing in a text or number field. Each control shows its key
(a small key next to it), and *⌨ Keys* in the top bar lists them all.

| Key | |
|---|---|
| ++space++ | play / pause the time-lapse (waits for each frame to load) |
| ++arrow-left++ ++arrow-right++ | previous / next frame |
| ++ctrl++ + scroll | previous / next frame, over the traces, the distribution, the trace in the cell panel and the time slider (over the image and the kymograph it zooms) |
| ++home++ ++end++ | first / last frame |
| ++f++ | fit the image |
| ++1++ | show the image at 100 % |
| ++z++ | zoom to the selection (or the hits) |
| ++o++ | show or hide the cell outlines |
| ++a++ | image: lifetime, second channel, overlay or side by side |
| ++shift+f++ | image full screen |
| ++r++ | switch to the other FLIM readout (same frame, zoom and selection) |
| ++l++ ++b++ ++d++ | traces: lines, bands, density |
| ++c++ | traces, the next choice of *Color*: all cells, hits and non-hits, hits only, non-hits only |
| ++s++ | traces: raw or smoothed (with time smoothing on) |
| ++shift+t++ | traces full screen |
| ++h++ | select the hits |
| ++esc++ | clear the selection |
| ++question++ or ++f1++ | the manual, at the part about the panel under the mouse (also: the **?** behind a panel title, *? Help* in the top bar) |
