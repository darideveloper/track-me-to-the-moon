"""A phase end plays its cue once; manual stops and idle ticks stay silent."""
import asyncio

import pytest

from moon_tracker import config, pomodoro, ui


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
        pass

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
            "clock": clock, "sent": sent, "page": page}


@pytest.fixture
def app(monkeypatch, tmp_path):
    return _build(monkeypatch, tmp_path)


def test_focus_end_plays_the_falling_cue_once(app):
    pom, clock, tick = app["pom"], app["clock"], app["tick"]

    pom.start_focus()
    clock.now += pom.focus_sec
    tick(1)

    assert app["audio"].cues == ["focus_done"]
    assert pom.phase == pomodoro.IDLE


def test_phase_stays_idle_and_silent_after_the_cue(app):
    pom, clock, tick = app["pom"], app["clock"], app["tick"]

    pom.start_focus()
    clock.now += pom.focus_sec
    tick(1)
    for n in range(2, 32):
        clock.now += 1
        tick(n)

    assert app["audio"].cues == ["focus_done"]  # no repeat, no auto break
    assert pom.phase == pomodoro.IDLE
    assert pom.completed_focus == 1


def test_break_end_plays_the_rising_cue(app):
    pom, clock, tick = app["pom"], app["clock"], app["tick"]

    pom.start_focus()
    clock.now += pom.focus_sec
    tick(1)
    pom.start_break()
    clock.now += pom.short_break_sec
    tick(2)

    assert app["audio"].cues == ["focus_done", "break_done"]
    assert pom.phase == pomodoro.IDLE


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
