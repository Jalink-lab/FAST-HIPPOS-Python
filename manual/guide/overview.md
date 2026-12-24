# The overviews

The overview compares all analyzed images of the **experiment** ([A screen of many images](screen.md)). Did the cells
respond? Are there images with few cells, or without calibration? Where are the hits? It is `index.html` in the
experiment folder; in the FAST-HIPPOS window it is **Experiment overview** in the bar at the top. Like the dashboards it is a
single file that works in any browser. Images from different input folders are compared in the same overview.

Every image folder also holds an `index.html` with the overview of that image alone (and of the other images of its
run, for a run made on the command line with a settings file). It has the same panels.

[See it: the overview of the example :material-arrow-right:](../start/demo.md){ .md-button }

<figure markdown>
![The experiment overview](../images/overview.png){ .shot }
</figure>

The top bar shows the totals: images, cells, valid cells, hits, and when the
analysis was made and last re-analyzed. *Files ▾* holds the files of the experiment (such as the summary table);
*Export* downloads tables and `.rgn` files for the selected images. *? Help* opens the manual next to the page; the **?** behind a panel title opens
the part about that panel. *▦ Grid* shows or hides the grid lines of the plots (in all overviews and dashboards).
**⤓** in the title bar of *Response over time*, *Cells* and *Hit positions* saves the plot as a figure (PNG or SVG; see
[Export](export.md#figures-and-movies)).

## Images

<figure markdown>
![The images table](../images/ov_images.png){ .shot }
</figure>

One row per image: its name (as in the window), its label, the **Source** (the folder that the image was read from), a thumbnail, the number of cells and valid cells, the hits, the median baseline, the median
response of all valid cells and of the hits, the calibration response, the frames and frame interval, the
stimulation and calibration frames (*auto* = detected, *set* = from the settings, *image* =
[set for this image only](own-settings.md)), the fraction of cells positive for the additional channel, and the tiles
and area of the scan. Hover over a column header for its exact meaning; click it to sort.

The name of an image opens its dashboard. The hit columns are left out, and '–' is shown for the images that were
not screened.

**QC.** The dot in the *QC* column is green when nothing stands out, orange or red when something does. Hover over
it for the reason:

| Flag | Means |
|---|---|
| few cells | fewer than 20 cells, or fewer than a quarter of the median of the images |
| low valid fraction | less than 70 % of the cells pass the quality gates (below 40 %: red) |
| no stimulation / calibration | none found, while most images have one |
| stimulation offset | the stimulation is more than 3 frames from the usual frame |
| no calibration response | the cells hardly respond to the calibration |
| no stage positions | the hits of this image cannot be visited |
| no hits | |

These are warnings only: nothing is left out because of them.

**Selecting.** The panels below show the *selected* images, each in its own colour. Click a row to select only that
image, ++ctrl++ + click to add or remove one, ++shift++ + click for a range; *all* and *none* at the top right.

### Several FLIM readouts { #several-flim-readouts }

An image with several [FLIM readouts](formats.md#flim-readouts) has a row for each of them, with the name of the readout in
the *Readout* column. The rows of an image have the same number, cells and hits; the valid cells, the baseline,
the responses and the curves are those of the readout. *Hit %* counts the cells that are valid in every readout.

*Readout* in the top bar shows one readout, or *all* of them next to each other. The same images stay selected. What
belongs to the image counts once: the totals in the top bar, the maps and the list of the hits, and the exports of the
hits. The other exports have a column with the readout.

## Response over time

<figure markdown>
![Response over time](../images/ov_response.png){ .shot width="640" }
</figure>

The median trace of the valid cells of each selected image, with a band holding the middle half of the cells.
*align on stimulation* puts time 0 at the stimulation of every image, so that images with the stimulation at different
frames line up. *hits only* shows the hits instead of all cells. Click a name above the plot to hide or show its
curve.

## Cells

<figure markdown>
![Cells](../images/ov_cells.png){ .shot width="520" }
</figure>

One cell value compared between the images. *distribution* shows a histogram per image on a common axis, with the
median and middle half (box), the hits as pink ticks and the threshold of the hit criterion as a dashed line.
*scatter* plots two values against each other, with the hits ringed. *log* makes an axis logarithmic.

### Curve fits

In the scatter plot, *fit* draws a curve through the cells of each selected image (in the colour of the image) and
lists its parameters below the plot, each with its standard error, the coefficient of determination R² and the number
of cells n.

| Fit | Function |
|---|---|
| linear | y = a + b·x |
| exponential | y = a·e^(b·x) + c |
| logarithmic | y = a + b·ln(x); cells with x ≤ 0 are left out |
| sigmoid | y = bottom + (top − bottom) / (1 + e^((x50 − x) / slope)): x50 is the midpoint, a negative slope a falling curve |

- The fit uses the valid cells of the image (those that pass the quality gates), invalid cells are left out.
- It is an ordinary least-squares fit of y on x, also when an axis is logarithmic; the curve covers the x range of the
  cells.
- For a large image the page holds all hits and a sample of the other cells. These then count for the cells that were
  left out (weights), so that the fit is that of all valid cells and is not pulled towards the hits (marked * in the
  table).
- A large standard error, for example of a sigmoid whose midpoint lies outside the cells, means that the data do not
  determine that parameter: choose a simpler function.

*Export → Curve fits → TSV* saves the table.

## Hit positions

<figure markdown>
![Hit positions](../images/ov_maps.png){ .shot }
</figure>

A map per image with its hits at their stage positions (in mm), the tiles of the scan, and the route that the
microscope will follow through the `.rgn` files (dashed where the route visits a neighbouring image in between;
images without stage positions get no map). Hover over a hit for its details; click it to open the cell in the
dashboard of its image. *same scale* draws all maps at the same scale, to compare the scanned areas.

## Hits

<figure markdown>
![The hits table](../images/ov_hits.png){ .shot }
</figure>

The hits of the selected images (unfold the panel with ▸): their rank in the image, their `.rgn` file and stop number
in it, their position and the value of the hit criterion. Click a row to open the cell in its dashboard.

## Export

| Export | Gives |
|---|---|
| *Hits → .rgn per image* | one `.rgn` file per selected image, in the visiting order of its hits |
| *Hits → .rgn, selected images together* | one route through the hits of all selected images (only for images of one run, so not in the experiment overview) |
| *Hits → TSV* | the hits of the selected images as a table |
| *Series table → TSV* | the images table as shown, with the QC flags |
| *Cells → TSV* | the values of the cells of the selected images |
| *Curve fits → TSV* | the [curve fits](#curve-fits) of the scatter plot: function, parameters with standard errors, R² and n per image |

When nothing was screened, the overview has no hit columns, maps or exports, and is a comparison of the responses of the images.
