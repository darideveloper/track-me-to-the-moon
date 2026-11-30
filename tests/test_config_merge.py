"""Config merge gate: the settings screen must persist any real change."""
from moon_tracker import config


def test_merge_reports_no_change():
    cfg = {"ui_scale": 0.75, "pomodoro_focus_sec": 1500}

    new, changed = config.merge(cfg, {"ui_scale": 0.75, "pomodoro_focus_sec": 1500})

    assert changed is False
    assert new == cfg


def test_merge_reports_a_duration_only_change_and_keeps_the_rest():
    cfg = {"ui_scale": 0.75, "pomodoro_focus_sec": 1500}

    new, changed = config.merge(cfg, {"ui_scale": 0.75, "pomodoro_focus_sec": 3000})

    assert changed is True
    assert new["pomodoro_focus_sec"] == 3000
    assert new["ui_scale"] == 0.75
    assert cfg["pomodoro_focus_sec"] == 1500  # the caller's dict is untouched
