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
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from . import __version__, events, kymograph, modalities, plots, preprocess, screening, segmentation, stage
from .config import GATES, RENAMED_COLUMNS, Modality, Settings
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
    # several FLIM readouts of one image: this one, the further ones (first readout) or the first one (a further readout)
    readout: dict | None = None
    secondaries: list[ImageResult] = field(default_factory=list)
    primary: ImageResult | None = None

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
    experiment is updated too, unless experiment_overview is off (re-applying all samples updates it once, at the end).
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
    log.info("FAST-HIPPOS (Python) %s%s", __version__, " - re-applying the analysis after segmentation" if reapply else "")
    if not reapply and moved:
        log.info("The results of the previous run in this folder were moved to %s%s (removed when this run is complete, "
                 "kept if it is not): %s", PREVIOUS_RUN, os.sep, ", ".join(moved))
    if not reapply:  # (a re-apply writes them when it is done: a failed one leaves the settings of the run)
        _write_settings(out, settings)

    results: list[ImageResult] = []
    if reapply:
        log.info("Re-applying stimulation detection, screening and dashboards to the %d image(s) of the run of %s "
                 "in this folder (segmentation and traces are kept): %s", len(info["images"]), info.get("started", "?"),
                 ", ".join(i["name"] for i in info["images"]))
        folders = _result_folders(out)
        for n, (folder, meta) in enumerate(folders, start=1):
            log.info("--- %s (%d of %d)", meta["name"], n, len(folders))
            result = load_result(folder)
            analyze(result, settings)
            save_tables(result, settings)
            for further in result.secondaries:
                save_tables(further, _further_settings(settings))
            results.append(result)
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
                                     settings.input.modality == Modality.TCSPC)
            for image in images:
                log.info("--- %s (file %d of %d: %s)", image.name, f, n_files, Path(path).name)
                image = link_readout_file(image, settings)
                if image.extra.get("tiles") and not Path(path).is_dir():  # a tile scan in a .lif, stitched
                    image.extra["stitched_file"] = _save_stitched(image, out)
                if "stitched_file" in image.extra:
                    _record_file(out, image.extra["stitched_file"])
                result = process_image(image, index, settings, positions_all, override, flat)
                if result is not None:
                    results.append(result)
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
        _write_dashboard(result, viewer, _for_readout(settings, result).for_image(result.name), routes.get(result.name))
        thumbs[result.name] = thumbnail(viewer.projection8)
        for further in result.secondaries:
            shown = copy.deepcopy(_for_readout(settings, further).for_image(further.name))
            shown.screening.criteria = []  # its hits are those of the first readout
            _write_dashboard(further, ViewerData.load(further.out_dir / "viewer.npz"), shown)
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
    """Re-apply the event, screening and display settings of `changes` to every sample of the experiment folder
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
        log.error("Not re-applied (they keep their earlier settings): %s", "; ".join(reasons))
    log.info("Done. %d of %d images re-applied; experiment overview in %s", len(folders) - len(failed), len(folders),
             experiment / "index.html")
    return failed


# ---------------------------------------------------------------- the run in an output folder

RUN_FILE = "run.json"  # the images of the run in an output folder, its input files and the files it wrote next to them
PREVIOUS_RUN = "_previous_run"  # where the last complete run waits while a new run is running (removed when it is done)
REAPPLY_SECTIONS = ("events", "screening", "display")  # what a re-apply may change
# settings in the units of the values (ns, a ratio, an intensity): not taken over from settings of another image type
UNIT_SETTINGS = {"screening": (*GATES, "criteria"), "display": ("min_lifetime", "max_lifetime")}
# settings in those sections that only take effect in a full run (overlay, dashboard image, stage positions): a re-apply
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
                            r"cells\.tsv|events\.json|lifetime_traces\.tsv|additional_traces\.tsv|viewer\.npz|dashboard\.html)")
_IMAGE_FOLDERS = ("frames", "tiles")
READOUT_FILE = "readout.json"  # marks the folder of a further FLIM readout, inside the folder of its image


def _image_meta(folder: Path) -> dict | None:
    """The meta.json of an image result that FAST-HIPPOS wrote (with a name and a version, and the traces next to it)."""
    try:
        meta = json.loads((folder / "meta.json").read_text())
    except (OSError, ValueError):
        return None
    return meta if isinstance(meta, dict) and "name" in meta and "version" in meta and (folder / "traces.npz").exists() else None


def _result_folders(out: Path) -> list[tuple[Path, dict]]:
    """The image results in an output folder, with their meta.json: the folder itself (a flat run of one image), or the
    folders of its images. Only what FAST-HIPPOS wrote: anything else in the folder is never touched, and neither are
    the previous run or the runs in subfolders (of an experiment folder)."""
    out = Path(out)
    if own := _image_meta(out):
        return [(out, own)]
    found = []
    for meta_path in sorted(out.glob("*/meta.json")):
        folder = meta_path.parent
        if folder.name != PREVIOUS_RUN and not (folder / RUN_FILE).exists() and (meta := _image_meta(folder)):
            found.append((folder, meta))
    return found


def _readout_folders(folder: Path) -> list[Path]:
    """The folders of the further FLIM readouts of an image."""
    return sorted(d for d in Path(folder).iterdir() if d.is_dir() and (d / READOUT_FILE).is_file())


def is_flat(out: Path) -> bool:
    """Whether the run in this folder has its one image directly in it."""
    return bool(_read_run_file(out).get("flat")) or _image_meta(Path(out)) is not None


def _read_run_file(out: Path) -> dict:
    try:
        info = json.loads((Path(out) / RUN_FILE).read_text(encoding="utf-8"))
        return info if isinstance(info, dict) else {}
    except (OSError, ValueError):
        return {}


def run_info(out: Path) -> dict | None:
    """The run in an output folder: {"started", "reapplied", "version", "complete", "inputs", "files", "images":
    [{"name", "folder", "source", "cells", "index"}], "previous_run"}; None if the folder holds no results. The images
    are read from the image folders themselves."""
    out = Path(out)
    folders = _result_folders(out)
    if not folders:
        return None
    images = sorted(({"name": m["name"], "folder": "." if d == out else d.name, "source": m.get("source", ""), "cells": m.get("n_cells"),
                      "index": m.get("index", 0)} for d, m in folders), key=lambda i: i["index"])
    info = _read_run_file(out)
    if "started" not in info:  # results of an earlier version: when the first image result was written
        first = min((d / "meta.json").stat().st_mtime for d, _ in folders)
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
    folders = [d for d, _ in _result_folders(out) if d != out]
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
    """run.json when a run (or re-apply) is complete; the previous run is then removed."""
    now = time.strftime("%Y-%m-%d %H:%M")
    info = _read_run_file(out)
    info |= {"version": __version__, "started": started or info.get("started", now), "complete": True,
             "images": [{"name": r.name, "folder": "." if r.out_dir == Path(out) else r.out_dir.name, "source": r.source, "cells": r.n_cells,
                         "index": r.index} for r in results]}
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
    """Settings for re-applying the analysis in an output folder: those of the run in it (settings_used.json), with
    the event, screening and display settings taken from `changes`, key by key (the images, segmentation and traces
    stay those of the run, and so do the RUN_TIME_ONLY settings, which a re-apply cannot change). A per-image part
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
    # the timing per readout can change (which readouts there are, and their names, only with a new run)
    frames = {r.get("channel"): r for r in (changes.get("input") or {}).get("readouts") or []}
    for r in base["input"].get("readouts") or []:
        if r.get("channel") in frames:
            r |= {k: frames[r["channel"]].get(k) for k in ("stimulation_frame", "calibration_frame")}
    for key in ("experiment", "sample_label"):  # labels, not analysis settings: a re-apply may set them (an empty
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


def process_image(
    image: ImageData, index: int, settings: Settings, positions_all: np.ndarray | None = None, override: bool = True,
    flat: bool = False,
) -> ImageResult | None:
    s_in, s_seg, s_disp = settings.input, settings.segmentation, settings.display
    if s_in.remove_last_frame and image.n_frames > 1:
        image.data = image.data[:-1]
    reg_channels = _reg_channels(settings)
    stitched = stage.parse_stitched_info(image.info)
    if stitched is not None and stitched.bidirectional is not None:
        log.info("Bidirectional phase correction: done per tile when stitching (%.2f px)", stitched.bidirectional)
    elif settings.preprocess.correct_bidirectional:
        image.data, _ = preprocess.correct_bidirectional(image.data, reg_channels, settings.preprocess.bidirectional_axis)
    if settings.preprocess.correct_drift and image.n_frames > 1:
        p = settings.preprocess
        image.data, _ = preprocess.correct_drift(image.data, reg_channels, p.drift_reference, p.drift_edge_detect, p.drift_blur_sigma)

    readouts = chosen_readouts(settings, image)
    if readouts:
        log.info("%s: readout%s %s", "Linked fitted TIFFs" if s_in.readout_files else "LAS X fit", "s" if len(readouts) > 1 else "",
                 ", ".join(_describe_readout(r) for r in readouts))
        intensity, lifetime = modalities.lif_fit(image.channel(readouts[0]["photons"]), image.channel(readouts[0]["weighted"]))
    else:
        intensity, lifetime = modalities.compute(image, s_in, settings.fdflim)
    n_frames, height, width = intensity.shape
    pixel_size = s_in.pixel_size or image.pixel_size
    if not pixel_size:
        log.warning("Pixel size unknown; using 1 µm (set input.pixel_size)")
        pixel_size = 1.0
    frame_interval = image.frame_interval or s_in.default_frame_interval
    if not image.frame_interval:
        log.warning("Frame interval not found; using %.3g s", frame_interval)

    # segmentation
    proj = segmentation.projection(intensity, s_seg.start_frame, s_seg.end_frame)
    seg_img = proj if s_seg.channel is None else segmentation.projection(image.channel(s_seg.channel), s_seg.start_frame, s_seg.end_frame)
    labels = segmentation.segment(seg_img, s_seg)
    # cell intensities as a mean per frame (in the units of the image), not the sum over the projected frames
    n_proj = len(range(intensity.shape[0])[slice(s_seg.start_frame or 0, None if s_seg.end_frame is None else s_seg.end_frame + 1)])
    mean_proj = proj / max(1, n_proj)
    labels = segmentation.filter_labels(labels, mean_proj, s_seg.min_cell_size, s_seg.max_circularity, s_seg.min_cell_intensity)
    n = int(labels.max())
    log.info("%d cells", n)
    if n == 0:
        log.warning("No cells found in %s - skipped", image.name)
        return None
    stats = segmentation.cell_statistics(labels, mean_proj)

    # traces
    kymo = kymograph.cell_values(intensity, lifetime, labels, s_in.modality)
    kymo_s = kymograph.smooth_time(kymo, s_disp.smooth_traces)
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

    out_dir = Path(s_in.output) if flat else Path(s_in.output) / _safe(image.name)
    out_dir.mkdir(parents=True, exist_ok=True)
    result = ImageResult(
        name=image.name, out_dir=out_dir, index=index, pixel_size=pixel_size, frame_interval=frame_interval,
        shape=(n_frames, height, width), unit=modalities.UNITS[s_in.modality], kymo=kymo, kymo_smoothed=kymo_s,
        additional=additional, base=pd.DataFrame(),
        source=str(image.source) + (f" (series {image.extra['series']})" if "series" in image.extra else ""),
    )
    _stage_geometry(result, image, positions_all, settings, override)
    base = pd.DataFrame({
        "image": image.name, "tile": index, "cell": stats["label"].to_numpy(),
        "area_(px)": stats["area_(px)"].to_numpy(), "mean_intensity": stats["mean_intensity"].to_numpy(),
        "circularity": stats["circularity"].to_numpy(),
        "centroid_x_(px)": centroids[:, 0], "centroid_y_(px)": centroids[:, 1],
        "position_x_(px)": positions[:, 0], "position_y_(px)": positions[:, 1],
        **{c: stats[c].to_numpy() for c in ("bbox_x0", "bbox_y0", "bbox_x1", "bbox_y1")},
    })
    base = with_area_um2(base, pixel_size)
    base["stage_x_(m)"] = base["stage_y_(m)"] = np.nan  # filled in by analyze (stage_to_rgn)
    result.base = base
    further = []  # (result, its images): the further readouts, on the same cells
    if readouts:
        result.readout = _readout_entry(readouts[0])
        for r in readouts[1:]:
            i2, l2 = modalities.lif_fit(image.channel(r["photons"]), image.channel(r["weighted"]))
            folder = out_dir / readout_folder(r["name"])
            folder.mkdir(parents=True, exist_ok=True)
            kymo2 = kymograph.cell_values(i2, l2, labels, s_in.modality)
            other = ImageResult(
                name=f"{image.name} · {r['name']}", out_dir=folder, index=index, pixel_size=pixel_size, frame_interval=frame_interval,
                shape=result.shape, unit=result.unit, kymo=kymo2, kymo_smoothed=kymograph.smooth_time(kymo2, s_disp.smooth_traces),
                additional=additional, base=base.copy(), source=result.source, stage_xy=result.stage_xy,
                tile_size=result.tile_size, tiles=result.tiles, stage_info_block=result.stage_info_block,
                stage_known=result.stage_known, readout=_readout_entry(r), primary=result)
            other.base["image"] = other.name
            result.secondaries.append(other)
            further.append((other, i2, l2))

    analyze(result, settings)
    save_image_outputs(result, labels, proj, lifetime, settings)
    from .dashboard import display_range

    addition = image.data[:, s_in.additional_channel - 1] if s_in.additional_channel else None
    for res, inten, life in [(result, intensity, lifetime), *further]:
        projection = proj
        if res is not result:
            projection = segmentation.projection(inten, s_seg.start_frame, s_seg.end_frame)
            save_image_outputs(res, labels, projection, life, _further_settings(settings))
            (res.out_dir / READOUT_FILE).write_text(json.dumps(res.readout | {"image": result.name}, indent=2), encoding="utf-8")
        tiles_dir = res.out_dir / "tiles"
        if tiles_dir.exists():
            shutil.rmtree(tiles_dir)
        big = max(height, width) > s_disp.dashboard_max_size
        viewer = prepare(
            inten, life, projection, labels, display_range(res, settings),
            s_disp.dashboard_max_size, s_disp.dashboard_max_megapixels,
            tiles_dir if (big and s_disp.dashboard and s_disp.dashboard_tiles) else None,
            # the additional channel without a copy (the viewer takes only the frames it shows)
            additional=addition,
        )
        viewer.save(res.out_dir / "viewer.npz")  # the dashboard is written at the end of the run
    return result


# ---------------------------------------------------------------- several FLIM readouts of one image


def chosen_readouts(settings: Settings, image: ImageData) -> list[dict]:
    """The FLIM channels of the LAS X fit to analyze, the first one being the first readout (its cells and hits)."""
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
    return {k: r[k] for k in ("name", "channel", "taus", "fixed", "detector", "emission_nm")}


def _describe_readout(r: dict) -> str:
    taus = " / ".join(f"{t:g}" for t in r["taus"]) + " ns" if r["fixed"] and r["taus"] else "free lifetimes"
    return f"{r['name']} (ch{r['channel']}, {taus})"


def _for_readout(settings: Settings, result: ImageResult) -> Settings:
    """The settings of a result, with the stimulation and calibration frames of its readout where it has its own."""
    if not result.readout:
        return settings
    own = next((r for r in settings.input.readouts if r.channel == result.readout["channel"]), None)
    if own is None or (own.stimulation_frame is None and own.calibration_frame is None):
        return settings
    s = copy.deepcopy(settings)
    if own.stimulation_frame is not None:
        s.events.stimulation_frame = own.stimulation_frame
    if own.calibration_frame is not None:
        s.events.calibration_frame = own.calibration_frame
    return s


def _further_settings(settings: Settings) -> Settings:
    """For measuring a further readout: its hits are those of the first readout, so no screening of its own."""
    s = copy.deepcopy(settings)
    s.screening.enabled = False
    s.screening.criteria = []
    s.screening.manual_hits = None
    s.screening.random_hits = None
    return s


READOUT_METRICS = ("baseline", "mean_during_response", "mean_response", "peak_during_response", "peak_response",
                   "mean_peak_response_ratio", "rise_time_(frames)", "late_early_response_ratio", "mean_during_calibration", "calibration_response")


def _metrics_of(result: ImageResult) -> pd.DataFrame:
    """The metrics of a readout as columns for the other readouts: '<readout>.<metric>'."""
    cols = [m for m in READOUT_METRICS if m in result.cells]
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
    """Events, sorting, metrics, classification and hits (cheap; re-run by `reapply`), with the image's own settings
    where it has them (Settings.image). With several readouts each has its own timing and metrics, and the hit criteria
    of the first readout can use the metrics of the others; every readout shows the same hits."""
    linked = None
    if result.secondaries:
        measured = _further_settings(settings)
        for further in result.secondaries:
            _analyze_one(further, measured)
        linked = pd.concat([_metrics_of(f) for f in result.secondaries], axis=1)
    _analyze_one(result, settings, linked)
    for further in result.secondaries:
        further.cells["hit"] = result.cells["hit"].to_numpy()
        others = [_metrics_of(result)] + [_metrics_of(f) for f in result.secondaries if f is not further]
        further.cells = pd.concat([further.cells.reset_index(drop=True), *others], axis=1)


def _analyze_one(result: ImageResult, settings: Settings, linked: pd.DataFrame | None = None) -> None:
    settings = _for_readout(settings, result)
    if settings.image.get(result.name):
        log.info("Own settings of this image: %s", _describe_own(settings.image[result.name]))
    settings = settings.for_image(result.name)
    sc = settings.screening
    stage_to_rgn(result, sc)
    ev = events.determine(kymograph.population_mean(result.kymo), settings.events, result.kymo)  # (from the raw traces)
    result.kymo_smoothed = kymograph.smooth_time(result.kymo, settings.display.smooth_traces,
                                                 kymograph.segment_starts(ev, settings.display.smooth_mode,
                                                                          kymograph.population_median(result.kymo)))
    result.events = ev
    result.order = events.response_order(result.kymo, ev)
    metrics = screening.compute_metrics(result.hit_kymo, ev, sc, result.additional)
    cells = pd.concat([result.base.reset_index(drop=True), metrics.drop(columns="cell")], axis=1)
    if linked is not None:
        cells = pd.concat([cells, linked], axis=1)
    if result.additional is not None and sc.classify_additional_channel:
        cells["class_additional"], result.classification_threshold = screening.classify_additional(
            cells["additional_channel_intensity"], sc.classification_threshold
        )
    has_cal = ev.calibration_window.stop > ev.calibration_window.start
    if sc.enabled and sc.manual_hits:
        cells["valid"] = screening.validity(cells, sc, has_cal)
        cells["hit"] = screening.manual_hits(Path(sc.manual_hits), result.name, cells["cell"])
    elif sc.enabled:
        cells = screening.find_hits(cells, sc, has_cal)
    else:
        cells["valid"] = screening.validity(cells, sc, has_cal)
        cells["hit"] = False
    rank = np.empty(result.n_cells, dtype=int)
    rank[result.order] = np.arange(result.n_cells)
    cells["response_rank"] = rank
    result.cells = cells


# ---------------------------------------------------------------- saving / loading


def save_image_outputs(result: ImageResult, labels, projection, lifetime, settings: Settings) -> None:
    d, px, fi = result.out_dir, result.pixel_size, result.frame_interval
    write_tiff(d / "labels.tif", labels.astype(np.uint16 if labels.max() < 65536 else np.float32), "YX", px, info=result.stage_info_block)
    write_tiff(d / "intensity_projection.tif", projection, "YX", px)
    write_tiff(d / "weighted_lifetime.tif", np.nan_to_num(lifetime), "TYX", px, fi)
    write_tiff(d / "kymograph.tif", result.kymo, "YX")
    write_tiff(d / "kymograph_smoothed.tif", result.kymo_smoothed, "YX")
    if result.additional is not None:
        write_tiff(d / "kymograph_additional.tif", result.additional, "YX")
    arrays = {"kymo": result.kymo} | ({"additional": result.additional} if result.additional is not None else {})
    np.savez_compressed(d / "traces.npz", **arrays)
    meta = {
        "name": result.name, "index": result.index, "pixel_size_um": px, "frame_interval_s": fi,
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
    write_tiff(d / "kymograph_sorted.tif", result.kymo[:, result.order], "YX")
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
    )
    if result.readout and not (d / READOUT_FILE).exists():  # the first readout: with the further ones
        result.secondaries = [load_result(f) for f in _readout_folders(d)]
        for further in result.secondaries:
            further.primary = result
    return result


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
        routes[r.name] = [[index[int(c)] for im, c in zip(ch["image"], ch["cell"], strict=True)
                           if str(im) == r.name and int(c) in index] for ch in chunks]
    return routes


# ---------------------------------------------------------------- screening output (all images)


def write_screening_outputs(results: list[ImageResult], settings: Settings, out: Path) -> pd.DataFrame:
    sc = settings.screening
    # remove hit files of an earlier run/reapply, so that no stale chunks remain next to the new ones
    stale = re.compile(r"(hits_\d+-\d+\.tsv|HITS_.*\.rgn|hit_positions\.png)")
    for p in out.iterdir():
        if p.is_file() and stale.fullmatch(p.name):
            p.unlink()
    all_cells = pd.concat([r.cells for r in results], ignore_index=True)
    coord_cols = [c for c in BASE_COLUMNS if c in all_cells.columns] + (
        ["additional_channel_intensity"] if "additional_channel_intensity" in all_cells else []
    ) + (["class_additional"] if "class_additional" in all_cells else [])
    all_cells[coord_cols].to_csv(out / "cell_coordinates.tsv", sep="\t", index=False, float_format="%.10g")

    hits = screening.sort_hits(all_cells[all_cells["hit"]].copy(), sc)
    hits.insert(0, "rank", np.arange(1, len(hits) + 1))
    hits.to_csv(out / "hits.tsv", sep="\t", index=False, float_format="%.10g")
    all_hits = hits
    run_name = _safe(results[0].name if len(results) == 1 else out.name)
    # only hits at real stage positions go to the microscope: (0, 0) stands in for a missing position
    unknown = [r.name for r in results if not r.stage_known]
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
        stage.write_rgn(out / f"HITS_{run_name}.rgn", hits[["stage_x_(m)", "stage_y_(m)"]].to_numpy())
        size = max(1, sc.max_hits_per_rgn)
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
            chunk.to_csv(out / f"hits_{a}-{b}.tsv", sep="\t", index=False, float_format="%.10g")
            xy = chunk[["stage_x_(m)", "stage_y_(m)"]].to_numpy()
            stage.write_rgn(out / f"HITS_{run_name}_{a}-{b}.rgn", xy)
            log.info("HITS_%s_%d-%d.rgn: %d positions, route %.1f mm%s", run_name, a, b, len(chunk),
                     1e3 * stage.path_length(xy, np.arange(len(xy))), " (optimized)" if sc.optimize_path and len(chunk) > 2 else "")
            chunks.append(chunk)
        tiles = [t for r in known for t in r.tiles]
        tiles = list(dict.fromkeys(tiles))
        plots.hit_positions(out / "hit_positions.png", chunks, tiles)
    elif len(hits):
        log.warning("Hits found but no stage positions: no .rgn files written")
    log.info("Screening total: %d hits in %d cells", len(all_hits), len(all_cells))
    names = {r.name for r in results} | {f.name for r in results for f in r.secondaries}
    for name in settings.image:
        if name not in names:
            log.warning("Own settings for image '%s' match no image of this run (images: %s)", name, ", ".join(sorted(names)))
    (out / "hit_chunks.json").write_text(
        json.dumps([{"image": c["image"].tolist(), "cell": c["cell"].tolist()} for c in chunks])
    )
    return all_hits
