"""Self-contained interactive HTML dashboards (one per image + an index page for the run)."""

from __future__ import annotations

import base64
import json
import math
import re
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
from matplotlib import colormaps

from . import __version__
from .config import CELL_MEASURES, METRICS, page_names
from .screening import criterion_dict, criterion_text, timed_window
from .viewer_data import FRAMES_DIR, ViewerData, float_b64, frame_urls, labels_url, png_data_url, write_frames

if TYPE_CHECKING:
    from .config import Settings
    from .pipeline import ImageResult

LUTS = ["turbo", "viridis", "plasma", "magma", "inferno", "cividis", "gray"]
# single colours (black to the colour) for the dashboard only: for showing two channels on top of each other
SINGLE_COLOURS = {"red": (1, 0, 0), "green": (0, 1, 0), "blue": (0, 0, 1), "cyan": (0, 1, 1), "magenta": (1, 0, 1),
                  "yellow": (1, 1, 0)}


def _template(name: str) -> str:
    return resources.files("fast_hippos").joinpath("templates", name).read_text(encoding="utf-8")


def _luts() -> dict[str, str]:
    out = {}
    ramp = np.linspace(0, 1, 256)
    for name in LUTS:
        rgb = (colormaps[name](ramp)[:, :3] * 255).round().astype(np.uint8)
        out[name] = base64.b64encode(rgb.tobytes()).decode("ascii")
    for name, colour in SINGLE_COLOURS.items():
        rgb = (np.outer(ramp, colour) * 255).round().astype(np.uint8)
        out[name] = base64.b64encode(rgb.tobytes()).decode("ascii")
    return out


def _clean(v):
    """JSON-safe values: NaN/inf -> None, numpy scalars -> Python."""
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    if isinstance(v, (np.floating, float)):
        f = float(v)
        return f if math.isfinite(f) else None
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, np.bool_):
        return bool(v)
    return v


def _columns(df: pd.DataFrame) -> dict[str, list]:
    cols = {}
    for name in df.columns:
        s = df[name]
        if s.dtype == bool:
            cols[name] = s.astype(int).tolist()
        elif pd.api.types.is_numeric_dtype(s):
            # stage positions in m keep full precision (the dashboard's routes must match those of the run)
            digits = 12 if name.endswith("_m") else 7
            cols[name] = [None if not np.isfinite(v) else (int(v) if float(v).is_integer() and abs(v) < 2**31 else round(float(v), digits)) for v in s.to_numpy(dtype=float)]
        else:
            cols[name] = s.astype(str).tolist()
    return cols


def display_range(result: ImageResult, settings: Settings) -> tuple[float, float]:
    """Initial colour / axis range: display.min_lifetime and max_lifetime if set, else from the data (1st-99th
    percentile of all cell values, rounded outward to a round step). The dashboard can change it later."""
    lo, hi = auto_range(result.kymo)
    d = settings.display
    lo = lo if d.min_lifetime is None else d.min_lifetime
    hi = hi if d.max_lifetime is None else d.max_lifetime
    return (lo, hi) if hi > lo else (lo, lo + 1.0)


def auto_range(values: np.ndarray) -> tuple[float, float]:
    finite = values[np.isfinite(values)]
    if not finite.size:
        return 0.0, 1.0
    p1, p99 = (float(x) for x in np.percentile(finite, [1, 99]))
    span = p99 - p1 or abs(p99) or 1.0
    raw = span / 10
    step = min((m * 10 ** math.floor(math.log10(raw)) for m in (1, 2, 2.5, 5, 10)), key=lambda s: abs(s - raw))
    return round(math.floor(p1 / step) * step, 10), round(math.ceil(p99 / step) * step, 10)


def _png_url(name: str) -> str:
    raw = resources.files("fast_hippos").joinpath("templates", name).read_bytes()
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


def help_json() -> str:
    """The context help (templates/help.json, made from the manual by tools/manual/make_help.py), for a <script>."""
    raw = resources.files("fast_hippos").joinpath("templates", "help.json").read_text(encoding="utf-8")
    return raw.replace("</", "<\\/")


def _embed(template: str, data: dict) -> str:
    payload = json.dumps(_clean(data), separators=(",", ":"), allow_nan=False).replace("</", "<\\/")
    page = template.replace("__FH_LOGO__", _png_url("logo.png")).replace("__FH_ICON__", _png_url("favicon.png"))
    return page.replace("__FH_HELP__", help_json()).replace("__FH_DATA__", payload)


# page modules, in load order; screening.js is shared with the tests, templates/common by the dashboard and the Overview
COMMON_JS = ["base.js", "dialog.js", "plot.js", "help.js"]
DASHBOARD_JS = ["core.js", "persist.js", "viewer.js", "traces.js", "kymo.js", "dist.js", "scatter.js", "cellcard.js",
                "table.js", "screenui.js", "export.js", "main.js"]


def _bundle(folder: str, css: list[str], js: list[str]) -> str:
    """templates/<folder>/page.html with the shared files of templates/common and its own CSS and scripts inlined."""
    t = resources.files("fast_hippos").joinpath("templates")

    def read(*parts: str) -> str:
        return t.joinpath(*parts).read_text(encoding="utf-8")

    styles = "\n".join([read("common", "base.css"), read("common", "help.css"), read("common", "dialog.css")] + [read(folder, f) for f in css])
    scripts = "\n".join([read("screening.js")] + [read("common", f) for f in COMMON_JS] + [read(folder, f) for f in js])
    return read(folder, "page.html").replace("/*__CSS__*/", styles).replace("/*__JS__*/", scripts)


def _dashboard_template() -> str:
    return _bundle("dashboard", ["style.css"], DASHBOARD_JS)


SCATTER_AT_FRAME = {"value_at_frame": "@value", "additional_at_frame": "@additional"}


def _axis(name: str) -> str:
    """A scatter axis of the settings as the dashboard names it (value_at_frame -> @value)."""
    return SCATTER_AT_FRAME.get(name, name)


def build_image_data(result: ImageResult, viewer: ViewerData, settings: Settings, route=None,
                     folder: Path | None = None) -> dict:
    ev = result.events
    sc = settings.screening
    cells = result.cells
    tw = timed_window(ev, sc)
    dmin, dmax = display_range(result, settings)
    criteria = [criterion_text(c) for c in sc.criteria]
    t, h, w = result.shape
    return {
        "version": __version__,
        "names": page_names(),  # readable names and tooltips of the cell values
        "name": result.name,
        # the image's own settings (Settings.image), if any: shown in the dashboard and kept by 'Apply to all images'
        "own_settings": settings.image.get(result.name) or None,
        "unit": result.unit,
        "is_lifetime": result.unit.startswith("Lifetime"),
        "n_cells": result.n_cells,
        "n_frames": t,
        "frame_interval": result.frame_interval,
        "pixel_size": result.pixel_size,
        "image_size": [w, h],
        "display": {"min": dmin, "max": dmax, "lut": settings.display.lut if settings.display.lut in LUTS else "turbo",
                    "bins": settings.display.histogram_bins,
                    # how the views start: the trace view, the axes of the scatter plot
                    "traces": settings.display.traces_view,
                    "sx": _axis(settings.display.scatter_x), "sy": _axis(settings.display.scatter_y),
                    "slogx": settings.display.scatter_log_x, "slogy": settings.display.scatter_log_y,
                    "smooth_xy": settings.display.overlay_smooth_xy},
        "smooth_traces": settings.display.smooth_traces,
        "viewer": {
            "factor": viewer.factor,
            "frames": viewer.frames.tolist(),
            "lo": viewer.lo,
            "hi": viewer.hi,
            # with a folder: the frames are files of their own next to the dashboard (only the first one is in it)
            "images": [write_frames(viewer, folder)] if folder is not None else frame_urls(viewer),
            "frames_path": FRAMES_DIR if folder is not None else None,
            "additional": viewer.additional8 is not None,  # the additional channel in B: can be shown instead of the lifetime
            "projection": png_data_url(viewer.projection8),
            "labels": labels_url(viewer.labels),
            "size": [int(viewer.labels.shape[1]), int(viewer.labels.shape[0])],
            "tiles": viewer.tiles,
            "smoothed_xy": viewer.smoothed_xy,  # None: smoothing already in the data (an older run)
        },
        "kymo": float_b64(result.kymo),
        "additional": float_b64(result.additional) if result.additional is not None else None,
        "order": result.order.tolist(),
        "events": ev.to_dict() | {"timed_window": [tw.start, tw.stop]},
        "screening": {
            "enabled": sc.enabled,
            "logic": sc.logic,
            "criteria": criteria,
            "n_hits": int(cells["hit"].sum()),
            "classification_threshold": result.classification_threshold,
            "random": bool(sc.random_hits),
            "manual": bool(sc.enabled and sc.manual_hits),  # hits chosen by hand: the page keeps them (not the criteria)
        },
        # starting point for the live screening panel (recomputed in the browser by screening.js)
        "screen": {
            "events": {"stimulation": ev.stimulation, "calibration": ev.calibration, "baseline_only": ev.baseline_only,
                       "margin": ev.margin, "detected": ev.detected},
            # how the frames of this image were given (None = detected): an export keeps what was not changed
            "event_settings": {"stimulation_frame": settings.events.stimulation_frame,
                               "calibration_frame": settings.events.calibration_frame,
                               "no_calibration": settings.events.no_calibration},
            "params": {
                "smooth_traces": settings.display.smooth_traces,
                "smooth_mode": settings.display.smooth_mode,
                "response_window": sc.response_window,
                "response_window_anchor": sc.response_window_anchor,
                "response_window_margin": sc.response_window_margin,
                "baseline_calibration_diff": list(sc.baseline_calibration_diff) if sc.baseline_calibration_diff else None,
                "max_baseline_deviation": sc.max_baseline_deviation,
                "rise_time_fraction": sc.rise_time_fraction,
                "additional_channel_metric": sc.additional_channel_metric,
                "classify_additional_channel": sc.classify_additional_channel,
                "classification_threshold": result.classification_threshold,
                "logic": sc.logic.upper(),
                "criteria": [criterion_dict(c, sc.logic) for c in sc.criteria],
                "sort_by": sc.sort_by,
                "sort_descending": sc.sort_descending,
                "max_hits_per_rgn": sc.max_hits_per_rgn,
                "optimize_path": sc.optimize_path,
            },
            "metrics": METRICS,
            "measures": CELL_MEASURES,  # criteria can also use these (from the segmentation)
        },
        # visiting order of the hits per .rgn chunk, as optimized by the run (row indices); None = not computed
        "route": route if route and any(route) else None,
        # where the routes start (centre of the first tile of the scan, stage frame in m), as in the run
        "route_start": [result.tiles[0][0] + result.tiles[0][2] / 2, result.tiles[0][1] + result.tiles[0][3] / 2] if result.tiles else None,
        "population_baseline": cells.attrs.get("population_baseline") if hasattr(cells, "attrs") else None,
        # pos_x/y_px is the cell position used for the stage positions (the centroid, or the centre of the nucleus with
        # a nuclei classifier); the centroid itself stays in the tables of the output folder
        "cells": _columns(cells.drop(columns=["centroid_x_(px)", "centroid_y_(px)"], errors="ignore")),
        "luts": _luts(),
    }


def run_files(image_dir: Path) -> list[str]:
    """The files of an image and of its run, relative to the dashboard (its Files menu); the run summary is written
    after the dashboards."""
    keep = re.compile(r"\.(tsv|rgn|png|txt|toml)$", re.IGNORECASE)
    own = sorted(f.name for f in image_dir.iterdir() if f.is_file() and keep.search(f.name))
    if (image_dir / "run.json").exists():  # a run of one image, directly in this folder
        return sorted({*own, "run_summary.tsv"})
    run = {f.name for f in image_dir.parent.iterdir() if f.is_file() and keep.search(f.name)} | {"run_summary.tsv"}
    return own + ["../" + n for n in sorted(run)]


def _readout_data(result: ImageResult, settings: Settings, own_viewer: ViewerData | None = None) -> dict:
    """The other readouts of the image: links to their dashboards, and the traces of the other one for the cell panel."""
    if not result.readout:
        return {}
    first = result.primary or result
    group = [first, *first.secondaries]
    data = {"readout": result.readout | {"first": result is first}}
    if len(group) < 2:
        return data
    def href(other):
        if other is result:
            return "dashboard.html"
        return f"{other.out_dir.name}/dashboard.html" if result is first else ("../dashboard.html" if other is first
                                                                                  else f"../{other.out_dir.name}/dashboard.html")
    data["readouts"] = [{"name": r.readout["name"], "href": href(r), "current": r is result} for r in group]
    other = next(r for r in group if r is not result)
    lo, hi = display_range(other, settings)
    data["partner"] = {"name": other.readout["name"], "kymo": float_b64(other.kymo), "min": lo, "max": hi}
    data["partner"]["viewer"] = _partner_viewer(other, href(other).removesuffix("dashboard.html"), own_viewer)
    return data


def _partner_viewer(other: ImageResult, folder: str, own: ViewerData | None) -> dict | None:
    """Where the image of the other readout is (its frames and tiles, relative to this dashboard), for the second
    channel of the image panel; None when it cannot be shown on top of this one (another size or set of frames)."""
    path = other.out_dir / "viewer.npz"
    meta = ViewerData.read_meta(path) if path.exists() else None
    if meta is None or own is None or meta["factor"] != own.factor:
        return None
    levels, own_levels = (meta.get("tiles") or {}).get("levels", []), (own.tiles or {}).get("levels", [])
    if [(lv["width"], lv["height"]) for lv in levels] != [(lv["width"], lv["height"]) for lv in own_levels]:
        return None
    return {"lo": meta["lo"], "hi": meta["hi"], "frames_path": folder + FRAMES_DIR,
            "tiles_path": folder + meta["tiles"]["path"] if levels else None}


def write_image_dashboard(result: ImageResult, viewer: ViewerData, settings: Settings, route=None) -> Path:
    path = result.out_dir / "dashboard.html"
    data = build_image_data(result, viewer, settings, route, folder=result.out_dir)
    data["files"] = run_files(result.out_dir)
    data |= _readout_data(result, settings, viewer)
    if result.readout:
        data["screen"]["metrics"] = data["screen"]["metrics"] | {
            c: f"{c.split('.', 1)[1]} of the readout {c.split('.', 1)[0]}" for c in result.cells.columns if "." in c}
    exp = settings.input.experiment
    here = result.out_dir.resolve()
    if exp and here.parent == Path(exp).resolve():  # ↑ Overview: that of the experiment (a run of one image in it)
        data["overview_href"] = "../index.html"
    elif exp and here.parent.parent == Path(exp).resolve():  # (a run with a folder per image)
        data["overview_href"] = "../../index.html"
    elif (here / "run.json").exists():  # a run of one image, not in an experiment: its own overview
        data["overview_href"] = "index.html"
    path.write_text(_embed(_dashboard_template(), data), encoding="utf-8")
    return path
