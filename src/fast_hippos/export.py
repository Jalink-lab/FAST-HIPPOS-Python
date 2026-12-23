"""Exports made on request, after the analysis (the Export page of the window, ``fast-hippos-cli export``): an Excel
workbook with the cells, hits and traces of an experiment, and TIFF images that the analysis no longer saves by itself
(since 0.1.0b9): the lifetime time-lapse, the intensity projection and the kymographs.

The workbook is written here, without a spreadsheet library: an .xlsx file is a zip of a few XML files."""

from __future__ import annotations

import json
import logging
import re
import time
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np
import pandas as pd

from . import __version__

log = logging.getLogger(__name__)
EXPORT_FOLDER = "export"  # in the experiment folder, unless another folder is chosen
IMAGES = ("lifetime", "projection", "kymographs")  # the TIFF images that can be exported
EXCEL_ROWS, EXCEL_COLUMNS = 1_048_576, 16_384


# ---------------------------------------------------------------- a minimal .xlsx writer

def _column(k: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA."""
    s = ""
    k += 1
    while k:
        k, r = divmod(k - 1, 26)
        s = chr(65 + r) + s
    return s


_BAD_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _cell(ref: str, v, style: str = "") -> str:
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return ""
    if isinstance(v, (bool, np.bool_)):
        return f'<c r="{ref}"{style} t="b"><v>{int(v)}</v></c>'
    if isinstance(v, (int, float, np.integer, np.floating)):
        f = float(v)
        if not np.isfinite(f):
            return ""
        return f'<c r="{ref}"{style}><v>{int(v) if isinstance(v, (int, np.integer)) else repr(f)}</v></c>'
    text = _BAD_XML.sub("", str(v))
    if not text:
        return ""
    space = ' xml:space="preserve"' if text != text.strip() else ""
    return f'<c r="{ref}"{style} t="inlineStr"><is><t{space}>{escape(text)}</t></is></c>'


def _sheet_xml(df: pd.DataFrame) -> str:
    cols = [_column(k) for k in range(df.shape[1])]
    rows = ['<row r="1">' + "".join(_cell(f"{c}1", h, ' s="1"') for c, h in zip(cols, df.columns, strict=True)) + "</row>"]
    values = [df[c].tolist() for c in df.columns]  # plain Python values: much faster than iterating rows of a frame
    for i in range(len(df)):
        r = i + 2
        rows.append(f'<row r="{r}">' + "".join(_cell(f"{c}{r}", v[i]) for c, v in zip(cols, values, strict=True)) + "</row>")
    widths = "".join(f'<col min="{k + 1}" max="{k + 1}" width="{min(40, max(9, len(str(h)) + 2))}" customWidth="1"/>'
                     for k, h in enumerate(df.columns))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
            '</sheetView></sheetViews>' + (f"<cols>{widths}</cols>" if widths else "")
            + "<sheetData>" + "".join(rows) + "</sheetData></worksheet>")


def _sheet_names(names: list[str]) -> list[str]:
    """Names that Excel accepts: at most 31 characters, none of []:*?/\\, all different (case ignored)."""
    out, seen = [], set()
    for name in names:
        base = re.sub(r"[\[\]:*?/\\]", "_", name).strip("'") or "Sheet"
        n, cand = 1, base[:31]
        while cand.lower() in seen:
            n += 1
            cand = f"{base[:31 - len(str(n)) - 1]} {n}"
        seen.add(cand.lower())
        out.append(cand)
    return out


def write_xlsx(path: Path, sheets: list[tuple[str, pd.DataFrame]]) -> None:
    """An Excel workbook with one sheet per table: a bold header row that stays in view, numbers as numbers."""
    if not sheets:
        raise ValueError("Nothing to write: no tables")
    for name, df in sheets:
        if len(df) + 1 > EXCEL_ROWS or df.shape[1] > EXCEL_COLUMNS:
            raise ValueError(f"The table {name} is too large for Excel ({len(df)} rows, {df.shape[1]} columns)")
    names = _sheet_names([n for n, _ in sheets])
    ns = "http://schemas.openxmlformats.org"
    content = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
               f'<Types xmlns="{ns}/package/2006/content-types">'
               '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
               '<Default Extension="xml" ContentType="application/xml"/>'
               '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
               '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
               + "".join(f'<Override PartName="/xl/worksheets/sheet{k}.xml" '
                         'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                         for k in range(1, len(sheets) + 1)) + "</Types>")
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            f'<Relationships xmlns="{ns}/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{ns}/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>")
    workbook = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                f'<workbook xmlns="{ns}/spreadsheetml/2006/main" xmlns:r="{ns}/officeDocument/2006/relationships"><sheets>'
                + "".join(f'<sheet name="{escape(n, {chr(34): "&quot;"})}" sheetId="{k}" r:id="rId{k}"/>'
                          for k, n in enumerate(names, start=1)) + "</sheets></workbook>")
    wb_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
               f'<Relationships xmlns="{ns}/package/2006/relationships">'
               + "".join(f'<Relationship Id="rId{k}" Type="{ns}/officeDocument/2006/relationships/worksheet" '
                         f'Target="worksheets/sheet{k}.xml"/>' for k in range(1, len(sheets) + 1))
               + f'<Relationship Id="rId{len(sheets) + 1}" Type="{ns}/officeDocument/2006/relationships/styles" '
               'Target="styles.xml"/></Relationships>')
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
              f'<styleSheet xmlns="{ns}/spreadsheetml/2006/main">'
              '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
              '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
              '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
              '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>'
              '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content)
        z.writestr("_rels/.rels", rels)
        z.writestr("xl/workbook.xml", workbook)
        z.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        z.writestr("xl/styles.xml", styles)
        for k, (_, df) in enumerate(sheets, start=1):
            z.writestr(f"xl/worksheets/sheet{k}.xml", _sheet_xml(df))
    tmp.replace(path)  # (a workbook that is open in Excel cannot be replaced: then this fails, and the old one stays)


# ---------------------------------------------------------------- what an experiment holds

def _runs(experiment: Path, series: list[str] | None) -> list[Path]:
    from .experiment import run_folders

    runs = run_folders(Path(experiment))
    if series is not None:
        wanted = set(series)
        runs = [r for r in runs if r.name in wanted]
    if not runs:
        raise ValueError(f"No analyzed series to export in {experiment}")
    return runs


def _readouts(run: Path) -> list[tuple[Path, list[tuple[Path, dict]]]]:
    from .pipeline import _image_folders

    return _image_folders(run)


def _readout_name(meta: dict) -> str:
    return (meta.get("readout") or {}).get("name") or ""


def _read_tsv(path: Path) -> pd.DataFrame | None:
    return pd.read_csv(path, sep="\t") if path.is_file() else None


def _with_series(df: pd.DataFrame, name: str) -> pd.DataFrame:
    df = df.copy()
    df.insert(0, "series", name)
    return df


def _traces(folder: Path, meta: dict, key: str) -> np.ndarray | None:
    with np.load(folder / "traces.npz") as z:
        return z[key] if key in z.files else None


def _trace_table(a: np.ndarray, series: str, frame_interval) -> pd.DataFrame:
    """A row per cell, a column per frame (not per time: the series of a workbook can have other frame intervals)."""
    t = pd.DataFrame(a.T.astype(float), columns=list(range(a.shape[0])))
    t.insert(0, "frame_interval_(s)", frame_interval)
    t.insert(0, "cell", np.arange(1, a.shape[1] + 1))
    t.insert(0, "series", series)
    return t


def workbook_tables(experiment: Path, series: list[str] | None = None) -> list[tuple[str, pd.DataFrame]]:
    """The sheets of the workbook of an experiment: what is in it, the series table, the cells and hits of all
    series, and the traces of every readout (a row per cell, a column per time point)."""
    experiment = Path(experiment)
    runs = _runs(experiment, series)
    cells, hits, traces, additional = [], [], {}, []
    for run in runs:
        h = _read_tsv(run / "hits.tsv")
        if h is not None:
            hits.append(_with_series(h, run.name))
        for folder, readouts in _readouts(run):
            c = _read_tsv(folder / "cells.tsv")
            if c is not None:
                cells.append(_with_series(c, run.name))
            for d, meta in readouts:
                kymo = _traces(d, meta, "kymo")
                if kymo is None:
                    continue
                fi = meta.get("frame_interval_s")

                table = _trace_table(kymo, run.name, fi)
                name = _readout_name(meta)
                traces.setdefault((name, meta.get("unit") or ""), []).append(table)
                add = _traces(d, meta, "additional") if (meta.get("readout") or {}).get("position", 0) == 0 else None
                if add is not None:
                    additional.append(_trace_table(add, run.name, fi))
    info = [("Experiment", str(experiment)), ("Exported", time.strftime("%Y-%m-%d %H:%M")),
            ("FAST-HIPPOS", __version__), ("Series", ", ".join(r.name for r in runs)), ("", ""),
            ("Sheet", "Contents")]
    sheets: list[tuple[str, pd.DataFrame]] = []
    summary = _read_tsv(experiment / "experiment_summary.tsv")
    if summary is not None and "sample" in summary:
        summary = summary[summary["sample"].isin([r.name for r in runs])]
        sheets.append(("Series", summary))
        info.append(("Series", "one row per series (and readout): cells, valid cells, hits, medians, timing"))
    if cells:
        sheets.append(("Cells", pd.concat(cells, ignore_index=True)))
        info.append(("Cells", "every cell of every series: position, size, values, gates, hit or not (as cells.tsv)"))
    if hits:
        sheets.append(("Hits", pd.concat(hits, ignore_index=True)))
        info.append(("Hits", "the hits of every series, by rank (as hits.tsv)"))
    for (name, unit), tables in traces.items():
        title = f"Traces {name}".strip()
        sheets.append((title, pd.concat(tables, ignore_index=True)))
        info.append((title, (f"{unit or 'value'} of every cell (a row) in every frame (a column: frame 0, 1, …; "
                             "the time is the frame × the frame interval)")))
    if additional:
        sheets.append(("Additional channel", pd.concat(additional, ignore_index=True)))
        info.append(("Additional channel", "mean intensity of the additional channel of every cell (a row) in every frame (a column)"))
    return [("About", pd.DataFrame(info, columns=["", "about this workbook"]))] + sheets


def export_workbook(experiment: Path, series: list[str] | None = None, dest: Path | None = None) -> Path:
    experiment = Path(experiment)
    dest = Path(dest) if dest else experiment / EXPORT_FOLDER
    path = dest / f"{experiment.name}.xlsx"
    write_xlsx(path, workbook_tables(experiment, series))
    log.info("Excel workbook: %s", path)
    return path


# ---------------------------------------------------------------- TIFF images

def _source_image(run: Path, image_name: str):
    """The image of a series as the analysis read it (from the settings of its run), or an error."""
    from .config import Modality, Settings
    from .io import iter_images
    from .pipeline import _reg_channels, link_readout_file

    settings = Settings.from_dict(json.loads((run / "settings_used.json").read_text()))
    p = settings.preprocess
    for path in settings.input.files:
        if Path(path).is_dir():
            from .stitch import stitch_folder

            sc = settings.screening
            lif = sc.stage_positions_file if sc.stage_positions_file and Path(sc.stage_positions_file).suffix.lower() == ".lif" else None
            images = [stitch_folder(Path(path), lif, settings.input.pixel_size,
                                    p.bidirectional_axis if p.correct_bidirectional else None, _reg_channels(settings))]
        elif not Path(path).exists():
            raise FileNotFoundError(f"The data of {run.name} is no longer at {path}")
        else:
            images = iter_images(Path(path), settings.input.series, p.bidirectional_axis if p.correct_bidirectional else None,
                                 _reg_channels(settings), settings.input.modality == Modality.TCSPC,
                                 bidirectional_auto=p.bidirectional_axis)
        found = list(images)
        match = [im for im in found if im.name == image_name] or (found if len(found) == 1 and len(settings.input.files) == 1 else [])
        if match:
            return link_readout_file(match[0], settings), settings
    raise ValueError(f"{image_name} was not found in the data of {run.name}")


def _safe(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', "_", name).strip() or "image"


def export_images(experiment: Path, series: list[str] | None = None, what: list[str] = IMAGES,
                  dest: Path | None = None) -> list[Path]:
    """TIFF images of the series, in a folder per series: the lifetime (or ratio) time-lapse and the intensity
    projection, computed again from the data as the analysis did, and the kymographs (cells × time) from the traces.
    Each FLIM readout gets its own files (named after it)."""
    from .io import write_tiff
    from .pipeline import prepare_values
    from .segmentation import projection

    experiment = Path(experiment)
    dest = Path(dest) if dest else experiment / EXPORT_FOLDER
    unknown = set(what) - set(IMAGES)
    if unknown:
        raise ValueError(f"Unknown images: {', '.join(sorted(unknown))}")
    written: list[Path] = []
    for run in _runs(experiment, series):
        for folder, readouts in _readouts(run):
            image_name = readouts[0][1].get("image") or folder.name
            out = dest / _safe(image_name)
            out.mkdir(parents=True, exist_ok=True)
            several = len(readouts) > 1
            prefix = {d: (_safe(_readout_name(m)) + "_" if several and _readout_name(m) else "") for d, m in readouts}
            if "kymographs" in what:  # (a row per frame, a column per cell; the additional channel is the same in each)
                for n, (d, meta) in enumerate(readouts):
                    for key, name in (("kymo", f"{prefix[d]}kymograph"), ("additional", "kymograph_additional")):
                        k = _traces(d, meta, key) if key == "kymo" or n == 0 else None
                        if k is not None:
                            write_tiff(out / f"{name}.tif", k.astype(np.float32), "YX")
                            written.append(out / f"{name}.tif")
            if not {"lifetime", "projection"} & set(what):
                continue
            image, settings = _source_image(run, image_name)
            names, values = prepare_values(image, settings)
            s = settings.segmentation
            for k, (inten, life) in enumerate(values):
                meta = next((m for _, m in readouts if (m.get("readout") or {}).get("position", 0) == k), readouts[0][1])
                pre = _safe(names[k]["name"]) + "_" if several and names else ""
                px, fi = meta.get("pixel_size_um"), meta.get("frame_interval_s")
                if "lifetime" in what:
                    unit = (meta.get("unit") or "").split(" (")[0].lower() or "value"
                    path = out / f"{pre}{unit.replace(' ', '_')}_timelapse.tif"
                    write_tiff(path, life.astype(np.float32), "TYX", px, fi)
                    written.append(path)
                if "projection" in what:
                    path = out / f"{pre}intensity_projection.tif"
                    write_tiff(path, projection(inten, s.start_frame, s.end_frame), "YX", px)
                    written.append(path)
    for p in written:
        log.info("Saved %s", p)
    return written
