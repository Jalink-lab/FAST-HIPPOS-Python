"""A screen of several samples: one run per sample inside an experiment folder, and the overview of all samples."""

import json
import tomllib

import numpy as np
import pytest

from fast_hippos.config import Criterion, Settings
from fast_hippos.experiment import (
    build_experiment_data,
    in_experiment,
    read_overview_data,
    run_folders,
    settings_differences,
)
from fast_hippos.pipeline import reapply_experiment, run
from fast_hippos.synthetic import make_timelapse, save_tiff


@pytest.fixture(scope="module")
def experiment(tmp_path_factory):
    """An experiment folder with two samples (runs): A and B, B with another criterion."""
    root = tmp_path_factory.mktemp("exp")
    exp = root / "screen"
    for k, (name, threshold) in enumerate([("sample_A", 0.2), ("sample_B", 0.3)]):
        image, _ = make_timelapse(seed=k + 1)
        src = save_tiff(image, root / f"{name}.tif")
        s = Settings()
        s.input.files = [src]
        s.input.experiment = exp
        s.input.output = exp / name
        s.input.sample_label = f"condition {name[-1]}"
        s.segmentation.method = "threshold"
        s.segmentation.diameter = 18
        s.segmentation.min_cell_size = 30
        s.screening.enabled = True
        s.screening.criteria = [Criterion("peak_response", ">", threshold)]
        run(s)
    return exp


def test_every_run_updates_the_experiment_overview(experiment):
    assert [f.name for f in run_folders(experiment)] == ["sample_A", "sample_B"]
    data = read_overview_data(experiment / "index.html")
    assert data["kind"] == "experiment" and [r["name"] for r in data["runs"]] == ["sample_A", "sample_B"]
    assert [r["label"] for r in data["runs"]] == ["condition A", "condition B"]
    assert [i["sample"] for i in data["images"]] == ["sample_A", "sample_B"]
    assert [i["index"] for i in data["images"]] == [0, 1]
    # the images of the two samples have the same name: made unique, and the links point into the sample folders
    assert len({i["name"] for i in data["images"]}) == 2
    for im in data["images"]:
        assert im["href"].startswith(im["sample"] + "/") and (experiment / im["href"]).exists()
    summary = (experiment / "experiment_summary.tsv").read_text().splitlines()
    assert summary[0].startswith("sample\tlabel\timage") and len(summary) == 3


def test_differing_settings_are_reported(experiment):
    data = build_experiment_data(experiment)
    assert [d["setting"] for d in data["differences"]] == ["screening.criteria"]
    assert data["notes"] and "not all analyzed with the same settings" in data["notes"][0]
    assert "0.2" in data["notes"][0] and "0.3" in data["notes"][0]


def test_settings_that_do_not_matter_are_not_compared():
    a = {"input": {"files": ["a.tif"], "output": "x/a", "sample_label": "A", "modality": "tcspc"},
         "display": {"lut": "a", "smooth_traces": 1}, "screening": {"random_seed": 1, "enabled": True},
         "image": {"a": {"events": {"stimulation_frame": 3}}}}
    b = {"input": {"files": ["b.tif"], "output": "x/b", "sample_label": "B", "modality": "tcspc"},
         "display": {"lut": "b", "smooth_traces": 1}, "screening": {"random_seed": 2, "enabled": True}, "image": {}}
    assert settings_differences({"a": a, "b": b}) == []
    b["display"]["smooth_traces"] = 3
    assert [d["setting"] for d in settings_differences({"a": a, "b": b})] == ["display.smooth_traces"]


def test_in_experiment(tmp_path):
    assert in_experiment(tmp_path / "e" / "s", tmp_path / "e")
    assert not in_experiment(tmp_path / "e" / "s" / "t", tmp_path / "e")
    assert not in_experiment(tmp_path / "e", tmp_path / "e")
    assert not in_experiment(tmp_path / "s", None)


def test_reapply_to_all_samples_makes_them_the_same(experiment):
    s = Settings()
    s.screening.enabled = True
    s.screening.criteria = [Criterion("peak_response", ">", 0.25)]
    assert reapply_experiment(experiment, s.to_dict()) == []
    data = read_overview_data(experiment / "index.html")
    assert data["differences"] == [] and not any("same settings" in n for n in data["notes"])
    for folder in run_folders(experiment):
        used = json.loads((folder / "settings_used.json").read_text())
        assert used["screening"]["criteria"][0]["value"] == 0.25
        assert used["input"]["sample_label"] == f"condition {folder.name[-1]}"  # each sample keeps its label
    assert (experiment / "experiment_log.txt").exists()


def test_cli_rebuilds_the_overview(experiment):
    from fast_hippos.cli import main

    (experiment / "index.html").unlink()
    assert main(["experiment", str(experiment)]) == 0
    assert (experiment / "index.html").exists()


def test_window_lists_the_samples_and_their_differences(experiment):
    from fast_hippos.gui import experiment_info, settings_from_plain

    used = json.loads((experiment / "sample_A" / "settings_used.json").read_text())
    same = experiment_info(str(experiment), settings_from_plain(used).to_dict())
    assert [s["name"] for s in same["samples"]] == ["sample_A", "sample_B"] and same["index"]
    assert [s["label"] for s in same["samples"]] == ["condition A", "condition B"]
    assert same["differs"] == {}  # the samples were made the same by the re-apply before
    used["screening"]["criteria"][0]["value"] = 0.9
    assert experiment_info(str(experiment), used)["differs"] == {"sample_A": ["screening.criteria"], "sample_B": ["screening.criteria"]}
    assert experiment_info(str(experiment / "nothing"))["exists"] is False


def test_differences_are_named_as_in_the_window(experiment):
    from fast_hippos.experiment import describe_differences

    line = describe_differences([{"setting": "screening.criteria", "values": {"a": [], "b": None}}])[0]
    assert line.startswith("Hit criteria (screening.criteria) — ")


def test_reapply_keeps_the_label_of_a_sample(experiment):
    from fast_hippos.pipeline import reapply_settings

    s = Settings()  # e.g. a settings file without a sample label
    assert reapply_settings(experiment / "sample_A", s.to_dict())["input"]["sample_label"] == "condition A"
    s.input.sample_label = "renamed"
    assert reapply_settings(experiment / "sample_A", s.to_dict())["input"]["sample_label"] == "renamed"


def test_reapply_keeps_the_gates_of_another_image_type(experiment, tmp_path):
    """Settings of a lifetime sample re-applied to a ratio sample: the ratio sample keeps its own quality gates."""
    import shutil

    from fast_hippos.pipeline import reapply_settings

    ratio = tmp_path / "exp" / "ratio_sample"
    shutil.copytree(experiment / "sample_A", ratio)
    used = json.loads((ratio / "settings_used.json").read_text())
    used["input"]["modality"] = "ratio"
    used["screening"]["baseline_calibration_diff"] = None
    used["screening"]["max_baseline_deviation"] = None
    (ratio / "settings_used.json").write_text(json.dumps(used))
    s = Settings()  # tcspc, with the default lifetime gates
    s.screening.criteria = [Criterion("peak_response", ">", 0.4)]
    merged = reapply_settings(ratio, s.to_dict())
    assert merged["screening"]["baseline_calibration_diff"] is None and merged["screening"]["max_baseline_deviation"] is None
    assert merged["screening"]["criteria"] == used["screening"]["criteria"]  # in the units of the ratio sample
    s.display.min_lifetime, s.display.max_lifetime = 2.0, 3.6
    assert reapply_settings(ratio, s.to_dict())["display"]["min_lifetime"] == used["display"]["min_lifetime"]
    # the experiment folder was copied: the sample now belongs to the folder it is in, when that is an experiment
    assert merged["input"]["experiment"] == str(experiment)  # tmp_path/exp has no experiment overview
    shutil.copy(experiment / "index.html", tmp_path / "exp" / "index.html")
    assert reapply_settings(ratio, s.to_dict())["input"]["experiment"] == str((tmp_path / "exp").resolve())


def test_output_folder_must_not_be_the_experiment_folder(tmp_path):
    from fast_hippos.checks import check_inputs

    s = Settings()
    s.input.experiment = tmp_path
    s.input.output = tmp_path
    assert any("is the experiment folder" in p for p in check_inputs(s))


def test_samples_in_natural_order_and_tables_with_the_image_names(experiment, tmp_path):
    import shutil

    exp = tmp_path / "plates"
    for name in ["plate 10", "plate 2"]:
        shutil.copytree(experiment / "sample_A", exp / name)
    assert [f.name for f in run_folders(exp)] == ["plate 2", "plate 10"]
    from fast_hippos.experiment import write_experiment_overview

    write_experiment_overview(exp, failed=["plate 10"])
    data = read_overview_data(exp / "index.html")
    assert len({i["name"] for i in data["images"]}) == 2 and {i["image"] for i in data["images"]} == {data["images"][0]["image"]}
    summary = (exp / "experiment_summary.tsv").read_text().splitlines()
    assert len({line.split("\t")[2] for line in summary[1:]}) == 1  # the image column: its own name in both samples
    assert "Not re-applied" in data["notes"][0] and "plate 10" in data["notes"][0]


def test_run_samples_makes_every_image_a_sample(tmp_path):
    """run_samples (the window's Run analysis): each image a run of its own in the experiment folder, named after it
    (or as given), with its label; then the experiment overview."""
    from fast_hippos.pipeline import run_samples, sample_list

    files = [save_tiff(make_timelapse(seed=k)[0], tmp_path / f"plate {k}.tif") for k in (1, 2)]
    s = Settings()
    s.input.files = files
    s.input.experiment = tmp_path / "screen"
    s.segmentation.method = "threshold"
    s.segmentation.diameter = 18
    s.segmentation.min_cell_size = 30
    assert [x["name"] for x in sample_list(s)] == ["plate 1", "plate 2"]
    samples = [{"file": str(files[0]), "series": None, "name": "first", "label": "control"},
               {"file": str(files[1]), "series": None, "name": "second", "label": None}]
    assert run_samples(s, samples) == []
    exp = tmp_path / "screen"
    assert [f.name for f in run_folders(exp)] == ["first", "second"]
    data = read_overview_data(exp / "index.html")
    assert [(r["name"], r["label"]) for r in data["runs"]] == [("first", "control"), ("second", "")]
    assert all(len(json.loads((exp / n / "run.json").read_text())["images"]) == 1 for n in ("first", "second"))


def _flat_experiment(tmp_path):
    from fast_hippos.pipeline import run_samples

    file = save_tiff(make_timelapse(seed=1)[0], tmp_path / "plate.tif")
    s = Settings()
    s.input.files = [file]
    s.input.experiment = tmp_path / "screen"
    s.segmentation.method = "threshold"
    s.segmentation.diameter = 18
    s.segmentation.min_cell_size = 30
    samples = [{"file": str(file), "series": None, "name": "first", "label": "control"}]
    assert run_samples(s, samples) == []
    return s, samples, tmp_path / "screen"


def test_an_image_has_one_folder(tmp_path):
    """The results of an image are directly in its folder, and everything that reads a run finds them there."""
    from fast_hippos.pipeline import run_info, run_samples

    s, samples, exp = _flat_experiment(tmp_path)
    image = exp / "first"
    assert (image / "dashboard.html").exists() and (image / "meta.json").exists() and not (image / "first").exists()
    assert [i["folder"] for i in run_info(image)["images"]] == ["."]
    assert run_info(exp) is None  # the experiment folder is not a run of its images
    assert read_overview_data(exp / "index.html")["images"][0]["href"] == "first/dashboard.html"
    page = (image / "dashboard.html").read_text(encoding="utf-8")
    assert '"overview_href":"../index.html"' in page.replace(" ", "")
    assert reapply_experiment(exp, {"screening": {"logic": "OR"}}) == []
    assert json.loads((image / "settings_used.json").read_text())["screening"]["logic"] == "OR"

    (image / "my notes.txt").write_text("mine")  # a second run replaces the results, and only those
    assert run_samples(s, samples) == []
    assert (image / "my notes.txt").read_text() == "mine"
    assert (image / "dashboard.html").exists() and not (image / "_previous_run").exists()


def test_a_new_run_does_not_overwrite_foreign_files(tmp_path):
    from fast_hippos.pipeline import clear_plan

    folder = tmp_path / "image"
    folder.mkdir()
    (folder / "labels.tif").write_bytes(b"not from FAST-HIPPOS")
    assert clear_plan(folder, [], flat=True)["blocked"]
    assert not clear_plan(folder, [])["blocked"]  # (a run with a folder per image does not write it here)
    assert "labels.tif" not in clear_plan(folder, [])["files"]


def test_the_previous_layout_still_works(tmp_path):
    """An experiment of an earlier version: a folder per image inside the folder of the run."""
    from fast_hippos.pipeline import run_info

    exp = tmp_path / "old"
    for k in (1, 2):
        s = Settings()
        s.input.files = [save_tiff(make_timelapse(seed=k)[0], tmp_path / f"p{k}.tif")]
        s.input.output = exp / f"p{k}"
        s.input.experiment = exp
        s.segmentation.method = "threshold"
        s.segmentation.diameter = 18
        s.segmentation.min_cell_size = 30
        run(s)
    assert (exp / "p1" / "p1" / "dashboard.html").exists()
    assert [i["folder"] for i in run_info(exp / "p1")["images"]] == ["p1"]
    assert reapply_experiment(exp, {"screening": {"logic": "OR"}}) == []
    assert read_overview_data(exp / "index.html")["images"][0]["href"] == "p1/p1/dashboard.html"


def _two_readouts(monkeypatch, tmp_path):
    """An image as read from a .lif with a LAS X fit: two more channels (photons, photons x mean arrival) per readout."""
    from fast_hippos import pipeline
    from fast_hippos.config import Modality, ReadoutSettings

    file = save_tiff(make_timelapse(seed=3)[0], tmp_path / "fit.tif")
    original = pipeline.iter_images

    def with_fit(path, series=None, bidirectional=None, channels=None, flim_fit=False):
        for image in original(path, series, bidirectional, channels):
            photons = image.data[:, :1].astype(np.float32) + 1
            first, second = photons * 2.5, photons * (3.0 + 0.2 * (np.arange(len(photons)) >= 30)[:, None, None, None])
            image.data = np.concatenate([image.data.astype(np.float32), photons, first, photons, second], axis=1)
            n = image.data.shape[1] - 4
            fit = {"taus": [0.6, 3.4], "fixed": True, "detector": "", "emission_nm": None}
            image.extra |= {"flim_fit": [fit | {"channel": 1, "photons": n + 1, "weighted": n + 2},
                                         fit | {"channel": 2, "photons": n + 3, "weighted": n + 4}]}
            yield image

    monkeypatch.setattr(pipeline, "iter_images", with_fit)
    s = Settings()
    s.input.files = [file]
    s.input.modality = Modality.TCSPC
    s.input.experiment = tmp_path / "screen"
    s.input.readouts = [ReadoutSettings("cAMP", 1), ReadoutSettings("Calcium", 2, stimulation_frame=30)]
    s.segmentation.method = "threshold"
    s.segmentation.diameter = 18
    s.segmentation.min_cell_size = 30
    s.screening.enabled = True
    s.screening.baseline_calibration_diff = None
    s.screening.max_baseline_deviation = None
    s.screening.criteria = [Criterion("Calcium.peak_response", ">", 0.1)]
    return s, [{"file": str(file), "series": None, "name": "image", "label": None}], tmp_path / "screen" / "image"


def test_two_readouts_share_cells_and_hits(tmp_path, monkeypatch):
    """Every readout has its own folder, traces and timing on the same cells; criteria can use the other readout."""
    import pandas as pd

    from fast_hippos import gui
    from fast_hippos.pipeline import clear_plan, run_info, run_samples

    s, samples, image = _two_readouts(monkeypatch, tmp_path)
    assert run_samples(s, samples) == []
    first, second = (pd.read_csv(d / "cells.tsv", sep="\t") for d in (image, image / "Calcium"))
    assert len(first) == len(second) and first["hit"].any() and (first["hit"] == second["hit"]).all()
    assert np.allclose(first["Calcium.peak_response"], second["peak_response"], equal_nan=True)
    assert json.loads((image / "Calcium" / "events.json").read_text())["stimulation"] == 30
    assert [i["folder"] for i in run_info(image)["images"]] == ["."]  # the readout is not another image
    assert "Calcium" in clear_plan(image)["folders"]
    assert gui._run_folder(image / "Calcium" / "dashboard.html") == image
    page = (image / "Calcium" / "dashboard.html").read_text(encoding="utf-8")
    assert '"overview_href":"../../index.html"' in page and '"href":"../dashboard.html"' in page
    # the image of the other readout, for the second channel of the image panel: its frames and projection
    assert '"frames_path":"../frames"' in page and (image / "frames" / "p.js").exists()

    assert reapply_experiment(s.input.experiment, {"screening": {"criteria": [
        {"metric": "Calcium.peak_response", "op": ">", "value": 99.0}]}}) == []
    assert not pd.read_csv(image / "cells.tsv", sep="\t")["hit"].any()
    assert not pd.read_csv(image / "Calcium" / "cells.tsv", sep="\t")["hit"].any()


def test_two_linked_fitted_tiffs_are_two_readouts(tmp_path):
    """A fitted TIFF with a second fitted TIFF linked to it: two readouts on the same cells, each with its own taus."""
    import pandas as pd

    from fast_hippos.checks import check_inputs
    from fast_hippos.config import Modality, ReadoutSettings
    from fast_hippos.gui import to_toml
    from fast_hippos.pipeline import run_samples

    camp = save_tiff(make_timelapse(seed=3)[0], tmp_path / "plate_cAMP.tif")
    ca = save_tiff(make_timelapse(seed=3, tau1=0.5, tau2=2.8, stimulation=30)[0], tmp_path / "plate_Ca.tif")
    s = Settings()
    s.input.files = [camp]
    s.input.modality = Modality.TCSPC
    s.input.experiment = tmp_path / "screen"
    s.input.readout_files = {str(camp): str(ca)}
    s.input.readouts = [ReadoutSettings("cAMP", 1), ReadoutSettings("Calcium", 2, tau1=0.5, tau2=2.8)]
    s.segmentation.method = "threshold"
    s.segmentation.diameter = 18
    s.segmentation.min_cell_size = 30
    s.screening.enabled = False
    assert Settings.from_dict(tomllib.loads(to_toml(s.to_dict()))).input.readout_files == s.input.readout_files  # (paths as keys)
    assert check_inputs(s, True) == []
    assert run_samples(s, [{"file": str(camp), "series": None, "name": "plate", "label": None}]) == []
    image = tmp_path / "screen" / "plate"
    first, second = (pd.read_csv(d / "cells.tsv", sep="\t") for d in (image, image / "Calcium"))
    assert len(first) == len(second) > 0
    assert json.loads((image / "Calcium" / "readout.json").read_text())["taus"] == [0.5, 2.8]
    assert json.loads((image / "Calcium" / "events.json").read_text())["stimulation"] == 30
    assert json.loads((image / "settings_used.json").read_text())["input"]["readout_files"] == {str(camp): str(ca)}

    other = save_tiff(make_timelapse(seed=3, n_frames=40)[0], tmp_path / "short.tif")
    s.input.readout_files = {str(camp): str(other)}
    assert any("must be the same image" in p for p in check_inputs(s, True))


def test_the_experiment_remembers_its_images(tmp_path):
    from fast_hippos import gui
    from fast_hippos.experiment import read_image_list, write_image_list

    _, _, exp = _flat_experiment(tmp_path)
    assert read_image_list(exp) == []  # an experiment without the list still shows its analyzed images
    info = gui.experiment_info(str(exp))
    assert info["samples"][0]["file"] == str(tmp_path / "plate.tif") and info["samples"][0]["label"] == "control"
    new = {"file": "D:/data/next.lif", "series": 2, "series_name": "Series003", "name": "next", "label": "drug", "use": True,
           "readout_file": "D:/data/next_Ca.tif"}
    write_image_list(exp, [new])
    assert gui.experiment_info(str(exp))["saved"] == [new]
    assert [f.name for f in run_folders(exp)] == ["first"]  # the list is not a run

    job = gui.Job()
    gui.set_image_label(job, str(exp), "first", "renamed")
    assert read_overview_data(exp / "index.html")["runs"][0]["label"] == "renamed"
    with pytest.raises(ValueError):
        gui.set_image_label(job, str(exp), "../elsewhere", "x")
