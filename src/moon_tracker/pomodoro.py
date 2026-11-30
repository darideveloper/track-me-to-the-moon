"""Pomodoro phases: countdown, one-shot expiry, long-break cadence.

Session-only by design: nothing here touches SQLite or the network. The UI owns
tracking; this module only answers "which phase, how long is left, what ended".
"""
from __future__ import annotations

import math
import time

IDLE = "idle"
FOCUS = "focus"
SHORT_BREAK = "short_break"
LONG_BREAK = "long_break"

FOCUS_DONE = "focus_done"
BREAK_DONE = "break_done"

DEFAULT_FOCUS_SEC = 1500
DEFAULT_SHORT_BREAK_SEC = 300
DEFAULT_LONG_BREAK_SEC = 900
DEFAULT_LONG_BREAK_EVERY = 4


def _positive(value, fallback: int) -> int:
    try:
        return max(1, int(value))
    except (TypeError, ValueError):
        return fallback


class Pomodoro:
    """Manual-transition cycle. `clock` is injectable so tests need no sleeps."""

    def __init__(
        self,
        focus_sec=DEFAULT_FOCUS_SEC,
        short_break_sec=DEFAULT_SHORT_BREAK_SEC,
        long_break_sec=DEFAULT_LONG_BREAK_SEC,
        long_break_every=DEFAULT_LONG_BREAK_EVERY,
        clock=time.monotonic,
    ) -> None:
        self.clock = clock
        self.phase = IDLE
        self.completed_focus = 0
        self.last_event: str | None = None
        self._ends = 0.0
        self.configure(focus_sec, short_break_sec, long_break_sec, long_break_every)

    def configure(
        self,
        focus_sec,
        short_break_sec,
        long_break_sec,
        long_break_every,
    ) -> None:
        """Take new durations for the next phase; a running phase keeps its own."""
        self.focus_sec = _positive(focus_sec, DEFAULT_FOCUS_SEC)
        self.short_break_sec = _positive(short_break_sec, DEFAULT_SHORT_BREAK_SEC)
        self.long_break_sec = _positive(long_break_sec, DEFAULT_LONG_BREAK_SEC)
        self.long_break_every = _positive(long_break_every, DEFAULT_LONG_BREAK_EVERY)

    def _duration(self, phase: str) -> int:
        return {
            FOCUS: self.focus_sec,
            SHORT_BREAK: self.short_break_sec,
            LONG_BREAK: self.long_break_sec,
        }[phase]

    def _start(self, phase: str) -> None:
        self.phase = phase
        self.last_event = None
        self._ends = self.clock() + self._duration(phase)

    def start_focus(self) -> None:
        self._start(FOCUS)

    def _long_break_due(self) -> bool:
        return bool(self.completed_focus) and (
            self.completed_focus % self.long_break_every == 0
        )

    def next_break_sec(self) -> int:
        """Duration the next break would get; the counter previews it while idle."""
        return self.long_break_sec if self._long_break_due() else self.short_break_sec

    def start_break(self) -> None:
        self._start(LONG_BREAK if self._long_break_due() else SHORT_BREAK)

    def stop(self) -> None:
        self.phase = IDLE
        self.last_event = None

    def remaining(self) -> int:
        """Seconds left, rounded up so a fresh 25:00 shows as 1500, never 1499."""
        if self.phase == IDLE:
            return 0
        return max(0, math.ceil(self._ends - self.clock()))

    def tick(self) -> str | None:
        """Return the phase-end event exactly once, or None."""
        if self.phase == IDLE or self.clock() < self._ends:
            return None
        finished = self.phase
        self.phase = IDLE
        if finished == FOCUS:
            self.completed_focus += 1
            self.last_event = FOCUS_DONE
        else:
            self.last_event = BREAK_DONE
        return self.last_event
