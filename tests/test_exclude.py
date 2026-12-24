"""Cells excluded by hand in a dashboard (excluded_cells.tsv in the folder of the image): never valid, so never a hit,
left out of the statistics, marked in the tables; a re-analysis keeps them, a new analysis does not."""

import pandas as pd
import pytest

from fast_hippos import screening
from fast_hippos.config import Criterion, Settings
from fast_hippos.pipeline import run
from fast_hippos.synthetic import make_timelapse, save_tiff


def test_excluded_cells_are_no_hits_and_not_valid(tmp_path):
    image, _ = make_timelapse(seed=2)
    s = Settings()
    s.input.files = [save_tiff(image, tmp_path / "img.tif")]
    s.input.output = out = tmp_path / "out"
    s.segmentation.method = "threshold"
    s.segmentation.diameter = 18
    s.screening.enabled = True
    s.screening.criteria = [Criterion("peak_response", ">", 0.2)]
    first = run(s)[0]
    folder = first.image_dir
    hits = first.cells.loc[first.cells["hit"], "cell"].tolist()
    assert len(hits) >= 2 and "excluded" not in first.cells
    gone = hits[:2]
    pd.DataFrame({"cell": gone}).to_csv(folder / screening.EXCLUDED_FILE, sep="\t", index=False)
    again = run(s, reapply=True)[0]
    cells = pd.read_csv(folder / "cells.tsv", sep="\t")
    ex = cells["cell"].isin(gone)
    assert (cells.loc[ex, "excluded"] == 1).all() and (cells.loc[~ex, "excluded"] == 0).all()
    assert not cells.loc[ex, "valid"].any() and not cells.loc[ex, "hit"].any()
    assert (cells["baseline"] - cells["baseline_offset_from_population"]).iloc[0] == pytest.approx(cells.loc[~ex, "baseline"].mean(), abs=1e-4)
    assert int(again.cells["hit"].sum()) == len(hits) - 2
    assert not set(gone) & set(pd.read_csv(out / "hits.tsv", sep="\t")["cell"])
    run(s)  # a new analysis (other cells, other numbers): the list goes with the previous run
    assert not (folder / screening.EXCLUDED_FILE).exists()
