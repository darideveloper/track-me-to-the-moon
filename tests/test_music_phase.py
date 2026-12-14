"""Music follows recording, not phases: it starts on Launch and dies on Land."""
import asyncio
from pathlib import Path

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
        self.added = controls

    def run_task(self, fn, *args, **kwargs):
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


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _build(monkeypatch, tmp_path, **cfg_overrides):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(ui, "start_background_threads", lambda *a, **k: [])
    monkeypatch.setattr(ui.notify, "send", lambda *a, **k: None)
    monkeypatch.setattr(ui.sync, "flush", lambda *a, **k: 0)
    monkeypatch.setattr(ui.store, "last_sync", lambda con: None)
    monkeypatch.setattr(ui.store, "validate_settings", lambda s: {})
    cfg = {"ui_scale": 0.75, "music_enabled": True, "music_volume": 0.25,
           "music_dir": "", "pomodoro_clock": True}
    cfg.update(cfg_overrides)
    monkeypatch.setattr(ui.config, "load", lambda: dict(cfg))
    monkeypatch.setattr(ui.music, "resolve", lambda value, bundled: [Path("/tmp/x.ogg")])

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
    home = page.added[0]
    return {"tick": captured["tick"], "pom": poms[0], "audio": audio,
            "clock": clock, "page": page, "home": home,
            "pill": home.controls[1], "line": home.controls[0].content.controls[2].controls[1]}


def _caption(app):
    return app["pill"].content.controls[0].content.value


def test_music_starts_with_the_session_and_dies_on_land(monkeypatch, tmp_path):
    app = _build(monkeypatch, tmp_path)

    app["pill"].on_click(None)  # Launch: tracking + focus
    assert app["audio"].levels[-1] == 0.25

    app["pill"].on_click(None)  # Land
    assert app["audio"].levels[-1] == 0.0


def test_breaks_are_silent(monkeypatch, tmp_path):
    app = _build(monkeypatch, tmp_path)
    pom, clock, tick = app["pom"], app["clock"], app["tick"]

    app["pill"].on_click(None)
    clock.now += pom.focus_sec
    tick(1)  # the focus lands and the break starts by itself

    assert app["audio"].levels[-1] == 0.0

    clock.now += 1
    tick(2)  # mid-break: nothing is recorded, so the bed stays down
    assert app["audio"].levels[-1] == 0.0


def test_music_off_never_raises_the_level(monkeypatch, tmp_path):
    app = _build(monkeypatch, tmp_path, music_enabled=False)

    app["pill"].on_click(None)

    assert set(app["audio"].levels) <= {0.0}


def test_volume_comes_from_the_setting(monkeypatch, tmp_path):
    app = _build(monkeypatch, tmp_path, music_volume=0.4)

    app["pill"].on_click(None)

    assert app["audio"].levels[-1] == pytest.approx(0.4)
