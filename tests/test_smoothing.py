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


def test_steps_of_several_frames_are_not_smoothed():
    """A step that takes two frames (half-way at S): that frame is left as it is, and not averaged into the plateaus."""
    k = np.full((20, 1), 2.0, np.float32)
    k[5] = 2.5
    k[6:] = 3.0
    ev = events.Events(20, stimulation=5, calibration=None)
    pop = kymograph.population_median(k)
    assert kymograph.step_frames(pop, ev) == [5]
    s = kymograph.smooth_time(k, 2, kymograph.segment_starts(ev, "segments", pop))
    np.testing.assert_array_equal(s[:, 0], k[:, 0])  # baseline 2.0, step frame 2.5, plateau 3.0: all unchanged


def test_step_frames_of_the_example_shape():
    """As in the 50-50 and 95-5 data: S reached 61 % in its first frame, C 55 % and then 92 %."""
    pop = np.array([2.30] * 5 + [2.787, 3.089] + [3.1] * 18 + [3.184, 3.257, 3.27, 3.274, 3.275])
    ev = events.Events(30, stimulation=5, calibration=25)
    assert kymograph.step_frames(pop, ev) == [5, 25, 26]
    assert kymograph.segment_starts(ev, "segments", pop) == [5, 6, 25, 26, 27]
    assert kymograph.segment_starts(ev, "box", pop) == []
