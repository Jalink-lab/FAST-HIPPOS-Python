"""Timing: the stimulation frame is the start of the rise (events.onset); an incomplete last frame is left out."""

import numpy as np

from fast_hippos import events
from fast_hippos.config import EventSettings


def _trace(n=60, stim=20, rise=1, noise=0.01, seed=0, drift=0.0):
    rng = np.random.default_rng(seed)
    t = np.arange(n, dtype=float)
    a = 2.5 + drift * t + rng.normal(0, noise, n)
    a += np.clip((t - stim + 1) / rise, 0, 1) * 0.4  # from frame `stim` on, reaching the plateau after `rise` frames
    return a


def test_a_sharp_step_keeps_its_frame():
    a = _trace(rise=1)
    assert events.onset(a, 20) == 20


def test_a_frame_within_a_gradual_rise_moves_to_its_start():
    a = _trace(rise=6)
    assert events.onset(a, 22) == 20
    assert events.onset(a, 20) == 20


def test_a_slow_drift_is_not_a_rise():
    a = _trace(rise=1, drift=0.004)
    assert events.onset(a, 20) == 20


def test_too_few_baseline_frames_keep_the_frame():
    a = _trace(stim=3, rise=4)
    assert events.onset(a, 4) == 4


def test_detection_of_one_series_without_replicates():
    a = _trace(n=80, stim=20, rise=3)
    a[60:] += 0.6  # calibration
    ev = events.determine(a, EventSettings())
    assert ev.stimulation is not None and ev.stimulation <= 20 and ev.calibration == 60


def test_a_trace_without_stimulation_stays_baseline_only():
    rng = np.random.default_rng(1)
    ev = events.determine(2.5 + rng.normal(0, 0.01, 50), EventSettings())
    assert ev.baseline_only


def test_an_incomplete_last_frame_is_found():
    from fast_hippos.pipeline import incomplete_last_frame

    data = np.ones((5, 2, 40, 30), np.uint16)
    data[:, :, 38:] = 0  # empty lines at the bottom of every frame (e.g. a stitched image): complete
    assert not incomplete_last_frame(data)
    data[-1, :, 25:] = 0  # the scan stopped in the last frame
    assert incomplete_last_frame(data)
    data[-1, 1, 30, 5] = 3  # a partly scanned line, then nothing
    assert incomplete_last_frame(data)


def test_a_trace_without_a_real_step_does_not_move_the_frame():
    # the population mean of a readout that does not respond, with a slight downward drift at the start (as cAMP in
    # the FAST FLIM of a real series): extrapolating the drift puts the frames before the stimulation "above" it
    flat = np.array([3.690, 3.675, 3.667, 3.660, 3.668, 3.667, 3.670, 3.668, 3.666, 3.662, 3.658, 3.667, 3.636, 3.664])
    assert events.onset(flat, 10) == 10
