"""OS toasts, throttled to once per calendar day per kind.

`desktop-notifier` lives in the optional `notifications` extra: with it, a phase
end or a sync failure reaches the desktop; without it the in-app snack is the
only cue and the reason is logged once, never raised into a timer tick.

Every call builds its own `DesktopNotifierSync`: that class wraps an event
loop, so one shared instance would be unsafe across the timer thread and the
sync worker, and toasts are rare enough that a fresh connection costs nothing.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from . import brand

log = logging.getLogger("moon_tracker.notify")

_missing_logged = False


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def should_notify(con, kind: str) -> bool:
    from . import store

    try:
        return store.get_setting(con, f"last_notify_{kind}") != _today()
    except Exception:
        return True


def mark_notified(con, kind: str) -> None:
    from . import store

    try:
        store.set_setting(con, f"last_notify_{kind}", _today())
    except Exception:
        pass


def _send_desktop(title: str, message: str) -> bool:
    """One toast; False when the extra is absent or the platform refuses it."""
    global _missing_logged
    try:
        from desktop_notifier import DesktopNotifierSync  # type: ignore
    except Exception as exc:
        if not _missing_logged:
            _missing_logged = True
            # WARNING, not INFO: the app configures no logging, so INFO would
            # be dropped and the reason for the missing toast never surface.
            log.warning("toasts off: install the notifications extra (%s)", exc)
        return False
    try:
        DesktopNotifierSync(app_name=brand.DISPLAY_NAME).send(title=title, message=message)
        return True
    except Exception as exc:
        log.warning("toast failed: %s", exc)
        return False


def send(con, kind: str, title: str, message: str, force: bool = False) -> bool:
    """Toast at most once/day per kind. `force` skips that for phase timers."""
    if not force:
        if not should_notify(con, kind):
            return False
        mark_notified(con, kind)
    try:
        _send_desktop(title, message)
    except Exception:
        pass
    return True
