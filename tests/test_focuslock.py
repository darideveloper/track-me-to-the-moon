"""The keyboard lock's gates: X11 only, never a claim on Wayland, always releasable."""
import pytest

from moon_tracker import focuslock


@pytest.fixture(autouse=True)
def clean_lock():
    focuslock.release()
    yield
    focuslock.release()


def test_an_x11_display_can_take_the_keyboard(monkeypatch):
    monkeypatch.setattr(focuslock.sys, "platform", "linux")
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)

    assert focuslock.available() is True


def test_wayland_refuses_even_with_xwayland(monkeypatch):
    monkeypatch.setattr(focuslock.sys, "platform", "linux")
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")

    assert focuslock.available() is False


def test_a_headless_session_cannot_lock(monkeypatch):
    monkeypatch.setattr(focuslock.sys, "platform", "linux")
    monkeypatch.delenv("DISPLAY", raising=False)

    assert focuslock.available() is False


def test_a_bad_window_id_refuses_the_grab(monkeypatch):
    monkeypatch.setattr(focuslock.sys, "platform", "linux")
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)

    assert focuslock.lock(0) is False
    assert focuslock.lock(None) is False
    assert focuslock._lock_state["active"] is False


def test_release_is_safe_without_a_lock():
    focuslock.release()
    focuslock.release()

    assert focuslock._lock_state["active"] is False


def test_one_esc_tap_never_ends_a_break():
    state = {}

    assert focuslock.esc_hold(state, "Escape", 10.0) is False


def test_esc_held_three_seconds_ends_the_break():
    state = {}
    held = [focuslock.esc_hold(state, "Escape", 10.0 + i * 0.05) for i in range(61)]

    assert held[0] is False
    assert held.index(True) == 60  # exactly three seconds after the first key-down
    assert held[-1] is True


def test_a_pause_makes_the_next_press_a_new_hold():
    state = {}

    assert focuslock.esc_hold(state, "Escape", 10.0) is False
    # 2 s of silence: the next key-down is a fresh press, not a continuation
    assert focuslock.esc_hold(state, "Escape", 12.0) is False
    assert state["start"] == 12.0
    # holding for 2.9 s never fires...
    for i in range(1, 30):
        assert focuslock.esc_hold(state, "Escape", 12.0 + i * 0.1) is False
    # ...and the third second does
    assert focuslock.esc_hold(state, "Escape", 15.0) is True


def test_another_key_drops_the_hold():
    state = {}

    focuslock.esc_hold(state, "Escape", 10.0)
    assert focuslock.esc_hold(state, "a", 10.5) is False
    assert state["start"] is None


def test_a_window_owned_by_a_descendant_is_recognised():
    import os

    assert focuslock._descends_from(os.getpid(), os.getpid()) is True
    assert focuslock._descends_from(os.getpid(), os.getppid()) is True   # we descend
    assert focuslock._descends_from(os.getppid(), os.getpid()) is False  # not upwards


def test_kill_descendants_ends_spawned_children():
    import os
    import subprocess
    import time

    child = subprocess.Popen(["sleep", "30"])
    try:
        killed = focuslock.kill_descendants(os.getpid())
        assert child.pid in killed
        for _ in range(50):
            if child.poll() is not None:
                break
            time.sleep(0.1)
        assert child.poll() is not None
    finally:
        if child.poll() is None:
            child.kill()


def test_the_killer_never_targets_pid_one_or_ourselves():
    import os

    assert focuslock.kill_windows_of(os.getpid()) == []  # no display: nothing to kill
    assert focuslock.window_pid(0) is None
