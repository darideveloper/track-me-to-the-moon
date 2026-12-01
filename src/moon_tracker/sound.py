"""Phase cues and the focus bed: one audio surface, silence on failure.

The UI owns the phase; this module only answers "play this cue" and "set the
bed level". Any engine or device problem silences audio for the session instead
of raising into the one-second tick that drives the timer.
"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from . import brand

log = logging.getLogger("moon_tracker.sound")

CUE_FOCUS = "focus_done"
CUE_BREAK = "break_done"
_FILES = {CUE_FOCUS: "focus_done.wav", CUE_BREAK: "break_done.wav"}
DUCK = 0.3  # a break keeps the bed audible but clearly under a focus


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


class Audio:
    """Two short cues plus a loopable bed.

    `engine` is `miniaudio`, or any stand-in exposing `PlaybackDevice`,
    `stream_file` and `get_file_info` (tests use a fake, no device involved).
    """

    def __init__(self, engine=None, sounds_dir=None, bed_path=None):
        self._engine = engine
        self._sounds = Path(sounds_dir) if sounds_dir is not None else brand.asset_path("sounds")
        self._bed_path = Path(bed_path) if bed_path is not None else self._sounds / "ambient.wav"
        self._dead = False
        self._bed_dead = False
        self._bed = None
        self._level = 0.0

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
            return False
        path = self._cue_path(name)
        if path is None:
            return False
        threading.Thread(target=self._play_once, args=(engine, str(path)),
                         daemon=True, name="moon-cue").start()
        return True

    @staticmethod
    def _play_once(engine, path: str) -> None:
        """Play one file to completion on its own device, then let it go."""
        duration = 0.6
        try:
            duration = float(engine.get_file_info(path).duration)
        except Exception:
            pass
        device = None
        try:
            device = engine.PlaybackDevice()
            device.start(_started(engine, path))
            time.sleep(duration + 0.12)
        except Exception as exc:
            log.debug("cue failed: %s", exc)
        finally:
            if device is not None:
                try:
                    device.close()
                except Exception:
                    pass

    def level(self, volume: float) -> None:
        """Bed level: above zero loops the bed, zero stops it.

        Called once per tick while a phase runs, so it is cheap and idempotent:
        it only touches the device when the level changes or the bed starts.
        """
        if volume <= 0:
            self.stop()
            return
        if self._bed_dead:
            return
        if self._bed is not None and volume == self._level:
            return
        if not self._bed_path.exists():  # still generating, or bad custom path
            return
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

    def set_bed_path(self, path) -> None:
        """Re-point the bed after a settings change; the next tick re-applies."""
        self.stop()
        self._bed_path = Path(path)
        self._bed_dead = False

    def _loop(self):
        """Gapless-enough loop: reopen the same file whenever it runs out."""
        engine = self._engine
        while True:
            yield from _started(engine, self._bed_path)
