"""Clock off: durations hidden, cue switches greyed, hidden values never saved."""
import tomllib

import flet as ft

from moon_tracker import config, ui


class FakePage:
    height = 600
    window = None
    snack_bar = None
    on_close = None

    def __init__(self):
        self.added = ()

    def update(self):
        pass

    def add(self, *controls):
        self.added = controls

    def run_task(self, fn, *a, **k):
        return None


class Recorder:
    def __init__(self):
        self.cues = []
        self.levels = []
        self.tracks = []
        self.stops = 0

    def play(self, name):
        self.cues.append(name)
        return True

    def level(self, volume):
        self.levels.append(volume)

    def stop(self):
        self.stops += 1

    def set_tracks(self, tracks, fallback=None):
        self.tracks = list(tracks)


def _walk(control):
    yield control
    for attr in ("controls", "content"):
        value = getattr(control, attr, None)
        if isinstance(value, (list, tuple)):
            for child in value:
                if isinstance(child, ft.Control):
                    yield from _walk(child)
        elif isinstance(value, ft.Control):
            yield from _walk(value)


def _build(monkeypatch, tmp_path, clock: bool):
    """Build the page with a real config file and a recording page."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(ui, "start_background_threads", lambda *a, **k: [])
    monkeypatch.setattr(ui.notify, "send", lambda *a, **k: None)
    monkeypatch.setattr(ui.sync, "flush", lambda *a, **k: 0)
    monkeypatch.setattr(ui.store, "last_sync", lambda con: None)
    monkeypatch.setattr(ui.store, "validate_settings", lambda s: {})
    config.save({**config.DEFAULTS, "pomodoro_clock": clock})
    audio = Recorder()
    monkeypatch.setattr(ui.sound, "Audio", lambda *a, **k: audio)

    page = FakePage()
    ui.main(page, data_dir=str(tmp_path / "data" / "moon-tracker"))
    return page, audio


def _settings(page):
    return list(_walk(page.added[1]))


def _by_label(page, label):
    for control in _settings(page):
        if getattr(control, "label", None) == label:
            return control
    raise AssertionError(f"no control labelled {label!r}")


def _text(page, value):
    for control in _settings(page):
        if isinstance(control, ft.Text) and control.value == value:
            return control
    raise AssertionError(f"no text {value!r}")


def _save_button(page):
    for control in _settings(page):
        if isinstance(control, ft.FilledButton) and control.content == "Save":
            return control
    raise AssertionError("no Save button")


def _slider(page):
    return next(c for c in _settings(page) if isinstance(c, ft.Slider))


DURATIONS = ("Focus (min)", "Short break (min)", "Long break (min)",
             "Long break every (focuses)")
CUES = ("Sound at phase end", "Flash the timer", "Ultra focus — block the screen on breaks",
        "Start breaks automatically", "Start the next focus automatically")


def test_clock_off_hides_durations_and_greys_cues(monkeypatch, tmp_path):
    page, _ = _build(monkeypatch, tmp_path, clock=False)

    for label in DURATIONS:
        assert _by_label(page, label).visible is False, label
    for label in CUES:
        assert _by_label(page, label).disabled is True, label
    assert _text(page, "Clock off — durations and cues are inactive").visible is True


def test_turning_the_clock_on_restores_the_fields(monkeypatch, tmp_path):
    page, _ = _build(monkeypatch, tmp_path, clock=False)
    switch = _by_label(page, "Pomodoro clock")

    switch.value = True
    switch.on_change(None)

    for label in DURATIONS:
        assert _by_label(page, label).visible is True, label
    for label in CUES:
        assert _by_label(page, label).disabled is False, label


def test_clock_off_ignores_hidden_durations_on_save(monkeypatch, tmp_path):
    page, _ = _build(monkeypatch, tmp_path, clock=False)
    _by_label(page, "Focus (min)").value = "999"
    _by_label(page, "Long break every (focuses)").value = "0"
    _slider(page).value = 40  # forces a write

    _save_button(page).on_click(None)

    saved = tomllib.loads((tmp_path / "config" / "moon-tracker" / "config.toml").read_text())
    assert saved["music_volume"] == 0.4
    assert saved["pomodoro_clock"] is False
    assert saved["pomodoro_focus_sec"] == config.DEFAULTS["pomodoro_focus_sec"]
    assert saved["pomodoro_long_break_every"] == config.DEFAULTS["pomodoro_long_break_every"]


ULTRA = "Ultra focus — block the screen on breaks"
LOCK_TOOLTIP = "Ultra focus: block the screen on breaks"


def _lock(page):
    """The header lock on the home view: the quick toggle for Ultra focus."""
    for control in _walk(page.added[0]):
        if getattr(control, "tooltip", None) == LOCK_TOOLTIP:
            return control
    raise AssertionError("no ultra focus lock on home")


def test_ultra_focus_greys_out_with_the_clock(monkeypatch, tmp_path):
    page, _ = _build(monkeypatch, tmp_path, clock=False)
    assert _by_label(page, ULTRA).disabled is True

    switch = _by_label(page, "Pomodoro clock")
    switch.value = True
    switch.on_change(None)

    assert _by_label(page, ULTRA).disabled is False


def test_the_home_lock_is_hidden_while_the_clock_is_off(monkeypatch, tmp_path):
    page, _ = _build(monkeypatch, tmp_path, clock=False)

    assert _lock(page).visible is False


def test_the_home_lock_shows_with_the_clock_and_writes_at_once(monkeypatch, tmp_path):
    page, _ = _build(monkeypatch, tmp_path, clock=True)
    lock = _lock(page)

    assert lock.visible is True
    assert config.load()["pomodoro_ultra_focus"] is False

    lock.on_click(None)

    assert config.load()["pomodoro_ultra_focus"] is True
    assert _by_label(page, ULTRA).value is True
