"""Phase cues and the background music: one audio surface, silence on failure.

The UI owns the state; this module only answers "play this cue" and "set the
music level". Any engine or device problem silences audio for the session
instead of raising into the one-second tick that drives the timer.
"""
from __future__ import annotations

import logging
import random
import threading
import time
from pathlib import Path

from . import brand

log = logging.getLogger("moon_tracker.sound")

CUE_FOCUS = "focus_done"
CUE_BREAK = "break_done"
CUE_RING = "ring"
RING_GAP = 1.0  # seconds of silence before each repeat, so a ring is a ring and not a drone
_FILES = {CUE_FOCUS: "focus_done.wav", CUE_BREAK: "break_done.wav", CUE_RING: "ring.wav"}


def _started(engine, path) -> object:
    """A stream the device can `send()` to.

    `PlaybackDevice.start()` sends the frame count on its very first callback,
    and a generator that has never run cannot receive a value, so it must be
    primed with `next()`. One frame is asked for and thrown away, which keeps
    the audible start of a cue intact.
    """
    stream = engine.stream_file(str(path), frames_to_read=1)
    next(stream)
    return stream


def _tracked(engine, path, done: threading.Event):
    """A cue stream that sets `done` when the device has pulled every frame.

    The device drives this generator with `send(framecount)`; exhaustion means
    the file is fully in the device buffer, however long a cold or suspended
    sink took to wake up and start asking.
    """
    stream = engine.stream_file(str(path), frames_to_read=1)
    try:
        next(stream)  # prime and discard one frame, same as `_started`
        chunk = stream.send(1)
        while True:
            frames = yield chunk
            try:
                chunk = stream.send(frames or 1)
            except StopIteration:
                return
    finally:
        done.set()


class Audio:
    """Two short cues plus a playlist that loops.

    `engine` is `miniaudio`, or any stand-in exposing `PlaybackDevice`,
    `stream_file` and `get_file_info` (tests use a fake, no device involved).
    """

    def __init__(self, engine=None, sounds_dir=None, tracks=None, fallback=None,
                 shuffle_seed=None):
        self._engine = engine
        self._sounds = Path(sounds_dir) if sounds_dir is not None else brand.asset_path("sounds")
        self._fallback = (Path(fallback) if fallback is not None
                          else self._sounds / "ambient.wav")
        self._tracks = [Path(p) for p in (tracks or [])]
        self._queue = []
        self._last = None
        self._random = random.Random(shuffle_seed)
        self._dead = False
        self._bed_dead = False
        self._bed = None
        self._level = 0.0
        self._ringing = threading.Event()
        self._ring_stop = threading.Event()

    def _eng(self):
        if self._dead:
            return None
        if self._engine is None:
            try:
                import miniaudio  # noqa: PLC0415 - optional, imported once
            except Exception as exc:
                self._dead = True
                log.warning("audio disabled: %s", exc)
                return None
            self._engine = miniaudio
        return self._engine

    def _cue_path(self, name: str) -> Path | None:
        filename = _FILES.get(name)
        if filename is None:
            return None
        path = self._sounds / filename
        return path if path.exists() else None

    def play(self, name: str) -> bool:
        """Play one cue on a daemon thread. False when it cannot play."""
        engine = self._eng()
        if engine is None:
            log.warning("cue %s skipped: no audio engine", name)
            return False
        path = self._cue_path(name)
        if path is None:
            log.warning("cue %s skipped: %s not found", name, _FILES.get(name) or name)
            return False
        threading.Thread(target=self._play_once, args=(engine, str(path)),
                         daemon=True, name="moon-cue").start()
        return True

    def start_ring(self, name: str = CUE_RING) -> bool:
        """Repeat the call cue until `stop_ring()`: a ring that dies is a missed call.

        Idempotent: a second call while ringing does nothing, so a 5 s poll can
        ask on every tick without stacking loops on top of each other.
        """
        if self._ringing.is_set():
            return True
        engine = self._eng()
        if engine is None:
            return False
        path = self._cue_path(name)
        if path is None:
            return False
        self._ring_stop.clear()
        self._ringing.set()
        threading.Thread(target=self._ring_loop, args=(engine, str(path)),
                         daemon=True, name="moon-ring").start()
        return True

    def stop_ring(self) -> None:
        """Silence the loop now; the file in flight finishes on its own (~1 s)."""
        self._ringing.clear()
        self._ring_stop.set()

    def _ring_loop(self, engine, path: str) -> None:
        while self._ringing.is_set():
            if self._ring_stop.wait(RING_GAP):
                return  # stopped during the silence before the next ring
            self._play_once(engine, path)

    @staticmethod
    def _play_once(engine, path: str) -> None:
        """Play one file on its own device; close only once it is consumed.

        A fixed sleep after `start()` assumes the sink pulls frames in real
        time from t=0. A cold Bluetooth sink (or a busy UI thread) can delay
        the first callback past that window, and closing then eats the cue —
        silent, with the failure visible only at debug level. Wait for the
        stream to exhaust instead, bounded so a dead device cannot hang us.
        """
        duration = 0.6
        try:
            duration = float(engine.get_file_info(path).duration)
        except Exception:
            pass
        device = None
        done = threading.Event()
        try:
            stream = _tracked(engine, path, done)
            next(stream)  # primed: the device sends on its first callback
            device = engine.PlaybackDevice()
            device.start(stream)
            done.wait(timeout=duration + 3.0)
            time.sleep(0.4)  # let the last frames drain out of the buffer
        except Exception as exc:
            log.warning("cue failed: %s", exc)
        finally:
            if device is not None:
                try:
                    device.close()
                except Exception:
                    pass

    def level(self, volume: float) -> None:
        """Music level: above zero plays the playlist, zero stops it.

        Called on every render of the clock, so it is cheap and idempotent: it
        only touches the device when the level changes or playback starts.
        """
        if volume <= 0:
            self.stop()
            return
        if self._bed_dead:
            return
        if self._bed is not None and volume == self._level:
            return
        if not self._playable():
            return  # still generating the bed, or a path that has no file yet
        engine = self._eng()
        if engine is None:
            return
        try:
            if self._bed is None:
                self._bed = engine.PlaybackDevice()
                loop = self._loop()
                next(loop)  # start() sends immediately; a fresh generator cannot receive
                self._bed.start(loop)
            self._bed.set_master_volume(min(1.0, float(volume)))
            self._level = volume
        except Exception as exc:
            self._bed_dead = True
            self._bed = None
            log.warning("bed disabled: %s", exc)

    def stop(self) -> None:
        self._level = 0.0
        if self._bed is None:
            return
        device, self._bed = self._bed, None
        try:
            device.stop()
        except Exception:
            pass

    def set_tracks(self, tracks, fallback=None) -> None:
        """Replace the playlist after a settings change; the next render applies."""
        self.stop()
        self._tracks = [Path(p) for p in tracks]
        if fallback is not None:
            self._fallback = Path(fallback)
        self._queue = []
        self._last = None
        self._bed_dead = False

    def _playable(self) -> bool:
        """Whether there is anything on disk to play right now."""
        return any(p.exists() for p in self._tracks) or self._fallback.exists()

    def _current(self) -> Path:
        """Next track: shuffled, never the same twice in a row, else the bed."""
        tracks = [p for p in self._tracks if p.exists()]
        if not tracks:
            return self._fallback
        if not self._queue:
            self._queue = tracks[:]
            self._random.shuffle(self._queue)
            if len(self._queue) > 1 and self._queue[0] == self._last:
                self._queue.append(self._queue.pop(0))
        path = self._queue.pop(0)
        self._last = path
        return path

    def _loop(self):
        """Play the playlist in order, skipping a file the decoder rejects."""
        engine = self._engine
        while True:
            path = self._current()
            try:
                yield from _started(engine, path)
            except Exception as exc:  # one bad file must not kill the music
                log.debug("skipping track %s: %s", path, exc)
                continue
