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

    assert defaults["pomodoro_clock"] is True
    assert defaults["pomodoro_sound"] is True
    assert defaults["pomodoro_flash"] is True
    assert defaults["music_enabled"] is False
    assert defaults["music_volume"] == 0.25
    assert defaults["music_dir"] == ""


def test_merge_persists_the_audio_keys():
    new, changed = config.merge(dict(config.DEFAULTS),
                                {"music_enabled": True, "music_volume": 0.4})

    assert changed is True
    assert new["music_enabled"] is True
    assert new["music_volume"] == 0.4
    assert new["pomodoro_sound"] is True


def test_save_round_trips_bools_and_quoted_paths(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    cfg = dict(config.DEFAULTS)
    cfg.update({"pomodoro_sound": False, "music_enabled": True,
                "music_volume": 0.4,
                "music_dir": "/home/me/my 'moon' mix"})

    config.save(cfg)
    loaded = config.load()

    assert loaded["pomodoro_sound"] is False
    assert loaded["music_enabled"] is True
    assert loaded["music_volume"] == 0.4
    assert loaded["music_dir"] == "/home/me/my 'moon' mix"


def test_load_migrates_the_old_music_keys(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    path = tmp_path / "config" / "moon-tracker" / "config.toml"
    path.parent.mkdir(parents=True)
    track = tmp_path / "mix.mp3"
    track.write_bytes(b"x")
    path.write_text(f'pomodoro_music = true\n'
                    f'pomodoro_music_volume = 0.4\n'
                    f'pomodoro_music_file = "{track}"\n')

    loaded = config.load()

    assert loaded["music_enabled"] is True
    assert loaded["music_volume"] == 0.4
    assert loaded["music_dir"] == str(tmp_path)  # the file becomes its folder


def test_always_record_is_hidden_and_off_by_default():
    assert config.DEFAULTS["always_record"] is False


def test_always_record_survives_a_save_round_trip(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    cfg = dict(config.DEFAULTS)
    cfg["always_record"] = True

    config.save(cfg)

    assert config.load()["always_record"] is True


def test_the_file_can_only_add_to_the_backend_policy():
    assert config.forced_record({"always_record": False}, True) is True
    assert config.forced_record({"always_record": True}, False) is True
    assert config.forced_record({}, False) is False
