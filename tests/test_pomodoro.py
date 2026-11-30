"""Pomodoro phase machine: countdown, one-shot expiry, long-break cadence."""
from moon_tracker.pomodoro import (
    BREAK_DONE,
    FOCUS,
    FOCUS_DONE,
    IDLE,
    LONG_BREAK,
    SHORT_BREAK,
    Pomodoro,
)


class FakeClock:
    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def make(**kwargs):
    clock = FakeClock()
    return Pomodoro(clock=clock, **kwargs), clock


def test_focus_runs_its_duration_and_expires_once():
    pom, clock = make(focus_sec=1500)

    pom.start_focus()
    assert pom.phase == FOCUS
    assert pom.remaining() == 1500

    clock.advance(1499)
    assert pom.tick() is None
    assert pom.remaining() == 1

    clock.advance(1)
    assert pom.tick() == FOCUS_DONE
    assert pom.phase == IDLE
    assert pom.completed_focus == 1
    assert pom.tick() is None  # a phase only ends once


def test_short_break_after_the_first_focus():
    pom, clock = make()
    pom.start_focus()
    clock.advance(1500)
    pom.tick()

    pom.start_break()
    assert pom.phase == SHORT_BREAK
    assert pom.remaining() == 300

    clock.advance(300)
    assert pom.tick() == BREAK_DONE
    assert pom.completed_focus == 1


def test_fourth_focus_earns_a_long_break():
    pom, clock = make(long_break_every=4)
    for _ in range(3):
        pom.start_focus()
        clock.advance(1500)
        pom.tick()
        pom.start_break()
        clock.advance(300)
        pom.tick()

    pom.start_focus()
    clock.advance(1500)
    pom.tick()
    pom.start_break()

    assert pom.phase == LONG_BREAK
    assert pom.remaining() == 900


def test_stop_cancels_without_an_event():
    pom, clock = make()
    pom.start_focus()
    clock.advance(10)

    pom.stop()
    assert pom.phase == IDLE
    assert pom.remaining() == 0

    clock.advance(5000)
    assert pom.tick() is None
    assert pom.completed_focus == 0


def test_configure_applies_to_the_next_phase_only():
    pom, clock = make(focus_sec=1500)
    pom.start_focus()

    pom.configure(focus_sec=60, short_break_sec=10, long_break_sec=20, long_break_every=2)

    assert pom.remaining() == 1500  # the running phase keeps the duration it started with
    clock.advance(1500)
    pom.tick()
    pom.start_focus()
    assert pom.remaining() == 60


def test_next_break_previews_short_then_long():
    pom, clock = make(long_break_every=2, short_break_sec=300, long_break_sec=900)
    assert pom.next_break_sec() == 300

    pom.start_focus()
    clock.advance(1500)
    pom.tick()
    assert pom.next_break_sec() == 300

    pom.start_break()
    clock.advance(300)
    pom.tick()
    pom.start_focus()
    clock.advance(1500)
    pom.tick()
    assert pom.next_break_sec() == 900


def test_remaining_rounds_up_and_never_goes_negative():
    pom, clock = make(focus_sec=2)
    pom.start_focus()

    clock.advance(1.2)
    assert pom.remaining() == 1

    clock.advance(10)
    assert pom.remaining() == 0
