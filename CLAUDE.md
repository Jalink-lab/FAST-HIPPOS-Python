# FAST-HIPPOS (Python) — notes for Claude Code

Python port of the FAST-HIPPOS Fiji macro: single-cell FLIM time-lapse analysis and hit selection for photoactivation
screens. Window (GUI) in the browser, HTML dashboards and overviews, `.rgn` files for LAS X.

## Environment
- The project folder is `C:/PythonProjects/FAST-HIPPOS-Python` on some computers and
  `D:/ClaudeProjects/FAST-HIPPOS-Python` on others (until 2026-12-02 it was in surfdrive, whose sync
  client kept turning `.git` files into online-only placeholders and broke git). Keep the repository out of synced
  folders; GitHub is the synchronisation between computers. The old copy in surfdrive is not used any more.
- The environment is a normal `.venv` in the project folder on every computer (on those with `C:/PythonProjects` since
  2026-12-23; before, it was in `C:/PythonProjects/FAST-HIPPOS/.venv`), made with `uv sync --python 3.12 --group docs`;
  FAST-HIPPOS is installed in it as editable. `UV_PROJECT_ENVIRONMENT` is not set. Call `.venv/Scripts/python.exe`.
- On the computers with `C:/PythonProjects`: the example and test data are in `C:/PythonProjects/FAST-HIPPOS-data/data`.
- On the computers with `D:/ClaudeProjects`: `uv` is `D:/Software/FAST-HIPPOS/bin/uv.exe` (of the installed app), and
  the example data are in `D:/DataTemp_FH`.
- Tests: `python -m pytest -q -p no:warnings` (~3 min); lint: `python -m ruff check src tests tools`.
- The user's own window state is in `~/.fast_hippos` (last_settings.toml): back it up before testing the window, or
  use an isolated test window: `python tools/manual/gui_instance.py <example folder> 8766` (own home folder).
  Another process may share port 8765 (it then answers 501): use another port.

## How it works now (2026-10)
- Every image (a .tif, a tile folder, or one .lif series) is analyzed in a folder of its own inside the experiment
  folder; the user only sees "images" (internally a run folder is still called a sample: `run_samples`, CLI
  `run-samples`, `experiment_info().samples`). Since 2026-11-23 its results are directly in that folder ("flat" run:
  `<experiment>/<image>/dashboard.html`, `run.json` has `"flat": true`, image folder `"."`). Older experiments and
  `fast-hippos-cli run` with several images keep a folder per image inside the run; both layouts must keep working.
- The experiment comes first: a bar on the Setup page (recent, New, Open). The Images table (`IMGS` in gui.html, kept in
  `<experiment>/fast_hippos_experiment.json`) has one row per image of the experiment, analyzed or not, with tick,
  name (= folder), label, status, hits, Open. `S.input.files` = the files of the ticked rows. Add images without an
  experiment proposes `<image folder>/FAST-HIPPOS`.
- The window (since 2026-12-15, after the skills local-browser-app and python-app-installer): a window of its own
  (`program.py`: Edge/Chrome `--app`, opened at its final size and place from `window_place()`; the page only corrects
  a window that opened elsewhere; preference "window" in gui_prefs.json). It stops ~60 s after the last page said
  goodbye (`/api/bye?token=` by sendBeacon on pagehide; a request counter, not the clock, decides; CLOSED_STOP /
  UNUSED_STOP 12 h; never while a run runs). Host header must be 127.0.0.1/localhost; tokens compared with
  compare_digest; `LocalServer` without SO_REUSEADDR on Windows; a 403 reloads the window once a minute at most.
  **Preferences** page (view "prefs"): `gui.PREFERENCES` (Cellpose environments, use_gpu) are settings of the computer:
  kept on Open/Defaults, left out of saved settings files (`without_preferences`), still in last_settings.toml and
  settings_used.json; the window option, updates, and a problem report (`program.problem_report`, user name and
  file names left out). Status bar at the bottom (run state, Stop, version); a system notice + tone when a run ends
  while the window is not in front. Explanations of settings are behind a ? (popover `#tipPop`, from TIPS); hover texts
  are one line (`tests/test_page_text.py`, also no alert/confirm/prompt).
- One window: the window (templates/gui.html) has a top bar Analysis settings | Experiment overview | Dashboard | Export |
  Preferences, with ← back (the current series =
  `S.input.output`, marked in the table, shown and re-analyzed) and shows the overview and
  the last three dashboards in frames, served by the GUI server; the pages stay stand-alone files
  (templates/common/base.js: `SHELL` hands links to the window). Purple theme (tokens in common/base.css and
  gui.html; `--accent-strong` for filled buttons).
- Dashboards: frames are files next to the dashboard (`frames/t<i>.js`, like the tiles); decoding in workers; the
  cache is a memory budget; playback waits for complete frames. The additional channel is the B channel of frames
  and tiles (viewer_data.additional8). Screening off (`D.screening.enabled`/`SCR.on`) = no hits anywhere.
- Excluded cells (`SCR.excluded`) are out of every plot, table and outline (`visible`, `kept`, `gone` in core.js); only the
  list *Rows: excluded* (`S.rows === "excl"`) shows them. A new plot or count must leave them out too.
- Measure dashboard speed before/after changes (Playwright + Edge, load time and frames/s at 1:1 full screen);
  the in-app browser does not draw while the app window is behind another window: use headless Playwright then.
- Export (0.1.0b9): `export.py` (Excel workbook without openpyxl, TIFFs recomputed via `pipeline.prepare_values`; the Export page, CLI `export`); figures from `templates/common/figure.js` (Canvas-to-SVG recorder, the ⤓ buttons); movies from `templates/dashboard/movie.js` (MP4 via WebCodecs, GIF, TIFF). Formats are window prefs (`FH_GUI.prefs`).
- Context help: `templates/help.json` is made from the manual by `tools/manual/make_help.py`; the pages' ? buttons
  point at `<page>#<anchor>` (data-help attributes, `CARD_HELP` in gui.html). `tests/test_help.py` fails when
  help.json is stale or a ? points at a heading that is gone.

## Installer, updates, releases (since 2026-11-23)
- `installer/` (adapted from Foci-analyzer): `install.py` (one install path for setup, install.sh, window), Inno Setup
  script, `build-windows.ps1`, `check.py`. `updates.py` = once-a-day GitHub check + "Check for updates" + self-update;
  `cellpose_envs.py` = search for Cellpose (names only), offered, never used by itself; copies in `<install>/cellpose{3,4}-env`.
- The version is only in `src/fast_hippos/__init__.py`. Release: bump it, add a `## <version>` section to CHANGELOG.md
  (shown as the update notes), commit, push a tag `v<version>`; `.github/workflows/build.yml` tests, builds and tries the
  installers and makes a DRAFT release; publishing it offers it to users.
- gui.html must not contain the literal bracketed word that marks the installer's progress page title (see the comment
  in the update code): that page would never hand back to the new version.

## Image formats (since 2026-11-23)
- `io.py` dispatches on the file: TIFF, OME-TIFF (`_ome_metadata`), `.lif` (liffile), `.czi` (`czi.py`, pylibCZIrw, beta:
  not yet tested on a real Zeiss file). A new format: a reader returning `ImageData`, an `image_info` branch with
  `format`, `has_series` (+ `hasSeries` in gui.html), `IMAGE_SUFFIXES`/the file dialog, `manual/guide/formats.md`.
- FLIM in a .lif (since 2026-11-23): `io.lif_fits` reads LAS X's fit images; `read_lif(flim_fit=True)` adds two channels per FLIM
  channel (photons, photons x `FlimMeanPhotonArivalTime`, = the component formula within 1.6 ps; `FlimMeanDecayTime` is another
  quantity). Children under `<image>/FLIM/` keep their series numbers but are `hidden`. Raw LMSRAW photons are not read: Leica IP.
- Readouts (`input.readouts`, two linked TIFFs: `input.readout_files`) are equal since 0.1.0b9 (the user: "there is no
  'preferred' FLIM channel"): never treat the first one specially. An `ImageResult` per readout in `<image>/<name>/`
  (`readout.json`), named `<image> · <name>`, linked by `group`; the image folder holds what they share (`image_cells`,
  hits, labels). Cells: `segmentation.combine`; timing: `events.shared_transitions`; per readout its own metrics and gates
  (`settings_of`, `_calibration_gates`); criteria name their readout (`cAMP.peak_response`), a hit is valid in all.
  The dashboard of each readout computes the other one live too (`recomputeOther`). Older results (first readout in the
  image folder) are moved by `_equal_layout` on a re-analysis. Tests: `tests/test_readouts.py`.
- Screening is for Leica data only (`io.NO_SCREENING`, enforced in `checks.py`, also for re-analysis).
- The numpy override in pyproject.toml exists because Cellpose 3 declares numpy<2.1; raise it only after comparing masks.

## The user manual (manual/, MkDocs Material, live at https://jalink-lab.github.io/FAST-HIPPOS-Python/)
- Read `tools/manual/MAINTAINING.md` first. Every change to the window, dashboards or overviews is checked against
  the manual in the same piece of work (the update-manual skill).
- Generated, never edit by hand: `manual/reference/settings.md`, `metrics.md` (gen_reference.py), help.json.
- `python tools/manual/refresh.py` re-analyzes the example experiment (C:/PythonProjects/FAST-HIPPOS-data/data/manual),
  retakes the screenshots, rebuilds the demo and the site (strict) and runs the manual tests. The demo ZIP goes to
  the `example-data` release (`gh release upload example-data <zip> --clobber`); upload it BEFORE pushing, so that
  the site build of the push takes the new demo.
- Style: plain, scientific register; no example numbers on overview pages; show the user a preview of visual changes.

## Git
- GitHub: Jalink-lab/FAST-HIPPOS-Python (public, beta). gh CLI: "C:/Program Files/GitHub CLI/gh.exe".
- Commit locally; push only when the user says so (small follow-ups of approved work: ask once).
