"""Forced toasts: phase timers must notify more than once a day."""
from moon_tracker import notify


def test_force_skips_the_daily_throttle(monkeypatch):
    sent = []
    monkeypatch.setattr(
        notify, "_send_desktop", lambda title, msg: sent.append((title, msg)) or True
    )

    assert notify.send(None, "pomodoro", "Focus done", "Take a break", force=True)
    assert notify.send(None, "pomodoro", "Break over", "Start the next focus", force=True)

    assert len(sent) == 2
