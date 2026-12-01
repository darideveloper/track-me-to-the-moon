"""One cycle state, one render: the pill, the line and the music never disagree."""
import pytest

from moon_tracker import brand, pomodoro, ui


def test_clock_view_table():
    cases = [
        # running, phase, last_event, clock_on -> kind, knob, caption
        ((False, pomodoro.IDLE, None, True), ("idle", "left", brand.LAUNCH_LABEL)),
        ((True, pomodoro.FOCUS, None, True), ("focus", "right", brand.LAND_LABEL)),
        ((False, pomodoro.SHORT_BREAK, None, True),
         ("break", "middle", "Tap to end break")),
        ((False, pomodoro.LONG_BREAK, None, True),
         ("break", "middle", "Tap to end break")),
        ((False, pomodoro.IDLE, pomodoro.FOCUS_DONE, True),
         ("break_next", "left", "Tap for a break")),
        ((True, pomodoro.IDLE, None, False), ("tracking", "right", brand.LAND_LABEL)),
        ((False, pomodoro.IDLE, None, False), ("idle", "left", brand.LAUNCH_LABEL)),
    ]
    for args, expected in cases:
        view = ui.clock_view(*args)
        assert (view["kind"], view["knob"], view["caption"]) == expected


def test_break_status_is_not_recording():
    view = ui.clock_view(False, pomodoro.SHORT_BREAK, None, True)

    assert view["status"] == "On break"
    assert view["tone"] == "break"


def test_pending_break_uses_the_next_caption():
    view = ui.clock_view(False, pomodoro.BREAK_DONE, pomodoro.BREAK_DONE, True)

    assert view["kind"] == "idle"
    assert view["caption"] == brand.LAUNCH_LABEL
