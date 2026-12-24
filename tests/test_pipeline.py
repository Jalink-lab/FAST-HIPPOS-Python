import json

import numpy as np
import pandas as pd
import pytest

from conftest import make_result
from fast_hippos import events, kymograph, modalities, screening, stage
from fast_hippos.config import Criterion, EventSettings, Modality, ScreeningSettings, Settings
from fast_hippos.pipeline import run
from fast_hippos.synthetic import make_timelapse, save_tiff


@pytest.fixture(scope="module")
def synthetic():
    return make_timelapse(seed=1)


def test_tcspc_pooled_lifetime_is_unbiased(synthetic):
    image, truth = synthetic  # low counts (~40 photons/pixel)
    intensity, lifetime = modalities.tcspc(image.channel(1), image.channel(2), 0.6, 3.4)
    pooled = kymograph.cell_values(intensity, lifetime, truth.labels, Modality.TCSPC)
    assert pooled.shape == truth.lifetimes.shape
    err = pooled - truth.lifetimes
    assert abs(np.nanmean(err)) < 0.005  # unbiased
    assert np.nanstd(err) < 0.025  # photon noise only
    # the Fiji estimator (intensity-weighted mean of pixel lifetimes) is biased upward and noisier (issue I19)
    fiji_err = kymograph.weighted_lifetime(intensity, lifetime, truth.labels) - truth.lifetimes
    assert np.nanmean(fiji_err) > 0.02
    assert np.nanstd(fiji_err) > np.nanstd(err)


def test_ratio_pooled():
    labels = np.array([[1, 1], [2, 2]])
    c1 = np.array([[[10.0, 30.0], [5.0, 5.0]]])
    c2 = np.array([[[10.0, 10.0], [10.0, 0.0]]])
    intensity, ratio = modalities.ratio(c1, c2)
    values = kymograph.cell_values(intensity, ratio, labels, Modality.RATIO)
    np.testing.assert_allclose(values[0], [40 / 20, 5 / 10])  # sum(C1) / sum(C2); pixels with a zero are excluded


def test_event_detection(synthetic):
    image, truth = synthetic
    intensity, lifetime = modalities.tcspc(image.channel(1), image.channel(2), 0.6, 3.4)
    kymo = kymograph.cell_values(intensity, lifetime, truth.labels, Modality.TCSPC)
    ev = events.determine(kymograph.population_mean(kymo), EventSettings(), kymo)
    assert (ev.stimulation, ev.calibration) == (truth.stimulation, truth.calibration)
    assert ev.baseline == slice(0, truth.stimulation - 1)
    assert ev.response == slice(truth.stimulation, truth.calibration - 1)


def test_no_transition_in_a_short_flat_trace():
    """5 frames: the MAD of d2 rests on 3 values and can be ~0 (two nearly equal), so that a flat trace showed a
    'stimulation'; the noise expected from the cells is the floor."""
    kymo = np.random.default_rng(4).normal(3.3, 0.05, size=(5, 1600))  # (T, N), no transition
    # a mean trace with the second differences of the flat testforbram data (5 frames): 0.00018, -0.00053, -0.00054
    mean = 3.3 + np.array([0.0, 0.0, 0.00018, -0.00017, -0.00106])
    np.testing.assert_allclose(events.second_derivative(mean)[1:-1], [0.00018, -0.00053, -0.00054], atol=1e-12)
    assert events.detect(mean, 5) == (2, None)  # the MAD alone sees a 0.0002 ns "stimulation"
    assert events.detect(mean, 5, kymo) == (None, None)
    ev = events.determine(mean, EventSettings(), kymo)
    assert ev.baseline_only and ev.detected


def test_cell_noise_floor_keeps_real_steps():
    rng = np.random.default_rng(5)
    kymo = rng.normal(2.5, 0.1, size=(12, 400))
    kymo[4:] += 0.15  # stimulation at frame 4; the noise of the mean's d2 is 0.1 * sqrt(6 / 400) = 0.012 ns
    assert events.detect(kymograph.population_mean(kymo), 5, kymo) == (4, None)
    assert events.cell_noise_sigma(kymo) == pytest.approx(0.1 * np.sqrt(6) / np.sqrt(400), rel=0.15)
    assert events.cell_noise_sigma(kymo[:2]) == 0.0  # too short to estimate


def test_screening_finds_responders(synthetic):
    _, truth = synthetic
    ev = events.Events(truth.lifetimes.shape[0], truth.stimulation, truth.calibration)
    sc = ScreeningSettings(enabled=True, criteria=[Criterion("peak_response", ">", 0.2)])
    df = screening.compute_metrics(truth.lifetimes, ev, sc)
    df = screening.find_hits(df, sc, has_calibration=True)
    assert (df["hit"].to_numpy() == truth.responders).mean() > 0.95


def test_and_logic_with_zero_metric():
    df = pd.DataFrame({"baseline": [0.0, 1.0], "calibration_response": [0.7, 0.7], "baseline_offset_from_population": [0, 0],
                       "peak_response": [0.5, 0.5]})
    sc = ScreeningSettings(enabled=True, logic="AND", max_baseline_deviation=None, criteria=[
        Criterion("baseline", "<", 0.5), Criterion("peak_response", ">", 0.2)])
    out = screening.find_hits(df, sc, has_calibration=True)
    assert out["hit"].tolist() == [True, False]  # a true value of 0 must not fail (issue I7)


def test_two_opt_improves_path():
    rng = np.random.default_rng(0)
    pts = rng.random((200, 2))
    nn = stage.nearest_neighbour_path(pts)
    opt = stage.two_opt(pts, nn, max_time=5)
    assert sorted(opt) == list(range(200))
    assert stage.path_length(pts, opt) < stage.path_length(pts, nn)


def test_stitched_info_roundtrip():
    info = stage.StageInfo(np.array([[0.01, 0.02], [0.011, 0.02]]), (2, 1), (1e-4, 1e-4), 0.1)
    parsed = stage.parse_stitched_info(stage.stitched_info_block(info))
    assert parsed.n_tiles == (2, 1)
    np.testing.assert_allclose(parsed.positions, info.positions)
    np.testing.assert_allclose(parsed.tile_size, info.tile_size)
    assert parsed.overlap == pytest.approx(0.1)
    assert parsed.origin is None and parsed.origin_xy == pytest.approx((0.01, 0.02))  # first tile (Fiji)
    # the Python stitching adds the image origin and the bidirectional correction after the Fiji lines
    info.origin, info.bidirectional = (0.0095, 0.0195), 0.9
    block = stage.stitched_info_block(info)
    assert block.splitlines()[6] == "overlap (%):"
    parsed = stage.parse_stitched_info(block)
    assert parsed.origin_xy == pytest.approx((0.0095, 0.0195)) and parsed.bidirectional == pytest.approx(0.9)


def test_full_run(tmp_path, synthetic):
    image, truth = synthetic
    positions = tmp_path / "stage.txt"
    positions.write_text("0.0123\n0.0456\n")
    src = save_tiff(image, tmp_path / "synthetic.tif")
    settings = Settings()
    settings.input.files = [src]
    settings.input.output = tmp_path / "out"
    settings.input.additional_channel = 3
    settings.segmentation.method = "threshold"
    settings.segmentation.diameter = 18
    settings.segmentation.min_cell_diameter = 3
    settings.screening.enabled = True
    settings.screening.criteria = [Criterion("peak_response", ">", 0.2)]
    settings.screening.stage_positions_file = positions
    settings.screening.classify_additional_channel = True
    results = run(settings)
    assert len(results) == 1
    r = results[0]
    assert (r.events.stimulation, r.events.calibration) == (truth.stimulation, truth.calibration)
    assert abs(r.n_cells - truth.labels.max()) <= 3
    # hits should be the responders: look up the true label at each cell's centroid
    cells = r.cells
    true_label = truth.labels[cells["centroid_y_(px)"].round().astype(int), cells["centroid_x_(px)"].round().astype(int)]
    agreement = (cells["hit"].to_numpy() == truth.responders[true_label - 1]).mean()
    assert agreement > 0.9
    out = tmp_path / "out"
    for name in ["hits.tsv", "cell_coordinates.tsv", "index.html", "HITS_synthetic.rgn", "hit_positions.png"]:
        assert (out / name).exists(), name
    assert (r.out_dir / "dashboard.html").exists()
    # the dashboard gets the route of the .rgn files: every hit once, as row indices of the cell table
    from fast_hippos.pipeline import _routes

    route = _routes(results, out)[r.name]
    assert sorted(i for chunk in route for i in chunk) == np.flatnonzero(cells["hit"].to_numpy()).tolist()
    # re-analyze with a different criterion uses the saved data
    settings.screening.criteria = [Criterion("peak_response", ">", 0.6)]
    stale = out / "HITS_synthetic_9001-9999.rgn"
    stale.write_text("")
    again = run(settings, reapply=True)
    assert again[0].cells["hit"].sum() < cells["hit"].sum()
    assert not stale.exists()  # chunk files of an earlier run are removed


def test_hits_without_stage_position_are_not_sent_to_the_microscope(tmp_path, synthetic):
    from fast_hippos.pipeline import write_screening_outputs

    image, _ = synthetic
    settings = Settings()
    settings.input.files = [save_tiff(image, tmp_path / f"img{k}.tif") for k in range(2)]  # no stage positions
    settings.input.output = out = tmp_path / "out"
    settings.segmentation.method = "threshold"
    settings.segmentation.diameter = 18
    settings.screening.enabled = True
    settings.screening.criteria = [Criterion("peak_response", ">", 0.2)]
    results = run(settings)
    assert not any(r.stage_known for r in results)
    n = [int(r.cells["hit"].sum()) for r in results]
    assert min(n) > 0 and not list(out.glob("*.rgn"))  # (0, 0) stands in for the positions: no .rgn files
    assert len(pd.read_csv(out / "hits.tsv", sep="\t")) == sum(n)  # but all hits are listed
    # one image with a real position: only its hits are in the .rgn files and their routes
    results[0].stage_known = True
    hits = write_screening_outputs(results, settings, out)
    assert len(hits) == sum(n)
    # one .rgn file: no copies per chunk; the hit list has the visiting order of the hits that are in it
    assert not list(out.glob("hits_*-*.tsv")) and [p.name for p in out.glob("HITS_*.rgn")] == ["HITS_out.rgn"]
    listed = pd.read_csv(out / "hits.tsv", sep="\t")
    routed = listed[listed["visit_order"].notna()]
    assert set(routed["image"]) == {results[0].name} and len(routed) == n[0]
    assert sorted(routed["visit_order"]) == list(range(1, n[0] + 1))
    settings.screening.max_hits_per_rgn = max(1, n[0] // 2)  # several: all by rank, and a file per chunk
    write_screening_outputs(results, settings, out)
    chunks = sorted(out.glob("hits_*-*.tsv"))
    routed = pd.concat(pd.read_csv(c, sep="\t") for c in chunks)
    assert set(routed["image"]) == {results[0].name} and len(routed) == n[0]
    assert len(list(out.glob("HITS_*.rgn"))) == len(chunks) + 1 and "visit_order" not in pd.read_csv(out / "hits.tsv", sep="\t")


def test_new_run_replaces_the_previous_one(tmp_path, synthetic):
    """One output folder holds one run: a new run moves the results of the previous one away (also of images that are
    not in the new run) and removes them when it is complete; other files stay. run.json lists images and inputs."""
    image, _ = synthetic
    src = save_tiff(image, tmp_path / "new.tif")
    out = tmp_path / "out"
    make_result(out / "old_image", "old image")
    (out / "old_STITCHED.tif").write_bytes(b"x")
    (out / "run.json").write_text(json.dumps({"started": "2026-01-01 10:00", "files": ["old_STITCHED.tif"], "complete": True}))
    (out / "HITS_old.rgn").write_text("x")
    (out / "my_notes.txt").write_text("keep")
    settings = Settings()
    settings.input.files = [src]
    settings.input.output = out
    settings.segmentation.method = "threshold"
    settings.segmentation.diameter = 18
    run(settings)
    assert not (out / "old_image").exists() and not (out / "old_STITCHED.tif").exists() and not (out / "HITS_old.rgn").exists()
    assert not (out / "_previous_run").exists()  # removed once the new run is complete
    assert (out / "my_notes.txt").read_text() == "keep"
    from fast_hippos.pipeline import run_info

    info = run_info(out)
    assert [i["name"] for i in info["images"]] == ["new"] and info["images"][0]["source"] == str(src)
    assert info["complete"] and info["inputs"] == [str(src)]
    log = (out / "run_log.txt").read_text(encoding="utf-8")
    assert "moved to _previous_run" in log and "old_image/" in log
    # a re-analysis processes the images of that run and says so
    run(settings, reapply=True)
    log = (out / "run_log.txt").read_text(encoding="utf-8")
    assert "for the 1 image(s) of the run of" in log and ": new" in log
    rj = json.loads((out / "run.json").read_text())
    assert rj["reapplied"] and rj["started"] == info["started"]


def test_new_run_never_moves_its_own_inputs(tmp_path, synthetic, monkeypatch):
    """A stitched image of the previous run used as input stays; a file the run reads inside a result folder blocks the
    run before anything is moved; a run that fails keeps the previous run in _previous_run."""
    from fast_hippos import pipeline
    from fast_hippos.checks import SettingsError

    image, _ = synthetic
    out = tmp_path / "out"
    out.mkdir()
    src = save_tiff(image, out / "scan_STITCHED.tif")  # written by the previous run, now an input
    (out / "run.json").write_text(json.dumps({"started": "2026-01-01 10:00", "files": ["scan_STITCHED.tif"], "complete": True}))
    make_result(out / "old", "old")
    settings = Settings()
    settings.input.files = [src]
    settings.input.output = out
    settings.segmentation.method = "labelmap"
    settings.segmentation.labelmap = out / "old" / "labels.tif"
    (out / "old" / "labels.tif").write_bytes(b"x")
    with pytest.raises(SettingsError, match="inside old"):
        run(settings)
    assert (out / "old" / "meta.json").exists() and src.exists()  # nothing moved
    settings.segmentation.method = "threshold"
    settings.segmentation.labelmap = None
    settings.segmentation.diameter = 18
    monkeypatch.setattr(pipeline, "process_image", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("crash")))
    with pytest.raises(RuntimeError):
        run(settings)
    assert src.exists()  # the input was not moved
    assert (out / "_previous_run" / "old" / "meta.json").exists()  # the previous run is kept
    monkeypatch.undo()
    run(settings)
    assert not (out / "_previous_run").exists() and [i["name"] for i in pipeline.run_info(out)["images"]] == ["scan_STITCHED"]


def test_settings_override(tmp_path):
    base = tmp_path / "config.toml"
    base.write_text('[input]\nfiles = ["a.tif"]\n[events]\nstimulation_frame = 6\n[screening]\nenabled = false\n'
                    'criteria = [{ metric = "baseline", op = "<", value = 2.5 }]\n')
    override = tmp_path / "screening.toml"
    override.write_text('[events]\nstimulation_frame = ""\n[screening]\nenabled = true\nbaseline_calibration_diff = []\n'
                        'criteria = [{ metric = "peak_response", op = ">", value = 0.3 }]\n')
    s = Settings.from_toml(base, overrides=[override])
    assert s.events.stimulation_frame is None  # "" clears a value
    assert s.screening.enabled and s.screening.baseline_calibration_diff is None
    assert [c.metric for c in s.screening.criteria] == ["peak_response"]  # lists are replaced
    assert s.input.files[0].name == "a.tif"  # untouched sections are kept


def test_mixed_and_or_criteria():
    df = pd.DataFrame({"baseline": [2.0, 2.0, 2.0, 3.0], "calibration_response": 0.7, "baseline_offset_from_population": 0.0,
                       "peak_response": [0.5, 0.1, 0.1, 0.5], "rise_time_(frames)": [9, 2, 9, 2]})
    sc = ScreeningSettings(enabled=True, logic="OR", max_baseline_deviation=None, criteria=[
        Criterion("baseline", "<", 2.5, logic="AND"),
        Criterion("peak_response", ">", 0.3), Criterion("rise_time_(frames)", "<", 5)])
    out = screening.find_hits(df, sc, has_calibration=True)
    # baseline required; then fast OR large response
    assert out["hit"].tolist() == [True, True, False, False]


def test_manual_hits(tmp_path):
    f = tmp_path / "hits.tsv"
    f.write_text("image\tcell\nimgA\t2\nimgB\t3\nimgA\t4\n")
    hits = screening.manual_hits(f, "imgA", pd.Series([1, 2, 3, 4]))
    assert hits.tolist() == [False, True, False, True]


def test_example_config_loads():
    from importlib import resources

    path = resources.files("fast_hippos").joinpath("templates", "example_config.toml")
    s = Settings.from_toml(path)
    assert s.screening.criteria[0].logic == "AND" and s.display.dashboard_tiles


def test_auto_display_range():
    from fast_hippos.dashboard import auto_range

    rng = np.random.default_rng(1)
    lo, hi = auto_range(rng.normal(2.7, 0.15, 10000))
    assert 2.2 <= lo <= 2.4 and 3.0 <= hi <= 3.2
    assert auto_range(np.array([np.nan])) == (0.0, 1.0)


def test_shift_x():
    from fast_hippos.preprocess import shift_x

    x = np.arange(64, dtype=np.float32)
    a = np.sin(x / 5)[None, :].repeat(3, axis=0)
    assert np.allclose(shift_x(a, 2)[:, 4:], a[:, 2:-2])  # integer shift: exact
    out = shift_x(a, 0.4)  # subpixel: cubic interpolation of a smooth signal
    assert np.abs(out[:, 4:-4] - np.sin((x[4:-4] - 0.4) / 5)).max() < 1e-3


def test_bidirectional_correction():
    from fast_hippos.preprocess import correct_bidirectional, estimate_bidirectional_shift, registration_image

    yy, xx = np.mgrid[0:96, 0:128].astype(np.float32)
    rng = np.random.default_rng(0)
    centres = rng.uniform([8, 8], [88, 120], size=(25, 2))

    def scene(dx):
        img = np.zeros((96, 128), np.float32)
        for cy, cx in centres:
            img += 1000 * np.exp(-((yy - cy) ** 2 + (xx - dx - cx) ** 2) / 18)
        return img

    img = scene(0)
    img[1::2] = scene(1.6)[1::2]  # the return scan lines are displaced by 1.6 px
    data = np.stack([img, img])[:, None].repeat(2, axis=1)  # (T, C, Y, X)
    out, s = correct_bidirectional(data, [1, 2], axis="x")
    assert abs(s - 1.6) < 0.1 or abs(s + 1.6) < 0.1
    assert abs(estimate_bidirectional_shift(registration_image(out, [1, 2]), "x")) < 0.1  # aligned after correction
    # the same, with a vertical fast scan axis: scan lines are columns, offset along y
    vert = np.ascontiguousarray(np.swapaxes(data, -1, -2))
    out_v, s_v = correct_bidirectional(vert, [1, 2], axis="y")
    assert abs(abs(s_v) - 1.6) < 0.1
    assert abs(estimate_bidirectional_shift(registration_image(out_v, [1, 2]), "y")) < 0.1
    assert np.allclose(np.swapaxes(out_v, -1, -2), out, atol=1e-3)  # same correction, transposed
    unchanged, s0 = correct_bidirectional(np.stack([scene(0)] * 2)[:, None], [1], axis="x")
    assert abs(s0) < 0.05 and unchanged.dtype == np.float32 and np.array_equal(unchanged[0, 0], scene(0))


def test_summed_image():
    from fast_hippos.preprocess import registration_image, summed_image

    rng = np.random.default_rng(2)
    ints = rng.integers(0, 4000, size=(5, 3, 16, 20), dtype=np.uint16)
    assert np.array_equal(summed_image(ints, [1, 2]), registration_image(ints, [1, 2]).sum(axis=0))
    floats = ints.astype(np.float32)
    floats[0, 0, 3, 4] = np.nan  # NaN gaps are ignored
    expected = np.nansum(registration_image(floats, [1, 3]), axis=0)
    assert np.allclose(summed_image(floats, [1, 3]), expected)


def test_bidirectional_estimate_large_values_no_overflow():
    import warnings

    from scipy import ndimage as ndi

    from fast_hippos.preprocess import estimate_bidirectional_shift

    rng = np.random.default_rng(3)
    img = ndi.gaussian_filter(rng.random((256, 512)), 3)  # structure shared by even and odd lines, no offset
    img = (img / img.max() * 4e6).astype(np.float32)  # values as in e.g. 60 summed frames of 16-bit data
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert abs(estimate_bidirectional_shift(img)) < 0.1
