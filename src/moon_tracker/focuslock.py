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
import signal
import sys
import time

ESC_HOLD_SEC = 3.0  # how long Esc must be held to end a locked break
ESC_REPEAT_GAP = 1.0  # a longer gap between key-downs means a new press, not a hold

_lock_state: dict = {"display": None, "hook": None, "thread": None, "active": False}


def esc_hold(state: dict, key: str | None, now: float) -> bool:
    """Fold a key-down into `state`; True once Esc has been held `ESC_HOLD_SEC`.

    Flet delivers key-down only (flet/controls/page.py:357), so a hold is a run of
    repeats: a gap longer than `ESC_REPEAT_GAP` starts a new press, which is what
    keeps a single tap from ending a break.
    """
    if not key or key.lower() not in ("escape", "esc"):
        state.update({"start": None, "last": None})
        return False
    last = state.get("last")
    if last is None or now - last > ESC_REPEAT_GAP:
        state["start"] = now
    state["last"] = now
    start = state.get("start")
    return start is not None and now - start >= ESC_HOLD_SEC



def monitors() -> list[dict]:
    """Every output's rect, `[0]` being the union of all of them (mss layout)."""
    try:
        import mss

        with mss.MSS() as sct:
            return [dict(m) for m in sct.monitors]
    except Exception:
        return []


def overlay_geometry(mons: list[dict] | None = None) -> dict | None:
    """Per-monitor rects for the break screens, plus the chosen clock monitor.

    One window per monitor (never a union-sized one: its first GL surface
    races the 1280x720 default and comes up black). The clock monitor is the
    one flagged primary, else the largest by area — macOS mss never flags
    one. Rects keep mss coordinates as-is, negative origins included.
    """
    mons = monitors() if mons is None else mons
    if not mons:
        return None
    physical = [m for m in mons[1:] if "width" in m and "height" in m]
    if not physical:
        physical = [mons[0]] if "width" in mons[0] and "height" in mons[0] else []
        if not physical:
            return None
    rects = [
        {
            "left": int(m.get("left", 0)),
            "top": int(m.get("top", 0)),
            "width": int(m["width"]),
            "height": int(m["height"]),
            "primary": bool(m.get("is_primary")),
        }
        for m in physical
    ]
    clock = next((i for i, r in enumerate(rects) if r["primary"]), None)
    if clock is None:
        clock = max(range(len(rects)), key=lambda i: rects[i]["width"] * rects[i]["height"])
    rects[clock]["primary"] = True
    virt = mons[0]
    return {
        "left": int(virt.get("left", 0)),
        "top": int(virt.get("top", 0)),
        "width": int(virt.get("width", 0)),
        "height": int(virt.get("height", 0)),
        "monitors": rects,
        "clock_index": clock,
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


def _descends_from(pid: int, root: int) -> bool:
    """Whether `pid` is `root` or a descendant of it, walked through /proc."""
    for _ in range(6):
        if pid == root:
            return True
        try:
            stat = open(f"/proc/{pid}/stat").read()
            pid = int(stat.rsplit(") ", 1)[1].split()[1])
        except Exception:
            return False
    return False


def _owned_windows(root_pid: int) -> list[tuple[int, int, bool]]:
    """[(window_id, owning_pid, viewable)] for every window owned under `root_pid`."""
    found: list[tuple[int, int, bool]] = []
    try:
        import Xlib.display
        from Xlib import X

        display = Xlib.display.Display()
    except Exception:
        return found
    try:
        atom = display.get_atom("_NET_WM_PID")
        queue, seen = list(display.screen().root.query_tree().children), 0
        while queue and seen < 400:
            seen += 1
            win = queue.pop(0)
            try:
                queue.extend(win.query_tree().children)
            except Exception:
                pass
            try:
                prop = win.get_full_property(atom, X.AnyPropertyType)
                pid = int(prop.value[0]) if prop else None
            except Exception:
                pid = None
            if pid is None or not _descends_from(pid, root_pid):
                continue
            try:
                viewable = win.get_attributes().map_state == X.IsViewable
            except Exception:
                viewable = False
            found.append((win.id, pid, viewable))
    except Exception:
        pass
    finally:
        try:
            display.close()
        except Exception:
            pass
    return found


def _scan_own() -> int | None:
    """Our own toplevel, once it is viewable.

    A window that is not viewable yet answers GrabKeyboard with GrabNotViewable, and
    the WM has not drawn it either: that is exactly how the first live runs lost the
    lock while the screen was already covering.
    """
    for win_id, _pid, viewable in _owned_windows(os.getpid()):
        if viewable:
            return win_id
    return None


def window_pid(window_id: int) -> int | None:
    """The client process that owns one window, from `_NET_WM_PID`."""
    try:
        import Xlib.display
        from Xlib import X

        display = Xlib.display.Display()
        try:
            win = display.create_resource_object("window", window_id)
            prop = win.get_full_property(display.get_atom("_NET_WM_PID"), X.AnyPropertyType)
            return int(prop.value[0]) if prop else None
        finally:
            display.close()
    except Exception:
        return None


def kill_windows_of(root_pid: int) -> list[int]:
    """SIGTERM the window clients spawned under `root_pid`; never pid 1, never us.

    Flet's client runs in its own session, so killing the break-screen process leaves
    the fullscreen window behind with nothing to close it. Its window is the only
    handle on that process, which is why this reads the pid back from X.
    """
    killed = []
    for pid in {pid for _wid, pid, _v in _owned_windows(root_pid)}:
        if pid <= 1 or pid == os.getpid():
            continue
        try:
            os.kill(pid, signal.SIGTERM)
            killed.append(pid)
        except Exception:
            pass
    return killed


def kill_descendants(root_pid: int) -> list[int]:
    """SIGTERM every descendant of `root_pid`; the cross-platform client kill.

    The Flet client is spawned under the break-screen process on every
    platform, so the process tree is the one handle that works off X11
    (where `kill_windows_of` reads the pid back from the window instead).
    """
    killed: list[int] = []
    try:
        import psutil

        children = psutil.Process(root_pid).children(recursive=True)
    except Exception:
        return killed
    for child in children:
        if child.pid <= 1 or child.pid == os.getpid():
            continue
        try:
            child.terminate()
            killed.append(child.pid)
        except Exception:
            pass
    return killed


def own_window(timeout: float = 6.0) -> int | None:
    """Our own window without trusting its title.

    Flet applies the page title late, so a title lookup races the map and lost: the
    first live runs found nothing and the screen stayed decorated and unlocked. The
    window's `_NET_WM_PID`, seen through our client's ancestry, is a stable key.
    """
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        found = _scan_own()
        if found is not None:
            return found
        time.sleep(0.1)
    return None


def available() -> bool:
    """Whether this session can actually take the keyboard.

    Wayland is excluded on purpose: a compositor hands out no global grab, and an
    XWayland grab would only silence X clients while native apps kept working, so
    claiming a lock there would be a lie.
    """
    if sys.platform.startswith("linux"):
        return bool(os.environ.get("DISPLAY")) and not os.environ.get("WAYLAND_DISPLAY")
    return False  # no verified grab outside X11; the screen then shows without a lock


def lock(window_id: int | None) -> bool:
    """Hold the keyboard on `window_id`; False when it cannot be had.

    The pointer is left free on purpose (`_lock_x11` explains why): a core pointer
    grab starves the screen's own End break button. The id comes from `own_window()`,
    never a title: the title lands late and a lookup by it lost the race.
    """
    release()
    if window_id is None or not available():
        return False
    try:
        return _lock_x11(window_id)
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

            display.ungrab_pointer(X.CurrentTime)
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


def _lock_x11(window_id: int) -> bool:
    """Hold the keyboard, on our own window, with events delivered to *this* connection.

    Two measured facts drive this shape:

    - a core grab starves GTK's XI2 input path, so the Flutter screen receives neither
      keys nor clicks while it holds: the escape hatch cannot live in the UI thread;
    - `owner_events=False` routes every key to the grabbing connection, which is where
      `watch_escape` reads it.

    The pointer is deliberately **not** grabbed: a core pointer grab starved the same
    path, and then the End break button could not be clicked at all. Covering the
    screen is what stops clicks; the grab is only for the keyboard.
    """
    import Xlib.display
    from Xlib import X

    display = Xlib.display.Display()
    try:
        win = display.create_resource_object("window", window_id)
        status = 1
        for _ in range(20):  # the WM may still be mapping it: retry for ~2 s
            status = win.grab_keyboard(False, X.GrabModeAsync, X.GrabModeAsync, X.CurrentTime)
            display.sync()
            if status == 0:
                break
            time.sleep(0.1)
        if status != 0:  # X.GrabSuccess
            display.close()
            return False
    except Exception:
        display.close()
        return False
    _lock_state.update({"display": display, "active": True})
    return True


def grab_display():
    """The connection holding the keyboard grab, for `watch_escape`."""
    return _lock_state.get("display")


def watch_escape(display, on_hold, keycode: int | None = None) -> None:
    """Call `on_hold` once Esc has been held `ESC_HOLD_SEC`, from the grab's stream.

    Runs on its own thread because the grabbing connection is the only place those
    key events arrive while the grab is active.
    """
    import threading

    from Xlib import X, XK

    if display is None:
        return
    code = keycode if keycode is not None else display.keysym_to_keycode(
        XK.string_to_keysym("Escape"))
    state: dict = {}

    def loop() -> None:
        while True:
            try:
                fired = False
                while display.pending_events():
                    event = display.next_event()
                    if event.type == X.KeyPress and getattr(event, "detail", None) == code:
                        fired = esc_hold(state, "Escape", time.monotonic())
                if fired:
                    on_hold()
                    return
                time.sleep(0.02)
            except Exception:
                return

    threading.Thread(target=loop, daemon=True, name="moon-esc").start()

