# Choosing the hits

You rarely know the right threshold before you have seen the data. That is why the whole screening can be changed in
the dashboard, after the analysis: you drag a threshold and see at once which cells become hits, in the image, the
traces and the table. When the hits look right, you apply the settings, which also makes new `.rgn` files of the image.

<figure markdown>
![The Screening pane](../images/dash_screening.png){ .shot }
<figcaption>The Screening pane of a dashboard. The bars at the top count the cells, the valid cells and the
hits.</figcaption>
</figure>

Hits are chosen per image: the criteria, the sorting and the `.rgn` files belong to the image of the dashboard
(use *Re-analyze all series* in the window to give all images the same criteria; see
[A screen of many images](screen.md#are-the-samples-comparable)).

The **screen for hits** switch in the title bar of the pane turns all of this on or off. Off means no hits anywhere:
the dashboard has no hit counter, hit colours or hit exports, and the overviews show no hits for the image. Switching
it on tries the criteria that are set; *↻ Save to results* then saves the screening as on.

A cell is a hit when it

1. passes the **quality gates** (it is *valid*), and
2. meets the **hit criteria**.

Before that, the **timing** decides which frames are the baseline, the response and the calibration, and so the
values of every cell. It has its own panel, *Timing*, above the Screening pane, and is there also when the
screening is off.

Cells can also be **excluded by hand**, in the table of cells (see [Excluded cells](#excluded-cells)).

## Timing

<figure markdown>
![Timing](../images/dash_timing.png){ .shot width="480" }
</figure>

The plot of the *Timing* panel shows the median trace of all cells, with the baseline (blue), the response (orange)
and the calibration (green). A dotted line marks the current frame; a click goes to a frame.

- **Stimulation and calibration.** Drag the *S* and *C* markers, or type the frames. Frames count from 0 and mark the
  *first* frame with the stimulus. After a change, *reset* goes back to the frames
  of the analysis. *baseline only* is for
  movies without stimulation. An empty *cal* means: no calibration (for experiments without one). The
  [FLIM readouts](formats.md#flim-readouts) of an image share the frames; tick *only for …* to change them for the readout
  of this dashboard only.
- **margin**: frames left out before each transition, so that a stimulus halfway through a frame doesn't count as
  baseline.
- **response window**: the frames whose average is the *Mean response* and *Mean during
  response*. *full* uses the whole response (in the window and in settings files: an empty *Response
  window*); *frames* uses a number of frames, counted *after S* (the early response) or *before C* (the late
  response), with an optional gap between them and the stimulation or the calibration.

The values of the cells, and so the hits, are computed from the traces with the *Time smoothing* that is set under the
traces (see [the dashboard](dashboard.md#traces)).

## Excluded cells { #excluded-cells }

Some cells are clearly wrong, but pass the gates: a cell that dies halfway, floats out of the image, or two cells
found as one. Select them (in the image, the traces or the table) and click **Exclude** above the table of cells.
They disappear from all plots, tables, histograms and outlines, and are never a hit. They
do not count in the population baseline either (the gate *|baseline − population|* and the *peak response vs
population*). Only their pixels stay visible in the image.

Nothing is lost: the button **… excluded** above the table, which appears then, lists the excluded cells and outlines
them in orange in the image. Click one to see its trace. **Include** takes the selected ones back and
*← Back to the cells* closes the list. **↺ Reset excluded** takes all of them back at once, also those that were saved
earlier; click *↻ Save to results* afterwards to change the results too.

*↻ Save to results* writes the excluded cells to `excluded_cells.tsv` in the folder of the image (with several
[FLIM readouts](formats.md#flim-readouts), for all readouts of the image), and `cells.tsv` gets a column `excluded`.
A re-analysis of the image keeps them out. A new analysis of the image finds the cells again, with new numbers: the
file is then moved aside with the other results of the earlier run.

## Quality gates

<figure markdown>
![Quality gates](../images/dash_gates.png){ .shot width="420" }
</figure>

Gates remove cells whose traces cannot be trusted; every hit must pass them. Each gate shows the histogram of its
value over all cells, with draggable limits, and how many cells fail.

The gates are in the unit of the measured value: ns for lifetimes, ratio units for ratio imaging, intensity for
intensity data. Their default values (0.5–1 ns and 0.2 ns) are meant for lifetimes; for ratio and intensity data the
gates start switched off. Switch them on in the dashboard: they then start with a range that all cells pass, which
you narrow on the histogram. When hardly any cells pass the gates, the log warns about it.

- **calibration − baseline**: how much the cell responds to the calibration. A cell that doesn't respond to the
  maximal stimulus probably has no working sensor, or isn't a healthy cell.
- **|baseline − population|**: how far the baseline of the cell is from that of all cells. Very different baselines
  often mean a segmentation error or a dead cell.

A gate can be switched off with its tick box.

An image with several [FLIM readouts](formats.md#flim-readouts) has gates for each of them, and a hit passes all. They start
as the gates set in the window, except that the calibration gate is off for a readout that does not respond to the
calibration while another one does. The gates that you change here only count for the readout of this dashboard; *use
the shared gates* goes back.

## Additional channel

With an additional channel (for instance a marker of transfection, or of one cell line in a mixed population), the
cells are split in two classes on its intensity. Drag the threshold, or click *Otsu* to let the histogram decide. The
class (*ch+* or *ch−*) is shown per cell, and can be used in criteria and in the scatter plot.

Fluorescence intensities are about log-normally distributed, so the threshold is found on the logarithm of the
intensity: Otsu's method (also the automatic threshold of the analysis) works on log10 of the intensities, and the
histogram has a logarithmic axis (*log*, on by default), where the two classes show as two peaks. The threshold itself
is an intensity, as in the table.

## Hit criteria

<figure markdown>
![A hit criterion](../images/dash_criteria.png){ .shot }
</figure>

Each criterion is a cell value, *<*, *>* or *between* (↔), and a threshold. The histogram shows the value over all
cells, with the passing cells in pink, and *… pass* counts them. Drag the black marker to change the threshold.

- **+ criterion** adds a criterion. Hover over a value in the list for its meaning, or see
  [Cell values](../reference/metrics.md) (which also gives the names of the columns in the files). Besides the values
  of the response, the list has the measures of the cell from the segmentation: *Mean intensity*, *Area (µm²)* and
  *Circularity*. With several [FLIM readouts](formats.md#flim-readouts), the list has the values of each of them, with
  the name of the readout: *Calcium · Peak response*.
- **AND / OR**: click the label of a criterion to switch. **AND** criteria are all required; of the **OR** criteria at
  least one must pass. For example *AND baseline < 2.4*, *OR response < 0.5*, *OR rise time > 5* gives cells with a
  low baseline that either respond weakly or slowly. (The rise time is only meaningful for cells that respond:
  combine it with an AND criterion on the response.)
- **×** removes a criterion.
- **Rise time**, below the criteria, is the fraction of the maximal response that a cell has to reach for its *Rise time
  (frames)*: 75 % unless you change it.

!!! example "In the example"
    The [example screen](../start/first-analysis.md#what-the-experiment-is-about) looks for ADRB2 knock-out cells
    among wild-type cells: cells that hardly respond to isoproterenol. Wild-type cells saturate the sensor at about
    3.25 ns, so the criteria are *Peak during response* **<** 3.1 (the lifetime stays low) **AND**
    *Baseline* **between** 2.0 and 2.7 (a normal baseline). The gate *calibration − baseline* (0.5–1.2 ns) makes sure that
    every hit still responds to the forskolin calibration; the *|baseline − population|* gate is off. The knock-out
    cells carry a marker (the additional channel), so here you can check the result: in the scatter plot of
    *Additional channel intensity* (log) against the lifetime during the response, 64 of the 75 hits are marker-positive.

### Gates

A **gate** is a criterion on two values at once: a region of the scatter plot. Cells whose two values lie inside it
pass (or, switched to *outside*, those outside it). It is the way to pick a population that no threshold on one value
separates, for instance cells with a high marker intensity *and* a low response, where the two groups lie diagonally.

1. In the scatter plot, choose two cell values for x and y, with *log* where the values span orders of magnitude.
   These can be the values of the response (as for the other criteria) and the measures of the cell from the
   segmentation: *Mean intensity*, *Area (µm²)* and *Circularity*. Not a value at a frame, nor a position.
2. Click **✎ Gate** and drag a box or a lasso around the cells (*Select* in the top bar chooses which, ++esc++
   cancels).
3. The gate appears in the plot and in the criteria list, as an **AND** criterion. Its cells turn pink.

In the criteria list a gate can be switched between AND and OR and between *inside* and *outside*, and removed (✕);
*show in scatter* sets the plot to its two values. To change its shape, remove it and draw a new one. A gate keeps the
axes it was drawn on: drawn on a log axis, its edges are straight on that log axis (and look curved on a linear one).

Unlike the hits chosen by hand, a gate is a setting, in the units of the two values: *↻ Save to results* uses it for this image,
the window takes it over for the next images, and *Re-analyze all series* uses it for every image of the experiment. In
the window (*Screening*) a gate is listed with the other criteria, where it can be switched or removed; it is drawn in
a dashboard.

**Hits chosen by hand.** You can also change the hits by hand. Select cells (click, Shift+drag a box or lasso in the
image or the scatter plot, or the table), then:

- *Add selection* adds them to the hits;
- *Remove selection* takes them out of the hits;
- *Use selection* makes them the hits (and only them);
- *Clear* removes all hits.

The first change starts from the hits of the criteria and switches *Hits from* to *selection*; switching back to
*criteria* gives the hits of the criteria again. The selection is cleared after each change, so that the new hits show
in pink (selected cells are drawn as the selection). *↻ Save to results* makes the hits chosen by hand those of the image (its hit
list and `.rgn` files), and its dashboard opens with them.

The hits chosen by hand are a list of cells of this image: they do not carry over to other images, and the window
does not use them for the images it analyzes next.

## Output

<figure markdown>
![Output](../images/dash_output.png){ .shot width="400" }
</figure>

- **sort hits by**: the order of the hits in the lists (e.g. strongest response first); by default the cell order.
- **.rgn chunks of**: the maximum number of positions per `.rgn` file. LAS X handles at most about 1000.
- **optimize path**: order the positions so that the microscope travels a short route. *Compute route* computes it
  for the current hits; *show in image* draws it.
- **Hits → .rgn**, **Hits → TSV**: save the current hits of this image (not when screening is off). **Settings → TOML**: save these settings.

## Save to results

What you change in a dashboard first only affects that dashboard: the top bar then says *unsaved changes*, and **↻ Save to
results** next to it is filled. Hover over it to see what changed (e.g. *Stimulation frame: 5 → 6*). To make the changes count, use that button, or *↻ Save as own timing* (under *Output* in the
Screening pane). These buttons are only there when the dashboard was opened from the FAST-HIPPOS window (with *Dashboard* in the
bar at the top, its menu, or via an overview), because FAST-HIPPOS itself does the work. In a [locked experiment](window.md#locking) they say so and save nothing.

**↻ Save to results** uses the timing, the screening settings and the excluded cells of the dashboard for this image. FAST-HIPPOS redoes the screening, the hit list and the
`.rgn` files with their route, the overview of the experiment and the dashboard. The segmentation and the traces are
kept, so it takes seconds. The FAST-HIPPOS window takes the settings over, so that the next images are analyzed with
them. Other images are not changed; to give them the same settings, use *Re-analyze all series* in the window.

**↻ Save as own timing** makes the timing set here (the stimulation and calibration frames and the response window)
this image's own, for instance when its stimulation was missed or started later. The settings of the window stay as
they are, and the own timing is kept when all images are re-analyzed. See
[Settings for single images](own-settings.md).

After applying, the dashboard reloads with the new results, and the FAST-HIPPOS window shows the new settings, so
that a later *Re-analyze this series* or *Run analysis* uses them too.

!!! tip "Changed your mind?"
    **↺ Undo changes**, next to *↻ Save to results*, brings back the saved results: the timing, the screening settings and
    the excluded cells. It is there when something changed, and first shows what it will undo. To take back a single
    change, hover over *↻ Save to results* and click **↺** behind it in the list.
