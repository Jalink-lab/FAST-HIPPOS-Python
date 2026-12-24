"""Self-contained interactive HTML dashboards (one per image + an index page for the run)."""

from __future__ import annotations

import base64
import hashlib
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
from .config import CELL_MEASURES, METRICS, is_readout_metric, page_names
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


def code_id(template: str) -> str:
    """A short fingerprint of the code of a page (its template with CSS and scripts), kept in its data: tells that a page
    was made by other code, also when the version number is the same (a development version)."""
    return hashlib.sha256(template.encode("utf-8")).hexdigest()[:12]


def _embed(template: str, data: dict) -> str:
    # (first in the data: the window reads them from the start of it, _WATCH in gui.py)
    first = {"version": data.get("version"), "code": code_id(template)} | ({"kind": data["kind"]} if "kind" in data else {})
    payload = json.dumps(_clean(first | data), separators=(",", ":"), allow_nan=False).replace("</", "<\\/")
    page = template.replace("__FH_LOGO__", _png_url("logo.png")).replace("__FH_ICON__", _png_url("favicon.png"))
    return page.replace("__FH_HELP__", help_json()).replace("__FH_DATA__", payload)


# page modules, in load order; screening.js is shared with the tests, templates/common by the dashboard and the Overview
COMMON_JS = ["base.js", "dialog.js", "plot.js", "figure.js", "help.js"]
DASHBOARD_JS = ["core.js", "persist.js", "viewer.js", "traces.js", "kymo.js", "dist.js", "scatter.js", "cellcard.js",
                "table.js", "screenui.js", "export.js", "movie.js", "main.js"]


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


def page_codes() -> list[str]:
    """The code_id of the pages as this program makes them now: the dashboard and the overview."""
    from .overview import OVERVIEW_JS

    return [code_id(_dashboard_template()), code_id(_bundle("overview", ["style.css"], OVERVIEW_JS))]


SCATTER_AT_FRAME = {"value_at_frame": "@value", "additional_at_frame": "@additional"}


def _axis(name: str) -> str:
    """A scatter axis of the settings as the dashboard names it (value_at_frame -> @value)."""
    return SCATTER_AT_FRAME.get(name, name)


def build_image_data(result: ImageResult, viewer: ViewerData, settings: Settings, route=None,
                     folder: Path | None = None) -> dict:
    """settings: as they hold for this result (pipeline.settings_of)."""
    from .pipeline import own_settings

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
        "image": result.image,  # (with several readouts the name is '<image> · <readout>')
        # the image's own settings (Settings.image), if any: shown in the dashboard and kept by 'Apply to all images'
        "own_settings": own_settings(settings, result) or None,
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
    files, folder, up = own, image_dir, ""
    while not (folder / "run.json").exists() and len(up) < 6:  # the folder of the image (several readouts), that of the run
        folder, up = folder.parent, up + "../"
        files = files + [up + n for n in sorted(f.name for f in folder.iterdir() if f.is_file() and keep.search(f.name))]
    summary = up + "run_summary.tsv"
    return files if summary in files else files + [summary]


def _event_frames(ev) -> dict:
    return {"stimulation": ev.stimulation, "calibration": ev.calibration, "baseline_only": ev.baseline_only, "margin": ev.margin,
            "detected": ev.detected}


def _gates(s) -> dict:
    """The quality gates (of ScreeningSettings or ReadoutGates) as the page has them."""
    return {"baseline_calibration_diff": list(s.baseline_calibration_diff) if s.baseline_calibration_diff else None,
            "max_baseline_deviation": s.max_baseline_deviation}


def _readout_data(result: ImageResult, settings: Settings, own_viewer: ViewerData | None = None) -> dict:
    """The other readouts of the image: links to their dashboards, and of the next one the traces, its timing and quality
    gates (the page computes its values live too, so that every readout shows the same hits)."""
    if not result.readout:
        return {}
    from .pipeline import settings_of

    data = {"readout": result.readout}
    if not result.several:
        return data
    group = result.group
    given = {r.channel: r for r in settings.input.readouts}

    def own(r):  # what the settings give this readout for itself (None: as for all readouts)
        e = given.get(r.readout["channel"])
        return {"stimulation_frame": e and e.stimulation_frame, "calibration_frame": e and e.calibration_frame,
                "gates": _gates(e.gates) if e and e.gates else None}

    data["readouts"] = [{"name": r.readout["name"], "channel": r.readout["channel"], "href": f"../{r.out_dir.name}/dashboard.html",
                         "current": r is result, "own": own(r)} for r in group]
    # what the readouts share, and where this one differs from it
    ev = settings.for_image(result.image).events
    data["shared"] = {"events": _event_frames(result.shared_events or result.events), "gates": _gates(settings.screening),
                      "event_settings": {k: getattr(ev, k) for k in ("stimulation_frame", "calibration_frame", "no_calibration")}}
    data["own_frames"], data["own_gates"] = result.own_frames, own(result)["gates"] is not None
    data["own_parts"] = {"image": settings.image.get(result.image) or {}, "readout": settings.image.get(result.name) or {}}
    # the cell values that each readout has for itself: named '<readout>.<value>' in the hit criteria
    data["readout_metrics"] = [m for m in [*METRICS, *CELL_MEASURES] if is_readout_metric(m)]
    other = group[(group.index(result) + 1) % len(group)]
    theirs = settings_of(other, settings)
    lo, hi = display_range(other, theirs)
    data["partner"] = {
        "name": other.readout["name"], "kymo": float_b64(other.kymo), "min": lo, "max": hi,
        "events": _event_frames(other.events), "own_frames": other.own_frames,
        "gates": _gates(theirs.screening), "own_gates": own(other)["gates"] is not None,
        "viewer": _partner_viewer(other, f"../{other.out_dir.name}/", own_viewer)}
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


def cells_found_in(result: ImageResult, settings: Settings) -> str | None:
    """In what the cells were found, when there was a choice: a channel, one readout or all readouts together."""
    seg = settings.segmentation
    if seg.method == "labelmap":
        return "an existing label image"
    if seg.channel is not None:
        return f"channel {seg.channel}"
    if result.readout and result.several:
        one = next((r for r in result.group if r.readout["channel"] == seg.readout), None) if seg.readout is not None else None
        return f"the readout {one.readout['name']}" if one else "all readouts together"
    return None


def write_image_dashboard(result: ImageResult, viewer: ViewerData, settings: Settings, route=None) -> Path:
    from .pipeline import settings_of

    path = result.out_dir / "dashboard.html"
    data = build_image_data(result, viewer, settings_of(result, settings), route, folder=result.out_dir)
    data["cells_found_in"] = cells_found_in(result, settings)
    data["files"] = run_files(result.out_dir)
    data |= _readout_data(result, settings, viewer)
    if result.readout:
        data["screen"]["metrics"] = data["screen"]["metrics"] | {
            c: f"{c.split('.', 1)[1]} of the readout {c.split('.', 1)[0]}" for c in result.cells.columns if "." in c and not c.endswith(".valid")}
    # ↑ Overview: that of the experiment, else that of the run (above a folder per image and one per readout, if any)
    exp = Path(settings.input.experiment).resolve() if settings.input.experiment else None
    here = result.out_dir.resolve()
    for up, folder in enumerate([here, *here.parents][:4]):
        if folder == exp or (exp not in here.parents and (folder / "run.json").exists()):
            data["overview_href"] = "../" * up + "index.html"
            break
    path.write_text(_embed(_dashboard_template(), data), encoding="utf-8")
    return path
