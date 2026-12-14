"""A phase end plays its cue once; manual stops and idle ticks stay silent."""
import asyncio
import math

import flet as ft
import pytest

from moon_tracker import config, pomodoro, store, ui


class FakePage:
    height = 600
    window = None
    snack_bar = None

    def __init__(self):
        self.updated = 0
        self.tasks = []

    def update(self):
        self.updated += 1

    def add(self, *controls):
        self.added = controls

    def run_task(self, fn, *args, **kwargs):
        if args or kwargs:  # the flash is scheduled with its arguments
            self.tasks.append(fn)
            fn(*args, **kwargs).close()  # never awaited here, and not leaked
            return None
        coro = fn()
        try:
            coro.send(None)  # the patched ticker returns immediately
        except StopIteration:
            pass
        return None


class Recorder:
    """Stands in for sound.Audio and records what the UI asks for."""

    def __init__(self):
        self.cues = []
        self.levels = []

    def play(self, name):
        self.cues.append(name)
        return True

    def level(self, volume):
        self.levels.append(volume)

    def stop(self):
        pass


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _build(monkeypatch, tmp_path, **overrides):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(ui, "start_background_threads", lambda *a, **k: [])
    cfg = dict(config.DEFAULTS)
    cfg.update(overrides)
    monkeypatch.setattr(ui.config, "load", lambda: dict(cfg))

    audio = Recorder()
    monkeypatch.setattr(ui.sound, "Audio", lambda *a, **k: audio)

    sent = []
    monkeypatch.setattr(ui.notify, "send",
                        lambda *a, **k: sent.append(a[3]))

    clock = Clock()
    poms = []
    real = pomodoro.Pomodoro

    def factory(**kwargs):
        kwargs.setdefault("clock", clock)
        made = real(**kwargs)
        poms.append(made)
        return made

    monkeypatch.setattr(ui.pomodoro, "Pomodoro", factory)

    captured = {}

    async def fake_ticker(closing, on_tick, sleep_fn=asyncio.sleep):
        captured["tick"] = on_tick

    monkeypatch.setattr(ui, "_run_ticker_until_closed", fake_ticker)

    page = FakePage()
    ui.main(page, data_dir=str(tmp_path / "data" / "moon-tracker"))
    return {"tick": captured["tick"], "pom": poms[0], "audio": audio,
            "clock": clock, "sent": sent, "page": page, "home": page.added[0]}


@pytest.fixture
def app(monkeypatch, tmp_path):
    return _build(monkeypatch, tmp_path)


def test_focus_end_plays_the_falling_cue_once(app):
    pom, clock, tick = app["pom"], app["clock"], app["tick"]

    pom.start_focus()
    clock.now += pom.focus_sec
    tick(1)

    assert app["audio"].cues == ["focus_done"]
    assert pom.phase == pomodoro.SHORT_BREAK  # the break is entered, not offered


def test_the_break_runs_silently_after_the_cue(app):
    pom, clock, tick = app["pom"], app["clock"], app["tick"]

    pom.start_focus()
    clock.now += pom.focus_sec
    tick(1)
    for n in range(2, 32):
        clock.now += 1
        tick(n)

    assert app["audio"].cues == ["focus_done"]  # one cue, never a repeat
    assert pom.phase == pomodoro.SHORT_BREAK
    assert pom.completed_focus == 1


def test_break_end_plays_the_rising_cue(monkeypatch, tmp_path):
    app = _build(monkeypatch, tmp_path, pomodoro_auto_focus=True)
    monkeypatch.setattr(ui.store, "validate_settings", lambda s: {})
    pom, clock, tick = app["pom"], app["clock"], app["tick"]

    pom.start_focus()
    clock.now += pom.focus_sec
    tick(1)
    pom.start_break()
    clock.now += pom.short_break_sec
    tick(2)

    assert app["audio"].cues == ["focus_done", "break_done"]
    assert pom.phase == pomodoro.FOCUS  # the cycle rolls into the next focus


def test_manual_stop_is_silent(app):
    pom, clock, tick = app["pom"], app["clock"], app["tick"]

    pom.start_focus()
    clock.now += 2
    pom.stop()  # what a click on the line does mid-focus
    tick(1)

    assert app["audio"].cues == []


def test_phase_end_schedules_the_flash(app):
    pom, clock, tick = app["pom"], app["clock"], app["tick"]

    pom.start_focus()
    clock.now += pom.focus_sec
    tick(1)

    assert app["page"].tasks == [ui.pulse_pomodoro]


def test_sound_off_keeps_the_phase_silent(monkeypatch, tmp_path):
    app = _build(monkeypatch, tmp_path, pomodoro_sound=False)
    pom, clock, tick = app["pom"], app["clock"], app["tick"]

    pom.start_focus()
    clock.now += pom.focus_sec
    tick(1)

    assert app["audio"].cues == []


def _open_session(tmp_path):
    con = store.connect(tmp_path / "data" / "moon-tracker" / "tracker.db")
    try:
        row = con.execute("SELECT id FROM sessions WHERE ended_at IS NULL").fetchone()
        return row[0] if row else None
    finally:
        con.close()


def test_forced_mode_keeps_the_session_and_the_focus_end_snack(monkeypatch, tmp_path):
    app = _build(monkeypatch, tmp_path, always_record=True)
    pom, clock, tick = app["pom"], app["clock"], app["tick"]
    assert _open_session(tmp_path) is not None  # forced mode records from launch

    pom.start_focus()
    clock.now += pom.focus_sec
    tick(1)

    assert pom.phase == pomodoro.SHORT_BREAK  # the break is entered
    assert _open_session(tmp_path) is not None  # ... and keeps recording
    assert isinstance(app["page"].snack_bar.content, ft.Row)  # the focus-end look


def _pill(app):
    """The eclipse toggle: its caption text and its handler."""
    track = app["home"].controls[1]
    caption = track.content.controls[0].content
    return track, caption


def _line(app):
    """The countdown line inside the header."""
    return app["home"].controls[0].content.controls[2].controls[1]


def test_land_from_a_focus_stops_the_line_and_the_music(monkeypatch, tmp_path):
    app = _build(monkeypatch, tmp_path, music_enabled=True)
    monkeypatch.setattr(ui.store, "validate_settings", lambda s: {})  # start gate open
    pom, clock, tick = app["pom"], app["clock"], app["tick"]

    _line(app).on_click(None)  # click the line: tracking + focus
    assert pom.phase == pomodoro.FOCUS
    clock.now += 5
    tick(1)
    assert app["audio"].levels[-1] == 0.25  # the bed is up during the focus

    track, caption = _pill(app)
    track.on_click(None)  # Land, as a click on the pill does

    assert pom.phase == pomodoro.IDLE
    assert app["audio"].levels[-1] == 0.0
    assert caption.value == "Tap to Launch"


def test_clock_off_hides_the_line_and_leaves_tracking_plain(monkeypatch, tmp_path):
    app = _build(monkeypatch, tmp_path, pomodoro_clock=False)
    monkeypatch.setattr(ui.store, "validate_settings", lambda s: {})

    line = _line(app)
    assert line.visible is False

    line.on_click(None)  # the hidden line cannot start a cycle

    assert app["pom"].phase == pomodoro.IDLE
    assert app["page"].added  # the page still built


def _knob(app):
    return app["home"].controls[1].content.controls[1]


def _header_moon(app):
    """The moon in the header hero: the same glyph language as the pill knob."""
    return app["home"].controls[0].content.controls[1].controls[1]


def test_pill_starts_the_cycle_when_the_clock_is_on(monkeypatch, tmp_path):
    app = _build(monkeypatch, tmp_path)
    monkeypatch.setattr(ui.store, "validate_settings", lambda s: {})

    track, caption = _pill(app)
    track.on_click(None)

    assert app["pom"].phase == pomodoro.FOCUS
    assert caption.value == "Tap to Land"
    assert _knob(app).left == ui.track_geometry()["knob_right"]


def test_pill_walks_the_cycle_focus_break_focus(monkeypatch, tmp_path):
    app = _build(monkeypatch, tmp_path, pomodoro_auto_focus=True)
    monkeypatch.setattr(ui.store, "validate_settings", lambda s: {})
    pom, clock, tick = app["pom"], app["clock"], app["tick"]
    track, caption = _pill(app)

    track.on_click(None)                  # focus
    clock.now += pom.focus_sec
    tick(1)                               # focus expires: the break starts by itself
    assert pom.phase == pomodoro.SHORT_BREAK
    assert caption.value == "Tap to end break"
    assert _knob(app).left == ui.track_geometry()["knob_right"]

    track.on_click(None)                  # end the break: the next focus starts
    assert pom.phase == pomodoro.FOCUS
    assert caption.value == "Tap to Land"


def test_a_break_turns_both_moons_half_a_turn(monkeypatch, tmp_path):
    app = _build(monkeypatch, tmp_path)
    monkeypatch.setattr(ui.store, "validate_settings", lambda s: {})
    pom, clock, tick = app["pom"], app["clock"], app["tick"]
    track, _ = _pill(app)

    track.on_click(None)                  # focus
    assert _knob(app).content.rotate is None
    clock.now += pom.focus_sec
    tick(1)                               # focus expires: the break is already running

    assert _knob(app).content.rotate.angle == pytest.approx(math.pi)
    assert _header_moon(app).rotate.angle == pytest.approx(math.pi)

    track.on_click(None)                  # end the break: the next focus starts
    assert _knob(app).content.rotate is None
    assert _header_moon(app).rotate is None
