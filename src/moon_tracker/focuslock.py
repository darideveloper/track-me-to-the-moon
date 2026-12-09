"""The break overlay's desktop geometry and its keyboard lock.

Three things were probed on X11 (Xfwm4) and are encoded here:

- `full_screen` covers one monitor only, so the span comes from the union rect.
- `title_bar_hidden` is ignored on GTK and `frameless` kills the Flutter view, so
  the WM is asked to drop the decorations (`_MOTIF_WM_HINTS`, honoured by Xfwm4):
  the client area then is the whole union rect, with no titlebar to shave off.
- pynput's `suppress=True` grabs the *root* window (keyboard/_xorg.py:590), which
  would starve our own End-break button. The grab therefore goes on our window.

Everything is best-effort: a grab that cannot be taken returns False and the caller
keeps the overlay without the lock. A dead process releases the grab by itself.
"""
from __future__ import annotations

import os
import sys

TITLE_BAR_H = 32  # measured on Xfwm4; the Windows frame differs and needs its own probe

_lock_state: dict = {"display": None, "hook": None, "thread": None, "active": False}


def monitors() -> list[dict]:
    """Every output's rect, `[0]` being the union of all of them (mss layout)."""
    try:
        import mss

        with mss.MSS() as sct:
            return [dict(m) for m in sct.monitors]
    except Exception:
        return []


def overlay_geometry(mons: list[dict] | None = None) -> dict | None:
    """Rect for one window over every monitor, plus the primary's slice of it.

    `primary_left` and `primary_width` drive the Row that places the break content
    on the primary: absolute `left` inside a Stack did not apply in the probe.
    """
    mons = monitors() if mons is None else mons
    if not mons:
        return None
    virt = mons[0]
    rest = mons[1:] or [virt]
    primary = next((m for m in rest if m.get("is_primary")), rest[0])
    left, top = virt.get("left", 0), virt.get("top", 0)
    return {
        "left": left,
        "top": top,
        "width": virt.get("width", 0),
        "height": virt.get("height", 0),
        "primary_left": primary.get("left", 0) - left,
        "primary_width": primary.get("width", 0),
    }


def undecorate(window_id: int, on: bool) -> None:
    """Drop or restore the WM decorations for one window (`_MOTIF_WM_HINTS`).

    Without this the titlebar eats 32 px of the coverage and the client can never
    start at y=0; with it, the frame extents are 0 and the union rect fits exactly.
    """
    try:
        import Xlib.display

        display = Xlib.display.Display()
        try:
            win = display.create_resource_object("window", window_id)
            atom = display.get_atom("_MOTIF_WM_HINTS")
            decorations = 0 if on else 1  # 0 = none, 1 = all
            win.change_property(atom, atom, 32, [2, 0, decorations, 0, 0])
            display.sync()
        finally:
            display.close()
    except Exception:
        pass


def frame_offsets(window_id: int) -> tuple[int, int]:
    """How far the client sits inside its WM frame — `(left, top)` in pixels.

    Flet positions the frame while pywinctl reports the client rect, so saving the
    client rect and restoring it verbatim would drop the window by one titlebar on
    every break. `_NET_FRAME_EXTENTS` is the WM's own answer: left, right, top, bottom.
    """
    try:
        import Xlib.display
        from Xlib import X

        display = Xlib.display.Display()
        try:
            win = display.create_resource_object("window", window_id)
            prop = win.get_full_property(display.get_atom("_NET_FRAME_EXTENTS"),
                                         X.AnyPropertyType)
            if prop and len(prop.value) >= 4:
                return int(prop.value[0]), int(prop.value[2])
        finally:
            display.close()
    except Exception:
        pass
    return 0, TITLE_BAR_H


def available() -> bool:
    """Whether this session can actually take the keyboard.

    Wayland is excluded on purpose: a compositor hands out no global grab, and an
    XWayland grab would only silence X clients while native apps kept working, so
    claiming a lock there would be a lie.
    """
    if sys.platform == "win32":
        return True
    if sys.platform.startswith("linux"):
        return bool(os.environ.get("DISPLAY")) and not os.environ.get("WAYLAND_DISPLAY")
    return False


def lock(window_title: str) -> bool:
    """Take the keyboard for `window_title`'s window; False when it cannot be had."""
    release()
    if not available():
        return False
    try:
        if sys.platform == "win32":
            return _lock_windows(window_title)
        return _lock_x11(window_title)
    except Exception:
        release()
        return False


def release() -> None:
    """Drop the grab. Safe to call at any time, twice, or after a failed lock."""
    display, hook = _lock_state.get("display"), _lock_state.get("hook")
    _lock_state.update({"display": None, "hook": None, "active": False})
    if display is not None:
        try:
            from Xlib import X

            display.ungrab_keyboard(X.CurrentTime)
            display.sync()
        except Exception:
            pass
        try:
            display.close()
        except Exception:
            pass
    if hook is not None:
        try:
            import ctypes

            ctypes.windll.user32.UnhookWindowsHookEx(hook)
        except Exception:
            pass


def _lock_x11(window_title: str) -> bool:
    """XGrabKeyboard on our own window: keys reach the break screen, nothing else."""
    import pywinctl
    import Xlib.display
    from Xlib import X

    wins = pywinctl.getWindowsWithTitle(window_title)
    if not wins:
        return False
    display = Xlib.display.Display()
    try:
        win = display.create_resource_object("window", wins[0].getHandle())
        status = win.grab_keyboard(True, X.GrabModeAsync, X.GrabModeAsync, X.CurrentTime)
        display.sync()
    except Exception:
        display.close()
        return False
    if status != 0:  # X.GrabSuccess
        display.close()
        return False
    _lock_state.update({"display": display, "active": True})
    return True


def _lock_windows(window_title: str) -> bool:  # pragma: no cover - needs win32
    """WH_KEYBOARD_LL that swallows a key only while our window is not foreground.

    ponytail: unverified on this host (X11). The guard is what makes it safe: the
    break screen keeps receiving its own keys, so End break and Esc keep working.
    """
    import ctypes
    import threading
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    hwnd = user32.FindWindowW(None, window_title)
    if not hwnd:
        return False

    hookproc = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_int, wintypes.WPARAM,
                                  wintypes.LPARAM)

    def proc(code, wparam, lparam):
        if code == 0 and user32.GetForegroundWindow() != hwnd:
            return 1  # swallow
        return user32.CallNextHookEx(None, code, wparam, lparam)

    callback = hookproc(proc)
    hook = user32.SetWindowsHookExW(13, callback, None, 0)  # WH_KEYBOARD_LL
    if not hook:
        return False
    _lock_state.update({"hook": hook, "callback": callback, "active": True})

    def pump() -> None:
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    thread = threading.Thread(target=pump, daemon=True, name="moon-keylock")
    thread.start()
    _lock_state["thread"] = thread
    return True
