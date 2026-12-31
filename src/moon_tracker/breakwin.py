"""The break screen: one disposable process per monitor for one break.

`ui.py` starts it when a break begins, with an absolute end time. It exits `0` when
the countdown reaches that time and `3` when someone ends the break early (`End
break` or three seconds of Esc). `4` means the Flet session itself ended before the
countdown did (the client died) — the parent retries it with backoff instead of
reading the death as a finished break. Nothing is restored on the way out: the process
dies and its window, its geometry and its input grab die with it, which is why the
tracker's own window can never be left oversized or moved.

It also watches stdin. The parent holds that pipe open for the whole break, so EOF
means the tracker is gone and this screen has no owner left.
"""
from __future__ import annotations

import argparse
import asyncio
import math
import os
import sys
import threading
import time

import flet as ft

from . import brand, config, focuslock

TITLE = "Track Me to the Moon — break"
EXIT_EXPIRED = 0
EXIT_USER = 3
EXIT_EARLY = 4


def phase_label(phase: str) -> str:
    """The one line above the countdown."""
    return "Long break" if phase == "long_break" else "Short break"


def remaining_sec(until: float, now: float) -> int:
    """Seconds left, rounded up like the tracker's own clock, never negative."""
    return int(max(0, math.ceil(until - now)))


def session_ended_early(until: float, now: float) -> bool:
    """True when the Flet session returned before the break's own end time."""
    return now < until


def countdown(until: float, now: float) -> str:
    left = remaining_sec(until, now)
    return f"{left // 60:02d}:{left % 60:02d}"


def next_line(focus_sec: int, index: int, every: int) -> str:
    """What comes after this break, in the same words the header uses."""
    minutes, seconds = divmod(max(0, int(focus_sec)), 60)
    return f"Next: focus {minutes:02d}:{seconds:02d} · focus {index} of {every}"


def outcome_line(auto_focus: bool) -> str:
    """How this break ends, in the words the switch controls."""
    return ("Break ends → focus starts on its own" if auto_focus
            else "Break ends → waits for your Launch")


def set_auto_focus(on: bool) -> bool:
    """Persist pomodoro_auto_focus from a break screen; False when not saved.

    The base is a strict load (retrying a torn read from a sibling screen's
    write), never defaults, so flipping the switch cannot clobber the rest
    of the config the tracker is running on.
    """
    cfg = None
    for _attempt in range(5):
        cfg = config.load_strict()
        if cfg is not None:
            break
        time.sleep(0.02)
    if cfg is None:
        return False
    new_cfg, changed = config.merge(cfg, {"pomodoro_auto_focus": bool(on)})
    if not changed:
        return True
    try:
        config.save(new_cfg)
    except Exception:
        return False
    return True


def _cleanup_client(handle=None) -> None:
    """Take the Flet client down with us, on every platform.

    Descendants first (the client is spawned under us everywhere); the X11
    window lookup is the fallback handle on Linux, a no-op elsewhere. Every
    exit path goes through here — the orphan watcher included — or the
    client's window outlives the break screen that owned it.
    """
    focuslock.release()
    if focuslock.kill_descendants(os.getpid()):
        return
    import signal

    pid = focuslock.window_pid(handle) if handle is not None else None
    if pid and pid > 1 and pid != os.getpid():
        try:
            os.kill(pid, signal.SIGTERM)
        except Exception:
            pass
    else:
        focuslock.kill_windows_of(os.getpid())


def _watch_parent() -> None:
    """EOF on stdin means the tracker is gone: drop the screen instead of orphaning it.

    A raw `os.read` on fd 0, never `sys.stdin`: a buffered read from a daemon thread
    takes the buffer lock, and Python aborts at shutdown with `_enter_buffered_busy`
    trying to finalise it (caught on a headless run).
    """
    try:
        os.read(0, 1)
    except Exception:
        pass
    finally:
        print("break screen: ending (tracker went away)", file=sys.stderr, flush=True)
        _cleanup_client()
        os._exit(EXIT_USER)


def apply_chrome(page, platform: str = sys.platform) -> None:
    """Borderless where Flet owns the switch; Linux keeps its X11 hint path.

    GTK ignores `title_bar_hidden` and `frameless` kills the Flutter view
    there (probed, ADR 0005), so Linux is left to `focuslock.undecorate`.
    """
    if page.window is None:
        return
    if platform in ("win32", "darwin"):
        page.window.title_bar_hidden = True


def run(until: float, phase: str, focus_sec: int, index: int, every: int,
        today: str, rect: dict, primary: bool = False,
        auto_focus: bool = False) -> None:
    def main(page: ft.Page) -> None:
        page.title = TITLE
        page.bgcolor = brand.NIGHT_SKY
        page.padding = 0

        # The auto-start switch: every screen shows it and writes the same
        # config key; watch() below adopts a sibling screen's flip within a
        # tick, and the tracker adopts it the same way (ui.reload_cfg_if_changed).
        auto_state = {"auto": bool(auto_focus), "stamp": config.stamp()}
        outcome = ft.Text(outcome_line(auto_focus), size=brand.fs(14),
                          color=brand.DARK_MUTED)
        # Label as plain text (a Switch label renders in the theme's dark
        # ink on this night-sky page and vanishes) and the switch alone on
        # its own centered row, so the knob sits on the screen's center axis
        # with every other line in the column.
        auto_label = ft.Text("Start the next focus automatically",
                             size=brand.fs(16), color=brand.MOON_WHITE,
                             text_align=ft.TextAlign.CENTER)
        auto_sw = ft.Switch(value=bool(auto_focus))
        auto_row = ft.Row([auto_sw], alignment=ft.MainAxisAlignment.CENTER,
                          vertical_alignment=ft.CrossAxisAlignment.CENTER,
                          spacing=0, tight=True)

        def on_auto_change(_e=None) -> None:
            on = bool(auto_sw.value)
            if set_auto_focus(on):
                auto_state.update({"auto": on, "stamp": config.stamp()})
                outcome.value = outcome_line(on)
            else:  # not saved: fall back to the value the config still holds
                auto_sw.value = auto_state["auto"]
                outcome.value = "Not saved — change it in Settings"
            try:
                page.update()
            except Exception:
                pass

        auto_sw.on_change = on_auto_change

        def watch_config() -> None:
            stamp = config.stamp()
            if stamp is None or stamp == auto_state["stamp"]:
                return
            fresh = config.load_strict()
            if fresh is None:  # mid-write by a sibling: retry next tick
                return
            auto_state["stamp"] = stamp
            on = bool(fresh.get("pomodoro_auto_focus", False))
            if on != auto_state["auto"]:
                auto_state["auto"] = on
                auto_sw.value = on
                outcome.value = outcome_line(on)

        clock = ft.Text(countdown(until, time.time()), size=brand.fs(200),
                        font_family="monospace", color=brand.ACCENT_SKY)
        body = ft.Container(
            expand=True, alignment=ft.Alignment.CENTER, bgcolor=brand.NIGHT_SKY,
            content=ft.Column(
                [ft.Text(brand.MOON_STOPPED, size=brand.fs(56), color=brand.MOON_WHITE),
                 ft.Text(phase_label(phase), size=brand.fs(24), color=brand.DARK_MUTED),
                 clock,
                 ft.Text(f"today {today}", size=brand.fs(20), color=brand.MOON_WHITE),
                 ft.Text(next_line(focus_sec, index, every), size=brand.fs(14),
                         color=brand.DARK_MUTED),
                 auto_label,
                 auto_row,
                 outcome,
                 ft.Container(height=brand.px(24)),
                 ft.FilledButton("End break",
                                  on_click=lambda _e: quit_screen(EXIT_USER, "End break button")),
                 ft.Text("Hold Esc 3 s to end the break", size=brand.fs(12),
                         color=brand.DARK_MUTED)],
                spacing=brand.px(10), tight=True,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER),
        )

        if not rect.get("width") or not rect.get("height"):
            print("break screen: ending (no screen rect to own)", file=sys.stderr, flush=True)
            os._exit(EXIT_USER)  # no screen to own
        # Undecorate BEFORE the resize, while the window is still at its start
        # size: changing the frame decorations after the resize makes the WM
        # reframe mid-resize and Flutter's frame wait times out ("Timed out
        # waiting for OpenGL frame") — bisected live, delay included. One
        # transition only: drop the decorations, then grow into the rect.
        deadline = time.time() + 3
        while time.time() < deadline:
            owned = focuslock._owned_windows(os.getpid())
            if owned:
                focuslock.undecorate(owned[0][0], True)
                time.sleep(0.3)  # the WM re-reads the hint before the resize lands
                break
            time.sleep(0.05)
        # Warm start, then grow: presenting the first frames at the client's
        # native size and only then resizing to the monitor rect avoids the
        # frame-size race ("Timed out waiting for OpenGL frame") that a cold
        # resize from 1280x720 loses ~1 time in 4 under load (probed). The
        # resize of a warm engine is routine; a cold one is not.
        if page.window is not None:
            page.window.always_on_top = True
            apply_chrome(page)
        page.add(body)
        if page.window is not None:
            page.window.focused = True
            page.update()
        time.sleep(1.0)
        if page.window is not None:
            page.window.resizable = False
            page.window.left = rect["left"]
            page.window.top = rect["top"]
            page.window.width = rect["width"]
            page.window.height = rect["height"]
            page.update()

        handle = focuslock.own_window()

        def quit_screen(code: int, reason: str = "") -> None:
            """Release the grab, then take the Flet client down with us.

            The client runs in its own session, so it does not die with this process:
            left alone its fullscreen window stays on screen with nothing behind it.
            Its window is the only handle we have on it.
            """
            if reason:
                print(f"break screen: ending ({reason})", file=sys.stderr, flush=True)
            _cleanup_client(handle)
            os._exit(code)

        if handle is None:
            print("break screen: own window not found — showing without the lock",
                  file=sys.stderr, flush=True)
        else:
            # GTK re-asserts its decorations on the resize, undoing the early
            # hint: repeat it on the warm, viewable window (frames are flowing
            # by now, so the reframe no longer races the first surface).
            focuslock.undecorate(handle, True)
            time.sleep(0.2)
            if primary:
                # One grab for the whole display server, owned by the primary
                # child's window; keys never reach Flutter, so Esc is read here.
                if focuslock.lock(handle):
                    focuslock.watch_escape(focuslock.grab_display(),
                                           lambda: quit_screen(EXIT_USER, "Esc hold 3 s"))
                else:
                    print("break screen: input lock unavailable on this display",
                          file=sys.stderr, flush=True)

        page.run_task(_tick, page, clock, until, quit_screen, watch_config)

    ft.run(main)


async def _tick(page: ft.Page, clock: ft.Text, until: float, quit_screen,
                watch=None) -> None:
    while True:
        if watch is not None:
            try:
                watch()
            except Exception:
                pass
        clock.value = countdown(until, time.time())
        try:
            page.update()
        except Exception:
            pass
        if remaining_sec(until, time.time()) <= 0:
            quit_screen(EXIT_EXPIRED, "countdown ended")
        await asyncio.sleep(0.25)


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="moon-tracker break screen")
    ap.add_argument("--until", type=float, required=True, help="epoch seconds to stop at")
    ap.add_argument("--phase", default="short_break")
    ap.add_argument("--focus-sec", type=int, default=1500)
    ap.add_argument("--index", type=int, default=1)
    ap.add_argument("--every", type=int, default=4)
    ap.add_argument("--today", default="00:00:00")
    ap.add_argument("--left", type=int, default=0)
    ap.add_argument("--top", type=int, default=0)
    ap.add_argument("--width", type=int, default=0)
    ap.add_argument("--height", type=int, default=0)
    ap.add_argument("--primary", action="store_true",
                    help="this monitor owns the keyboard grab (Linux)")
    ap.add_argument("--auto-focus", action=argparse.BooleanOptionalAction,
                    default=False,
                    help="start the next focus automatically after this break")
    return ap


def main_cli(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if not sys.stdin.isatty():
        threading.Thread(target=_watch_parent, daemon=True, name="moon-break-orphan").start()
    rect = {"left": args.left, "top": args.top,
            "width": args.width, "height": args.height}
    run(args.until, args.phase, args.focus_sec, args.index, args.every,
        args.today, rect, primary=args.primary, auto_focus=args.auto_focus)
    _cleanup_client()  # session ended on its own: the client must not outlive us
    if session_ended_early(args.until, time.time()):
        print("break screen: session ended early", file=sys.stderr, flush=True)
        return EXIT_EARLY
    return EXIT_EXPIRED


if __name__ == "__main__":
    sys.exit(main_cli())
