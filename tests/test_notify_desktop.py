"""The toast path uses desktop-notifier only, and a failure never escapes."""
import sys
import types

from moon_tracker import brand, notify


class FakeNotifier:
    calls = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs

    def send(self, **kwargs):
        FakeNotifier.calls.append((self.kwargs, kwargs))


def _fake_module(cls):
    module = types.ModuleType("desktop_notifier")
    module.DesktopNotifierSync = cls
    return module


def test_missing_extra_is_false_and_never_raises(monkeypatch):
    monkeypatch.setitem(sys.modules, "desktop_notifier", None)

    assert notify._send_desktop("Title", "Body") is False


def test_toast_carries_the_app_name(monkeypatch):
    FakeNotifier.calls = []
    monkeypatch.setitem(sys.modules, "desktop_notifier", _fake_module(FakeNotifier))

    assert notify._send_desktop("Focus done", "Take a break") is True
    assert FakeNotifier.calls == [
        ({"app_name": brand.DISPLAY_NAME},
         {"title": "Focus done", "message": "Take a break"})
    ]


def test_a_failing_backend_is_false_not_an_exception(monkeypatch):
    class Boom:
        def __init__(self, **kwargs):
            raise RuntimeError("no dbus")

    monkeypatch.setitem(sys.modules, "desktop_notifier", _fake_module(Boom))

    assert notify._send_desktop("Title", "Body") is False
