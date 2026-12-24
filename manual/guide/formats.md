# Image formats

FAST-HIPPOS reads time-lapse images from several file formats. Add them with **Add images…** in the
[Input data card](window.md#input-data). A file with several images (series or scenes) gets one row per image in the Images
list, and every row is analyzed in a folder of its own.

| Format | Extensions | Several images in a file | Pixel size and frame interval | Screening |
|---|---|---|---|---|
| **Leica LIF** | `.lif` | yes, every series | from the file | **yes** |
| **TIFF exported from LAS X** | `.tif` with its `MetaData` folder | no | from the file | **yes** |
| **Tile folder from LAS X** | a folder of `.tif` tiles | stitched into one image | from the file | **yes** |
| **ImageJ / Fiji TIFF** | `.tif`, `.tiff` | no | from the file | **yes**, with a [stage positions file](microscope.md#where-the-stage-positions-come-from) |
| **OME-TIFF** | `.ome.tif`, `.ome.tiff` | yes, every series | from the OME metadata | no |
| **Zeiss CZI** (beta) | `.czi` | yes, every scene | from the file | no |

## Screening is for Leica data

*Screen for hits* writes the stage positions of the hits as `.rgn` files for the LAS X Navigator, so that the Leica
microscope can revisit them. It is therefore available for Leica data only. CZI and OME-TIFF images are analyzed in
full (segmentation, traces, metrics, dashboards and overviews), but without hits. With such an image in the list and
*Screen for hits* on, the Run card says what to change before the analysis starts.


## FLIM data in a .lif file { #flim-in-lif }

A Leica `.lif` holds the FLIM fit that you made in LAS X, so you do not have to export TIFFs. Add the `.lif` with
**Add images…**, with the data type *Fitted TCSPC data / TauSeparation*:

- Every image of the file gets one row. The parts of its FLIM analysis (phasor, decay and fit maps) are not listed.
- FAST-HIPPOS reads LAS X's photon counts and mean photon arrival time per pixel. That image is the photon-weighted mean
  of the lifetimes of the components, so it works for a fit with any number of components.
- The lifetimes **τ₁** and **τ₂** are read from the file and greyed out in the window.
- An image with FLIM data **that was not fitted** in LAS X is analyzed with the **FAST FLIM** images that LAS X makes
  of every FLIM series: per pixel the photons and the mean arrival time, without a fit. The FLIM readouts table says
  *FAST FLIM, not fitted*, and the log warns. The mean arrival time includes the delay of the instrument response, so
  it is about 1 ns higher than fitted lifetimes (in a test series: 3.6 against 2.7 ns for cAMP); the responses are
  similar. Do not compare series with and without a fit in one experiment: the FLIM readouts table warns when both are
  in the list. For lifetimes that can be compared with other work, fit the series in LAS X and save the file.
- A series that the metadata say was **scanned bidirectionally** is corrected for the phase offset between the scan
  directions, also when *Correct bidirectional scanning phase* is off; the Series table shows *bidirectional* and the
  log says so.

### Several FLIM readouts { #flim-readouts }

When the fit has several FLIM channels, for instance cAMP and calcium, the *Images* card shows a **FLIM readouts** table.
Give each readout a name, and untick one to leave it out. Fitted TIFFs can be two readouts as well: see
[Two fitted TIFFs of one image](#linked-tiffs).

The readouts are equal: none of them comes before the others, and their order in the table does not matter.

- **Cells.** The cells are found in the intensity of all ticked readouts together, so that a cell that is bright in only
  one of them is found too. *Find cells in* (Cell segmentation, advanced) can choose one readout instead, or set a
  *Segmentation channel*, e.g. the additional channel. All readouts are measured in exactly the same cells. *Minimum cell intensity* is compared
  with the photons of all readouts together.
- **Timing.** The readouts share the stimulation and calibration frames, also when only one of them shows the change
  (a calibration with ionomycin, for instance, is seen in calcium and not in cAMP). The automatic detection uses the
  strongest change in any of the readouts. When one readout needs another frame, fill it in for that readout in the
  table, or tick *only for …* under *Timing* in its dashboard; empty means *shared*.
- **Quality gates.** The gates under *Screening* are used for every readout. A readout that does not respond to the
  calibration, while another one does, is checked without the calibration gate; the log and the dashboard say so. When
  you change the gates in the dashboard of a readout, they become the gates of that readout only, since each sensor has
  its own range. The FLIM readouts table shows them, with a button to go back to the shared gates.
- **Hits.** There is one hit list and one set of `.rgn` files per image, and every readout shows the same hits. A hit
  is valid in every readout. Each hit criterion names the readout it is about, for instance
  *cAMP · Peak response > 0.3* AND *Calcium · Peak response < 0.1* (in the files: `cAMP.peak_response`).
- **Dashboards.** Every readout has its own dashboard. A click on the other readout under *Readout* in the top bar (or
  ++r++) switches to it, with the same frame, zoom and selection, and with the changes in the Screening pane
  that are not applied yet. The screening can be changed and applied in either one. The cell panel shows the trace of the
  other readout as a dashed line on its own scale, and the scatter plot can use its values (*Calcium · Peak response*, or
  *Calcium @ frame*).
- **Overview.** The [overview](overview.md#several-flim-readouts) has a row for each readout of an image, and a switch
  to show one readout or all of them.
- **Files.** Every readout has a folder with its name in the folder of the image (`plate 1\cAMP\`,
  `plate 1\Calcium\`); what they share is in the folder of the image itself. See
  [The output folder](output-folder.md#several-flim-readouts).

!!! note "Cells without signal in one of the readouts"
    Because the cells are found in all readouts together, some of them can be nearly empty in one readout (for instance
    cells that were not transfected with that sensor), and their traces are noise there. A criterion on the *Mean intensity*
    of that readout leaves them out of the hits.

Images that were analyzed with version 0.1.0b8 or earlier, in which the first readout found the cells and held the
results, keep working. *Re-analyze* gives them the equal layout and the shared timing; to find the cells in all readouts, analyze
them again.

### Two fitted TIFFs of one image { #linked-tiffs }

When the two FLIM channels of an image were fitted and exported as two TIFFs (for instance `plate1_cAMP.tif` and
`plate1_Ca.tif`), link them, so that they are analyzed as two readouts of one image:

1. Choose the data type *Fitted TCSPC data / TauSeparation* and add the first TIFF with **Add images…**.
2. Click **＋ readout** in its row and choose the other TIFF. The row then shows *＋ readout:* with its name; ✕ removes
   the link.
3. In the **FLIM readouts** table, name both readouts and give each its **τ₁** and **τ₂**. A TIFF does not store the
   lifetimes of the fit, so an empty box takes τ₁ or τ₂ under *Images*.

Both TIFFs must be the same image: the same number of frames and pixels, with the two fitted components in the same
channels (*First FLIM / ratio channel*, under *Images → Advanced settings*). Everything else works as for the FLIM channels of a `.lif`, described above. Link
the TIFFs of every image of the experiment that has two readouts; the experiment remembers the links.

## Zeiss CZI (beta)

- Every scene is an image. A tile scan is read as one image, already stitched by the Zeiss reader.
- A colour image gets one channel each for red, green and blue.
- Images with both z-slices and time frames are not supported. Neither are files with other varying dimensions, such as
  phases or views; FAST-HIPPOS names them when it refuses the file.
- On a Mac with an Intel processor CZI files cannot be read: export them as TIFF.

!!! warning "Not yet tested on real Zeiss files"
    CZI reading has been tested on files written with Zeiss's own library, not yet on time-lapses from a Zeiss
    microscope. Check the pixel size and frame interval shown in the Series table. If the frame interval is missing, set
    *Default frame interval* in the advanced settings of the Input data card.

## OME-TIFF

The pixel size and frame interval come from the OME metadata. Files whose name ends in `.ome.tif` or `.ome.tiff` get
one row per series. An OME-TIFF with another name is also recognized, but only its first series is read.
