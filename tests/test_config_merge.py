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


def test_pomodoro_audio_defaults():
    defaults = config.DEFAULTS

    assert defaults["pomodoro_sound"] is True
    assert defaults["pomodoro_flash"] is True
    assert defaults["pomodoro_music"] is False
    assert defaults["pomodoro_music_volume"] == 0.25
    assert defaults["pomodoro_music_file"] == ""


def test_merge_persists_the_audio_keys():
    new, changed = config.merge(dict(config.DEFAULTS),
                                {"pomodoro_music": True, "pomodoro_music_volume": 0.4})

    assert changed is True
    assert new["pomodoro_music"] is True
    assert new["pomodoro_music_volume"] == 0.4
    assert new["pomodoro_sound"] is True


def test_save_round_trips_bools_and_quoted_paths(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    cfg = dict(config.DEFAULTS)
    cfg.update({"pomodoro_sound": False, "pomodoro_music": True,
                "pomodoro_music_volume": 0.4,
                "pomodoro_music_file": "/home/me/my 'moon' mix.ogg"})

    config.save(cfg)
    loaded = config.load()

    assert loaded["pomodoro_sound"] is False
    assert loaded["pomodoro_music"] is True
    assert loaded["pomodoro_music_volume"] == 0.4
    assert loaded["pomodoro_music_file"] == "/home/me/my 'moon' mix.ogg"
