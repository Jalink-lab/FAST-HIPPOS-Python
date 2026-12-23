"""Exports on request (export.py): the Excel workbook and the TIFF images that the analysis no longer saves itself."""

import re
import xml.etree.ElementTree as ET
import zipfile

import numpy as np
import pandas as pd
import pytest
import tifffile

from fast_hippos.config import Settings
from fast_hippos.export import _column, _sheet_names, export_images, export_workbook, write_xlsx
from fast_hippos.synthetic import make_timelapse, save_tiff

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


@pytest.fixture(scope="module")
def experiment(tmp_path_factory):
    from fast_hippos.pipeline import run_samples

    root = tmp_path_factory.mktemp("export")
    files = [save_tiff(make_timelapse(seed=k)[0], root / f"plate {k}.tif") for k in (1, 2)]
    s = Settings()
    s.input.files = files
    s.input.experiment = root / "screen"
    s.segmentation.method = "threshold"
    s.segmentation.diameter = 18
    s.segmentation.min_cell_diameter = 3
    samples = [{"file": str(f), "series": None, "name": f.stem, "label": None} for f in files]
    assert run_samples(s, samples) == []
    return root / "screen"


def read_sheets(path):
    """{sheet name: rows (lists of cell texts)} of an .xlsx, read as Excel would: by the cell references."""
    with zipfile.ZipFile(path) as z:
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        names = [s.get("name") for s in wb.find("m:sheets", NS)]
        out = {}
        for k, name in enumerate(names, start=1):
            rows = []
            for row in ET.fromstring(z.read(f"xl/worksheets/sheet{k}.xml")).iter(f"{{{NS['m']}}}row"):
                cells = {}
                for c in row:
                    col = re.match(r"[A-Z]+", c.get("r")).group()
                    idx = sum((ord(ch) - 64) * 26 ** i for i, ch in enumerate(reversed(col))) - 1
                    v = c.find("m:v", NS)
                    t = c.find("m:is/m:t", NS)
                    cells[idx] = t.text if t is not None else v.text if v is not None else None
                rows.append([cells.get(i) for i in range(max(cells) + 1)] if cells else [])
            out[name] = rows
    return out


def test_column_letters_and_sheet_names():
    assert [_column(k) for k in (0, 25, 26, 27, 701, 702)] == ["A", "Z", "AA", "AB", "ZZ", "AAA"]
    assert _sheet_names(["Traces cAMP", "traces camp", "a/b:c", "x" * 40]) == ["Traces cAMP", "traces camp 2", "a_b_c", "x" * 31]


def test_xlsx_keeps_numbers_text_and_empty_cells(tmp_path):
    df = pd.DataFrame({"name": ["a & b", "<c>"], "value": [1.5, np.nan], "n": [3, 4], "ok": [True, False]})
    write_xlsx(tmp_path / "t.xlsx", [("Data", df)])
    rows = read_sheets(tmp_path / "t.xlsx")["Data"]
    assert rows[0] == ["name", "value", "n", "ok"]
    assert rows[1] == ["a & b", "1.5", "3", "1"]
    assert rows[2] == ["<c>", None, "4", "0"]  # NaN: an empty cell, and the next cells stay in their columns


def test_workbook_of_an_experiment(experiment, tmp_path):
    path = export_workbook(experiment, None, tmp_path)
    assert path == tmp_path / "screen.xlsx"
    sheets = read_sheets(path)
    assert list(sheets)[:3] == ["About", "Series", "Cells"] and "Traces" in sheets
    cells = pd.read_csv(experiment / "plate 1" / "cells.tsv", sep="\t")
    rows = sheets["Cells"]
    assert rows[0][:3] == ["series", "image", "tile"]
    assert sum(r[0] == "plate 1" for r in rows[1:]) == len(cells)
    traces = sheets["Traces"]
    assert traces[0][:3] == ["series", "cell", "frame_interval_(s)"] and traces[0][3] == "0"
    with np.load(experiment / "plate 2" / "traces.npz") as z:
        kymo = z["kymo"]
    first = next(r for r in traces[1:] if r[0] == "plate 2" and r[1] == "1")
    got = np.array([float(v) if v is not None else np.nan for v in first[3:]])
    np.testing.assert_allclose(got, kymo[:, 0], rtol=1e-6, equal_nan=True)
    # one series only
    only = read_sheets(export_workbook(experiment, ["plate 2"], tmp_path / "one"))
    assert {r[0] for r in only["Cells"][1:]} == {"plate 2"}


def test_images_of_a_series(experiment, tmp_path):
    files = export_images(experiment, ["plate 1"], ["lifetime", "projection", "kymographs"], tmp_path)
    names = sorted(f.name for f in files)
    assert names == ["intensity_projection.tif", "kymograph.tif", "lifetime_timelapse.tif"]
    folder = files[0].parent
    with np.load(experiment / "plate 1" / "traces.npz") as z:
        np.testing.assert_array_equal(tifffile.imread(folder / "kymograph.tif"), z["kymo"].astype(np.float32))
    meta = __import__("json").loads((experiment / "plate 1" / "meta.json").read_text())
    life = tifffile.imread(folder / "lifetime_timelapse.tif")
    assert life.shape == tuple(meta["shape"]) and 1 < np.nanmedian(life) < 5
    assert tifffile.imread(folder / "intensity_projection.tif").shape == tuple(meta["shape"][1:])


def test_cli_export(experiment, tmp_path):
    from fast_hippos.cli import main

    assert main(["export", str(experiment), "--excel", "--images", "kymographs", "--to", str(tmp_path)]) == 0
    assert (tmp_path / "screen.xlsx").is_file()
    assert sorted(p.name for p in tmp_path.rglob("*.tif")) == ["kymograph.tif", "kymograph.tif"]


def test_window_export_and_formats(experiment, tmp_path, monkeypatch):
    from fast_hippos import gui

    monkeypatch.setattr(gui, "PREFS", tmp_path / "prefs.json")
    monkeypatch.setattr(gui, "STATE_DIR", tmp_path)
    gui.save_prefs({"figure_format": "svg", "movie_format": "gif"})
    gui.save_prefs({"figure_format": "bmp"})  # (not a format: ignored)
    assert {k: gui.load_prefs()[k] for k in ("figure_format", "movie_format")} == {"figure_format": "svg", "movie_format": "gif"}
    r = gui.export_files(str(experiment), ["plate 2"], True, [], str(tmp_path / "out"))
    assert r["files"] == ["screen.xlsx"]
