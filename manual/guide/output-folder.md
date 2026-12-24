# The output folder

All results go into the **experiment folder** that you choose in the *Images* card. Every image gets a folder of its
own in it, named as in the Series table: **one image folder holds one run** of one image, with its hit list and `.rgn`
files. The experiment folder itself holds the overview of all images, which may come from different input folders. (A run of several images in one folder, with
one combined hit list, can still be made with a settings file on the
[command line](../reference/command-line.md).)

## What is in it

```text
example_screen_1/               one image: its folder in the experiment folder
├── index.html                 the overview of this image alone
├── HITS_example_screen_1.rgn  stage positions of all its hits, in the order of the route
├── hits.tsv                   the hit list, by rank, with the visiting order
├── cell_coordinates.tsv       positions of all cells
├── run_summary.tsv            the images table of the overview
├── hit_positions.png          a map of the hits and their routes
├── run_log.txt                the log
├── fast_hippos_settings.toml  the settings of the run, to open in the window or use on the command line
├── settings_used.json         the same, as the program used them
├── run.json, hit_chunks.json  bookkeeping of the run (which files it wrote; the hits per .rgn file)
├── dashboard.html             the dashboard
├── frames/                    the frames of the dashboard, one file each
├── cells.tsv                  all cells: position, size, values, gates, hit or not
├── lifetime_traces.tsv        the trace of every cell (and additional_traces.tsv)
├── labels.tif                 the segmentation: one number per cell
├── excluded_cells.tsv         the cells excluded by hand in the dashboard (only when there are any)
├── traces.png                 the traces (and other plots, when *Save plots as PNG* is on)
├── traces.npz, viewer.npz, meta.json, cells_base.tsv, events.json   read by the program: leave them
└── tiles/                     full-resolution parts of large images, for the dashboard
```

With more hits than *Hits per .rgn file* (1000 by default), `HITS_example_screen_1.rgn` has all hits in the order
of their rank, and they are split over files `HITS_example_screen_1_1-1000.rgn`, `…_1001-1450.rgn`, each with its own
route and a hit list `hits_1-1000.tsv`, … in visiting order.

Since version 0.1.0b9 the images that FAST-HIPPOS does not need itself are no longer saved: the lifetime time-lapse
(`weighted_lifetime.tif`), the projection in which the cells were found (`intensity_projection.tif`) and the
kymographs as TIFFs. Results of earlier versions keep them. They can be made when needed, with an Excel workbook of
the cells, hits and traces: see [Export](export.md).

Cells [excluded by hand](choosing-hits.md#excluded-cells) in the dashboard are listed in `excluded_cells.tsv` (one
column, `cell`); `cells.tsv` then has a column `excluded` (1 for those cells), and they are not valid.

The `.tsv` files are tab-separated tables: open them in Excel, or in Python or R. Their columns have short names without spaces (`peak_response`); [Cell values](../reference/metrics.md) gives for each the name that the program shows (*Peak response*) and its meaning. The TIFF images open in Fiji.

### Several FLIM readouts { #several-flim-readouts }

An image with several [FLIM readouts](formats.md#flim-readouts) has a folder for each of them, with the files of its own
values. What the readouts share is in the folder of the image:

```text
plate 1/
├── index.html, hits.tsv, *.rgn, run_log.txt, …   the run, as above
├── cells.tsv                  all cells, with the values of every readout (cAMP.baseline, Calcium.baseline, …)
├── labels.tif                 the segmentation, the same for every readout
├── excluded_cells.tsv         the cells excluded by hand, for every readout (only when there are any)
├── cAMP/                      dashboard.html, frames/, cells.tsv, lifetime_traces.tsv, …
└── Calcium/                   the same files
```

The `valid` column of `cells.tsv` in the image folder is true for cells that are valid in every readout; `cAMP.valid` and
`Calcium.valid` say it per readout.

Results of version 0.1.0b8 or earlier have the files of the first readout in the folder of the image itself. They keep working;
a re-analysis moves them to a folder of that readout.

### Results of earlier versions

Results of an earlier version have the image files one level deeper (`plate 1\plate 1\dashboard.html`). They keep
working as they are; analyzing such an image again writes it in the layout above.

The experiment folder holds one such folder per image, and adds `index.html` (the overview of all images),
`experiment_summary.tsv` (its images table, with the label and the source of each image),
`fast_hippos_experiment.json` (the images of the experiment in the window), `fast_hippos_lock.json` when it is
[locked](window.md#locking), and, after
*Re-analyze all series*, `experiment_log.txt`; see [A screen of many images](screen.md).

!!! tip "Sharing"
    The overview and the dashboards work without FAST-HIPPOS. The frames of a dashboard are files of their own, in
    its `frames/` folder, and large images have a `tiles/` folder. To share the results of an image, copy its whole
    folder, with `frames/` and `tiles/`. To share the experiment, copy the whole experiment folder.

## Running again

An image that already has results in the experiment is unticked in the Images
table. When you tick it and click **Run analysis**, its results are replaced. FAST-HIPPOS first lists exactly what
will be replaced (the folders and the files of the run), and moves them into a subfolder `_previous_run` of the image
folder before it starts. When the new run is complete,
`_previous_run` is deleted; if the run is stopped or fails, it is kept, so nothing is lost. Other files in the
folder are never touched. To keep both runs, give the image another name.

To go back to the previous run after a stopped run: delete the partial results of the stopped run (the files
listed above), and move the contents of `_previous_run` back into the image folder. Do this before
the next complete run, which deletes `_previous_run` (the window reminds you).

**Re-analyze this series** keeps the segmentation and the traces of the current image, and redoes the rest with the
current settings: stimulation detection, screening, hit lists, `.rgn` files, overview and dashboard. It takes
seconds. It always processes the image *as analyzed*, also when the settings in the window have changed since; the
window warns when they differ. **Re-analyze all series** does this for every image of the experiment.

What a re-analysis can change: the stimulation and calibration, the screening, the hit lists and `.rgn` files, and the
display settings. What only a new run changes: the images, the segmentation, the traces, and a few settings that are
needed while measuring (the size of the dashboards, the stage positions file).

The *↻ Save to results* buttons in the dashboards do a re-analysis too; see [Choosing the hits](choosing-hits.md#save-to-results).
