"""One cycle state, one render: the pill, the line and the music never disagree."""
from moon_tracker import brand, pomodoro, ui


def test_clock_view_table():
    cases = [
        # running, phase, clock_on -> kind, knob, caption
        ((False, pomodoro.IDLE, True), ("idle", "left", brand.LAUNCH_LABEL)),
        ((True, pomodoro.FOCUS, True), ("focus", "right", brand.LAND_LABEL)),
        ((False, pomodoro.SHORT_BREAK, True), ("break", "right", "Tap to end break")),
        ((False, pomodoro.LONG_BREAK, True), ("break", "right", "Tap to end break")),
        ((False, pomodoro.IDLE, True), ("idle", "left", brand.LAUNCH_LABEL)),
        ((True, pomodoro.IDLE, False), ("tracking", "right", brand.LAND_LABEL)),
        ((False, pomodoro.IDLE, False), ("idle", "left", brand.LAUNCH_LABEL)),
    ]
    for args, expected in cases:
        view = ui.clock_view(*args)
        assert (view["kind"], view["knob"], view["caption"]) == expected


def test_break_status_is_not_recording():
    view = ui.clock_view(False, pomodoro.SHORT_BREAK, True)

    assert view["status"] == "On break"
    assert view["tone"] == "break"


def test_a_pending_break_offers_the_one_tap_start():
    view = ui.clock_view(False, pomodoro.IDLE, pomodoro.FOCUS_DONE, True)

    assert view["kind"] == "break_next"
    assert view["caption"] == "Tap for a break"
    assert view["knob"] == "left"


def test_an_idle_cycle_always_offers_the_next_focus():
    """The break is entered by itself now, so idle only ever means "start a focus"."""
    view = ui.clock_view(False, pomodoro.IDLE, True)

    assert view["kind"] == "idle"
    assert view["caption"] == brand.LAUNCH_LABEL
