"""Time smoothing: a plain moving mean, or one that does not reach across the stimulation and calibration."""

import numpy as np

from fast_hippos import events, kymograph


def _steps():
    """One cell: 2.0 before frame 5, 3.0 from frame 5, 3.5 from frame 12 (20 frames)."""
    k = np.full((20, 1), 2.0, np.float32)
    k[5:] = 3.0
    k[12:] = 3.5
    return k


def test_segments_keep_the_steps_sharp():
    ev = events.Events(20, stimulation=5, calibration=12)
    s = kymograph.smooth_time(_steps(), 2, kymograph.segment_starts(ev, "segments"))
    np.testing.assert_array_equal(s[:, 0], _steps()[:, 0])  # constant within each stretch: unchanged


def test_box_spreads_the_steps():
    ev = events.Events(20, stimulation=5, calibration=12)
    s = kymograph.smooth_time(_steps(), 2, kymograph.segment_starts(ev, "box"))
    assert 2.0 < s[4, 0] < 3.0 and 2.0 < s[5, 0] < 3.0 and 3.0 < s[11, 0] < 3.5


def test_segments_without_events():
    k = np.random.default_rng(1).normal(size=(15, 3)).astype(np.float32)
    for ev in (events.Events(15, baseline_only=True), events.Events(15)):
        np.testing.assert_array_equal(kymograph.smooth_time(k, 2, kymograph.segment_starts(ev, "segments")),
                                      kymograph.smooth_time(k, 2))


def test_segment_edges_repeat_the_edge_frame():
    """At the edge of a stretch the window repeats its edge frame, as at the start and end of the movie."""
    k = np.arange(10, dtype=np.float32)[:, None]
    s = kymograph.smooth_time(k, 1, [5])
    assert s[4, 0] == np.float32((3 + 4 + 4) / 3) and s[5, 0] == np.float32((5 + 5 + 6) / 3)
