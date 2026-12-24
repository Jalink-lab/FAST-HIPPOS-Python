"""The dashboard recomputes screening in JavaScript (templates/screening.js); it must match Python."""

import itertools
import json
from importlib import resources

import numpy as np
import pytest

from fast_hippos import events, kymograph, screening
from fast_hippos.config import Criterion, ScreeningSettings
from fast_hippos.synthetic import make_timelapse

py_mini_racer = pytest.importorskip("py_mini_racer")


@pytest.fixture(scope="module")
def js():
    ctx = py_mini_racer.MiniRacer()
    ctx.eval(resources.files("fast_hippos").joinpath("templates", "screening.js").read_text(encoding="utf-8"))
    ctx.eval("""
      function f32(a) { return Float32Array.from(a, v => v === null ? NaN : v); }
      function plain(o) { return JSON.stringify(o, (k, v) => (v instanceof Float64Array || v instanceof Uint8Array || v instanceof Float32Array)
        ? Array.from(v, x => Number.isFinite(x) ? x : (Number.isNaN(x) ? "nan" : (x > 0 ? "inf" : "-inf"))) : v); }
      function run(a) {
        const K = f32(a.K), A = a.A ? f32(a.A) : null;
        const Ks = FHScreen.smooth(K, a.T, a.N, a.p.smooth_traces, FHScreen.segmentStarts(a.ev, a.p.smooth_mode, FHScreen.populationMedian(K, a.T, a.N)));
        const m = FHScreen.metrics(Ks, a.T, a.N, a.ev, a.p, A, a.ex ? new Set(a.ex) : null);
        const has = m.windows.calibration[1] > m.windows.calibration[0];
        const h = FHScreen.hits(m.cols, a.N, a.p, has);
        const order = FHScreen.order(K, a.T, a.N, m.windows);
        return plain({ cols: m.cols, valid: h.valid, hit: h.hit, order, otsu: A ? FHScreen.otsuLog10(m.cols.additional_channel_intensity) : null,
                       smooth: Array.from(Ks) });
      }""")
    return ctx


def _decode(values):
    return np.array([np.nan if v == "nan" else np.inf if v == "inf" else -np.inf if v == "-inf" else v for v in values], float)


@pytest.fixture(scope="module")
def data():
    _, truth = make_timelapse(seed=4, n_frames=40, stimulation=10, calibration=30)
    rng = np.random.default_rng(0)
    kymo = truth.lifetimes + rng.normal(0, 0.03, truth.lifetimes.shape).astype(np.float32)
    kymo[rng.random(kymo.shape) < 0.01] = np.nan  # some missing values
    additional = np.tile(truth.additional, (kymo.shape[0], 1)).astype(np.float32) * rng.uniform(0.9, 1.1, kymo.shape).astype(np.float32)
    return kymo.astype(np.float32), additional


EVENTS = [(10, 30, False), (10, None, False), (None, 30, False), (None, None, True), (12, 28, False)]
PARAMS = list(itertools.product(
    [-1, 3],                                    # response_window
    ["before_calibration", "after_stimulation"],
    [0, 2],                                     # response_window_margin
    [0, 2],                                     # smoothing radius
    ["box", "segments"],                        # smoothing across S and C, or not
    ["OR", "AND", "mixed"],
))


@pytest.mark.parametrize("ev", EVENTS)
@pytest.mark.parametrize("window,anchor,wmargin,smooth,mode,logic", PARAMS)
def test_js_matches_python(js, data, ev, window, anchor, wmargin, smooth, mode, logic):
    kymo, additional = data
    t, n = kymo.shape
    stim, cal, baseline_only = ev
    per = ["AND", "OR", "OR"] if logic == "mixed" else [None, None, None]
    logic = "OR" if logic == "mixed" else logic
    sc = ScreeningSettings(
        enabled=True, logic=logic, response_window=window, response_window_anchor=anchor,
        response_window_margin=wmargin, baseline_calibration_diff=(0.4, 1.0), max_baseline_deviation=0.15,
        criteria=[Criterion("peak_response", ">", 0.2, logic=per[0]), Criterion("rise_time_(frames)", "<", 6, logic=per[1]),
                  Criterion("additional_channel_intensity", "between", 50, 1000, logic=per[2])],
    )
    e = events.Events(t, stim, cal, baseline_only, margin=1)
    ks = kymograph.smooth_time(kymo, smooth, kymograph.segment_starts(e, mode, kymograph.population_median(kymo)))
    df = screening.compute_metrics(ks, e, sc, additional)
    has_cal = e.calibration_window.stop > e.calibration_window.start
    df = screening.find_hits(df, sc, has_cal)
    order = events.response_order(kymo, e)

    p = {"response_window": window, "response_window_anchor": anchor, "response_window_margin": wmargin,
         "baseline_calibration_diff": [0.4, 1.0], "max_baseline_deviation": 0.15, "rise_time_fraction": 0.75,
         "additional_channel_metric": "mean", "logic": logic, "smooth_traces": smooth, "smooth_mode": mode,
         "criteria": [{"metric": c.metric, "op": c.op, "value": c.value, "value2": c.value2, "logic": c.logic} for c in sc.criteria]}
    arg = {"K": [None if np.isnan(v) else float(v) for v in kymo.ravel()], "A": additional.ravel().tolist(),
           "T": t, "N": n, "ev": {"stimulation": stim, "calibration": cal, "baseline_only": baseline_only, "margin": 1}, "p": p}
    out = json.loads(js.call("run", arg))

    np.testing.assert_allclose(_decode(out["smooth"]), ks.ravel(), rtol=0, equal_nan=True)
    for name, values in out["cols"].items():
        np.testing.assert_allclose(_decode(values), df[name].to_numpy(float), rtol=1e-9, atol=1e-12, equal_nan=True, err_msg=name)
    assert out["valid"] == df["valid"].astype(int).tolist()
    assert out["hit"] == df["hit"].astype(int).tolist()
    assert out["order"] == order.tolist()
    _, thr = screening.classify_additional(df["additional_channel_intensity"])
    assert out["otsu"] == pytest.approx(thr, rel=1e-9)


def test_excluded_cells_do_not_count_in_the_population_baseline(js, data):
    kymo, _ = data
    t, n = kymo.shape
    kymo = kymo.copy()
    kymo[:, [1, 3]] += 5  # two cells far off, excluded by hand
    out_cells = np.isin(np.arange(n), [1, 3])
    sc, e = ScreeningSettings(max_baseline_deviation=0.15), events.Events(t, 10, 30, False, margin=1)
    df = screening.compute_metrics(kymo, e, sc, None, out_cells)
    assert df.attrs["population_baseline"] == pytest.approx(df["baseline"][~out_cells].mean())
    assert df.attrs["population_baseline"] < screening.compute_metrics(kymo, e, sc).attrs["population_baseline"]
    p = {"response_window": None, "response_window_anchor": "before_calibration", "response_window_margin": 0, "baseline_calibration_diff": None,
         "max_baseline_deviation": 0.15, "rise_time_fraction": sc.rise_time_fraction, "additional_channel_metric": "mean", "logic": "OR",
         "smooth_traces": 0, "smooth_mode": "box", "criteria": []}
    out = json.loads(js.call("run", {"K": [None if np.isnan(v) else float(v) for v in kymo.ravel()], "A": None, "T": t, "N": n, "p": p, "ex": [1, 3],
                                     "ev": {"stimulation": 10, "calibration": 30, "baseline_only": False, "margin": 1}}))
    for name in ("baseline_offset_from_population", "peak_response_vs_population"):
        np.testing.assert_allclose(_decode(out["cols"][name]), df[name].to_numpy(float), rtol=1e-9, atol=1e-12, equal_nan=True)


def test_unsaved_changes_are_listed():
    """What Save to results would save, a line per change; nothing when nothing changed."""
    source = resources.files("fast_hippos").joinpath("templates", "dashboard", "export.js").read_text(encoding="utf-8")
    start = source.index("function changeList()")
    ctx = py_mini_racer.MiniRacer()
    ctx.eval("""
      const SEVERAL = false, READOUT = "", MANUAL0 = "", EXCLUDED0 = "1,2", nameOf = (k) => k, fullKey = (k) => k, ownValue = (v) => v;
      const FHScreen = { isGate: () => false }, critText = (c) => `${c.metric} ${c.op} ${c.value}`, sharedEvents = () => SCR.events;
      const crit = (metric, value) => ({ metric, op: ">", value, value2: null, logic: "AND" });
      const start = () => ({ on: true, mode: "criteria", ownFrames: false, events: { stimulation: 5, calibration: 25, baseline_only: false, margin: 1 },
        params: { baseline_calibration_diff: [0.5, 1], max_baseline_deviation: null, rise_time_fraction: 0.8, criteria: [crit("a", 1), crit("b", 2)], sort_by: null } });
      const SCR0 = JSON.stringify(start()), SCR = Object.assign(start(), { manual: new Set(), excluded: new Set([1, 2]) });
    """ + source[start:source.index("// the same as text for a question", start)])
    assert json.loads(ctx.eval("JSON.stringify(unsavedChanges())")) == []
    ctx.eval("""SCR.events.stimulation = 6; SCR.params.baseline_calibration_diff = null; SCR.params.criteria = [crit("a", 1.5), crit("c", 3)];
      SCR.excluded = new Set([2, 7, 8]);""")
    assert json.loads(ctx.eval("JSON.stringify(unsavedChanges())")) == [
        "Stimulation frame: 5 → 6", "Gate calibration − baseline: 0.5 – 1 → off", "Criterion: AND a > 1 → AND a > 1.5",
        "Criterion added: AND c > 3", "Criterion removed: AND b > 2", "Excluded: 2 cells", "No longer excluded: 1 cell"]
    # one line taken back: the others stay; all of them, in any order: the results again
    ctx.eval('changeList().find(c => c.text.startsWith("Stimulation")).undo()')
    left = json.loads(ctx.eval("JSON.stringify(unsavedChanges())"))
    assert len(left) == 6 and not any(x.startswith("Stimulation") for x in left)
    ctx.eval("for (let n = 0; n < 20 && changeList().length; n++) changeList().pop().undo();")
    assert json.loads(ctx.eval("JSON.stringify([unsavedChanges(), JSON.stringify(SCR.params) === JSON.stringify(start().params), [...SCR.excluded].sort()])")) == [[], True, [1, 2]]
    # S never ends up after C: 5/25 -> 26/28, the calibration back alone would be 26/25
    ctx.eval("SCR.events.stimulation = 26; SCR.events.calibration = 28; changeList().find(c => c.text.startsWith('Calibration')).undo()")
    assert json.loads(ctx.eval("JSON.stringify([SCR.events.stimulation, SCR.events.calibration])")) == [5, 25]


def test_dashboard_javascript_compiles():
    """All dashboard modules together must parse (catches syntax errors and duplicate declarations)."""
    from fast_hippos.dashboard import _dashboard_template

    html = _dashboard_template()
    src = html[html.index('"use strict";'):html.rindex("</script>")]
    py_mini_racer.MiniRacer().eval(f"new Function({json.dumps(src)}); 0")


def test_dashboard_payload_reproduces_python_hits(js, tmp_path):
    """The screening parameters embedded in a dashboard must give the pipeline's hits in the browser."""
    from fast_hippos.config import Settings
    from fast_hippos.dashboard import build_image_data
    from fast_hippos.pipeline import run
    from fast_hippos.synthetic import save_tiff
    from fast_hippos.viewer_data import ViewerData

    image, _ = make_timelapse(seed=6, size=192, n_frames=30, stimulation=8, calibration=22)
    s = Settings()
    s.input.files = [save_tiff(image, tmp_path / "img.tif")]
    s.input.output = tmp_path / "out"
    s.input.additional_channel = 3
    s.segmentation.method = "threshold"
    s.segmentation.diameter = 18
    s.display.smooth_traces = 1
    s.screening.enabled = True
    s.screening.logic = "OR"
    s.screening.criteria = [Criterion("peak_response", ">", 0.2, logic="AND"),
                            Criterion("rise_time_(frames)", "<", 4), Criterion("additional_channel_intensity", ">", 50)]
    r = run(s)[0]
    d = build_image_data(r, ViewerData.load(r.out_dir / "viewer.npz"), s)
    arg = {"K": [None if np.isnan(v) else float(v) for v in r.kymo.ravel()], "A": r.additional.ravel().tolist(),
           "T": d["n_frames"], "N": d["n_cells"], "ev": d["screen"]["events"], "p": d["screen"]["params"]}
    out = json.loads(js.call("run", arg))
    assert out["hit"] == r.cells["hit"].astype(int).tolist()
    assert 0 < sum(out["hit"]) < len(out["hit"])


def test_a_hit_is_valid_in_every_readout(js):
    """With several FLIM readouts the table also has the values of the others, with their own gates in '<readout>.valid'."""
    cols = {"baseline": [1.0] * 4, "baseline_offset_from_population": [0.0, 0.0, 0.0, 9.0], "calibration_response": [1.0] * 4,
            "Calcium.valid": [1, 0, True, 1], "Calcium.peak_response": [0.5, 0.5, 0.1, 0.5]}
    p = {"baseline_calibration_diff": None, "max_baseline_deviation": 0.2, "logic": "AND",
         "criteria": [{"metric": "Calcium.peak_response", "op": ">", "value": 0.2}]}
    out = json.loads(js.eval(f"plain(FHScreen.hits({json.dumps(cols)}, 4, {json.dumps(p)}, true))"))
    assert (out["valid"], out["all"], out["hit"]) == ([1, 1, 1, 0], [1, 0, 1, 0], [1, 0, 0, 0])


def test_route_matches_python(js):
    """The dashboard's 'Compute route' gives the same route as the .rgn files of a run."""
    import logging

    from fast_hippos import stage

    logging.disable(logging.INFO)
    rng = np.random.default_rng(5)
    for n, start, grid in ((7, None, False), (60, None, False), (300, [0.2, 0.9], False), (800, [0.5, 0.5], False),
                           (600, [0.3, 0.3], True)):
        pts = rng.random((n, 2))
        if grid:  # positions on a pixel grid: many exactly equal distances
            pts = np.unique(np.round(pts * 60) / 60, axis=0)
        py = stage.optimize_path(pts, 60, None if start is None else np.array(start)).tolist()
        route = json.loads(js.eval(f"JSON.stringify(FHScreen.optimizePath({json.dumps(pts.tolist())}, 60000, {json.dumps(start)}))"))
        assert route == py, n
    logging.disable(logging.NOTSET)


def test_startup_functions_are_defined():
    """Every function called at start-up (the top-level calls in main.js) is defined in the dashboard bundle."""
    import re

    from fast_hippos.dashboard import _dashboard_template

    bundle = _dashboard_template()
    main = resources.files("fast_hippos").joinpath("templates", "dashboard", "main.js").read_text(encoding="utf-8")
    top = "\n".join(line for line in main.splitlines() if line and not line[0].isspace() and not line.startswith(("//", "function", "}")))
    # plain calls (not methods like el.addEventListener), without keywords and browser built-ins
    called = set(re.findall(r"(?<![.\w])([A-Za-z_]\w*)\(", top)) - {"if", "for", "new", "ResizeObserver", "matchMedia", "invalidate", "request", "select", "setTimeout", "zoomTo"}
    missing = [f for f in called if not re.search(rf"(function\*?\s+{f}\s*\(|const {f} = )", bundle)]
    assert not missing, missing


def test_window_and_overview_javascript_compile():
    """The scripts of the FAST-HIPPOS window and of the run overview must parse too."""
    import re
    from importlib import resources

    templates = resources.files("fast_hippos") / "templates"
    gui = (templates / "gui.html").read_text(encoding="utf-8")
    sources = re.findall(r"<script>(.*?)</script>", gui, re.DOTALL)
    sources += [(templates / "overview" / f).read_text(encoding="utf-8")
                for f in ("data.js", "table.js", "panels.js", "maps.js", "export.js", "main.js")]
    assert len(sources) > 6
    for src in sources:
        py_mini_racer.MiniRacer().eval(f"new Function({json.dumps(src)}); 0")


@pytest.mark.parametrize("r, nt", [(1, 1), (2, 1), (3, 1), (0, 3), (1, 5)])
def test_image_smoothing_matches_python(r, nt):
    """The dashboard smooths the lifetime colours itself (viewer.js smoothCodes) over a square of pixels and over
    neighbouring frames, NaN-aware, as viewer_data._nan_box did in the run."""
    import re

    from fast_hippos.viewer_data import _nan_box

    src = resources.files("fast_hippos").joinpath("templates", "dashboard", "viewer.js").read_text(encoding="utf-8")
    fn = re.search(r"^function smoothCodes\(.*?^}$", src, re.DOTALL | re.MULTILINE).group(0)
    ctx = py_mini_racer.MiniRacer()
    ctx.eval(fn)
    rng = np.random.default_rng(r + 10 * nt)
    h, w = 37, 53
    codes = rng.integers(1, 256, (nt, h, w))
    codes[rng.random((nt, h, w)) < 0.3] = 0  # no value
    codes[:, 5:15, 10:25] = 0  # a hole
    frames = [{"w": w, "h": h, "c": c.ravel().tolist()} for c in codes]  # the decoded lifetime codes (viewer.js)
    own = nt // 2
    got = np.array(ctx.eval(f"Array.from(smoothCodes({json.dumps(frames)}, {r}, {own}))")).reshape(h, w)
    ref = _nan_box(np.where(codes > 0, codes, np.nan).astype(np.float32), r, nt // 2)[own]
    assert np.array_equal(got == 0, ~np.isfinite(ref))
    assert np.abs(got - np.nan_to_num(ref))[got > 0].max() <= 0.5 + 1e-3  # rounded (ties may go either way)


STEPS = [  # population traces (one cell is enough: its median is itself) with steps of one to several frames
    ([2.0] * 5 + [3.0] * 15, (5, 15)),
    ([2.0] * 5 + [2.6, 2.95, 3.0] + [3.0] * 12, (5, 15)),
    ([2.0] * 4 + [2.2, 2.6, 3.0] + [3.0] * 8 + [3.1, 3.3] + [3.3] * 3, (5, 15)),
    ([2.0] * 5 + [2.7] + [float("nan")] + [3.0] * 13, (5, None)),
    ([2.0] * 20, (5, 15)),
]


@pytest.mark.parametrize("trace,ev", STEPS)
def test_step_frames_js_matches_python(js, trace, ev):
    t = len(trace)
    e = events.Events(t, ev[0], ev[1])
    kymo = np.array(trace, np.float32)[:, None]
    pop = kymograph.population_median(kymo)
    out = json.loads(js.eval(f"""JSON.stringify((() => {{ const K = f32({json.dumps([None if np.isnan(v) else v for v in trace])});
        const pop = FHScreen.populationMedian(K, {t}, 1), ev = {{stimulation: {json.dumps(ev[0])}, calibration: {json.dumps(ev[1])}, baseline_only: false}};
        return [FHScreen.stepFrames(pop, ev), FHScreen.segmentStarts(ev, "segments", pop)]; }})())"""))
    assert out == [kymograph.step_frames(pop, e), kymograph.segment_starts(e, "segments", pop)]
