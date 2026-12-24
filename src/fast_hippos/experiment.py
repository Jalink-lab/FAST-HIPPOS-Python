"""A screen of several samples: one run (output folder) per sample, all inside one experiment folder.

The experiment folder gets its own overview (index.html, with experiment_summary.tsv): the images of all its samples
in one table, with the same plots as the overview of a run, and a warning when the samples were not all analyzed with
the same settings. It is made from the overviews of the runs (their index.html holds all the data it needs), and
updated after every run and re-analysis of a sample in the folder (pipeline.run).
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import pandas as pd

from . import __version__
from .config import new_column, page_names
from .overview import QC, _flags, _level, summary_table

log = logging.getLogger(__name__)

SUMMARY_FILE = "experiment_summary.tsv"
LOG_FILE = "experiment_log.txt"  # of the last "Re-analyze all series"
IMAGES_FILE = "fast_hippos_experiment.json"  # the images of the experiment in the window, also those not analyzed yet
LOCK_FILE = "fast_hippos_lock.json"  # a finished experiment: read-only (who locked it, and when)

# settings that make no difference to how comparable the samples are (paths, output, display, .rgn files, ...)
NOT_COMPARED = {
    "input": {"files", "output", "experiment", "sample_label", "series", "readout_files"},
    # min_cell_size: the smallest cell in pixels of settings files of before 0.1.0b9 (now min_cell_diameter, in µm)
    "segmentation": {"cellpose3_python", "cellpose4_python", "use_gpu", "min_cell_size"},
    "screening": {"stage_positions_file", "n_tiles", "tile_overlap", "max_hits_per_rgn", "optimize_path",
                  "max_optimization_time", "random_seed", "rgn_swap_xy", "rgn_invert_x", "rgn_invert_y",
                  "sort_by", "sort_descending", "manual_hits"},
}
COMPARED_DISPLAY = {"smooth_traces", "smooth_mode"}  # of [display], only this changes the analysis
SKIPPED_SECTIONS = {"image"}  # own settings of single images are deliberate differences


def is_run_folder(folder: Path) -> bool:
    return (folder / "run.json").is_file() and (folder / "index.html").is_file() and (folder / "settings_used.json").is_file()


def run_folders(experiment: Path) -> list[Path]:
    """The output folders (runs) of the samples: the subfolders with a run in them, by name."""
    experiment = Path(experiment)
    if not experiment.is_dir():
        return []
    return sorted((d for d in experiment.iterdir() if d.is_dir() and not d.name.startswith("_") and is_run_folder(d)),
                  key=lambda d: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", d.name.lower())])


def lock_info(experiment: Path) -> dict | None:
    """Who locked the experiment and when ({'name', 'date', 'note'}), or None when it is not locked."""
    try:
        data = json.loads((Path(experiment) / LOCK_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None if not (Path(experiment) / LOCK_FILE).exists() else {"name": "?", "date": "", "note": ""}
    return {"name": str(data.get("name") or "?"), "date": str(data.get("date") or ""), "note": str(data.get("note") or "")}


def lock_of(folder: Path) -> dict | None:
    """The lock of the experiment that a folder is, or that it is a sample of (the folder of a run, or of a readout
    inside it); None when it is not in a locked experiment."""
    folder = Path(folder)
    for f in [folder, *folder.parents][:3]:
        if (f / LOCK_FILE).exists():
            return lock_info(f)
    return None


def check_unlocked(folder: Path | str | None) -> None:
    """Refuse to change the results of a locked experiment."""
    lock = lock_of(Path(folder)) if folder else None
    if lock:
        raise ValueError(f"The experiment is locked ({lock['name']}, {lock['date']}): unlock it, or save it as a copy, to "
                         "change its results")


def lock_experiment(experiment: Path, name: str, note: str = "") -> dict:
    """Lock a finished experiment: a typed name (one shared account on the microscope computer) and the date."""
    import datetime

    name = (name or "").strip()
    if not name:
        raise ValueError("Type your name to lock the experiment")
    if not Path(experiment).is_dir():
        raise ValueError(f"No experiment folder {experiment}")
    data = {"name": name[:80], "date": datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M"), "note": (note or "").strip()[:300]}
    (Path(experiment) / LOCK_FILE).write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data


def unlock_experiment(experiment: Path) -> None:
    (Path(experiment) / LOCK_FILE).unlink(missing_ok=True)


def copy_experiment(experiment: Path, target: Path) -> None:
    """A copy of an experiment, not locked, to go on with (the previous runs of its samples are left out)."""
    import shutil

    experiment, target = Path(experiment).resolve(), Path(target).resolve()
    if not experiment.is_dir():
        raise ValueError(f"No experiment folder {experiment}")
    if target == experiment or experiment in target.parents:
        raise ValueError("Choose a folder outside the experiment for the copy")
    if target.exists() and any(target.iterdir()):
        raise ValueError(f"{target} is not empty: choose a new or empty folder for the copy")
    shutil.copytree(experiment, target, dirs_exist_ok=True,
                    ignore=lambda d, names: [n for n in names if n in (LOCK_FILE, "_previous_run")])


def in_experiment(out: Path, experiment: Path | None) -> bool:
    """Whether an output folder is a sample of the experiment (a folder directly inside it)."""
    if not experiment:
        return False
    try:
        return Path(out).resolve().parent == Path(experiment).resolve()
    except OSError:
        return False


def read_image_list(experiment: Path) -> list[dict]:
    """The images added to this experiment in the window: [{file, series, name, label, use}]. Empty for an experiment
    without the file (from an earlier version: the window then lists its analyzed images)."""
    try:
        data = json.loads((Path(experiment) / IMAGES_FILE).read_text(encoding="utf-8"))
        images = data.get("images", [])
    except (OSError, ValueError, AttributeError):
        return []
    return [_image_entry(i) for i in images if isinstance(i, dict) and i.get("file") and i.get("name")]


def _image_entry(image: dict) -> dict:
    series = image.get("series")
    entry = {"file": str(image["file"]), "series": None if series is None else int(series), "name": str(image["name"]),
             "label": str(image.get("label") or "")}
    if isinstance(image.get("series_name"), str):
        entry["series_name"] = image["series_name"]
    if isinstance(image.get("use"), bool):  # (no value: ticked unless it has results)
        entry["use"] = image["use"]
    if isinstance(image.get("readout_file"), str) and image["readout_file"]:  # a linked fitted TIFF: a second readout
        entry["readout_file"] = image["readout_file"]
    return entry


def write_image_list(experiment: Path, images: list[dict]) -> None:
    """Keep the images of the experiment in its folder (written whole, so that a crash leaves the previous list)."""
    experiment = Path(experiment)
    if not experiment.is_dir():
        raise ValueError(f"No experiment folder {experiment}")
    data = {"version": __version__, "images": [_image_entry(i) for i in images]}
    temporary = experiment / (IMAGES_FILE + ".tmp")
    temporary.write_text(json.dumps(data, indent=1), encoding="utf-8")
    temporary.replace(experiment / IMAGES_FILE)


def read_overview_data(index_html: Path) -> dict:
    """The data embedded in an overview page (written by overview.write_overview)."""
    page = Path(index_html).read_text(encoding="utf-8")
    m = re.search(r'<script id="fh-data" type="application/json">(.*?)</script>', page, re.DOTALL)
    if not m:
        raise ValueError(f"{index_html}: no overview data")
    return _current_names(json.loads(m.group(1).replace("<\\/", "</")))


def _current_names(data: dict) -> dict:
    """Overview data of an earlier version: its cell values under their current names (config.RENAMED_COLUMNS)."""
    for im in data.get("images", []):
        im.setdefault("of", im.get("name"))
        im.setdefault("readout", None)
        im.setdefault("n_valid_image", im.get("n_valid"))
        im.setdefault("y_range", data.get("y_range"))
        if isinstance(im.get("cells"), dict):
            im["cells"] = {new_column(k): v for k, v in im["cells"].items()}
    if isinstance(data.get("metrics"), dict):
        data["metrics"] = {new_column(k): v for k, v in data["metrics"].items()}
    if data.get("response_metric"):
        data["response_metric"] = new_column(data["response_metric"])
    for c in data.get("criteria", []):
        for k in ("metric", "metric2"):
            if c.get(k):
                c[k] = new_column(c[k])
    return data


def comparable_settings(settings: dict) -> dict[str, object]:
    """The settings of a run that matter for comparing samples, as {'section.key': value}."""
    out = {}
    for section, values in settings.items():
        if section in SKIPPED_SECTIONS or not isinstance(values, dict):
            continue
        for key, value in values.items():
            if section == "display" and key not in COMPARED_DISPLAY:
                continue
            if key in NOT_COMPARED.get(section, set()):
                continue
            out[f"{section}.{key}"] = [_readout_settings(r) for r in value] if (section, key) == ("input", "readouts") and value else value
    return out


def _readout_settings(r: dict) -> dict:
    """The settings of a FLIM readout that were given (settings of an earlier version do not have all of them)."""
    out = {k: v for k, v in r.items() if v is not None and (k, v) != ("use", True)}
    if r.get("gates"):
        out["gates"] = {k: v or None for k, v in r["gates"].items()}
    return out


def settings_differences(by_run: dict[str, dict]) -> list[dict]:
    """The settings that differ between runs: [{'setting', 'values': {run: value}}], in the order of the settings."""
    flat = {run: comparable_settings(s) for run, s in by_run.items()}
    keys = list(dict.fromkeys(k for f in flat.values() for k in f))
    diffs = []
    for key in keys:
        values = {run: f.get(key) for run, f in flat.items()}
        if len({json.dumps(v, sort_keys=True, default=str) for v in values.values()}) > 1:
            diffs.append({"setting": key, "values": values})
    return diffs


def _reappliable(diff: dict) -> bool:
    """Whether a re-analysis can make this setting the same: also the frames and the quality gates of a readout."""
    from .pipeline import READOUT_CHOICES, REAPPLY_SECTIONS

    if diff["setting"] == "input.readouts":
        return len({json.dumps([{k: v for k, v in r.items() if k not in READOUT_CHOICES} for r in rs or []], sort_keys=True)
                    for rs in diff["values"].values()}) == 1
    return diff["setting"].split(".")[0] in REAPPLY_SECTIONS


def _short(value) -> str:
    if value is None:
        return "empty"
    if isinstance(value, list) and value and isinstance(value[0], dict) and "channel" in value[0]:  # FLIM readouts
        return "; ".join(" ".join([str(r.get("name") or f"ch{r['channel']}"), *(
            f"{k.replace('_', ' ')} {json.dumps(v)}" for k, v in r.items() if k not in ("name", "channel"))]) for r in value)
    if isinstance(value, list) and value and isinstance(value[0], dict):  # criteria
        from .screening import criterion_text

        return "; ".join(f"{c.get('logic') or ''} {criterion_text(c)}" for c in value).strip()
    return json.dumps(value, default=str) if not isinstance(value, str) else value


def _label(key: str) -> str:
    """The name of a setting in the window ('Hit criteria'), or its key."""
    try:
        from .gui import FIELDS

        return FIELDS.get(key, {}).get("label") or key
    except Exception:  # noqa: BLE001 - only a nicer name
        return key


def describe_differences(diffs: list[dict], max_runs: int = 6) -> list[str]:
    """One readable line per differing setting: 'Hit criteria (screening.criteria) — A: …; B, C: …'."""
    lines = []
    for d in diffs:
        groups: dict[str, list[str]] = {}
        for run, v in d["values"].items():
            groups.setdefault(_short(v), []).append(run)
        parts = []
        for v, runs in groups.items():
            names = ", ".join(runs[:max_runs]) + (f" and {len(runs) - max_runs} more" if len(runs) > max_runs else "")
            parts.append(f"{names}: {v}")
        name = _label(d["setting"])
        lines.append((f"{name} ({d['setting']})" if name != d["setting"] else name) + " — " + " · ".join(parts))
    return lines


def build_experiment_data(experiment: Path, failed: list[str] | None = None) -> dict:
    """The overview data of all samples of an experiment folder (the images of all runs, with their sample)."""
    from .pipeline import _image_folders

    experiment = Path(experiment)
    runs = run_folders(experiment)
    images, settings_by_run, notes, run_list = [], {}, [], []
    first: dict | None = None
    names = set()
    y_lo, y_hi = [], []
    earlier = []  # images with several readouts, analyzed when the overview only had the first one
    for folder in runs:
        try:
            data = read_overview_data(folder / "index.html")
            settings = json.loads((folder / "settings_used.json").read_text())
        except (OSError, ValueError) as e:
            notes.append(f"{folder.name} is left out: its overview cannot be read ({e})")
            continue
        first = first or data
        settings_by_run[folder.name] = settings
        label = (settings.get("input") or {}).get("sample_label") or ""
        run_list.append({"name": folder.name, "href": f"{folder.name}/index.html", "label": label,
                         "started": data.get("started"), "reapplied": data.get("reapplied"), "n_images": len({im["of"] for im in data["images"]})})
        y_lo.append(data["y_range"][0]); y_hi.append(data["y_range"][1])
        n_images = len({im["of"] for im in data["images"]})
        if not any(im["readout"] for im in data["images"]) and any(len(found) > 1 for _, found in _image_folders(folder)):
            earlier.append(folder.name)
        for im in data["images"]:
            im = dict(im)
            im["image"] = im["of"]  # its own name (the tables); "name" is unique in the page
            # in the window every image has a folder of its own, named as the image (or renamed): that name
            im["of"] = folder.name if n_images == 1 else f"{folder.name}: {im['of']}"
            im["name"] = im["of"] + (f" · {im['readout']}" if im["readout"] else "")
            im["screened"] = bool(data.get("screening"))  # hits only for images that were screened
            names.add(im["name"])
            im["sample"], im["label"] = folder.name, label
            im["run_started"] = data.get("started")
            if im.get("href"):
                im["href"] = f"{folder.name}/{im['href']}"
            images.append(im)
    numbers = {name: k for k, name in enumerate(dict.fromkeys(im["of"] for im in images))}
    for im in images:
        im["index"] = numbers[im["of"]]  # (the readouts of an image have its number)
    for name in dict.fromkeys(im["readout"] for im in images):  # one range per readout, over all images
        mine = [im for im in images if im["readout"] == name]
        lo, hi = min(im["y_range"][0] for im in mine), max(im["y_range"][1] for im in mine)
        for im in mine:
            im["y_range"] = [lo, hi]
    if earlier:
        notes.append(f"Only the first FLIM readout is shown of {', '.join(earlier)}: analyzed with an earlier version. "
                     "'Re-analyze all series' in the FAST-HIPPOS window adds the other readouts.")
    # QC flags compared with all samples of the experiment
    stim = [i["events"]["stimulation"] for i in images if i["events"]["stimulation"] is not None]
    stats = {"n_images": len({im["of"] for im in images}),
             "median_cells": float(pd.Series([i["n_cells"] for i in images]).median()) if images else 0,
             "with_stimulation": len({i["of"] for i in images if i["events"]["stimulation"] is not None}),
             "with_calibration": len({i["of"] for i in images if i["events"]["calibration"] is not None}),
             "stimulation_mode": max(set(stim), key=stim.count) if stim else None}
    screening = any(im["screened"] for im in images)
    for im in images:
        im["flags"] = [{"key": f, "level": _level(f, im), "text": QC[f]} for f in _flags(im, stats, im["screened"])]
    diffs = settings_differences(settings_by_run)
    if diffs:
        fixable = any(map(_reappliable, diffs))
        fixed_only = not all(map(_reappliable, diffs))
        notes.insert(0, "The images were not all analyzed with the same settings, so their results are not fully "
                        "comparable: " + " | ".join(describe_differences(diffs)) + "."
                        + (" 'Re-analyze all series' in the FAST-HIPPOS window makes the stimulation, screening and "
                           "display settings the same." if fixable else "")
                        + (" Other settings (segmentation, traces, image type, …) only change by analyzing those images "
                           "again." if fixed_only else ""))
    if failed:
        notes.insert(0, f"Not re-analyzed (the last 'Re-analyze all series' failed for them; they keep their earlier "
                        f"results): {', '.join(failed)}. See experiment_log.txt.")
    units = {i.get("unit") for i in images if i.get("unit")}
    if len(units) > 1:
        notes.append("The images hold different kinds of values: " + ", ".join(sorted(units)))
    base = first or {}
    return {
        "version": __version__, "names": page_names(), "kind": "experiment", "title": experiment.name, "screening": screening,
        "unit": base.get("unit", ""), "is_lifetime": base.get("is_lifetime", False),
        "response_metric": base.get("response_metric", "peak_response"), "criteria": base.get("criteria", []),
        "max_hits_per_rgn": base.get("max_hits_per_rgn", 1000), "optimize_path": base.get("optimize_path", True),
        "metrics": base.get("metrics", {}), "qc": QC, "bands": base.get("bands", []), "max_cells": base.get("max_cells"),
        "y_range": [min(y_lo), max(y_hi)] if y_lo else [0, 1],
        "started": min((r["started"] for r in run_list if r["started"]), default=None), "reapplied": None,
        "chunks": [], "files": ([SUMMARY_FILE] if images else []) + [f for f in [LOG_FILE] if (experiment / f).exists()],
        "runs": run_list, "notes": notes,
        "differences": diffs, "images": images,
    }


def write_experiment_overview(experiment: Path, failed: list[str] | None = None) -> Path | None:
    """index.html (the overview of all samples) and experiment_summary.tsv in the experiment folder; None when the
    folder holds no runs yet. failed: samples whose re-analysis failed (noted on the page)."""
    from .dashboard import _bundle, _embed
    from .overview import OVERVIEW_JS

    experiment = Path(experiment)
    if not run_folders(experiment):
        return None
    data = build_experiment_data(experiment, failed)
    for note in data["notes"]:
        if "is left out" in note:
            log.warning(note)
    table = summary_table(data)
    if len(table):
        table["image"] = [im["image"] for im in data["images"]]
    table.insert(0, "label", [im["label"] for im in data["images"]] if len(table) else [])
    table.insert(0, "sample", [im["sample"] for im in data["images"]] if len(table) else [])
    table.to_csv(experiment / SUMMARY_FILE, sep="\t", index=False, float_format="%.6g")
    path = experiment / "index.html"
    path.write_text(_embed(_bundle("overview", ["style.css"], OVERVIEW_JS), data), encoding="utf-8")
    log.info("Experiment overview: %s (%d images)%s", path, len({im["of"] for im in data["images"]}),
             "; the images were analyzed with different settings" if data["differences"] else "")
    return path
