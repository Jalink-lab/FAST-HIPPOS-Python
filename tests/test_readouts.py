"""Several FLIM readouts (channels of a LAS X fit, or linked fitted TIFFs) of one image: they share the cells, the timing
and the hits, and none of them comes before the others."""

import json
import shutil
import tomllib
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from fast_hippos import events, gui, pipeline
from fast_hippos.checks import check_inputs
from fast_hippos.config import Criterion, Modality, ReadoutGates, ReadoutSettings, Settings
from fast_hippos.experiment import build_experiment_data, read_overview_data
from fast_hippos.pipeline import clear_plan, reapply_experiment, reapply_settings, run_info, run_samples
from fast_hippos.synthetic import make_timelapse, save_tiff

T = 60
STIMULATION, CALIBRATION = 15, 45


def _camp(t):  # rises at the stimulation, goes down at the calibration: no calibration for this sensor
    return 2.5 + 0.3 * (t >= STIMULATION) - 0.5 * (t >= CALIBRATION)


def _calcium(t):  # a response that fades, and a calibration
    return 3.0 + 0.4 * (t >= STIMULATION) * np.exp(-np.maximum(t - STIMULATION, 0) / 15.0) * (t < CALIBRATION) + 0.8 * (t >= CALIBRATION)


def two_readouts(monkeypatch, tmp_path, order=(1, 2)):
    """An image as read from a .lif with a LAS X fit: two more channels (photons, photons x mean arrival) per readout."""
    file = save_tiff(make_timelapse(seed=3, n_frames=T)[0], tmp_path / "image.tif")
    original = pipeline.iter_images

    def with_fit(path, series=None, bidirectional=None, channels=None, flim_fit=False, bidirectional_auto=None):
        for image in original(path, series, bidirectional, channels):
            photons = image.data[:, :1].astype(np.float32) + 1
            t, rng = np.arange(T), np.random.default_rng(1)
            noise = rng.normal(0, 0.01, (2, T))
            first, second = (photons * (f(t) + n).astype(np.float32)[:, None, None, None] for f, n in zip((_camp, _calcium), noise, strict=True))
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
    s.input.readouts = [{1: ReadoutSettings("cAMP", 1), 2: ReadoutSettings("Calcium", 2)}[k] for k in order]
    s.segmentation.method = "threshold"
    s.segmentation.diameter = 18
    s.segmentation.min_cell_diameter = 3
    s.screening.enabled = True
    s.screening.criteria = [Criterion("Calcium.peak_response", ">", 0.2), Criterion("cAMP.mean_response", ">", 0.1, logic="AND")]
    return s, [{"file": str(file), "series": None, "name": "image", "label": None}], tmp_path / "screen" / "image"


def cells(folder):
    return pd.read_csv(folder / "cells.tsv", sep="\t")


@pytest.fixture
def analyzed(monkeypatch, tmp_path):
    s, samples, image = two_readouts(monkeypatch, tmp_path)
    assert run_samples(s, samples) == []
    return s, image


def test_every_readout_has_a_folder_and_the_same_cells_and_hits(analyzed):
    _, image = analyzed
    camp, calcium, both = cells(image / "cAMP"), cells(image / "Calcium"), cells(image)
    assert len(camp) == len(calcium) == len(both) > 0
    assert both["hit"].all() and (camp["hit"] == calcium["hit"]).all()
    assert np.allclose(camp["Calcium.peak_response"], calcium["peak_response"], equal_nan=True)
    assert np.allclose(calcium["cAMP.peak_response"], camp["peak_response"], equal_nan=True)
    assert {"cAMP.peak_response", "Calcium.peak_response", "cAMP.valid", "Calcium.valid"} <= set(both) and "peak_response" not in both
    assert set(pd.read_csv(image / "hits.tsv", sep="\t")["image"]) == {"image"}

    info = run_info(image)["images"]
    assert [(i["name"], i["folder"], i["pages"]) for i in info] == [("image", ".", ["cAMP", "Calcium"])]  # one image
    assert {"cAMP", "Calcium"} <= set(clear_plan(image)["folders"])
    assert gui.output_info(str(image))["images"] == ["cAMP", "Calcium"]
    for name, other in (("cAMP", "Calcium"), ("Calcium", "cAMP")):
        assert gui._run_folder(image / name / "dashboard.html") == image
        page = (image / name / "dashboard.html").read_text(encoding="utf-8")
        assert '"overview_href":"../../index.html"' in page and f'"href":"../{other}/dashboard.html"' in page
        assert f'"frames_path":"../{other}/frames"' in page and (image / other / "frames" / "p.js").exists()


def test_the_readouts_share_the_timing_and_a_calibration_that_only_one_of_them_shows(analyzed):
    _, image = analyzed
    for name in ("cAMP", "Calcium"):
        ev = json.loads((image / name / "events.json").read_text())
        assert (ev["stimulation"], ev["calibration"]) == (STIMULATION, CALIBRATION)
    # the gate on the calibration response is for calcium; it would reject every cell of cAMP, which goes down
    assert cells(image / "cAMP")["calibration_response"].median() < 0
    assert cells(image / "cAMP")["valid"].all() and cells(image / "Calcium")["valid"].all()


def test_the_order_of_the_readouts_does_not_matter(monkeypatch, tmp_path):
    found = []
    for k, order in enumerate([(1, 2), (2, 1)]):
        (tmp_path / str(k)).mkdir()
        with monkeypatch.context() as m:
            s, samples, image = two_readouts(m, tmp_path / str(k), order)
            assert run_samples(s, samples) == []
            found.append({name: cells(image / name) for name in ("cAMP", "Calcium")} | {"": cells(image)})
    for name, table in found[0].items():
        pd.testing.assert_frame_equal(table, found[1][name], check_like=True)


def test_shared_transitions_are_found_in_any_readout():
    rng = np.random.default_rng(0)
    flat = rng.normal(0, 0.01, (60, 40)) + 2.0
    step = rng.normal(0, 0.01, (60, 40)) + 2.0 + 0.5 * (np.arange(60) >= 20)[:, None] + 0.5 * (np.arange(60) >= 45)[:, None]
    for traces in ([flat, step], [step, flat]):
        found = events.shared_transitions([(k.mean(axis=1), k) for k in traces], 5.0)
        assert [f for f, _ in found] == [20, 45]
        assert all(traces[k] is step for _, k in found)


def test_a_readout_can_have_its_own_frames_and_gates(monkeypatch, tmp_path):
    s, samples, image = two_readouts(monkeypatch, tmp_path)
    s.input.readouts[0].stimulation_frame = 20
    s.input.readouts[1].gates = ReadoutGates(max_baseline_deviation=0.0)  # no calcium value is exactly that of the population
    assert run_samples(s, samples) == []
    frames = {n: json.loads((image / n / "events.json").read_text())["stimulation"] for n in ("cAMP", "Calcium")}
    assert frames == {"cAMP": 20, "Calcium": STIMULATION}
    camp, calcium = cells(image / "cAMP"), cells(image / "Calcium")
    assert camp["valid"].all() and calcium["valid"].sum() <= 1
    assert (camp["hit"] <= calcium["valid"]).all() and (cells(image)["valid"] == calcium["valid"]).all()


def test_the_overview_has_every_readout(analyzed):
    _, image = analyzed
    for data in (read_overview_data(image / "index.html"), build_experiment_data(image.parent)):
        assert [(im["of"], im["readout"]) for im in data["images"]] == [("image", "cAMP"), ("image", "Calcium")]
        a, b = data["images"]
        assert a["n_hits"] == b["n_hits"] > 0 and a["n_valid_image"] == b["n_valid_image"]
        assert a["y_range"] != b["y_range"]
        assert "no_cal_response" not in [f["key"] for im in data["images"] for f in im["flags"]]
    assert [im["href"] for im in data["images"]] == ["image/cAMP/dashboard.html", "image/Calcium/dashboard.html"]
    table = pd.read_csv(image.parent / "experiment_summary.tsv", sep="\t")
    assert list(table["readout"]) == ["cAMP", "Calcium"] and list(table["image"]) == ["image", "image"]
    info = gui.experiment_info(str(image.parent))["samples"][0]
    assert info["images"] == ["cAMP", "Calcium"] and info["hits"] == a["n_hits"]  # (counted once)


def test_reapply_with_criteria_on_any_readout(analyzed):
    s, image = analyzed
    for metric in ("Calcium.peak_response", "cAMP.peak_response", "peak_response"):  # (without a name: settings of before)
        assert reapply_experiment(s.input.experiment, {"screening": {"criteria": [{"metric": metric, "op": ">", "value": 99.0}]}}) == []
        assert not any(cells(d)["hit"].any() for d in (image, image / "cAMP", image / "Calcium"))
    # readouts that were given another name in the window since: the results keep theirs, the criteria follow
    changes = {"screening": {"criteria": [{"metric": "Ca.peak_response", "op": ">", "value": 0.2}]},
               "input": {"readouts": [{"name": "Epac", "channel": 1}, {"name": "Ca", "channel": 2}]}}
    assert reapply_settings(image, changes)["screening"]["criteria"][0]["metric"] == "Calcium.peak_response"


def test_results_of_before_get_the_equal_layout(analyzed):
    """Until 0.1.0b8 the first readout was in the folder of the image itself, the other one in a folder inside it."""
    s, image = analyzed
    was = {n: cells(image / n) for n in ("cAMP", "Calcium")}
    for f in (image / "cAMP").iterdir():
        if f.name != "readout.json":
            target = image / f.name
            if target.is_dir():
                shutil.rmtree(target)
            shutil.move(str(f), str(target)) if not target.exists() else f.replace(target)
    shutil.rmtree(image / "cAMP")
    for d, name in ((image, "image"), (image / "Calcium", "image · Calcium")):
        meta = json.loads((d / "meta.json").read_text())
        meta["name"] = name
        del meta["image"], meta["readout"]["position"]
        (d / "meta.json").write_text(json.dumps(meta))
    assert run_info(image)["images"][0]["pages"] == [".", "Calcium"]
    for _ in range(2):
        assert reapply_experiment(s.input.experiment, {}) == []
        assert run_info(image)["images"][0]["pages"] == ["cAMP", "Calcium"]
        assert not (image / "dashboard.html").exists() and (image / "labels.tif").exists()
        for name, table in was.items():
            pd.testing.assert_frame_equal(cells(image / name), table)


def test_a_dashboard_applies_for_the_image_whichever_readout_it_shows(analyzed, monkeypatch, tmp_path):
    _, image = analyzed
    monkeypatch.setattr(gui, "LAST_SETTINGS", tmp_path / "last.toml")
    started = []
    job = SimpleNamespace(removed={}, applied="", start=lambda settings, **k: started.append(settings) or 1)
    toml = ('[[input.readouts]]\nname = "cAMP"\nchannel = 1\nstimulation_frame = 17\n[[input.readouts]]\nname = "Calcium"\nchannel = 2\n'
            'gates = { baseline_calibration_diff = [], max_baseline_deviation = 0.1 }\n[events]\nstimulation_frame = 16\n'
            '[screening]\nenabled = true\ncriteria = [{ metric = "cAMP.peak_response", op = ">", value = 0.1 }]\n')
    for name in ("cAMP", "Calcium"):
        gui.apply_from_dashboard(job, str(image / name / "dashboard.html"), toml, None, "image", "all", f"image · {name}", True)
        s = Settings.from_dict(started[-1])
        camp, calcium = s.input.readouts
        assert (camp.stimulation_frame, calcium.stimulation_frame, s.events.stimulation_frame) == (17, None, 16)
        assert camp.gates is None and calcium.gates == ReadoutGates(None, 0.1)
        assert s.screening.max_baseline_deviation == Settings().screening.max_baseline_deviation  # (those for all readouts)
    # as own timing: that of the image, and the frames that only count for the readout of the page
    own = '[image."image".events]\nstimulation_frame = 14\n[image."image · Calcium".events]\ncalibration_frame = 44\n'
    gui.apply_from_dashboard(job, str(image / "Calcium" / "dashboard.html"), own, None, "image", "image", "image · Calcium", True)
    assert started[-1]["image"] == {"image": {"events": {"stimulation_frame": 14}}, "image · Calcium": {"events": {"calibration_frame": 44}}}


def test_the_frames_of_a_run_with_every_channel_can_be_set_afterwards(monkeypatch, tmp_path):
    """No list of readouts in the settings (every channel of the fit): own frames of one of them keep them all."""
    s, samples, image = two_readouts(monkeypatch, tmp_path)
    s.input.readouts, s.screening.criteria = [], []
    assert run_samples(s, samples) == []
    assert (image / "ch1").is_dir() and (image / "ch2").is_dir()
    changes = {"input": {"readouts": [{"name": "ch1", "channel": 1}, {"name": "ch2", "channel": 2, "stimulation_frame": 20}]}}
    assert [(r["name"], r.get("stimulation_frame")) for r in reapply_settings(image, changes)["input"]["readouts"]] == [("ch1", None), ("ch2", 20)]
    assert reapply_settings(image, {})["input"]["readouts"] == []


def test_checks_of_the_readouts(monkeypatch, tmp_path):
    s, _, _ = two_readouts(monkeypatch, tmp_path)
    assert check_inputs(s, True) == []
    s.input.readouts[1].name = "camp"
    assert any("Two FLIM readouts are named" in p for p in check_inputs(s, True))
    s.input.readouts[1].name = "Ca"
    assert any("uses the readout Calcium, which is not analyzed" in p for p in check_inputs(s, True))
    s.input.readouts[1].name = "Calcium"
    s.input.readouts[1].stimulation_frame, s.events.calibration_frame = 50, 45
    assert any("readout Calcium" in p for p in check_inputs(s, True))


def test_two_linked_fitted_tiffs_are_two_readouts(tmp_path):
    """A fitted TIFF with another fitted TIFF linked to it: two readouts of the same cells, each with its own taus."""
    camp = save_tiff(make_timelapse(seed=3)[0], tmp_path / "plate_cAMP.tif")
    ca = save_tiff(make_timelapse(seed=3, tau1=0.5, tau2=2.8)[0], tmp_path / "plate_Ca.tif")
    s = Settings()
    s.input.files = [camp]
    s.input.modality = Modality.TCSPC
    s.input.experiment = tmp_path / "screen"
    s.input.readout_files = {str(camp): str(ca)}
    s.input.readouts = [ReadoutSettings("cAMP", 1), ReadoutSettings("Calcium", 2, tau1=0.5, tau2=2.8)]
    s.segmentation.method = "threshold"
    s.segmentation.diameter = 18
    s.segmentation.min_cell_diameter = 3
    s.screening.enabled = False
    assert Settings.from_dict(tomllib.loads(gui.to_toml(s.to_dict()))).input.readout_files == s.input.readout_files  # (paths as keys)
    assert check_inputs(s, True) == []
    assert run_samples(s, [{"file": str(camp), "series": None, "name": "plate", "label": None}]) == []
    image = tmp_path / "screen" / "plate"
    assert len(cells(image / "cAMP")) == len(cells(image / "Calcium")) > 0
    assert json.loads((image / "Calcium" / "readout.json").read_text())["taus"] == [0.5, 2.8]
    assert json.loads((image / "settings_used.json").read_text())["input"]["readout_files"] == {str(camp): str(ca)}

    other = save_tiff(make_timelapse(seed=3, n_frames=40)[0], tmp_path / "short.tif")
    s.input.readout_files = {str(camp): str(other)}
    assert any("must be the same image" in p for p in check_inputs(s, True))


def test_the_cells_can_be_found_in_one_readout(monkeypatch, tmp_path, caplog):
    s, samples, image = two_readouts(monkeypatch, tmp_path)
    s.segmentation.readout = 2
    with caplog.at_level("INFO"):
        assert run_samples(s, samples) == []
    assert "Cells are found in the readout Calcium" in caplog.text and len(cells(image)) > 0
    assert '"cells_found_in":"the readout Calcium"' in (image / "cAMP" / "dashboard.html").read_text(encoding="utf-8")
    s.segmentation.readout = 5  # not a readout of this image: all of them together, with a warning
    caplog.clear()
    with caplog.at_level("INFO"):
        assert run_samples(s, samples) == []
    assert "no readout ch5" in caplog.text and "Cells are found in the readouts together" in caplog.text
