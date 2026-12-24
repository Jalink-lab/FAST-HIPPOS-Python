"""End-to-end processing: per image (segment, measure, analyze, save, dashboard) and per run (screening output)."""

from __future__ import annotations

import copy
import json
import logging
import math
import os
import re
import shutil
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np
import pandas as pd

from . import __version__, events, kymograph, modalities, plots, preprocess, screening, segmentation, stage
from .config import GATES, RENAMED_COLUMNS, Modality, Settings, is_readout_metric
from .io import ImageData, iter_images, safe_name, write_tiff
from .viewer_data import ViewerData, prepare

log = logging.getLogger("fast_hippos")

BASE_COLUMNS = [
    "image", "tile", "cell", "area_(px)", "area_(um2)", "mean_intensity", "circularity", "centroid_x_(px)", "centroid_y_(px)",
    "position_x_(px)", "position_y_(px)", "stage_x_(m)", "stage_y_(m)",
]


@dataclass
class ImageResult:
    name: str
    out_dir: Path
    index: int
    pixel_size: float
    frame_interval: float
    shape: tuple[int, int, int]  # (T, Y, X)
    unit: str
    kymo: np.ndarray
    kymo_smoothed: np.ndarray
    additional: np.ndarray | None
    base: pd.DataFrame  # BASE_COLUMNS
    stage_xy: tuple[float, float] | None = None
    tile_size: tuple[float, float] | None = None
    tiles: list[tuple[float, float, float, float]] = field(default_factory=list)  # (x0, y0, w, h) in abs frame (m)
    stage_info_block: str | None = None
    events: events.Events | None = None
    order: np.ndarray | None = None
    cells: pd.DataFrame | None = None
    classification_threshold: float | None = None
    source: str = ""  # the input file (or tile folder) the image came from
    stage_known: bool = True  # False: no stage position was found and (0, 0) stands in for it
    readout: dict | None = None  # the FLIM readout (channel of the fit) that this is
    # several readouts of one image: all of them, this one included, the same list in each (none comes before the
    # others). Their names are '<image> · <readout>'; what they share is in the folder of the image.
    group: list[ImageResult] = field(default_factory=list, repr=False, compare=False)
    image: str = ""  # the name of the image
    image_dir: Path | None = None  # its folder (that of the result itself when there is one readout)
    image_cells: pd.DataFrame | None = None  # the cells with the values of all readouts ('<readout>.<metric>')
    skip_calibration_gate: bool = False  # the calibration is not one for this readout, but it is for another one
    shared_events: events.Events | None = None  # the timing that the readouts of the image share
    own_frames: dict = field(default_factory=dict)  # the frames in which this readout differs from that, from the settings

    def __post_init__(self):
        self.group = self.group or [self]
        self.image = self.image or self.name
        self.image_dir = self.image_dir or self.out_dir

    @property
    def several(self) -> bool:
        """Whether the image has other readouts than this one."""
        return len(self.group) > 1

    @property
    def n_cells(self) -> int:
        return self.kymo.shape[1]

    @property
    def hit_kymo(self) -> np.ndarray:
        return self.kymo_smoothed


# ---------------------------------------------------------------- run


def run(settings: Settings, reapply: bool = False, experiment_overview: bool = True, flat: bool = False) -> list[ImageResult]:
    """Analyze the images (one output folder holds one run: a new run first removes the results of the previous one),
    or, with reapply, redo the analysis after segmentation for the images of the run in the output folder. For a
    reapply, `settings` are those of that run with other event / screening / display settings (reapply_settings).
    When the output folder is a sample of an experiment (a folder inside the experiment folder), the overview of the
    experiment is updated too, unless experiment_overview is off (re-analyzing all samples updates it once, at the end).
    flat: a run of exactly one image, whose results go directly in the output folder (<experiment>/<image>/dashboard.html)
    instead of a folder per image inside it."""
    out = Path(settings.input.output)
    out.mkdir(parents=True, exist_ok=True)
    _close_logging()  # the log of an earlier run in this process is moved along with that run
    info = run_info(out) if reapply else None
    if reapply and not info:
        raise ValueError(f"No analysis results in {out}: run the analysis first")
    if reapply:
        from .checks import SettingsError, screening_problems

        if problems := screening_problems(settings):
            raise SettingsError(problems)
    if not reapply:  # stop now, not after minutes of work, if the settings do not fit the images
        from .checks import SettingsError, check_inputs

        problems = check_inputs(settings)
        if not problems:
            try:
                moved = clear_run(out, input_paths(settings), flat)
            except ValueError as e:
                problems = str(e).splitlines()
        if problems:
            _setup_logging(out / "run_log.txt")
            for p in problems:
                log.error(p)
            raise SettingsError(problems)
        _start_run_file(out, settings, flat)
    _setup_logging(out / "run_log.txt")
    log.info("FAST-HIPPOS (Python) %s%s", __version__, " - re-analyzing from the saved segmentation and traces" if reapply else "")
    if not reapply and moved:
        log.info("The results of the previous run in this folder were moved to %s%s (removed when this run is complete, "
                 "kept if it is not): %s", PREVIOUS_RUN, os.sep, ", ".join(moved))
    if not reapply:  # (a re-analysis writes them when it is done: a failed one leaves the settings of the run)
        _write_settings(out, settings)

    results: list[ImageResult] = []
    if reapply:
        log.info("Re-analyzing: stimulation detection, screening and dashboards for the %d image(s) of the run of %s "
                 "in this folder (segmentation and traces are kept): %s", len(info["images"]), info.get("started", "?"),
                 ", ".join(i["name"] for i in info["images"]))
        folders = _image_folders(out)
        for n, (folder, readouts) in enumerate(folders, start=1):
            group = load_image(_equal_layout(folder, readouts))
            log.info("--- %s (%d of %d)", group[0].image, n, len(folders))
            analyze(group[0], settings)
            for result in group:
                save_tables(result, settings)
            save_image_cells(group)
            results += group
        results.sort(key=lambda r: r.index)
    else:
        positions_all = None
        positions_file = settings.screening.stage_positions_file
        if settings.screening.enabled and positions_file:
            positions_all = stage.read_positions_file(Path(positions_file))
        # a text file overrides the positions in the images; a .lif only fills in where an image has none
        override = positions_file is not None and Path(positions_file).suffix.lower() != ".lif"
        p = settings.preprocess
        bidirectional = p.bidirectional_axis if p.correct_bidirectional else None
        index = 0
        n_files = len(settings.input.files)
        for f, path in enumerate(settings.input.files, start=1):
            if Path(path).is_dir():
                images = [_stitch(Path(path), settings, out)]
            else:
                images = iter_images(Path(path), settings.input.series, bidirectional, _reg_channels(settings),
                                     settings.input.modality == Modality.TCSPC, bidirectional_auto=p.bidirectional_axis)
            for image in images:
                log.info("--- %s (file %d of %d: %s)", image.name, f, n_files, Path(path).name)
                image = link_readout_file(image, settings)
                if image.extra.get("tiles") and not Path(path).is_dir():  # a tile scan in a .lif, stitched
                    image.extra["stitched_file"] = _save_stitched(image, out)
                if "stitched_file" in image.extra:
                    _record_file(out, image.extra["stitched_file"])
                results += process_image(image, index, settings, positions_all, override, flat)
                index += 1
    if not results:
        log.warning("No images with cells were analyzed%s", "" if reapply else
                    f"; the previous run (if any) is kept in {PREVIOUS_RUN}{os.sep}")
        return results
    hits = write_screening_outputs(results, settings, out) if settings.screening.enabled else None
    # dashboards last, so that they can show the route of the .rgn files
    routes = _routes(results, out) if settings.screening.enabled else {}
    from .overview import thumbnail, write_overview

    thumbs = {}
    for result in results:
        viewer = ViewerData.load(result.out_dir / "viewer.npz")
        _write_dashboard(result, viewer, settings, routes.get(result.image))
        thumbs[result.name] = thumbnail(viewer.projection8)
    started = info["started"] if reapply else _read_run_file(out).get("started")
    write_overview(results, settings, out, hits, thumbs, {"started": started,
                                                          "reapplied": time.strftime("%Y-%m-%d %H:%M") if reapply else None})
    if reapply:
        _write_settings(out, settings)
    _write_run_file(out, results, reapply, info["started"] if reapply else None)
    if experiment_overview:
        update_experiment(out, settings.input.experiment)
    log.info("Done. Output in %s", out)
    return results


def _write_settings(out: Path, settings: Settings) -> None:
    from .gui import SETTINGS_NAME, to_toml

    (out / "settings_used.json").write_text(json.dumps(settings.to_dict(), indent=2))
    (out / SETTINGS_NAME).write_text(to_toml(settings.to_dict(), f"# FAST-HIPPOS {__version__}: the settings of the run in "
                                     f"this folder\n# Run again with: fast-hippos-cli run {SETTINGS_NAME}"), encoding="utf-8")


def update_experiment(out: Path, experiment: Path | None) -> None:
    """The overview of the experiment that the output folder is a sample of (if any); a failure there does not fail
    the run, whose own results are complete."""
    from .experiment import in_experiment, write_experiment_overview

    if not experiment:
        return
    if not in_experiment(out, experiment):
        log.warning("The output folder is not directly inside the experiment folder %s, so this run is not a sample of "
                    "the experiment (the experiment overview is not updated)", experiment)
        return
    try:
        write_experiment_overview(experiment)
    except Exception as e:  # noqa: BLE001
        log.warning("The experiment overview could not be updated: %s", e)


def sample_name(path: str | Path, series_name: str | None = None, n_series: int = 1) -> str:
    """The folder name of a sample: the name of its image file or tile folder; for a .lif with several series also
    the name of the series (the window names its rows the same way)."""
    p = Path(path)
    base = p.name if p.is_dir() else re.sub(r"\.(ome\.)?(tiff?|lif|czi)$", "", p.name, flags=re.IGNORECASE)
    name = f"{base} - {series_name}" if series_name and n_series > 1 else base
    name = re.sub(r'[\\/:*?"<>|]', "_", name).strip()
    return re.sub(r"^[_.\s]+|[.\s]+$", "", name) or "sample"  # not skipped like _folders, not . or ..


def sample_list(settings: Settings) -> list[dict]:
    """One sample per image of the settings: a .tif, a folder of tiles, or one series of a .lif, .czi or .ome.tif
    (input.series chooses series). Names repeated within the list get a number."""
    from .io import has_series, image_info

    samples, taken = [], set()
    for f in settings.input.files:
        p = Path(f)
        multi = has_series(p)
        infos = image_info(p) if multi else [{"name": None}]
        n_images = sum(not x.get("hidden") for x in infos)
        for i, info in enumerate(infos):
            if info.get("hidden") or (multi and settings.input.series and i not in settings.input.series):
                continue
            name = base = sample_name(p, info.get("name") or f"series {i}", n_images)  # (as the window)
            for k in range(2, 1000):
                if name.lower() not in taken:
                    break
                name = f"{base} {k}"
            taken.add(name.lower())
            samples.append({"file": str(p), "series": i if multi else None, "name": name, "label": settings.input.sample_label})
    return samples


def run_samples(settings: Settings, samples: list[dict] | None = None) -> list[str]:
    """Every image a sample: each one analyzed in a run of its own, in <experiment folder>/<sample name> (a sample of
    that name is replaced), then the experiment overview once. samples: [{file, series, name, label}] (default: one per
    image, sample_list). Returns the samples that failed."""
    from .experiment import LOG_FILE, write_experiment_overview
    from .io import has_series

    if not settings.input.experiment:
        raise ValueError("No experiment folder: set [input] experiment, the folder that holds one folder per sample")
    experiment = Path(settings.input.experiment).resolve()
    samples = samples if samples is not None else sample_list(settings)
    if not samples:
        raise ValueError("No images: add them to [input] files")
    base = settings.to_dict()
    failed = []
    for k, s in enumerate(samples, 1):
        print(f"=== Image {k} of {len(samples)}: {s['name']}", flush=True)  # the run logs go to their own folders
        d = copy.deepcopy(base)
        name = sample_name(s["name"])  # a safe folder name inside the experiment folder
        linked = s.get("readout_file") or readout_file_for(settings, s["file"])  # (only its own: the runs stay comparable)
        d["input"] |= {"files": [s["file"]], "series": None if s.get("series") is None else [int(s["series"])],
                       "output": str(experiment / name), "sample_label": s.get("label") or None,
                       "experiment": str(experiment), "readout_files": {str(s["file"]): str(linked)} if linked else {}}
        try:
            # one image per folder, so its results go directly in it (a file with series, without a chosen one, may hold more)
            flat = s.get("series") is not None or not has_series(Path(s["file"]))
            if not run(Settings.from_dict(d), experiment_overview=False, flat=flat):
                failed.append(s["name"])
        except Exception as e:  # noqa: BLE001 - the other samples go on
            print(f"Image {s['name']} failed: {e}", flush=True)
            failed.append(s["name"])
    _setup_logging(experiment / LOG_FILE)
    write_experiment_overview(experiment, failed)
    if failed:
        log.error("Not analyzed: %s (see the run_log.txt in their folders)", ", ".join(failed))
    log.info("Done. %d of %d images analyzed; experiment overview in %s", len(samples) - len(failed), len(samples),
             experiment / "index.html")
    return failed


def reapply_experiment(experiment: Path, changes: dict) -> list[str]:
    """Apply the event, screening and display settings of `changes` to every sample of the experiment folder
    (each keeps the own settings of its single images), then update the experiment overview once. Returns the
    samples that failed."""
    from .experiment import LOG_FILE, run_folders, write_experiment_overview

    experiment = Path(experiment).resolve()
    folders = run_folders(experiment)
    if not folders:
        raise ValueError(f"No samples (runs) in the experiment folder {experiment}")
    changes = {k: v for k, v in changes.items() if k != "image"}
    if isinstance(changes.get("screening"), dict):  # hand-picked hits belong to one sample
        changes["screening"] = {k: v for k, v in changes["screening"].items() if k != "manual_hits"}
    # (the image type only tells reapply_settings which quality gates fit: lifetime gates are not for ratio data)
    changes["input"] = {k: v for k, v in (changes.get("input") or {}).items() if k in ("experiment", "modality", "readouts")}
    changes["input"]["experiment"] = str(experiment)
    failed, reasons = [], []
    for k, folder in enumerate(folders, 1):
        print(f"=== Image {k} of {len(folders)}: {folder.name}", flush=True)  # the run logs go to their own folders
        try:
            if not run(Settings.from_dict(reapply_settings(folder, changes)), reapply=True, experiment_overview=False):
                failed.append(folder.name); reasons.append(f"{folder.name}: no images with cells")
        except Exception as e:  # noqa: BLE001 - the other samples go on
            print(f"Image {folder.name} failed: {e}", flush=True)
            failed.append(folder.name); reasons.append(f"{folder.name}: {e}")
    _setup_logging(experiment / LOG_FILE)  # after the logs of the samples, which are in their folders
    write_experiment_overview(experiment, failed)
    if failed:
        log.error("Not re-analyzed (they keep their earlier settings): %s", "; ".join(reasons))
    log.info("Done. %d of %d images re-analyzed; experiment overview in %s", len(folders) - len(failed), len(folders),
             experiment / "index.html")
    return failed


# ---------------------------------------------------------------- the run in an output folder

RUN_FILE = "run.json"  # the images of the run in an output folder, its input files and the files it wrote next to them
PREVIOUS_RUN = "_previous_run"  # where the last complete run waits while a new run is running (removed when it is done)
REAPPLY_SECTIONS = ("events", "screening", "display")  # what a re-analysis may change
READOUT_CHOICES = ("stimulation_frame", "calibration_frame", "gates")  # and per readout (input.readouts)
# settings in the units of the values (ns, a ratio, an intensity): not taken over from settings of another image type
UNIT_SETTINGS = {"screening": (*GATES, "criteria"), "display": ("min_lifetime", "max_lifetime")}
# settings in those sections that only take effect in a full run (overlay, dashboard image, stage positions): a re-analysis
# keeps the values of the run, so that the record of the run stays true
RUN_TIME_ONLY = {"display": ("dashboard_max_size", "dashboard_max_megapixels",
                             "dashboard_tiles"), "screening": ("stage_positions_file",)}
# files that a run writes in the output folder itself (they go with the run)
_RUN_OUTPUTS = re.compile(r"(index\.html|cell_coordinates\.tsv|hits\.tsv|hits_\d+-\d+\.tsv|HITS_.*\.rgn|hit_positions\.png|"
                          r"hit_chunks\.json|screening_from_dashboard\.toml|settings_used\.json|run\.json|run_log\.txt|run_summary\.tsv|"
                          r"fast_hippos_settings\.toml)")
_QUIET = ("settings_used.json", "run.json", "run_log.txt")  # moved along, but not worth listing to the user
# what a run of one image writes directly in its folder (a "flat" run; other runs have these in a folder per image)
_IMAGE_OUTPUTS = re.compile(r"(labels\.tif|intensity_projection\.tif|weighted_lifetime\.tif|"
                            r"kymograph(_smoothed|_additional|_sorted)?\.tif|traces\.npz|traces\.png|meta\.json|cells_base\.tsv|"
                            r"cells\.tsv|events\.json|lifetime_traces\.tsv|additional_traces\.tsv|viewer\.npz|dashboard\.html|excluded_cells\.tsv)")
_IMAGE_FOLDERS = ("frames", "tiles")
SHARED_FILES = ("labels.tif", "intensity_projection.tif")  # of the image: also there when its readouts have their own folders
READOUT_FILE = "readout.json"  # marks the folder of one of several FLIM readouts, inside the folder of their image


def _image_meta(folder: Path) -> dict | None:
    """The meta.json of an image result that FAST-HIPPOS wrote (with a name and a version, and the traces next to it)."""
    try:
        meta = json.loads((folder / "meta.json").read_text())
    except (OSError, ValueError):
        return None
    return meta if isinstance(meta, dict) and "name" in meta and "version" in meta and (folder / "traces.npz").exists() else None


def _image_folders(out: Path) -> list[tuple[Path, list[tuple[Path, dict]]]]:
    """The images in an output folder, each with its results [(folder, meta.json)]: one, in the folder of the image
    itself, or one per FLIM readout, in folders inside it (before 0.1.0b9 the first readout was in the folder of the
    image and only the others inside it). The output folder is itself the folder of the image for a flat run of one
    image. Only what FAST-HIPPOS wrote: anything else in the folder is never touched, and neither are the previous run
    or the runs in subfolders (of an experiment folder)."""
    def results(folder: Path) -> list[tuple[Path, dict]]:
        found = [(d, meta) for d in [folder, *_readout_folders(folder)] if (meta := _image_meta(d))]
        return sorted(found, key=lambda f: (f[1].get("readout") or {}).get("position", 0 if f[0] == folder else 1))

    out = Path(out)
    if not out.is_dir():
        return []
    if own := results(out):
        return [(out, own)]
    folders = sorted(d for d in out.iterdir() if d.is_dir() and d.name != PREVIOUS_RUN and not (d / RUN_FILE).exists())
    return [(d, found) for d in folders if (found := results(d))]


def _readout_folders(folder: Path) -> list[Path]:
    """The folders of the FLIM readouts of an image that has several."""
    return sorted(d for d in Path(folder).iterdir() if d.is_dir() and (d / READOUT_FILE).is_file())


def is_flat(out: Path) -> bool:
    """Whether the run in this folder has its one image directly in it."""
    return bool(_read_run_file(out).get("flat")) or any(d == Path(out) for d, _ in _image_folders(out))


def _equal_layout(folder: Path, readouts: list[tuple[Path, dict]]) -> list[Path]:
    """The folders of the results of an image. An image with several readouts from before 0.1.0b9, whose first readout is
    in the folder of the image itself, gets the layout of now: that readout moves to a folder of its own too."""
    if len(readouts) < 2 or all(d != folder for d, _ in readouts):
        return [d for d, _ in readouts]
    meta = next(m for d, m in readouts if d == folder)
    target = folder / readout_folder(meta["readout"]["name"])
    if target.exists():
        raise ValueError(f"{target} already exists: move it, so that the readout {meta['readout']['name']} can get its folder")
    target.mkdir()
    moved = []
    try:
        for p in [p for p in folder.iterdir() if (p.is_file() and _IMAGE_OUTPUTS.fullmatch(p.name) and p.name != screening.EXCLUDED_FILE)
                  or (p.is_dir() and p.name in _IMAGE_FOLDERS)]:  # (the excluded cells are of the image: they stay)
            shutil.move(str(p), str(target / p.name))
            moved.append(p)
        for name in SHARED_FILES:
            if (target / name).exists():
                shutil.copy2(target / name, folder / name)
        order = [(target, meta), *((d, m) for d, m in readouts if d != folder)]
        for k, (d, m) in enumerate(order):  # as a new analysis writes them
            readout = m["readout"] | {"position": k}
            names = {"name": f"{meta['name']} · {readout['name']}", "image": meta["name"]}
            (d / "meta.json").write_text(json.dumps(m | names | {"readout": readout}, indent=2))
            (d / READOUT_FILE).write_text(json.dumps(readout | {"image": meta["name"]}, indent=2), encoding="utf-8")
    except OSError:  # e.g. a file that is open in another program: back as it was
        for p in moved:
            if p.is_file():  # (the copy of a shared file)
                p.unlink()
            shutil.move(str(target / p.name), str(p))
        shutil.rmtree(target, ignore_errors=True)
        raise
    log.info("The readout %s now has a folder of its own, as the other readouts: %s", meta["readout"]["name"], target)
    return [target, *(d for d, _ in readouts if d != folder)]


def _read_run_file(out: Path) -> dict:
    try:
        info = json.loads((Path(out) / RUN_FILE).read_text(encoding="utf-8"))
        return info if isinstance(info, dict) else {}
    except (OSError, ValueError):
        return {}


def _relative(folder: Path, out: Path) -> str:
    """A result folder relative to its output folder ('.', 'cAMP', 'image 1/cAMP')."""
    return Path(folder).relative_to(out).as_posix()


def run_info(out: Path) -> dict | None:
    """The run in an output folder: {"started", "reapplied", "version", "complete", "inputs", "files", "images":
    [{"name", "folder", "source", "cells", "index", "pages"}], "previous_run"}; None if the folder holds no results.
    pages: the folders with a dashboard, one per readout. The images are read from the image folders themselves."""
    out = Path(out)
    folders = _image_folders(out)
    if not folders:
        return None
    images = []
    for d, found in folders:
        m = found[0][1]
        images.append({"name": m.get("image") or m["name"], "folder": _relative(d, out), "source": m.get("source", ""),
                       "cells": m.get("n_cells"), "index": m.get("index", 0), "pages": [_relative(f, out) for f, _ in found]})
    images.sort(key=lambda i: i["index"])
    info = _read_run_file(out)
    if "started" not in info:  # results of an earlier version: when the first image result was written
        first = min((f / "meta.json").stat().st_mtime for _, found in folders for f, _ in found)
        info["started"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(first))
    return info | {"images": images, "previous_run": (out / PREVIOUS_RUN).is_dir()}


def input_paths(settings: Settings) -> list[Path]:
    """Every file or folder that a run reads."""
    s_in, seg, sc, fd = settings.input, settings.segmentation, settings.screening, settings.fdflim
    paths = list(s_in.files) + [seg.labelmap, seg.classifier, sc.stage_positions_file, sc.manual_hits, fd.reference,
                                fd.background]
    return [Path(p).resolve() for p in paths if p]


def clear_plan(out: Path, keep: list[Path] = (), flat: bool = False) -> dict:
    """What a new run in this output folder would move away: {"folders": image result folders, "files": files of the
    run next to them, "blocked": reasons why it cannot (a file the new run reads lies inside a result folder)}. Files in
    `keep` (the inputs of the new run) are never moved. flat: the new run writes its one image directly in this folder."""
    out = Path(out).resolve()
    keep = [Path(k).resolve() for k in keep]
    folders = [d for d, _ in _image_folders(out) if d != out]
    blocked = [f"{k} is inside {d.name}{os.sep}, a result of the previous run that a new run moves away: move it out of "
               "the output folder first, or choose another output folder" for d in folders for k in keep if k.is_relative_to(d)]
    files = {out / n for n in _read_run_file(out).get("files", []) if (out / n).is_file() and (out / n).parent == out}
    files |= {p for p in out.iterdir() if p.is_file() and _RUN_OUTPUTS.fullmatch(p.name)} if out.is_dir() else set()
    names = [d.name for d in folders]
    if out.is_dir():
        image_files = {p for p in out.iterdir() if p.is_file() and _IMAGE_OUTPUTS.fullmatch(p.name)}
        image_dirs = [out / n for n in _IMAGE_FOLDERS if (out / n).is_dir()] + _readout_folders(out)
        was_flat = is_flat(out)
        if flat or was_flat:
            blocked += [f"{k} is a result file that a new run replaces: move it out of the folder first"
                        for k in keep if k in image_files or any(k.is_relative_to(d) for d in image_dirs)]
        if was_flat:
            files |= image_files
            names += [d.name for d in image_dirs]
        elif flat:  # not written by FAST-HIPPOS: never overwritten
            blocked += [f"{p} is not a result of FAST-HIPPOS, but a new run would write a file or folder of that name: "
                        "move it, or give the image another name" for p in [*sorted(image_files), *image_dirs] if p not in keep]
    files = sorted(p for p in files if p not in keep)
    return {"folders": names, "files": [p.name for p in files], "blocked": blocked}


def clear_run(out: Path, keep: list[Path] = (), flat: bool = False) -> list[str]:
    """Before a new run: move the results of the previous run to PREVIOUS_RUN (they are removed once the new run is
    complete; if it is not, they stay there). If PREVIOUS_RUN already exists, an earlier attempt did not finish: its
    partial results are removed and the complete run in PREVIOUS_RUN is kept. Raises ValueError when a file that the
    new run reads would be moved. Returns the names of what was moved (or removed)."""
    out = Path(out)
    plan = clear_plan(out, keep, flat)
    if plan["blocked"]:
        raise ValueError("\n".join(plan["blocked"]))
    prev = out / PREVIOUS_RUN
    if not plan["folders"] and not plan["files"]:
        return []  # nothing to move: no (empty) _previous_run
    if prev.is_dir() and _read_run_file(out).get("complete", True):
        shutil.rmtree(prev)  # left over from a complete run (its removal failed): the folder holds the newer run
    partial = prev.is_dir()
    prev.mkdir(exist_ok=True)
    for name in plan["folders"] + plan["files"]:
        src = out / name
        if partial:
            shutil.rmtree(src) if src.is_dir() else src.unlink()
        else:
            shutil.move(str(src), str(prev / name))
    return [n + "/" for n in plan["folders"]] + [n for n in plan["files"] if n not in _QUIET]


def _start_run_file(out: Path, settings: Settings, flat: bool = False) -> None:
    """run.json at the start of a run: not complete yet, and every file the run writes next to the image folders is
    added as soon as it exists (so that a run that does not finish leaves no unknown files)."""
    info = {"version": __version__, "started": time.strftime("%Y-%m-%d %H:%M"), "complete": False,
            "inputs": [str(f) for f in settings.input.files], "files": [], "images": [], "flat": flat}
    (Path(out) / RUN_FILE).write_text(json.dumps(info, indent=2), encoding="utf-8")


def _record_file(out: Path, name: str) -> None:
    info = _read_run_file(out)
    info["files"] = sorted(set(info.get("files", [])) | {name})
    (Path(out) / RUN_FILE).write_text(json.dumps(info, indent=2), encoding="utf-8")


def _write_run_file(out: Path, results: list[ImageResult], reapply: bool, started: str | None = None) -> None:
    """run.json when a run (or re-analysis) is complete; the previous run is then removed."""
    now = time.strftime("%Y-%m-%d %H:%M")
    info = _read_run_file(out)
    info |= {"version": __version__, "started": started or info.get("started", now), "complete": True,
             "images": [{"name": r.image, "folder": _relative(r.image_dir, out), "source": r.source, "cells": r.n_cells,
                         "index": r.index} for r in one_per_image(results)]}
    if reapply:
        info["reapplied"] = now
    (Path(out) / RUN_FILE).write_text(json.dumps(info, indent=2), encoding="utf-8")
    shutil.rmtree(Path(out) / PREVIOUS_RUN, ignore_errors=True)


OWN_NAMES = {"stimulation_frame": "stimulation frame", "calibration_frame": "calibration frame",
             "baseline_only": "baseline only", "no_calibration": "no calibration", "sensitivity": "detection threshold",
             "margin": "margin", "response_window": "response window", "response_window_anchor": "response window anchor",
             "response_window_margin": "response window margin"}
OWN_VALUES = {"after_stimulation": "after S", "before_calibration": "before C", True: "yes", False: "no"}


def _describe_own(own: dict) -> str:
    """'stimulation frame 148, calibration frame 1052, response window 20' (empty frames: automatic, or none)."""
    no_cal = bool(own.get("events", {}).get("no_calibration"))
    def value(k, v):
        if v is None:
            if k == "response_window":
                return "full"
            return "none" if k == "calibration_frame" and no_cal else "automatic"
        return OWN_VALUES.get(v, v) if isinstance(v, (bool, str)) else v
    return ", ".join(f"{OWN_NAMES.get(k, k)} {value(k, v)}" for section in own.values() for k, v in section.items())


def run_image_settings(out: Path) -> dict:
    """The per-image settings of the run in an output folder (Settings.image of its settings_used.json)."""
    try:
        return json.loads((Path(out) / "settings_used.json").read_text()).get("image", {}) or {}
    except (OSError, ValueError):
        return {}


def reapply_settings(out: Path, changes: dict) -> dict:
    """Settings for redoing the analysis in an output folder: those of the run in it (settings_used.json), with
    the event, screening and display settings taken from `changes`, key by key (the images, segmentation and traces
    stay those of the run, and so do the RUN_TIME_ONLY settings, which a re-analysis cannot change). A per-image part
    ("image") in `changes` replaces that of the run as a whole (the GUI and the dashboard send the complete set)."""
    out = Path(out).resolve()
    used = out / "settings_used.json"
    if not used.exists() or not run_info(out):
        raise ValueError(f"No analysis results in {out}: run the analysis first")
    base = json.loads(used.read_text())
    own_units = {sec: {k: base[sec][k] for k in keys if k in base.get(sec, {})} for sec, keys in UNIT_SETTINGS.items()}
    for section in REAPPLY_SECTIONS:
        if isinstance(changes.get(section), dict):
            kept = {k: base.get(section, {})[k] for k in RUN_TIME_ONLY.get(section, ()) if k in base.get(section, {})}
            base[section] = base.get(section, {}) | changes[section] | kept
    if isinstance(changes.get("image"), dict):
        base["image"] = changes["image"]
    # the own timing and gates of a readout can change (which readouts there are, and their names, only with a new run)
    theirs = {r.get("channel"): r for r in (changes.get("input") or {}).get("readouts") or []}
    names = {r["channel"]: r["name"] for _, found in _image_folders(out) for _, m in found if (r := m.get("readout"))}
    if not base["input"].get("readouts") and any(r.get(k) is not None for r in theirs.values() for k in READOUT_CHOICES):
        base["input"]["readouts"] = [{"name": n, "channel": c} for c, n in names.items()]  # (it was empty: every channel)
    _follow_names(base["screening"], {r.get("name") or f"ch{c}": names[c] for c, r in theirs.items() if c in names})
    for r in base["input"].get("readouts") or []:
        if r.get("channel") in theirs:
            r |= {k: theirs[r["channel"]].get(k) for k in READOUT_CHOICES}
    for key in ("experiment", "sample_label"):  # labels, not analysis settings: a re-analysis may set them (an empty
        if (changes.get("input") or {}).get(key):  # one, e.g. from a settings file without them, keeps the run's)
            base["input"][key] = changes["input"][key]
    # settings of another image type (e.g. of a lifetime sample, for a ratio sample): the run keeps the settings that
    # are in the units of its values (quality gates, hit criteria, colour range)
    src = (changes.get("input") or {}).get("modality")
    if src and src != base["input"].get("modality"):
        for sec, values in own_units.items():
            base.setdefault(sec, {}).update(values)
    # an experiment folder that was moved or copied: the folder the sample is in now
    exp = base["input"].get("experiment")
    if exp and Path(exp).resolve() != out.parent and _is_experiment(out.parent):
        base["input"]["experiment"] = str(out.parent)
    base["input"]["output"] = str(out)
    return base


def _follow_names(screening: dict, names: dict[str, str]) -> None:
    """Hit criteria (and the sort order) for results in which the readouts have other names: {name in the criteria: name
    in the results}. A readout keeps the name that it was analyzed with."""
    def follow(metric):
        name, dot, base = str(metric or "").partition(".")
        return f"{names[name]}.{base}" if dot and name in names else metric

    if screening.get("criteria"):
        screening["criteria"] = [c | {k: follow(c[k]) for k in ("metric", "metric2") if c.get(k)} for c in screening["criteria"]]
    if screening.get("sort_by"):
        screening["sort_by"] = follow(screening["sort_by"])


def set_sample_label(folder: Path, label: str | None) -> None:
    """The label of an analyzed image: only a name in the overviews, so nothing has to be analyzed again."""
    used = json.loads((Path(folder) / "settings_used.json").read_text())
    used.setdefault("input", {})["sample_label"] = label or None
    _write_settings(Path(folder), Settings.from_dict(used))


def _is_experiment(folder: Path) -> bool:
    from .experiment import read_overview_data

    try:
        return read_overview_data(folder / "index.html").get("kind") == "experiment"
    except (OSError, ValueError):
        return False


def _reg_channels(settings: Settings) -> list[int]:
    """1-based channels used for the bidirectional and drift correction."""
    c = settings.input.intensity_channel
    return [c, c + 1] if settings.input.modality in (Modality.TCSPC, Modality.RATIO) else [c]


def _stitch(folder: Path, settings: Settings, out: Path) -> ImageData:
    """Stitch a folder of tiles (bidirectional correction per tile, if on) and save the result in the output folder,
    where Fiji or a next run can use it as an ordinary stitched image."""
    from .stitch import stitch_folder

    p, sc = settings.preprocess, settings.screening
    lif = sc.stage_positions_file if sc.stage_positions_file and Path(sc.stage_positions_file).suffix.lower() == ".lif" else None
    image = stitch_folder(folder, lif, settings.input.pixel_size, p.bidirectional_axis if p.correct_bidirectional else None,
                          _reg_channels(settings))
    image.extra["stitched_file"] = _save_stitched(image, out)
    return image


def _save_stitched(image: ImageData, out: Path) -> str:
    path = out / f"{_safe(image.name)}{'' if image.name.endswith('_STITCHED') else '_STITCHED'}.tif"
    data = image.data
    if "raw_channels" in image.extra:  # the channels of the image itself (the fit stays in the .lif)
        data = data[:, : image.extra["raw_channels"]].astype(image.extra["raw_dtype"])
    write_tiff(path, data, "TCYX", image.pixel_size, image.frame_interval, image.info)
    log.info("Stitched image saved: %s", path)
    return path.name


def _close_logging() -> None:
    logger = logging.getLogger("fast_hippos")
    for h in list(logger.handlers):
        logger.removeHandler(h)
        h.close()


def _setup_logging(path: Path) -> None:
    logger = logging.getLogger("fast_hippos")
    logger.setLevel(logging.INFO)
    _close_logging()
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%H:%M:%S")
    for handler in (logging.FileHandler(path, mode="w", encoding="utf-8"), logging.StreamHandler()):
        handler.setFormatter(fmt)
        logger.addHandler(handler)


# ---------------------------------------------------------------- per image


def prepare_values(image: ImageData, settings: Settings) -> tuple[list[dict], list[tuple[np.ndarray, np.ndarray]]]:
    """The first steps of the analysis of an image, before the cells are found: the last frame, the bidirectional and
    drift corrections (image.data is changed), then the (intensity, lifetime or ratio) time-lapses of every FLIM
    readout, or of the one modality. Also used to export these images afterwards (export.py)."""
    s_in = settings.input
    if image.n_frames > 1 and (s_in.remove_last_frame or incomplete_last_frame(image.data)):
        if not s_in.remove_last_frame:
            log.info("The last frame is incomplete (the acquisition stopped while it was scanned): left out")
        image.data = image.data[:-1]
    reg_channels = _reg_channels(settings)
    stitched = stage.parse_stitched_info(image.info)
    if stitched is not None and stitched.bidirectional is not None:
        log.info("Bidirectional phase correction: done per tile when stitching (%.2f px)", stitched.bidirectional)
    elif settings.preprocess.correct_bidirectional or image.extra.get("bidirectional_scan"):
        if not settings.preprocess.correct_bidirectional:
            log.info("Bidirectional scanning (from the metadata): phase correction switched on")
        image.data, _ = preprocess.correct_bidirectional(image.data, reg_channels, settings.preprocess.bidirectional_axis)
    if settings.preprocess.correct_drift and image.n_frames > 1:
        p = settings.preprocess
        image.data, _ = preprocess.correct_drift(image.data, reg_channels, p.drift_reference, p.drift_edge_detect, p.drift_blur_sigma)

    readouts = chosen_readouts(settings, image)
    if readouts:
        log.info("%s: readout%s %s", "Linked fitted TIFFs" if s_in.readout_files else "LAS X fit", "s" if len(readouts) > 1 else "",
                 ", ".join(_describe_readout(r) for r in readouts))
        if any(r.get("fast_flim") for r in readouts):
            log.warning("This series has no LAS X fit: the values are the FAST FLIM of LAS X (the mean arrival time, about "
                        "1 ns higher than fitted lifetimes; compare them only with other series without a fit)")
        values = [modalities.lif_fit(image.channel(r["photons"]), image.channel(r["weighted"])) for r in readouts]
    else:
        values = [modalities.compute(image, s_in, settings.fdflim)]
    return readouts, values


def process_image(
    image: ImageData, index: int, settings: Settings, positions_all: np.ndarray | None = None, override: bool = True,
    flat: bool = False,
) -> list[ImageResult]:
    """Analyze one image: its result, or one per FLIM readout (none without cells)."""
    s_in, s_seg, s_disp = settings.input, settings.segmentation, settings.display
    readouts, values = prepare_values(image, settings)
    n_frames, height, width = values[0][0].shape
    pixel_size = s_in.pixel_size or image.pixel_size
    if not pixel_size:
        log.warning("Pixel size unknown; using 1 µm (set input.pixel_size)")
        pixel_size = 1.0
    frame_interval = image.frame_interval or s_in.default_frame_interval
    if not image.frame_interval:
        log.warning("Frame interval not found; using %.3g s", frame_interval)

    # segmentation: in all readouts together, so that a cell that is dim in one of them is found too
    projections = [segmentation.projection(inten, s_seg.start_frame, s_seg.end_frame) for inten, _ in values]
    proj = segmentation.combine(projections)
    if s_seg.channel is not None:
        seg_img = segmentation.projection(image.channel(s_seg.channel), s_seg.start_frame, s_seg.end_frame)
        if s_seg.method != "labelmap":
            log.info("Cells are found in channel %d", s_seg.channel)
    else:
        which = [i for i, r in enumerate(readouts) if r["channel"] == s_seg.readout] if s_seg.readout is not None else []
        if s_seg.readout is not None and len(values) > 1 and not which:
            log.warning("There is no readout ch%d to find the cells in: they are found in all readouts together", s_seg.readout)
        if which and len(values) > 1:
            seg_img = projections[which[0]]
            if s_seg.method != "labelmap":
                log.info("Cells are found in the readout %s", readouts[which[0]]["name"])
        else:
            seg_img = proj
            if len(values) > 1 and s_seg.method != "labelmap":
                log.info("Cells are found in the readouts together: %s", " + ".join(r["name"] for r in readouts))
    labels = segmentation.segment(seg_img, s_seg)
    # cell intensities as a mean per frame (in the units of the image), not the sum over the projected frames
    n_proj = len(range(n_frames)[slice(s_seg.start_frame or 0, None if s_seg.end_frame is None else s_seg.end_frame + 1)])
    mean_projs = [p / max(1, n_proj) for p in projections]
    min_area = segmentation.min_area(s_seg, pixel_size)
    labels = segmentation.filter_labels(labels, sum(mean_projs), min_area, s_seg.max_circularity, s_seg.min_cell_intensity)
    n = int(labels.max())
    log.info("%d cells", n)
    if n == 0:
        log.warning("No cells found in %s - skipped", image.name)
        return []
    stats = segmentation.cell_statistics(labels, mean_projs[0])
    additional = None
    if s_in.additional_channel:
        additional = kymograph.mean_intensity(image.channel(s_in.additional_channel), labels)

    # positions
    centroids = stats[["centroid_x_(px)", "centroid_y_(px)"]].to_numpy()
    positions = centroids
    if s_seg.classifier:
        from .pixel_classifier import predict_probability

        prob = predict_probability(proj, Path(s_seg.classifier), s_seg.classifier_class)
        positions = stage.refined_positions(labels, prob, centroids, s_seg.position_erosion)

    image_dir = Path(s_in.output) if flat else Path(s_in.output) / _safe(image.name)
    image_dir.mkdir(parents=True, exist_ok=True)
    several = len(readouts) > 1  # then each readout has a folder of its own, inside that of the image
    group = []
    for k, (inten, life) in enumerate(values):
        r = readouts[k] if readouts else None
        kymo = kymograph.cell_values(inten, life, labels, s_in.modality)
        out_dir = image_dir / readout_folder(r["name"]) if several else image_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        base = pd.DataFrame({
            "image": image.name, "tile": index, "cell": stats["label"].to_numpy(),
            "area_(px)": stats["area_(px)"].to_numpy(),
            "mean_intensity": segmentation.cell_statistics(labels, mean_projs[k])["mean_intensity"].to_numpy(),
            "circularity": stats["circularity"].to_numpy(),
            "centroid_x_(px)": centroids[:, 0], "centroid_y_(px)": centroids[:, 1],
            "position_x_(px)": positions[:, 0], "position_y_(px)": positions[:, 1],
            **{c: stats[c].to_numpy() for c in ("bbox_x0", "bbox_y0", "bbox_x1", "bbox_y1")},
        })
        base = with_area_um2(base, pixel_size)
        base["stage_x_(m)"] = base["stage_y_(m)"] = np.nan  # filled in by analyze (stage_to_rgn)
        group.append(ImageResult(
            name=f"{image.name} · {r['name']}" if several else image.name, out_dir=out_dir, index=index, pixel_size=pixel_size,
            frame_interval=frame_interval, shape=(n_frames, height, width), unit=modalities.UNITS[s_in.modality], kymo=kymo,
            kymo_smoothed=kymo, additional=additional, base=base,
            source=str(image.source) + (f" (series {image.extra['series']})" if "series" in image.extra else ""),
            readout=_readout_entry(r) | {"position": k} if r else None, image=image.name, image_dir=image_dir,
        ))
    _stage_geometry(group[0], image, positions_all, settings, override)
    for result in group:
        result.group = group
        for name in ("stage_xy", "tile_size", "tiles", "stage_info_block", "stage_known"):
            setattr(result, name, getattr(group[0], name))

    analyze(group[0], settings)
    from .dashboard import display_range

    addition = image.data[:, s_in.additional_channel - 1] if s_in.additional_channel else None
    for result, (inten, life), projection in zip(group, values, projections, strict=True):
        save_image_outputs(result, labels, settings)
        if several:
            (result.out_dir / READOUT_FILE).write_text(json.dumps(result.readout | {"image": image.name}, indent=2), encoding="utf-8")
        tiles_dir = result.out_dir / "tiles"
        if tiles_dir.exists():
            shutil.rmtree(tiles_dir)
        big = max(height, width) > s_disp.dashboard_max_size
        viewer = prepare(
            inten, life, projection, labels, display_range(result, settings),
            s_disp.dashboard_max_size, s_disp.dashboard_max_megapixels,
            tiles_dir if (big and s_disp.dashboard and s_disp.dashboard_tiles) else None,
            # the additional channel without a copy (the viewer takes only the frames it shows)
            additional=addition,
        )
        viewer.save(result.out_dir / "viewer.npz")  # the dashboard is written at the end of the run
    if several:  # what the readouts share: the cells
        _write_labels(image_dir, labels, group[0])
    save_image_cells(group)
    return group


# ---------------------------------------------------------------- several FLIM readouts of one image


def _empty_bottom_rows(frame: np.ndarray) -> int:
    """The number of rows at the bottom of a (C, Y, X) frame without any signal in any channel."""
    rows = np.flatnonzero(np.any(np.asarray(frame).reshape(-1, frame.shape[-2], frame.shape[-1]) != 0, axis=(0, 2)))
    return frame.shape[-2] if rows.size == 0 else frame.shape[-2] - 1 - int(rows[-1])


def incomplete_last_frame(data: np.ndarray) -> bool:
    """Whether the last frame of a (T, C, Y, X) time-lapse is incomplete: its bottom lines are empty, as when the
    acquisition was stopped during that frame, while the frame before has signal there."""
    if data.shape[0] < 2:
        return False
    return _empty_bottom_rows(data[-1]) > _empty_bottom_rows(data[-2])


def chosen_readouts(settings: Settings, image: ImageData) -> list[dict]:
    """The FLIM channels of the LAS X fit to analyze, in the order of the settings."""
    fits = image.extra.get("flim_fit") or []
    if not fits:
        return []
    if not settings.input.readouts:
        return [f | {"name": f"ch{f['channel']}"} for f in fits]
    out = []
    for r in settings.input.readouts:
        if r.use:
            fit = next((f for f in fits if f["channel"] == r.channel), None)
            if fit is None:
                log.warning("%s has no FLIM channel %d in its fit: readout %s left out", image.name, r.channel, r.name)
            else:
                out.append(fit | {"name": r.name.strip() or f"ch{r.channel}"})
    if not out:
        raise ValueError(f"{image.name}: none of the chosen readouts is in its LAS X fit")
    return out


def readout_folder(name: str) -> str:
    folder = safe_name(name).strip(" .") or "readout"
    return f"readout {folder}" if folder.lower() in (*_IMAGE_FOLDERS, PREVIOUS_RUN) else folder


def _same_file(a, b) -> bool:
    return os.path.normcase(os.path.abspath(str(a))) == os.path.normcase(os.path.abspath(str(b)))


def readout_file_for(settings: Settings, image_file) -> str | None:
    """The fitted TIFF linked to this image file as its second readout (input.readout_files), if any."""
    if settings.input.modality != Modality.TCSPC:
        return None
    return next((v for k, v in settings.input.readout_files.items() if _same_file(k, image_file)), None)


def link_readout_file(image: ImageData, settings: Settings) -> ImageData:
    """A fitted TIFF with a second fitted TIFF linked to it (input.readout_files): both become readouts, as the FLIM
    channels of a LAS X fit in a .lif. Per file the photons A1 + A2 and photons x lifetime A1 tau1 + A2 tau2 (with the
    taus of that readout) are added as channels, so that registration and the readouts work as for a .lif."""
    from .io import read_tiff

    linked = readout_file_for(settings, image.source)
    if linked is None:
        return image
    s_in = settings.input
    other = read_tiff(Path(linked), 0)
    a, b = image.data.shape, other.data.shape
    if (a[0], *a[2:]) != (b[0], *b[2:]):
        raise ValueError(f"{Path(linked).name} cannot be a readout of {image.source.name}: {b[0]} frames of {b[3]} x {b[2]} "
                         f"pixels, against {a[0]} frames of {a[3]} x {a[2]}")
    c = s_in.intensity_channel - 1
    if b[1] < c + 2:
        raise ValueError(f"{Path(linked).name} has {b[1]} channel(s): a fitted TCSPC image needs the two components in "
                         f"channels {c + 1} and {c + 2}")
    own = {r.channel: r for r in s_in.readouts}
    n, extra, fits = a[1], [], []
    for k, (src, path) in enumerate([(image.data, image.source), (other.data, Path(linked))], start=1):
        r = own.get(k)
        t1 = r.tau1 if r is not None and r.tau1 is not None else s_in.tau1
        t2 = r.tau2 if r is not None and r.tau2 is not None else s_in.tau2
        a1, a2 = src[:, c].astype(np.float32), src[:, c + 1].astype(np.float32)
        extra += [a1 + a2, a1 * t1 + a2 * t2]
        fits.append({"channel": k, "taus": [t1, t2], "fixed": True, "detector": Path(path).name, "emission_nm": None,
                     "photons": n + 2 * k - 1, "weighted": n + 2 * k})
    del other
    image.data = np.concatenate([image.data.astype(np.float32), np.stack(extra, axis=1)], axis=1)
    image.extra["flim_fit"] = fits
    return image


def _readout_entry(r: dict) -> dict:
    return {k: r[k] for k in ("name", "channel", "taus", "fixed", "detector", "emission_nm")} | (
        {"fast_flim": True} if r.get("fast_flim") else {})


def _describe_readout(r: dict) -> str:
    taus = ("FAST FLIM, no fit" if r.get("fast_flim") else " / ".join(f"{t:g}" for t in r["taus"]) + " ns" if r["fixed"] and r["taus"]
            else "free lifetimes")
    return f"{r['name']} (ch{r['channel']}, {taus})"


def one_per_image(results: list[ImageResult]) -> list[ImageResult]:
    """One result of every image, for what its readouts share (cells, positions, hits)."""
    return [r for r in results if r is r.group[0]]


def own_settings(settings: Settings, result: ImageResult) -> dict:
    """The own settings of an image (Settings.image): those of the image, and of this readout of it where it has some
    ('<image> · <readout>')."""
    out: dict[str, dict] = {}
    for name in dict.fromkeys([result.image, result.name]):
        for section, values in (settings.image.get(name) or {}).items():
            out[section] = out.get(section, {}) | values
    return out


def settings_of(result: ImageResult, settings: Settings) -> Settings:
    """The settings as they hold for one result: with the own timing and quality gates of its readout, the own settings of
    its image, and hit criteria that name a readout where the image has several."""
    s = copy.deepcopy(settings)
    sc = s.screening
    own = next((r for r in s.input.readouts if result.readout and r.channel == result.readout["channel"]), None)
    if own is not None:
        if own.stimulation_frame is not None:
            s.events.stimulation_frame = own.stimulation_frame
        if own.calibration_frame is not None:
            s.events.calibration_frame = own.calibration_frame
        if own.gates is not None:
            sc.baseline_calibration_diff, sc.max_baseline_deviation = own.gates.baseline_calibration_diff, own.gates.max_baseline_deviation
    if result.skip_calibration_gate and (own is None or own.gates is None):
        sc.baseline_calibration_diff = None
    for name in dict.fromkeys([result.image, result.name]):
        s = s.for_image(name)
    sc = s.screening
    sc.criteria = [replace(c, metric=_named_metric(c.metric, result), metric2=_named_metric(c.metric2, result)) for c in sc.criteria]
    sc.sort_by = _named_metric(sc.sort_by, result)
    return s


def _named_metric(name: str | None, result: ImageResult) -> str | None:
    """A cell value in a hit criterion as the table of this image has it. With several readouts a value of a readout is
    '<readout>.<metric>'; without a name (settings from before 0.1.0b9, or of an image with one readout) it is taken from
    the first one in the list, as it was then. With one readout it has no prefix."""
    if not name:
        return name
    if result.several:
        return f"{result.group[0].readout['name']}.{name}" if is_readout_metric(name) else name
    prefix = f"{result.readout['name']}." if result.readout else None
    return name.removeprefix(prefix) if prefix else name


def _readout_columns(result: ImageResult) -> pd.DataFrame:
    """What a readout says about the cells, for the tables of the image and of the other readouts: '<readout>.<metric>',
    and '<readout>.valid' (whether the cell passes its quality gates)."""
    cols = [m for m in result.cells if is_readout_metric(m) or m == "valid"]
    return result.cells[cols].reset_index(drop=True).rename(columns={m: f"{result.readout['name']}.{m}" for m in cols})


_safe = safe_name


def _stage_geometry(result: ImageResult, image: ImageData, positions_all: np.ndarray | None, settings: Settings,
                    override: bool = True):
    """Stage position of the image origin, tile size and tile outlines (only needed for screening)."""
    if not settings.screening.enabled:
        return
    _, height, width = result.shape
    px = result.pixel_size
    info = stage.parse_stitched_info(image.info)
    if info is not None and len(info.positions):
        n_tiles = info.n_tiles
        overlap = info.overlap
        tile_size = info.tile_size or stage.tile_size_from_image(width, height, px, n_tiles, overlap)
        positions = info.positions
        origin_xy = info.origin_xy
        log.info("Stitched image: %d x %d tiles, overlap %.1f %%", n_tiles[0], n_tiles[1], overlap * 100)
        result.stage_info_block = stage.stitched_info_block(stage.StageInfo(positions, n_tiles, tile_size, overlap,
                                                                            info.origin, info.bidirectional))
    else:
        # one image = one tile (fixes the macro dividing a single tile by the number of tiles, issue I16)
        tile_size = (width * px * 1e-6, height * px * 1e-6)
        if positions_all is not None and (override or image.stage_position is None):
            if result.index >= len(positions_all):
                raise ValueError(f"The stage positions file has {len(positions_all)} positions, but this is image "
                                 f"{result.index + 1} ({image.name}); give X and Y for every image")
            position = positions_all[result.index]
        elif image.stage_position is not None:
            position = image.stage_position
        else:
            log.warning("No stage position for %s: its hits will not go into the .rgn files", image.name)
            position = (0.0, 0.0)
            result.stage_known = False
        positions = np.array([position], dtype=float)
        origin_xy = tuple(positions[0])
    result.stage_xy = tuple(float(v) for v in origin_xy)
    result.tile_size = tuple(tile_size)
    w, h = tile_size
    result.tiles = [(-p[1] - w / 2, -p[0] - h / 2, w, h) for p in positions]


def stage_to_rgn(result: ImageResult, sc) -> None:
    """The stage positions of the cells (stage_x_(m), stage_y_(m), the coordinates of the .rgn files), from their pixel
    positions and the stage position of the image, with the axis convention of the settings."""
    base = result.base
    if result.stage_xy is None or result.tile_size is None or "position_x_(px)" not in base:
        base["stage_x_(m)"] = base["stage_y_(m)"] = np.nan
        return
    xy = base[["position_x_(px)", "position_y_(px)"]].to_numpy(dtype=float)
    absolute = stage.absolute_positions(xy, np.asarray(result.stage_xy), result.tile_size, result.pixel_size,
                                        sc.rgn_swap_xy, sc.rgn_invert_x, sc.rgn_invert_y)
    base["stage_x_(m)"], base["stage_y_(m)"] = absolute[:, 0], absolute[:, 1]


def analyze(result: ImageResult, settings: Settings) -> None:
    """Events, sorting, metrics, classification and hits (cheap; re-run by `reapply`) of an image, with its own settings
    where it has them (Settings.image). Several readouts are treated alike: they share the timing, each has its own
    metrics and quality gates, and the hits belong to the cell: valid in every readout, with criteria on any of them."""
    group = result.group
    if own := settings.image.get(result.image):
        log.info("Own settings of this image: %s", _describe_own(own))
    shared = _shared_events(group, settings)
    for r in group:
        _measure(r, settings, _events_of(r, shared, settings))
    _calibration_gates(group, settings)
    for r in group:
        _validate(r, settings)
    _find_hits(group, settings)


def _shared_events(group: list[ImageResult], settings: Settings) -> events.Events:
    """The timing of an image: from the settings, or detected in the population means of all its readouts together (an
    addition to the dish is at the same frame for all of them, but not every sensor shows it)."""
    s = settings.for_image(group[0].image).events
    traces = [(kymograph.population_mean(r.kymo), r.kymo) for r in group]  # (from the raw traces)
    if len(group) == 1:
        return events.determine(traces[0][0], settings_of(group[0], settings).events, traces[0][1])
    steps = events.shared_transitions(traces, s.sensitivity)
    ev = events.determine(traces[0][0], s, traces[0][1], found=[f for f, _ in steps], onset_traces=[t[0] for t in traces])
    seen = [f"{what} at frame {frame} ({group[k].readout['name']})" for what, frame, given in (
        ("stimulation", ev.stimulation, s.stimulation_frame), ("calibration", ev.calibration, s.calibration_frame))
        if frame is not None and given is None
        for k in [next((k for f, k in steps if 0 <= f - frame <= events.ONSET_MAX_BACK), None)] if k is not None]
    if seen:
        log.info("Used for all readouts: %s", ", ".join(seen))
    return ev


def _events_of(result: ImageResult, shared: events.Events, settings: Settings) -> events.Events:
    """The timing of one readout: the shared one, unless this readout has frames of its own in the settings."""
    result.shared_events, result.own_frames = shared, {}
    if not result.several:
        return shared
    s, e = settings.for_image(result.image).events, settings_of(result, settings).events
    result.own_frames = {k: getattr(e, k) for k in ("stimulation_frame", "calibration_frame") if getattr(e, k) != getattr(s, k)}
    if e == s:
        return copy.copy(shared)
    if e.baseline_only:
        return events.Events(shared.n_frames, baseline_only=True, margin=e.margin)
    stimulation = shared.stimulation if e.stimulation_frame is None else e.stimulation_frame
    calibration = None if e.no_calibration else shared.calibration if e.calibration_frame is None else e.calibration_frame
    log.info("%s has its own timing: stimulation frame %s, calibration frame %s", result.readout["name"], stimulation, calibration)
    return events.Events(shared.n_frames, stimulation, calibration, baseline_only=stimulation is None and calibration is None,
                         margin=e.margin)


def _measure(result: ImageResult, settings: Settings, ev: events.Events) -> None:
    """The metrics of one result, with this timing."""
    s = settings_of(result, settings)
    sc = s.screening
    stage_to_rgn(result, sc)
    result.kymo_smoothed = kymograph.smooth_time(result.kymo, s.display.smooth_traces,
                                                 kymograph.segment_starts(ev, s.display.smooth_mode,
                                                                          kymograph.population_median(result.kymo)))
    result.events = ev
    result.order = events.response_order(result.kymo, ev)
    metrics = screening.compute_metrics(result.hit_kymo, ev, sc, result.additional,
                                        screening.excluded_cells(result.image_dir, result.base["cell"]).to_numpy())
    cells = pd.concat([result.base.reset_index(drop=True), metrics.drop(columns="cell")], axis=1)
    if result.additional is not None and sc.classify_additional_channel:
        cells["class_additional"], result.classification_threshold = screening.classify_additional(
            cells["additional_channel_intensity"], sc.classification_threshold
        )
    rank = np.empty(result.n_cells, dtype=int)
    rank[result.order] = np.arange(result.n_cells)
    cells["response_rank"] = rank
    result.cells = cells


def _calibration_gates(group: list[ImageResult], settings: Settings) -> None:
    """The calibration is shared, but it need not be one for every sensor (ionomycin raises calcium, not cAMP): a gate on
    its response would reject every cell. A readout of which the typical cell does not reach the gate for all readouts,
    while that of another readout does, is checked without it. (When no readout reaches it, the gate stays: then the
    calibration itself did not work.)"""
    gate = settings.screening.baseline_calibration_diff
    reaches = [gate is not None and bool(r.cells["calibration_response"].median() >= gate[0]) for r in group]
    for r, ok in zip(group, reaches, strict=True):
        r.skip_calibration_gate = gate is not None and not ok and any(reaches)
        if r.skip_calibration_gate and settings_of(r, settings).screening.baseline_calibration_diff is None:
            log.warning("%s does not respond to the calibration: the calibration gate is not used for it (it can have its own "
                        "quality gates: set them in its dashboard)", r.readout["name"])


def _validate(result: ImageResult, settings: Settings) -> None:
    """Which cells pass the quality gates of this result."""
    cells, window = result.cells, result.events.calibration_window
    excluded = screening.excluded_cells(result.image_dir, cells["cell"])
    valid = screening.validity(cells, settings_of(result, settings).screening, window.stop > window.start) & ~excluded
    cells.insert(cells.columns.get_loc("response_rank"), "valid", valid)
    if excluded.any():  # (marked in the tables; without exclusions there is no such column)
        cells.insert(cells.columns.get_loc("valid") + 1, "excluded", excluded.astype(int))
        if result is result.group[0]:
            log.info("%d cells excluded by hand (%s): not valid, so no hits", excluded.sum(), screening.EXCLUDED_FILE)
    if result.several:
        log.info("%s: %d of %d cells pass its quality gates", result.readout["name"], cells["valid"].sum(), len(cells))


def _find_hits(group: list[ImageResult], settings: Settings) -> None:
    """The hits of an image: one list for all its readouts. A hit passes the quality gates of every readout, and the
    criteria, which can use the values of any of them."""
    first = group[0]
    sc = settings_of(first, settings).screening
    cells = first.cells
    if first.several:  # the cells of the image, with the values of all readouts side by side
        own = [c for c in cells if is_readout_metric(c) or c in ("valid", "response_rank")]
        cells = pd.concat([cells.drop(columns=own).reset_index(drop=True), *(_readout_columns(r) for r in group)], axis=1)
        cells["valid"] = np.logical_and.reduce([r.cells["valid"].to_numpy(dtype=bool) for r in group])
    rank = cells.pop("response_rank") if "response_rank" in cells else None
    if sc.enabled and sc.manual_hits:
        cells["hit"] = screening.manual_hits(Path(sc.manual_hits), first.image, cells["cell"])
        if "excluded" in cells:
            cells["hit"] &= cells["excluded"] == 0
    elif sc.enabled:
        cells = screening.find_hits(cells, sc, True, valid=cells["valid"])
    else:
        cells["hit"] = False
    if rank is not None:
        cells["response_rank"] = rank
    for r in group:
        r.image_cells = cells
        if first.several:
            r.cells["hit"] = cells["hit"].to_numpy()
    if first.several:  # each readout also has the values of the others (the dashboards, the tables)
        columns = {id(r): _readout_columns(r) for r in group}
        for r in group:
            r.cells = pd.concat([r.cells.reset_index(drop=True), *(columns[id(o)] for o in group if o is not r)], axis=1)
    else:
        first.cells = cells


# ---------------------------------------------------------------- saving / loading


def _write_labels(folder: Path, labels: np.ndarray, result: ImageResult) -> None:
    write_tiff(folder / "labels.tif", labels.astype(np.uint16 if labels.max() < 65536 else np.float32), "YX", result.pixel_size,
               info=result.stage_info_block)


def save_image_cells(group: list[ImageResult]) -> None:
    """The table of the cells of an image with several readouts, with the values of all of them (cells.tsv in its folder)."""
    if group[0].several:
        group[0].image_cells.to_csv(group[0].image_dir / "cells.tsv", sep="\t", index=False, float_format="%.6g")


def save_image_outputs(result: ImageResult, labels, settings: Settings) -> None:
    """What the program reads again, and the tables. Since 0.1.0b9 not the images it does not need (the lifetime
    time-lapse, the projection, the kymographs as TIFFs); with several readouts the segmentation is in the folder of
    the image only."""
    d, px, fi = result.out_dir, result.pixel_size, result.frame_interval
    if not result.several:
        _write_labels(d, labels, result)
    arrays = {"kymo": result.kymo} | ({"additional": result.additional} if result.additional is not None else {})
    np.savez_compressed(d / "traces.npz", **arrays)
    meta = {
        "name": result.name, "image": result.image, "index": result.index, "pixel_size_um": px, "frame_interval_s": fi,
        "shape": list(result.shape), "n_cells": result.n_cells, "unit": result.unit,
        "stage_xy_m": result.stage_xy, "tile_size_m": result.tile_size, "tiles": result.tiles,
        "stage_info_block": result.stage_info_block, "version": __version__, "source": result.source,
        "stage_known": result.stage_known, "readout": result.readout,
    }
    (d / "meta.json").write_text(json.dumps(meta, indent=2))
    result.base.to_csv(d / "cells_base.tsv", sep="\t", index=False)
    save_tables(result, settings)


def save_tables(result: ImageResult, settings: Settings) -> None:
    d = result.out_dir
    result.cells.to_csv(d / "cells.tsv", sep="\t", index=False, float_format="%.6g")
    (d / "events.json").write_text(json.dumps(result.events.to_dict(), indent=2))
    if settings.display.save_tables:
        time = np.arange(result.kymo.shape[0]) * result.frame_interval
        cols = [f"cell_{i:05d}" for i in range(1, result.n_cells + 1)]
        table = pd.DataFrame(result.kymo, columns=cols)
        table.insert(0, "time_s", time)
        table.to_csv(d / "lifetime_traces.tsv", sep="\t", index=False, float_format="%.6g")
        if result.additional is not None:
            add = pd.DataFrame(result.additional, columns=cols)
            add.insert(0, "time_s", time)
            add.to_csv(d / "additional_traces.tsv", sep="\t", index=False, float_format="%.6g")
    if settings.display.save_png_plots:
        from .dashboard import display_range

        ylim = None if settings.input.modality == Modality.INTENSITY else display_range(result, settings)
        hits = result.cells["hit"].to_numpy() if settings.screening.enabled else None
        plots.traces(d / "traces.png", result.kymo_smoothed, result.frame_interval, result.events, result.unit, ylim, hits, result.name)


def with_area_um2(base: pd.DataFrame, pixel_size: float) -> pd.DataFrame:
    """The cell area in µm² (area_(px) x pixel size²) next to area_(px); also for results saved before it existed."""
    if "area_(px)" in base and "area_(um2)" not in base:
        base = base.copy()
        base.insert(base.columns.get_loc("area_(px)") + 1, "area_(um2)", base["area_(px)"] * float(pixel_size) ** 2)
    return base


def load_result(d: Path) -> ImageResult:
    meta = json.loads((d / "meta.json").read_text())
    with np.load(d / "traces.npz") as z:
        kymo = z["kymo"]
        additional = z["additional"] if "additional" in z.files else None
    result = ImageResult(
        name=meta["name"], out_dir=d, index=meta["index"], pixel_size=meta["pixel_size_um"],
        frame_interval=meta["frame_interval_s"], shape=tuple(meta["shape"]), unit=meta["unit"],
        kymo=kymo, kymo_smoothed=kymo, additional=additional,
        base=with_area_um2(pd.read_csv(d / "cells_base.tsv", sep="\t").rename(columns=RENAMED_COLUMNS), meta["pixel_size_um"]),
        stage_xy=tuple(meta["stage_xy_m"]) if meta["stage_xy_m"] else None,
        tile_size=tuple(meta["tile_size_m"]) if meta["tile_size_m"] else None,
        tiles=[tuple(t) for t in meta["tiles"]], stage_info_block=meta["stage_info_block"],
        source=meta.get("source", ""), stage_known=meta.get("stage_known", True), readout=meta.get("readout"),
        image=meta.get("image") or meta["name"],
    )
    return result


def load_image(folders: list[Path]) -> list[ImageResult]:
    """The results of one image, one per readout (the folders of _image_folders)."""
    group = [load_result(d) for d in folders]
    for result in group:
        result.group = group
        if len(group) > 1:  # (results of before 0.1.0b9 only knew their image from readout.json)
            result.image = json.loads((result.out_dir / READOUT_FILE).read_text(encoding="utf-8"))["image"]
            result.name, result.image_dir = f"{result.image} · {result.readout['name']}", result.out_dir.parent
            result.base["image"] = result.image
    return group


def _write_dashboard(result: ImageResult, viewer: ViewerData, settings: Settings, route=None) -> None:
    if settings.display.dashboard:
        from .dashboard import write_image_dashboard

        write_image_dashboard(result, viewer, settings, route)


def _routes(results: list[ImageResult], out: Path) -> dict[str, list[list[int]]]:
    """Visiting order of the .rgn chunks per image, as row indices into result.cells (from hit_chunks.json)."""
    path = out / "hit_chunks.json"
    if not path.exists():
        return {}
    chunks = json.loads(path.read_text())
    routes = {}
    for r in results:
        index = {int(c): i for i, c in enumerate(r.cells["cell"])}
        routes[r.image] = [[index[int(c)] for im, c in zip(ch["image"], ch["cell"], strict=True)
                            if str(im) == r.image and int(c) in index] for ch in chunks]
    return routes


# ---------------------------------------------------------------- screening output (all images)


def write_screening_outputs(results: list[ImageResult], settings: Settings, out: Path) -> pd.DataFrame:
    names = {n for r in results for n in (r.name, r.image)}
    results = one_per_image(results)
    sc = settings_of(results[0], settings).screening  # (the sort order names a readout where the images have several)
    # remove hit files of an earlier run/reapply, so that no stale chunks remain next to the new ones
    stale = re.compile(r"(hits_\d+-\d+\.tsv|HITS_.*\.rgn|hit_positions\.png)")
    for p in out.iterdir():
        if p.is_file() and stale.fullmatch(p.name):
            p.unlink()
    all_cells = pd.concat([r.image_cells for r in results], ignore_index=True)
    coord_cols = [c for c in BASE_COLUMNS if c in all_cells.columns] + (
        ["additional_channel_intensity"] if "additional_channel_intensity" in all_cells else []
    ) + (["class_additional"] if "class_additional" in all_cells else [])
    all_cells[coord_cols].to_csv(out / "cell_coordinates.tsv", sep="\t", index=False, float_format="%.10g")

    hits = screening.sort_hits(all_cells[all_cells["hit"]].copy(), sc)
    hits.insert(0, "rank", np.arange(1, len(hits) + 1))
    hits.to_csv(out / "hits.tsv", sep="\t", index=False, float_format="%.10g")
    all_hits = hits
    run_name = _safe(results[0].image if len(results) == 1 else out.name)
    # only hits at real stage positions go to the microscope: (0, 0) stands in for a missing position
    unknown = [r.image for r in results if not r.stage_known]
    if unknown and len(hits):
        left_out = hits["image"].astype(str).isin(unknown)
        for name in unknown:
            n = int((hits["image"].astype(str) == name).sum())
            if n:
                log.warning("No stage position for %s: its %d hit%s are not in the .rgn files", name, n, "s" if n > 1 else "")
        hits = hits[~left_out]
    known = [r for r in results if r.stage_known] or results
    have_positions = hits[["stage_x_(m)", "stage_y_(m)"]].notna().all(axis=None) if len(hits) else False
    chunks: list[pd.DataFrame] = []
    if len(hits) and have_positions:
        size = max(1, sc.max_hits_per_rgn)
        one = len(hits) <= size  # one .rgn file: the hit list and HITS_<name>.rgn are those of the route, not twice
        if not one:
            stage.write_rgn(out / f"HITS_{run_name}.rgn", hits[["stage_x_(m)", "stage_y_(m)"]].to_numpy())
        # the routes are chained: the first starts near the first tile of the scan, every next one near the end
        # of the previous one
        first_tile = known[0].tiles[0] if known[0].tiles else None
        start = np.array([first_tile[0] + first_tile[2] / 2, first_tile[1] + first_tile[3] / 2]) if first_tile else None
        for k in range(math.ceil(len(hits) / size)):
            chunk = hits.iloc[k * size : (k + 1) * size]
            a, b = k * size + 1, k * size + len(chunk)
            if sc.optimize_path and len(chunk) > 2:
                order = stage.optimize_path(chunk[["stage_x_(m)", "stage_y_(m)"]].to_numpy(), sc.max_optimization_time, start)
                chunk = chunk.iloc[order]  # whole rows are reordered (fixes issue I9)
                start = chunk[["stage_x_(m)", "stage_y_(m)"]].to_numpy()[-1]
            chunk = chunk.copy()
            chunk.insert(1, "visit_order", np.arange(1, len(chunk) + 1))
            xy = chunk[["stage_x_(m)", "stage_y_(m)"]].to_numpy()
            rgn = f"HITS_{run_name}.rgn" if one else f"HITS_{run_name}_{a}-{b}.rgn"
            if one:  # the hit list (in the order of the ranks) gets the visiting order
                visits = dict(zip(chunk["rank"], chunk["visit_order"], strict=True))
                all_hits.insert(1, "visit_order", all_hits["rank"].map(visits).astype("Int64"))
                all_hits.to_csv(out / "hits.tsv", sep="\t", index=False, float_format="%.10g")
            else:
                chunk.to_csv(out / f"hits_{a}-{b}.tsv", sep="\t", index=False, float_format="%.10g")
            stage.write_rgn(out / rgn, xy)
            log.info("%s: %d positions, route %.1f mm%s", rgn, len(chunk),
                     1e3 * stage.path_length(xy, np.arange(len(xy))), " (optimized)" if sc.optimize_path and len(chunk) > 2 else "")
            chunks.append(chunk)
        tiles = [t for r in known for t in r.tiles]
        tiles = list(dict.fromkeys(tiles))
        plots.hit_positions(out / "hit_positions.png", chunks, tiles)
    elif len(hits):
        log.warning("Hits found but no stage positions: no .rgn files written")
    log.info("Screening total: %d hits in %d cells", len(all_hits), len(all_cells))
    for name in settings.image:
        if name not in names:
            log.warning("Own settings for image '%s' match no image of this run (images: %s)", name, ", ".join(sorted(names)))
    (out / "hit_chunks.json").write_text(
        json.dumps([{"image": c["image"].tolist(), "cell": c["cell"].tolist()} for c in chunks])
    )
    return all_hits
