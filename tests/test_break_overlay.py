"""Auto-advance, the break screen process and its geometry: seams plus one drive."""
import asyncio

from moon_tracker import config, focuslock, pomodoro, ui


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
    plan = ui.phase_end_plan(event, ultra_focus=True, clock_on=True, auto_focus=True)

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


def test_both_advances_follow_their_settings():
    focus_end = {"start_break": True, "start_focus": False, "overlay": True}
    off = {"start_break": False, "start_focus": False, "overlay": False}

    on = ui.phase_end_plan(pomodoro.FOCUS_DONE, True, True, True, True)
    assert on == focus_end
    # auto-break off: the finished focus parks, and no screen is spawned for it
    assert ui.phase_end_plan(pomodoro.FOCUS_DONE, True, True, False, True) == off
    # auto-focus on: the break rolls into work
    assert ui.phase_end_plan(pomodoro.BREAK_DONE, True, True, True, True)[
        "start_focus"] is True
    # auto-focus off: the break ends in idle
    assert ui.phase_end_plan(pomodoro.BREAK_DONE, True, True, True, False) == off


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



# --- the break screen process: its numbers are the only thing worth testing here ---

def test_breakwin_counts_down_from_an_absolute_end():
    from moon_tracker import breakwin

    assert breakwin.countdown(1000.0, 700.0) == "05:00"
    assert breakwin.countdown(1000.0, 999.2) == "00:01"  # rounded up, never 00:00 early
    assert breakwin.countdown(1000.0, 1000.0) == "00:00"
    assert breakwin.countdown(1000.0, 1200.0) == "00:00"  # never negative


def test_breakwin_names_the_phase_and_the_next_focus():
    from moon_tracker import breakwin

    assert breakwin.phase_label("long_break") == "Long break"
    assert breakwin.phase_label("short_break") == "Short break"
    assert breakwin.next_line(1500, 2, 4) == "Next: focus 25:00 · focus 2 of 4"
    assert breakwin.next_line(5400, 1, 2) == "Next: focus 90:00 · focus 1 of 2"


# --- the parent: one spawn per break, and a child that exits ends the break ---

class FakePage:
    height = 600
    window = None
    snack_bar = None

    def __init__(self):
        self.added = ()
        self.tasks = []

    def update(self):
        pass

    def add(self, *controls):
        self.added = controls

    def run_task(self, fn, *args, **kwargs):
        if args or kwargs:  # the pulse and the break countdown are scheduled with args
            self.tasks.append(fn)
            fn(*args, **kwargs).close()
            return None
        coro = fn()
        try:
            coro.send(None)  # the patched ticker returns immediately
        except StopIteration:
            pass
        return None


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class FakeProc:
    def __init__(self):
        self.pid = 4242
        self.returncode = None
        self.code = None
        self.terminated = False
        self.stdin = type("Stdin", (), {"closed": False,
                                       "close": lambda s: setattr(s, "closed", True)})()

    def poll(self):
        return self.code

    def terminate(self):
        self.terminated = True
        self.code = -15


def _app(monkeypatch, tmp_path, **overrides):
    """A built page, a fake pomodoro clock and a fake Popen, in one place."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(ui, "start_background_threads", lambda *a, **k: [])
    monkeypatch.setattr(ui.notify, "send", lambda *a, **k: None)
    monkeypatch.setattr(ui.sound, "Audio", lambda *a, **k: type(
        "A", (), {"play": lambda s, n: True, "level": lambda s, v: None,
                  "stop": lambda s: None, "stop_ring": lambda s: None,
                  "set_tracks": lambda s, t, fallback=None: None})())
    cfg = dict(config.DEFAULTS)
    cfg.update({"pomodoro_ultra_focus": True, **overrides})
    monkeypatch.setattr(ui.config, "load", lambda: dict(cfg))
    monkeypatch.setattr(ui.store, "validate_settings", lambda s: {})

    clock = Clock()
    poms, procs = [], []
    real = pomodoro.Pomodoro

    def factory(**kwargs):
        kwargs.setdefault("clock", clock)
        made = real(**kwargs)
        poms.append(made)
        return made

    monkeypatch.setattr(ui.pomodoro, "Pomodoro", factory)
    monkeypatch.setattr(ui, "_popen",
                        lambda argv, **kw: procs.append(FakeProc()) or procs[-1])

    captured = {}

    async def fake_ticker(closing, on_tick, sleep_fn=asyncio.sleep):
        captured["tick"] = on_tick

    monkeypatch.setattr(ui, "_run_ticker_until_closed", fake_ticker)
    page = FakePage()
    ui.main(page, data_dir=str(tmp_path / "data" / "moon-tracker"))
    return {"tick": captured["tick"], "pom": poms[0], "clock": clock,
            "procs": procs, "home": page.added[0]}


def test_a_finished_focus_spawns_one_break_screen(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    pom, clock, tick = app["pom"], app["clock"], app["tick"]

    pom.start_focus()
    clock.now += pom.focus_sec
    tick(1)

    assert len(app["procs"]) == 1
    assert pom.phase == pomodoro.SHORT_BREAK

    clock.now += 1
    tick(2)  # still on the same break: no second screen

    assert len(app["procs"]) == 1


def test_the_screen_going_away_ends_the_break(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path, pomodoro_auto_focus=True)
    pom, clock, tick = app["pom"], app["clock"], app["tick"]
    pom.start_focus()
    clock.now += pom.focus_sec
    tick(1)

    app["procs"][0].code = 3  # End break, pressed on the screen itself
    tick(2)

    assert pom.phase == pomodoro.FOCUS
    assert app["procs"][0].stdin.closed is True


def test_a_break_without_ultra_focus_spawns_nothing(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path, pomodoro_ultra_focus=False)
    pom, clock, tick = app["pom"], app["clock"], app["tick"]

    pom.start_focus()
    clock.now += pom.focus_sec
    tick(1)

    assert app["procs"] == []
    assert pom.phase == pomodoro.SHORT_BREAK


def test_starting_tracking_during_a_break_stops_the_screen(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    pom, clock, tick = app["pom"], app["clock"], app["tick"]
    pom.start_focus()
    clock.now += pom.focus_sec
    tick(1)
    assert len(app["procs"]) == 1

    track = app["home"].controls[1]
    track.on_click(None)  # "Tap to end break": the screen goes, the cycle parks

    assert app["procs"][0].stdin.closed is True
    assert pom.phase == pomodoro.IDLE  # auto-focus is off, so the next focus waits


def test_auto_break_off_parks_the_finished_focus_until_a_tap(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path, pomodoro_auto_break=False)
    pom, clock, tick = app["pom"], app["clock"], app["tick"]

    pom.start_focus()
    clock.now += pom.focus_sec
    tick(1)

    assert app["procs"] == []                     # nothing took the screen
    assert pom.phase == pomodoro.IDLE
    assert pom.last_event == pomodoro.FOCUS_DONE  # the break is pending

    app["home"].controls[1].on_click(None)        # the tap starts it

    assert pom.phase == pomodoro.SHORT_BREAK
    assert len(app["procs"]) == 1                 # and the screen follows the break


# --- an early session death: distinct code, backed-off retries, then it ends ---

def _ticks(app, n):
    for i in range(n):
        app["tick"](100 + i)


def _start_a_break(app):
    pom, clock, tick = app["pom"], app["clock"], app["tick"]
    pom.start_focus()
    clock.now += pom.focus_sec
    tick(1)
    assert len(app["procs"]) >= 1


def test_breakwin_knows_a_session_that_ended_before_its_time():
    from moon_tracker import breakwin

    assert breakwin.session_ended_early(1000.0, 999.0) is True
    assert breakwin.session_ended_early(1000.0, 1000.0) is False
    assert breakwin.session_ended_early(1000.0, 1200.0) is False
    assert breakwin.EXIT_EARLY not in (breakwin.EXIT_EXPIRED, breakwin.EXIT_USER)


def test_an_early_death_respawns_after_backoff_until_the_budget_runs_out(
        monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    pom = app["pom"]
    _start_a_break(app)

    app["procs"][0].code = 4  # the client died before the countdown did
    app["tick"](2)
    assert len(app["procs"]) == 1                 # backing off, not instant

    _ticks(app, 3)
    assert len(app["procs"]) == 2                 # one fresh screen
    assert pom.phase == pomodoro.SHORT_BREAK      # still the same break

    for index in (1, 2, 3):  # every retry dies early too: bounded, then over
        app["procs"][index].code = 4
        _ticks(app, 12)  # covers the longest backoff plus slack

    assert len(app["procs"]) == 4                 # 1 spawn + 3 respawns, no loop
    assert pom.phase == pomodoro.IDLE             # the break is over (auto-focus off)


def test_a_user_exit_never_respawns(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    pom = app["pom"]
    _start_a_break(app)

    app["procs"][0].code = 3  # End break, pressed on purpose
    app["tick"](2)

    assert len(app["procs"]) == 1
    assert pom.phase == pomodoro.IDLE


def test_no_retry_once_the_break_is_almost_over(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    pom, clock = app["pom"], app["clock"]
    _start_a_break(app)

    clock.now += pom.remaining() - 5  # five seconds left: not worth respawning
    app["procs"][0].code = 4
    _ticks(app, 5)

    assert len(app["procs"]) == 1
    assert pom.phase == pomodoro.IDLE


def test_ending_the_break_during_backoff_cancels_the_respawn(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    pom = app["pom"]
    _start_a_break(app)

    app["procs"][0].code = 4
    app["tick"](2)                               # a respawn is now scheduled

    track = app["home"].controls[1]
    track.on_click(None)  # tap during the backoff: the break ends for real
    _ticks(app, 5)

    assert len(app["procs"]) == 1                 # nothing spawns late
    assert pom.phase == pomodoro.IDLE


def test_the_respawn_budget_resets_on_the_next_break(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    pom = app["pom"]

    _start_a_break(app)
    for _ in range(4):  # exhaust break one's budget: 1 spawn + 3 respawns
        app["procs"][-1].code = 4
        _ticks(app, 12)
    assert len(app["procs"]) == 4
    assert pom.phase == pomodoro.IDLE             # budget spent on break one

    _start_a_break(app)
    app["procs"][-1].code = 4
    _ticks(app, 3)

    assert len(app["procs"]) == 6                 # break two may retry again
    assert pom.phase == pomodoro.SHORT_BREAK
