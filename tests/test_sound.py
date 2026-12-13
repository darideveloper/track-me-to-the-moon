"""Cues and the focus bed: the audio surface must never raise into the UI."""
import logging
import sys
import threading
import time

from moon_tracker import sound


class FakeDevice:
    def __init__(self, started=None):
        self.generator = None
        self.volume = None
        self.stopped = False
        self.closed = False
        self._signal = started

    def start(self, generator):
        self.generator = generator
        frame = getattr(generator, "gi_frame", None)
        # miniaudio sends on the first callback: an unstarted generator raises.
        self.primed = frame is not None and frame.f_lasti != -1
        if self._signal is not None:
            self._signal.set()
        # Like a real device: pull frames until the stream exhausts (bounded,
        # because the bed loop legitimately never ends).
        try:
            for _ in range(64):
                generator.send(1024)
        except StopIteration:
            pass

    def set_master_volume(self, value):
        self.volume = value

    def stop(self):
        self.stopped = True

    def close(self):
        self.closed = True


class FakeInfo:
    duration = 0.0


class FakeEngine:
    def __init__(self):
        self.played = []
        self.primed = []
        self.yielded = 0
        self.done = threading.Event()
        self.started = threading.Event()
        self.devices = []

    def get_file_info(self, path):
        return FakeInfo()

    def stream_file(self, path, **kwargs):
        self.played.append(path)
        self.done.set()

        def stream():  # finite, like a real cue file: 3 chunks then EOF
            self.primed.append(path)
            for _ in range(3):
                self.yielded += 1
                yield b"\x00\x00"

        return stream()

    def PlaybackDevice(self, *a, **k):
        device = FakeDevice(self.started)
        self.devices.append(device)
        return device


def _audio(tmp_path, engine):
    (tmp_path / "focus_done.wav").write_bytes(b"RIFF")
    (tmp_path / "break_done.wav").write_bytes(b"RIFF")
    (tmp_path / "ring.wav").write_bytes(b"RIFF")
    (tmp_path / "ambient.wav").write_bytes(b"RIFF")
    return sound.Audio(engine=engine, sounds_dir=tmp_path)


def _wait_no_ring(timeout: float = 2.0) -> list:
    """Let any loop left by an earlier test finish before counting threads."""
    end = time.time() + timeout
    live = [t for t in threading.enumerate() if t.name == "moon-ring"]
    while live and time.time() < end:
        time.sleep(0.05)
        live = [t for t in threading.enumerate() if t.name == "moon-ring"]
    return live


def test_the_call_ring_cue_ships_and_plays(tmp_path):
    engine = FakeEngine()
    audio = _audio(tmp_path, engine)

    assert audio.play(sound.CUE_RING) is True
    assert engine.done.wait(2)
    assert [p.rsplit("/", 1)[-1] for p in engine.played] == ["ring.wav"]


def test_the_ring_repeats_until_stopped(tmp_path):
    engine = FakeEngine()
    audio = _audio(tmp_path, engine)

    assert audio.start_ring() is True
    time.sleep(3.4)  # rings at ~1.0 s and ~2.4 s (1 s of silence + 0.4 s drain)
    audio.stop_ring()
    played = len(engine.played)
    assert played >= 2  # it really loops, one second apart
    time.sleep(0.6)
    assert len(engine.played) <= played + 1  # only the file already in flight


def test_a_second_start_does_not_stack_a_second_ring(tmp_path):
    engine = FakeEngine()
    audio = _audio(tmp_path, engine)
    _wait_no_ring()

    assert audio.start_ring() is True
    assert audio.start_ring() is True
    time.sleep(0.2)
    loops = [t for t in threading.enumerate() if t.name == "moon-ring"]
    audio.stop_ring()
    assert len(loops) == 1


def test_a_ring_without_its_file_stays_silent(tmp_path):
    _wait_no_ring()
    audio = sound.Audio(engine=FakeEngine(), sounds_dir=tmp_path)  # no ring.wav

    assert audio.start_ring() is False
    assert _wait_no_ring() == []


def test_cue_plays_the_matching_file(tmp_path):
    engine = FakeEngine()
    audio = _audio(tmp_path, engine)

    assert audio.play(sound.CUE_FOCUS) is True
    assert engine.done.wait(2)
    assert [p.rsplit("/", 1)[-1] for p in engine.played] == ["focus_done.wav"]


def test_unknown_cue_plays_nothing(tmp_path):
    engine = FakeEngine()
    audio = _audio(tmp_path, engine)

    assert audio.play("nope") is False
    assert engine.played == []


def test_missing_file_plays_nothing(tmp_path, caplog):
    engine = FakeEngine()
    audio = sound.Audio(engine=engine, sounds_dir=tmp_path)

    with caplog.at_level(logging.WARNING, logger="moon_tracker.sound"):
        assert audio.play(sound.CUE_FOCUS) is False
    assert engine.played == []
    assert "cue focus_done" in caplog.text


def test_bed_opens_one_device_and_stops_at_zero(tmp_path):
    engine = FakeEngine()
    audio = _audio(tmp_path, engine)

    audio.level(0.25)
    audio.level(0.075)

    assert len(engine.devices) == 1
    assert engine.devices[0].volume == 0.075
    assert engine.devices[0].stopped is False

    audio.level(0)

    assert engine.devices[0].stopped is True


def test_missing_engine_stays_silent(tmp_path, monkeypatch, caplog):
    monkeypatch.setitem(sys.modules, "miniaudio", None)
    audio = sound.Audio(sounds_dir=tmp_path)

    with caplog.at_level(logging.WARNING, logger="moon_tracker.sound"):
        assert audio.play(sound.CUE_FOCUS) is False
    audio.level(0.25)
    audio.level(0)
    assert "cue focus_done" in caplog.text


def test_cue_stream_is_primed_before_start(tmp_path):
    """miniaudio's device sends on its first callback; an unstarted generator raises."""
    engine = FakeEngine()
    audio = _audio(tmp_path, engine)

    assert audio.play(sound.CUE_FOCUS) is True
    assert engine.started.wait(2)

    assert engine.primed, "the cue stream was never started"
    assert engine.devices[-1].primed is True


def test_every_cue_outlives_its_file(tmp_path, monkeypatch):
    """A cold sink pulls late: the device closes only after full consumption.

    The fake device pumps the stream to exhaustion inside `start()`, so a
    correct `_play_once` must have every chunk pulled before it closes —
    the old fixed `sleep(duration + 0.8)` closed on schedule regardless.
    """
    engine = FakeEngine()
    info = type("Info", (), {"duration": 0.45})()
    engine.get_file_info = lambda path: info
    slept = []
    monkeypatch.setattr(sound.time, "sleep", lambda s: slept.append(s))

    sound.Audio._play_once(engine, str(tmp_path / "break_done.wav"))

    assert engine.yielded == 3  # the whole file was pulled by the device
    assert slept == [0.4]  # only the post-exhaustion drain grace remains
    assert engine.devices[-1].closed


def test_bed_stream_is_primed_before_start(tmp_path):
    engine = FakeEngine()
    audio = _audio(tmp_path, engine)

    audio.level(0.25)

    assert engine.primed, "the bed stream was never started"
    assert engine.devices[0].primed is True


class SkipEngine(FakeEngine):
    def stream_file(self, path, **kwargs):
        if str(path).endswith("bad.ogg"):
            raise ValueError("cannot decode")
        return super().stream_file(path, **kwargs)


def test_playlist_never_repeats_back_to_back(tmp_path):
    tracks = []
    for name in ("a.ogg", "b.ogg", "c.ogg"):
        path = tmp_path / name
        path.write_bytes(b"RIFF")
        tracks.append(path)
    audio = sound.Audio(engine=FakeEngine(), tracks=tracks, shuffle_seed=7,
                        fallback=tmp_path / "ambient.wav")

    picked = [audio._current() for _ in range(30)]

    assert set(picked) == set(tracks)  # all of them get a turn
    assert all(a != b for a, b in zip(picked, picked[1:]))


def test_loop_skips_a_track_that_will_not_decode(tmp_path):
    (tmp_path / "bad.ogg").write_bytes(b"x")
    (tmp_path / "ok.ogg").write_bytes(b"x")
    engine = SkipEngine()
    audio = sound.Audio(engine=engine,
                        tracks=[tmp_path / "bad.ogg", tmp_path / "ok.ogg"],
                        fallback=tmp_path / "ambient.wav", shuffle_seed=1)

    loop = audio._loop()
    next(loop)

    assert str(engine.played[-1]).endswith("ok.ogg")
