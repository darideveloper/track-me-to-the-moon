"""The break screen: one disposable process that owns every monitor for one break.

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

from . import brand, focuslock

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
        os._exit(EXIT_USER)


def run(until: float, phase: str, focus_sec: int, index: int, every: int,
        today: str) -> None:
    def main(page: ft.Page) -> None:
        page.title = TITLE
        page.bgcolor = brand.NIGHT_SKY
        page.padding = 0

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
                 ft.Container(height=brand.px(24)),
                 ft.FilledButton("End break", on_click=lambda _e: quit_screen(EXIT_USER)),
                 ft.Text("Hold Esc 3 s to end the break", size=brand.fs(12),
                         color=brand.DARK_MUTED)],
                spacing=brand.px(10), tight=True,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER),
        )

        geom = focuslock.overlay_geometry()
        if geom is None:
            os._exit(EXIT_USER)  # no screen to own
        # Geometry BEFORE the first add: a window that starts at 255x411 and jumps to
        # the union rect never gets a matching GL surface ("Timed out waiting for
        # OpenGL frame of size 5280x1620 (have 1280x720)"), and the page blocks before
        # it can undecorate or grab. The working probe set everything up front.
        if page.window is not None:
            page.window.resizable = False
            page.window.always_on_top = True
            page.window.left = geom["left"]
            page.window.top = geom["top"]
            page.window.width = geom["width"]
            page.window.height = geom["height"]
        spacer = max(0, int(geom.get("primary_left") or 0))
        page.add(ft.Row([ft.Container(width=spacer, bgcolor=brand.NIGHT_SKY), body],
                        spacing=0, expand=True))
        if page.window is not None:
            page.window.focused = True
            page.update()

        handle = focuslock.own_window()

        def quit_screen(code: int) -> None:
            """Release the grab, then take the Flet client down with us.

            The client runs in its own session, so it does not die with this process:
            left alone its fullscreen window stays on screen with nothing behind it.
            Its window is the only handle we have on it.
            """
            focuslock.release()
            import signal

            pid = focuslock.window_pid(handle) if handle is not None else None
            if pid and pid > 1 and pid != os.getpid():
                try:
                    os.kill(pid, signal.SIGTERM)
                except Exception:
                    pass
            else:
                focuslock.kill_windows_of(os.getpid())
            os._exit(code)

        if handle is None:
            print("break screen: own window not found — showing without the lock",
                  file=sys.stderr, flush=True)
        else:
            time.sleep(0.3)  # let the WM finish mapping it before we touch the frame
            focuslock.undecorate(handle, True)  # no titlebar shaving the coverage
            time.sleep(0.2)  # Xfwm4 re-reads the hint on the property change
            if focuslock.lock(handle):
                # Keys never reach Flutter once the keyboard is grabbed: read Esc here.
                focuslock.watch_escape(focuslock.grab_display(),
                                       lambda: quit_screen(EXIT_USER))
            else:
                print("break screen: input lock unavailable on this display",
                      file=sys.stderr, flush=True)

        page.run_task(_tick, page, clock, until, quit_screen)

    ft.run(main)


async def _tick(page: ft.Page, clock: ft.Text, until: float, quit_screen) -> None:
    while True:
        clock.value = countdown(until, time.time())
        try:
            page.update()
        except Exception:
            pass
        if remaining_sec(until, time.time()) <= 0:
            quit_screen(EXIT_EXPIRED)
        await asyncio.sleep(0.25)


def main_cli(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="moon-tracker break screen")
    ap.add_argument("--until", type=float, required=True, help="epoch seconds to stop at")
    ap.add_argument("--phase", default="short_break")
    ap.add_argument("--focus-sec", type=int, default=1500)
    ap.add_argument("--index", type=int, default=1)
    ap.add_argument("--every", type=int, default=4)
    ap.add_argument("--today", default="00:00:00")
    args = ap.parse_args(argv)
    if not sys.stdin.isatty():
        threading.Thread(target=_watch_parent, daemon=True, name="moon-break-orphan").start()
    run(args.until, args.phase, args.focus_sec, args.index, args.every, args.today)
    if session_ended_early(args.until, time.time()):
        print("break screen: session ended early", file=sys.stderr, flush=True)
        return EXIT_EARLY
    return EXIT_EXPIRED


if __name__ == "__main__":
    sys.exit(main_cli())
