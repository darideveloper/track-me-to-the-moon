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


def test_no_window_means_no_grab(monkeypatch):
    monkeypatch.setattr(focuslock.sys, "platform", "linux")
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setattr("pywinctl.getWindowsWithTitle", lambda title: [])

    assert focuslock.lock("Track Me to the Moon") is False
    assert focuslock._lock_state["active"] is False


def test_release_is_safe_without_a_lock():
    focuslock.release()
    focuslock.release()

    assert focuslock._lock_state["active"] is False
