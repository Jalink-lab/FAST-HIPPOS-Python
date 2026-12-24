# Export

The analysis saves what FAST-HIPPOS needs to show and re-analyze the results, and the tables (see
[The output folder](output-folder.md)). Everything else can be made afterwards, when it is needed: an Excel workbook,
TIFF images, figures of the plots and movies of the time-lapse.

## Files of the experiment

**Export** in the top bar of the window opens a page with the analyzed series of the current experiment. Tick the
series and what to make, and click **Export**. The files go to the folder `export` inside the experiment folder, or
to another folder (*Change…*), in a folder per series. A file of the same name is replaced. With several FLIM
readouts, the name of a TIFF starts with that of its readout, as in the table; with one readout it does not. A [locked](window.md#locking) experiment can be
exported too: its results do not change.

| Choice | Gives |
|---|---|
| **Excel workbook** | one file, `<experiment>.xlsx`, for the ticked series together, with the sheets *About* (what is in it), *Series* (the images table of the experiment overview), *Cells* (all cells of all series, as `cells.tsv`, with a column `series`), *Hits* (as `hits.tsv`) and *Traces …*, one per FLIM readout: a row per cell, a column per frame (frame 0, 1, …; the time is the frame times the frame interval, which is in a column of its own), and *Additional channel* when there is one |
| **Lifetime time-lapse** | per series and readout a 32-bit TIFF of the lifetime (or ratio) of every pixel in every frame, without a value as NaN, with the pixel size and frame interval for Fiji (`cAMP_lifetime_timelapse.tif`) |
| **Intensity projection** | the sum of the intensity over the frames in which the cells were found (`cAMP_intensity_projection.tif`) |
| **Kymographs** | the value of every cell (a column) in every frame (a row), as a 32-bit TIFF (`cAMP_kymograph.tif`); the additional channel as `kymograph_additional.tif` |

The lifetime time-lapse and the intensity projection are computed again from the data, as the analysis did (with the
same corrections): the data must still be where it was analyzed, and this takes about as long as reading it. The
workbook and the kymographs come from the saved results and take seconds.

From the command line:

```text
fast-hippos-cli export "D:\screens\histamine" --excel --images lifetime kymographs
```

`--series NAME` limits it to one series (repeat it for more), `--to FOLDER` chooses the folder.

## Figures and movies

Figures and movies are made in the [dashboards](dashboard.md) and the [experiment overview](overview.md), from what
they show at that moment: the same colours, ranges, selection and choices.

- **⤓** in the title bar of a plot saves it as a figure. **PNG** is a picture at twice the resolution of the screen.
  **SVG** keeps lines, points and text as such, so that they stay sharp at any size and can be edited in Illustrator or
  Inkscape; images in it (the lifetime image, the kymograph, a density view) stay pictures. Which of the two a click
  gives is set under *Figures and movies* on the Export page; ++shift++ + click gives the other one. A dashboard or
  overview opened directly from its folder, without the window, saves PNG unless it is shift-clicked. For traces on a
  plain background, untick *timing colours* below them first.
- **🎞** in the title bar of the image of a dashboard saves the time-lapse as a movie:
    - **the image**: the whole image as the viewer shows it (colours, channels, side by side, *Cells*), with
      the scale bar and the colour bar, and optionally the time at the top left and the cell outlines that the viewer
      shows (all cells, the hits, or the selection only);
    - **the traces, growing over time**: the Traces panel as it is shown (view, colour, selection), with the traces
      drawn up to each frame;
    - **both side by side**: the image on the left, the traces on the right at the same height.

    When an area was drawn to select cells (++shift++ + drag, in the traces or the image), *selection area* shows it in
    the movie, dashed. *timing colours* are the coloured backgrounds of the baseline, response and calibration in the
    traces. The dialog also sets the first and last frame and the speed (frames per second). The size is that on the screen:
    a larger window gives a larger movie. The formats:

    | Format | |
    |---|---|
    | **MP4** | H.264 video: small, plays in PowerPoint, in any video player and on the web. Made by the browser's own video encoder, which Edge and Chrome have |
    | **GIF** | plays in any browser, slide or chat; at most 256 colours per frame, larger files |
    | **TIFF stack** | every frame exactly, as RGB, with the frame interval for Fiji; large |

    The default format is set on the Export page.
