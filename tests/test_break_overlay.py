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


def test_overlay_geometry_lists_every_monitor_with_the_primary_flagged():
    geom = focuslock.overlay_geometry(MONITORS)

    assert (geom["left"], geom["top"], geom["width"], geom["height"]) == (0, 0, 5280, 1620)
    assert geom["monitors"] == [
        {"left": 2400, "top": 0, "width": 2880, "height": 1620, "primary": True},
        {"left": 0, "top": 137, "width": 2400, "height": 1350, "primary": False},
    ]
    assert geom["clock_index"] == 0


def test_overlay_geometry_picks_the_largest_when_no_screen_is_flagged():
    # macOS mss never sets is_primary: the biggest monitor carries the clock.
    geom = focuslock.overlay_geometry([
        {"left": 0, "top": 0, "width": 4480, "height": 1440},
        {"left": 0, "top": 0, "width": 1920, "height": 1080},
        {"left": 1920, "top": 0, "width": 2560, "height": 1440},
    ])

    assert geom["clock_index"] == 1
    assert geom["monitors"][1]["primary"] is True
    assert geom["monitors"][0]["primary"] is False


def test_overlay_geometry_keeps_negative_origins_and_middle_primaries():
    geom = focuslock.overlay_geometry([
        {"left": -1920, "top": 0, "width": 6400, "height": 1440},
        {"left": -1920, "top": 100, "width": 1920, "height": 1080},
        {"left": 0, "top": 0, "width": 2560, "height": 1440, "is_primary": True},
        {"left": 2560, "top": 0, "width": 1920, "height": 1080},
    ])

    assert geom["clock_index"] == 1
    assert geom["monitors"][0]["left"] == -1920
    assert (geom["monitors"][1]["left"], geom["monitors"][1]["top"]) == (0, 0)


def test_overlay_geometry_survives_a_single_unseparated_screen():
    geom = focuslock.overlay_geometry(
        [{"left": 0, "top": 0, "width": 1920, "height": 1080}])

    assert geom["width"] == 1920
    assert geom["monitors"] == [
        {"left": 0, "top": 0, "width": 1920, "height": 1080, "primary": True}]
    assert geom["clock_index"] == 0


def test_overlay_geometry_without_screens_is_none():
    assert focuslock.overlay_geometry([]) is None



# --- the break screen process: its numbers are the only thing worth testing here ---

def test_breakwin_counts_down_from_an_absolute_end():
    from moon_tracker import breakwin

    assert breakwin.countdown(1000.0, 700.0) == "05:00"
    assert breakwin.countdown(1000.0, 999.2) == "00:01"  # rounded up, never 00:00 early
    assert breakwin.countdown(1000.0, 1000.0) == "00:00"
    assert breakwin.countdown(1000.0, 1200.0) == "00:00"  # never negative


def test_breakwin_takes_one_rect_and_a_primary_flag():
    from moon_tracker import breakwin

    args = breakwin._parser().parse_args([
        "--until", "1000.0", "--left", "-1920", "--top", "0",
        "--width", "1920", "--height", "1080", "--primary",
    ])
    assert (args.left, args.top, args.width, args.height) == (-1920, 0, 1920, 1080)
    assert args.primary is True

    plain = breakwin._parser().parse_args(["--until", "1000.0"])
    assert plain.primary is False


def test_breakwin_hides_the_titlebar_only_off_linux():
    from types import SimpleNamespace

    from moon_tracker import breakwin

    for platform in ("win32", "darwin"):
        window = SimpleNamespace(title_bar_hidden=False)
        breakwin.apply_chrome(SimpleNamespace(window=window), platform)
        assert window.title_bar_hidden is True, platform

    window = SimpleNamespace(title_bar_hidden=False)
    breakwin.apply_chrome(SimpleNamespace(window=window), "linux")
    assert window.title_bar_hidden is False  # GTK ignores it; the X11 hint owns Linux

    breakwin.apply_chrome(SimpleNamespace(window=None), "win32")  # never raises


def test_breakwin_cleanup_kills_a_spawned_client():
    # The EOF/orphan path exits from a thread: it must take the client with it,
    # or the fullscreen window outlives the break screen that owned it.
    import os
    import subprocess
    import time

    from moon_tracker import breakwin

    child = subprocess.Popen(["sleep", "30"])
    try:
        breakwin._cleanup_client()
        for _ in range(50):
            if child.poll() is not None:
                break
            time.sleep(0.1)
        assert child.poll() is not None
    finally:
        if child.poll() is None:
            child.kill()
    assert os.getpid() not in (child.pid,)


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
    # A real config file, not a load() stub: mid-break flip tests rewrite it
    # the way a break screen does and expect the tracker to adopt the change.
    config.save(cfg)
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
    argvs = []

    def fake_popen(argv, **kw):
        argvs.append(list(argv))
        procs.append(FakeProc())
        return procs[-1]

    monkeypatch.setattr(ui, "_popen", fake_popen)
    monkeypatch.setattr(ui.focuslock, "overlay_geometry", lambda mons=None: {
        "left": 0, "top": 0, "width": 1920, "height": 1080,
        "monitors": [{"left": 0, "top": 0, "width": 1920, "height": 1080,
                      "primary": True}],
        "clock_index": 0,
    })

    captured = {}

    async def fake_ticker(closing, on_tick, sleep_fn=asyncio.sleep):
        captured["tick"] = on_tick

    monkeypatch.setattr(ui, "_run_ticker_until_closed", fake_ticker)
    page = FakePage()
    ui.main(page, data_dir=str(tmp_path / "data" / "moon-tracker"))
    return {"tick": captured["tick"], "pom": poms[0], "clock": clock,
            "procs": procs, "argvs": argvs, "home": page.added[0], "page": page}


DUAL = {
    "left": 0, "top": 0, "width": 4800, "height": 1080,
    "monitors": [
        {"left": 0, "top": 0, "width": 1920, "height": 1080, "primary": False},
        {"left": 1920, "top": 0, "width": 2880, "height": 1080, "primary": True},
    ],
    "clock_index": 1,
}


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


def test_a_second_break_spawns_after_the_first_expires_on_its_own(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    pom, clock, tick = app["pom"], app["clock"], app["tick"]

    pom.start_focus()
    clock.now += pom.focus_sec
    tick(1)
    assert len(app["procs"]) == 1
    assert pom.phase == pomodoro.SHORT_BREAK

    app["procs"][0].code = 0  # the screen reached its own countdown end
    clock.now += pom.short_break_sec
    tick(2)  # the break expires on its own: BREAK_DONE, phase idle
    assert pom.phase == pomodoro.IDLE

    pom.start_focus()  # a manual Launch: phase is idle, so nothing stops the screen
    clock.now += pom.focus_sec
    tick(3)

    assert pom.phase == pomodoro.SHORT_BREAK
    assert len(app["procs"]) == 2  # the next break gets its screen too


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


# --- one child per monitor: rects in argv, primary first, failures per screen ---

def test_every_monitor_gets_a_screen_and_only_the_primary_grabs(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    monkeypatch.setattr(ui.focuslock, "overlay_geometry", lambda mons=None: DUAL)
    pom, tick = app["pom"], app["tick"]

    pom.start_focus()
    app["clock"].now += pom.focus_sec
    tick(1)
    assert len(app["procs"]) == 1  # the primary child comes up first
    assert "--primary" in app["argvs"][0]
    assert "--left" in app["argvs"][0] and "1920" in app["argvs"][0]

    _ticks(app, 2)
    assert len(app["procs"]) == 2  # the secondary follows on the next ticks
    assert "--primary" not in app["argvs"][1]
    assert "0" in app["argvs"][1]  # its own left=0 rect


def test_a_secondary_that_keeps_dying_leaves_the_break_running(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    monkeypatch.setattr(ui.focuslock, "overlay_geometry", lambda mons=None: DUAL)
    pom = app["pom"]
    _start_a_break(app)
    _ticks(app, 2)
    assert len(app["procs"]) == 2

    for _ in range(4):  # secondary (procs[1] and its respawns) dies early every time
        app["procs"][-1].code = 4
        _ticks(app, 12)

    assert pom.phase == pomodoro.SHORT_BREAK  # the primary still covers its screen
    assert app["procs"][0].code is None       # primary child untouched


def test_the_primary_exhausting_its_retries_ends_the_break(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    monkeypatch.setattr(ui.focuslock, "overlay_geometry", lambda mons=None: DUAL)
    pom = app["pom"]
    _start_a_break(app)
    _ticks(app, 2)
    assert len(app["procs"]) == 2

    primary = app["procs"][0]  # spawned first: it is the primary (clock) child
    for _ in range(4):  # primary dies early through its whole backoff budget
        primary.code = 4
        before = len(app["procs"])
        _ticks(app, 12)
        if len(app["procs"]) > before:
            primary = app["procs"][-1]  # its respawn is the newest spawn

    assert pom.phase == pomodoro.IDLE


def test_end_break_on_a_secondary_ends_everything(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    monkeypatch.setattr(ui.focuslock, "overlay_geometry", lambda mons=None: DUAL)
    pom = app["pom"]
    _start_a_break(app)
    _ticks(app, 2)
    assert len(app["procs"]) == 2

    app["procs"][1].code = 3  # End break pressed on the secondary screen
    app["tick"](9)

    assert pom.phase == pomodoro.IDLE
    assert all(p.stdin.closed for p in app["procs"])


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


def test_breakwin_parser_takes_auto_focus_both_ways():
    from moon_tracker import breakwin

    on = breakwin._parser().parse_args(["--until", "1", "--auto-focus"])
    off = breakwin._parser().parse_args(["--until", "1", "--no-auto-focus"])
    plain = breakwin._parser().parse_args(["--until", "1"])

    assert on.auto_focus is True
    assert off.auto_focus is False
    assert plain.auto_focus is False


def test_breakwin_outcome_line_names_both_endings():
    from moon_tracker import breakwin

    assert breakwin.outcome_line(True) == "Break ends → focus starts on its own"
    assert breakwin.outcome_line(False) == "Break ends → waits for your Launch"


def test_breakwin_set_auto_focus_flips_only_that_key(tmp_path, monkeypatch):
    from moon_tracker import breakwin

    path = tmp_path / "config.toml"
    path.write_text("pomodoro_auto_focus = false\npomodoro_focus_sec = 1234\n")
    monkeypatch.setattr(config, "config_path", lambda: path)

    assert breakwin.set_auto_focus(True) is True

    cfg = config.load_strict()
    assert cfg["pomodoro_auto_focus"] is True
    assert cfg["pomodoro_focus_sec"] == 1234


def test_config_strict_load_never_invents_defaults(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("pomodoro_auto_focus = tru")  # a torn write, mid-line

    assert config.load_strict(path) is None
    assert config.stamp(path) is not None


def _walk_controls(control):
    import flet as ft

    yield control
    for attr in ("controls", "content", "items"):
        value = getattr(control, attr, None)
        if isinstance(value, (list, tuple)):
            for child in value:
                if isinstance(child, ft.Control):
                    yield from _walk_controls(child)
        elif isinstance(value, ft.Control):
            yield from _walk_controls(value)


def _auto_item(app):
    import flet as ft

    for control in _walk_controls(app["home"]):
        if (isinstance(control, ft.PopupMenuItem)
                and str(control.content).startswith("Auto-start focus")):
            return control
    raise AssertionError("no auto-start item in header menu")


def _flip_auto(on: bool) -> None:
    """A break screen flipping the switch: same write, same file."""
    from moon_tracker import breakwin

    assert breakwin.set_auto_focus(on) is True


def test_spawn_argv_carries_auto_focus_on(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path, pomodoro_auto_focus=True)
    _start_a_break(app)
    assert "--auto-focus" in app["argvs"][0]
    assert "--no-auto-focus" not in app["argvs"][0]


def test_spawn_argv_carries_auto_focus_off(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)  # auto-focus defaults off
    _start_a_break(app)
    assert "--no-auto-focus" in app["argvs"][0]


def test_a_mid_break_flip_on_starts_focus_at_natural_expiry(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    pom, clock, tick = app["pom"], app["clock"], app["tick"]
    _start_a_break(app)
    assert pom.phase == pomodoro.SHORT_BREAK

    _flip_auto(True)  # flipped on a break screen, mid-break
    clock.now += pom.remaining()
    tick(2)

    assert pom.phase == pomodoro.FOCUS


def test_a_mid_break_flip_off_parks_at_natural_expiry(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path, pomodoro_auto_focus=True)
    pom, clock, tick = app["pom"], app["clock"], app["tick"]
    _start_a_break(app)

    _flip_auto(False)
    clock.now += pom.remaining()
    tick(2)

    assert pom.phase == pomodoro.IDLE


def test_a_mid_break_flip_on_is_honored_by_end_break(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    pom, tick = app["pom"], app["tick"]
    _start_a_break(app)

    _flip_auto(True)
    app["procs"][0].code = 3  # End break pressed on the screen
    tick(2)

    assert pom.phase == pomodoro.FOCUS


def test_header_auto_toggle_persists_and_mirrors(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    item = _auto_item(app)

    assert item.content == "Auto-start focus off"
    assert item.visible

    item.on_click(None)
    assert item.content == "Auto-start focus on"
    assert config.load_strict()["pomodoro_auto_focus"] is True

    item.on_click(None)
    assert item.content == "Auto-start focus off"
    assert config.load_strict()["pomodoro_auto_focus"] is False


def test_header_auto_item_hides_with_the_clock(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path, pomodoro_clock=False)
    assert not _auto_item(app).visible
