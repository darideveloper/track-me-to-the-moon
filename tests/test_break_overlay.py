"""Auto-advance and the break overlay's geometry: pure seams, no window."""
from moon_tracker import focuslock, pomodoro, ui


class FakeClock:
    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


MONITORS = [
    {"left": 0, "top": 0, "width": 5280, "height": 1620},
    {"left": 2400, "top": 0, "width": 2880, "height": 1620, "is_primary": True},
    {"left": 0, "top": 137, "width": 2400, "height": 1350},
]


def test_a_finished_focus_enters_its_break_without_a_tap():
    clock = FakeClock()
    pom = pomodoro.Pomodoro(focus_sec=1500, short_break_sec=300, clock=clock)
    pom.start_focus()
    clock.advance(1500)

    event = pom.tick()
    plan = ui.phase_end_plan(event, ultra_focus=False, clock_on=True)

    assert plan == {"start_break": True, "start_focus": False, "overlay": False}
    pom.start_break()
    assert pom.phase == pomodoro.SHORT_BREAK
    assert pom.remaining() == 300


def test_a_finished_break_starts_the_next_focus():
    clock = FakeClock()
    pom = pomodoro.Pomodoro(short_break_sec=300, clock=clock)
    pom.start_focus()
    clock.advance(1500)
    pom.tick()
    pom.start_break()
    clock.advance(300)

    event = pom.tick()
    plan = ui.phase_end_plan(event, ultra_focus=True, clock_on=True)

    assert plan == {"start_break": False, "start_focus": True, "overlay": False}


def test_the_fourth_focus_gets_the_long_break_on_its_own():
    clock = FakeClock()
    pom = pomodoro.Pomodoro(focus_sec=1, short_break_sec=2, long_break_sec=9,
                            long_break_every=4, clock=clock)

    for done in range(1, 5):
        pom.start_focus()
        clock.advance(1)
        assert pom.tick() == pomodoro.FOCUS_DONE
        assert ui.phase_end_plan(pomodoro.FOCUS_DONE, True, True)["start_break"] is True
        pom.start_break()
        expected = pomodoro.LONG_BREAK if done % 4 == 0 else pomodoro.SHORT_BREAK
        assert pom.phase == expected
        clock.advance(pom.remaining())
        assert pom.tick() == pomodoro.BREAK_DONE


def test_the_overlay_is_optional_and_a_clock_off_stops_the_cycle():
    off = {"start_break": False, "start_focus": False, "overlay": False}

    assert ui.phase_end_plan(pomodoro.FOCUS_DONE, True, True)["overlay"] is True
    assert ui.phase_end_plan(pomodoro.FOCUS_DONE, False, True)["overlay"] is False
    assert ui.phase_end_plan(pomodoro.FOCUS_DONE, True, False) == off
    assert ui.phase_end_plan(pomodoro.BREAK_DONE, True, False) == off
    assert ui.phase_end_plan(None, True, True) == off


def test_overlay_geometry_spans_every_monitor_and_keeps_the_primary_slice():
    geom = focuslock.overlay_geometry(MONITORS)

    assert (geom["left"], geom["top"], geom["width"], geom["height"]) == (0, 0, 5280, 1620)
    assert (geom["primary_left"], geom["primary_width"]) == (2400, 2880)


def test_overlay_geometry_survives_a_screen_without_a_primary_flag():
    geom = focuslock.overlay_geometry(
        [{"left": 0, "top": 0, "width": 1920, "height": 1080}])

    assert geom["width"] == 1920
    assert geom["primary_left"] == 0
    assert geom["primary_width"] == 1920


def test_overlay_geometry_without_screens_is_none():
    assert focuslock.overlay_geometry([]) is None


def test_one_esc_tap_never_ends_a_break():
    state = {}

    assert ui.esc_hold(state, "Escape", 10.0) is False


def test_esc_held_three_seconds_ends_the_break():
    state = {}
    held = [ui.esc_hold(state, "Escape", 10.0 + i * 0.05) for i in range(61)]

    assert held[0] is False
    assert held.index(True) == 60  # exactly three seconds after the first key-down
    assert held[-1] is True


def test_a_pause_makes_the_next_press_a_new_hold():
    state = {}

    assert ui.esc_hold(state, "Escape", 10.0) is False
    # 2 s of silence: the next key-down is a fresh press, not a continuation
    assert ui.esc_hold(state, "Escape", 12.0) is False
    assert state["start"] == 12.0
    # holding for 2.9 s never fires...
    for i in range(1, 30):
        assert ui.esc_hold(state, "Escape", 12.0 + i * 0.1) is False
    # ...and the third second does
    assert ui.esc_hold(state, "Escape", 15.0) is True


def test_another_key_drops_the_hold():
    state = {}

    ui.esc_hold(state, "Escape", 10.0)
    assert ui.esc_hold(state, "a", 10.5) is False
    assert state["start"] is None
