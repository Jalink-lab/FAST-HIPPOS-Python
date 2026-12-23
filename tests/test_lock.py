"""A finished experiment can be locked with a typed name: read-only until it is unlocked; a copy is not locked."""

import json

import pytest

from fast_hippos import gui
from fast_hippos.config import Settings
from fast_hippos.experiment import (
    LOCK_FILE,
    check_unlocked,
    copy_experiment,
    lock_experiment,
    lock_info,
    lock_of,
    unlock_experiment,
)


@pytest.fixture
def experiment(tmp_path):
    x = tmp_path / "exp"
    (x / "sample 1" / "cAMP").mkdir(parents=True)
    (x / "sample 1" / "run.json").write_text("{}")
    (x / "sample 1" / "_previous_run").mkdir()
    (x / "index.html").write_text("overview")
    return x


def test_lock_needs_a_name_and_keeps_who_and_when(experiment):
    with pytest.raises(ValueError, match="name"):
        lock_experiment(experiment, "  ")
    assert lock_info(experiment) is None
    lock = lock_experiment(experiment, " Sra ", "final, 23 Dec")
    assert lock["name"] == "Sra" and lock["date"] and lock_info(experiment) == lock
    assert json.loads((experiment / LOCK_FILE).read_text(encoding="utf-8"))["note"] == "final, 23 Dec"
    for folder in (experiment, experiment / "sample 1", experiment / "sample 1" / "cAMP"):
        assert lock_of(folder) == lock
        with pytest.raises(ValueError, match="locked"):
            check_unlocked(folder)
    unlock_experiment(experiment)
    assert lock_of(experiment / "sample 1") is None
    check_unlocked(experiment / "sample 1")


def test_a_locked_experiment_is_not_changed(experiment):
    lock_experiment(experiment, "Bram")
    with pytest.raises(ValueError, match="locked"):
        gui.save_image_list(str(experiment), [])
    with pytest.raises(ValueError, match="locked"):
        gui.set_image_label(gui.Job(), str(experiment), "sample 1", "control")
    s = Settings()
    s.input.output = experiment / "sample 1"
    with pytest.raises(ValueError, match="locked"):
        gui.Job().start(s.to_dict(), reapply=True)
    assert gui.experiment_info(str(experiment))["lock"]["name"] == "Bram"


def test_a_copy_is_not_locked(experiment, tmp_path):
    lock_experiment(experiment, "Bram")
    with pytest.raises(ValueError, match="outside"):
        copy_experiment(experiment, experiment / "copy")
    copy_experiment(experiment, tmp_path / "copy")
    copy = tmp_path / "copy"
    assert (copy / "index.html").exists() and (copy / "sample 1" / "cAMP").is_dir()
    assert lock_info(copy) is None and not (copy / "sample 1" / "_previous_run").exists()
    with pytest.raises(ValueError, match="not empty"):
        copy_experiment(experiment, copy)
