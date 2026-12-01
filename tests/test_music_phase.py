"""The bed follows the phase: full in focus, ducked in a break, silent at idle."""
import asyncio

import pytest

from moon_tracker import pomodoro, ui


class FakePage:
    height = 600
    window = None
    snack_bar = None
    on_close = None

    def update(self):
        pass

    def add(self, *controls):
        pass

    def run_task(self, fn):
        coro = fn()
        try:
            coro.send(None)
        except StopIteration:
            pass
        return None


class Recorder:
    def __init__(self):
        self.cues = []
        self.levels = []
        self.stops = 0

    def play(self, name):
        self.cues.append(name)
        return True

    def level(self, volume):
        self.levels.append(volume)

    def stop(self):
        self.stops += 1


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _build(monkeypatch, tmp_path, music=True):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(ui, "start_background_threads", lambda *a, **k: [])
    monkeypatch.setattr(ui.notify, "send", lambda *a, **k: None)
    monkeypatch.setattr(ui.sync, "flush", lambda *a, **k: 0)
    monkeypatch.setattr(ui.store, "last_sync", lambda con: None)
    monkeypatch.setattr(ui.config, "load", lambda: {
        "ui_scale": 0.75,
        "pomodoro_sound": True,
        "pomodoro_music": music,
        "pomodoro_music_volume": 0.25,
        "pomodoro_music_file": "",
    })

    audio = Recorder()
    monkeypatch.setattr(ui.sound, "Audio", lambda *a, **k: audio)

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
            "clock": clock, "page": page}


def test_bed_full_in_focus_and_ducked_in_break(monkeypatch, tmp_path):
    app = _build(monkeypatch, tmp_path)
    pom, clock, tick = app["pom"], app["clock"], app["tick"]

    pom.start_focus()
    clock.now += 1
    tick(1)

    assert app["audio"].levels[-1] == 0.25

    pom.stop()
    pom.start_break()
    clock.now += 1
    tick(2)

    assert app["audio"].levels[-1] == pytest.approx(0.075)


def test_bed_goes_silent_when_the_phase_ends(monkeypatch, tmp_path):
    app = _build(monkeypatch, tmp_path)
    pom, clock, tick = app["pom"], app["clock"], app["tick"]

    pom.start_focus()
    clock.now += pom.focus_sec
    tick(1)

    assert pom.phase == pomodoro.IDLE
    assert app["audio"].levels[-1] == 0


def test_bed_stops_on_close(monkeypatch, tmp_path):
    app = _build(monkeypatch, tmp_path)
    pom, clock, tick = app["pom"], app["clock"], app["tick"]

    pom.start_focus()
    clock.now += 1
    tick(1)
    before = app["audio"].stops

    app["page"].on_close(None)

    assert app["audio"].stops > before


def test_music_off_never_raises_the_bed(monkeypatch, tmp_path):
    app = _build(monkeypatch, tmp_path, music=False)
    pom, clock, tick = app["pom"], app["clock"], app["tick"]

    pom.start_focus()
    clock.now += 1
    tick(1)
    pom.stop()
    pom.start_break()
    clock.now += 1
    tick(2)

    assert set(app["audio"].levels) <= {0}
