"""Tray app: Start/Stop + collector/screenshot/uploader threads."""
from __future__ import annotations

import argparse
import os
import random
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import psutil

from . import brand, collect, config, idle, presence, shots, store, sync


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def start_background_threads(con, cfg: dict, state: dict, stop: threading.Event,
                             data_dir=None) -> list:
    """Collector + uploader daemon threads shared by tray and Flet frontends."""
    from pathlib import Path

    ddir = Path(data_dir) if data_dir is not None else config.data_dir()
    watcher = idle.IdleWatcher()

    def workers():
        last_shot = 0.0
        while not stop.wait(cfg.get("poll_interval_sec", 360)):
            if not state["running"]:
                continue
            is_idle = watcher.is_idle(cfg.get("idle_after_sec", 180))
            app, title = collect.poll()
            store.add_activity(con, state["sid"], _now(), app, title, int(is_idle))
            iv = cfg.get("screenshot_interval_sec", 900)
            if not is_idle and time.time() - last_shot >= iv + random.uniform(0, 120):
                p = shots.take(ddir)
                if p:
                    store.add_screenshot(con, state["sid"], _now(), str(p))
                last_shot = time.time()

    threads = [
        threading.Thread(target=workers, daemon=True),
        threading.Thread(target=sync.loop, args=(con, cfg, stop),
                         kwargs={"control": state.get("sync_control")}, daemon=True),
        threading.Thread(target=presence.loop, args=(con, state, stop), daemon=True),
    ]
    for t in threads:
        t.start()
    return threads


def _pending_total(con) -> int:
    try:
        c = store.pending_counts(con)
        return c.get("sessions", 0) + c.get("activities", 0) + c.get("screenshots", 0)
    except Exception:
        return -1


def _tray_title(con, stopped: bool = True, data_dir=None, paused: bool = False) -> str:
    """Tray title with pending count + last-sync status (reads ledger, no thread)."""
    suffix = brand.dev_suffix(data_dir)
    try:
        total = brand.pending_total(store.pending_counts(con))
        if paused:
            base = brand.tray_title(stopped, 0, False)
            return f"{base} \u00b7 {brand.paused_label(total)}{suffix}"
        last = store.last_sync(con)
        synced = bool(last and not last[6]) and total == 0
        return brand.tray_title(stopped, total, synced, suffix=suffix)
    except Exception:
        pass
    return brand.tray_title(stopped, 0, False, suffix=suffix)


def _new_tray_state() -> dict:
    """Tray-local mutable state (own SyncControl, shared with the sync loop)."""
    return {"running": False, "sid": None, "sync_control": sync.SyncControl()}


def _sync_menu_label(state: dict) -> str:
    """Dynamic tray menu text for the pause toggle."""
    try:
        control = state.get("sync_control")
        if control is not None and not control.is_enabled():
            return "Resume sync"
    except Exception:
        pass
    return "Pause sync"


def _close_flush(con, cfg: dict, timeout: float = 30, control=None) -> int:
    """Blocking close flush with console message. Returns remaining pending."""
    try:
        kept = sync.kept_while_paused(con, control)
        if kept is not None:
            print(f"Sync paused \u2014 {kept} items kept for next start")
            return kept
        total = _pending_total(con)
        if total > 0:
            print(f"Syncing… {total} items left (up to {int(timeout)}s)")
        remaining = sync.flush(con, cfg, timeout=timeout, reason="close")
        if remaining > 0:
            print(f"Sync incomplete: {remaining} items remain, will retry next start")
        elif remaining == 0:
            print("Sync complete")
        return remaining
    except Exception as e:
        print(f"Sync failed: {e}")
        return -1


def _icon(running: bool):
    """Moon-asset tray icon (gold ring when recording), legacy dot fallback."""
    try:
        from PIL import Image, ImageDraw

        p = brand.asset_path()
        if p.exists():
            img = Image.open(p).convert("RGBA").resize((64, 64))
            if running:
                d = ImageDraw.Draw(img)
                d.ellipse([2, 2, 62, 62], outline="#7DD3FC", width=4)
            return img
    except Exception:
        pass
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (64, 64), "green" if running else "grey")
    d = ImageDraw.Draw(img)
    d.ellipse([16, 16, 48, 48], fill="white" if running else "black")
    return img


SHOW_REQUEST_FILE = "show.request"


def request_show(ddir) -> None:
    """Ask the running instance to bring its window to the front.

    A second launch drops this file instead of starting; the running app's
    ticker consumes it. This is the way back when the window is hidden to a
    tray the desktop panel cannot display.
    """
    try:
        (Path(ddir) / SHOW_REQUEST_FILE).write_text("show\n")
    except OSError:
        pass


def consume_show_request(ddir) -> bool:
    """True once per request_show; the request is spent by consuming it."""
    try:
        (Path(ddir) / SHOW_REQUEST_FILE).unlink()
        return True
    except OSError:
        return False


def acquire_instance_lock(ddir) -> Path | None:
    """One live instance per data dir, via a pid file. None when one holds it."""
    path = Path(ddir) / "instance.pid"
    for _ in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                pid = int(path.read_text().strip())
            except (OSError, ValueError):
                pid = None
            if pid and pid != os.getpid() and psutil.pid_exists(pid):
                return None
            try:
                path.unlink()  # stale: its process is gone
            except OSError:
                return None
            continue
        with os.fdopen(fd, "w") as f:
            f.write(str(os.getpid()))
        consume_show_request(ddir)  # a stale request must not flash the window
        return path
    return None


def release_instance_lock(path: Path | None) -> None:
    try:
        if path is not None and path.read_text().strip() == str(os.getpid()):
            path.unlink()
    except OSError:
        pass


def start_tray(on_show) -> object | None:
    """Tray icon for the Flet app with one Show item. None when unavailable.

    Show only asks the UI tick to re-open the window, so no widget is ever
    touched from the tray thread. No Quit: managed recording has no tray exit.
    """
    try:
        import pystray

        icon = pystray.Icon(
            brand.DISPLAY_NAME, _icon(True), brand.DISPLAY_NAME,
            pystray.Menu(pystray.MenuItem("Show", lambda *a: on_show())),
        )
        threading.Thread(target=icon.run, daemon=True, name="moon-tray").start()
        return icon
    except Exception:
        return None


def run_tray(data_dir=None) -> None:
    import logging
    import signal

    import pystray

    # ponytail: pystray xorg _mainloop has bare `except:` that logs
    # KeyboardInterrupt from Xlib select() as "An error occurred in the
    # main loop". Silence that logger; we shut down cleanly below.
    logging.getLogger("pystray").setLevel(logging.CRITICAL)

    ddir = config.data_dir(data_dir)
    print(f"data dir: {ddir}")
    cfg = config.load()
    con = store.connect(ddir / "tracker.db")
    state = _new_tray_state()
    stop = threading.Event()
    start_background_threads(con, cfg, state, stop, ddir)

    def _paused() -> bool:
        try:
            return not state["sync_control"].is_enabled()
        except Exception:
            return False

    def start(icon, _):
        if not state["running"]:
            state["sid"] = store.start_session(con, _now())
            state["running"] = True
            icon.icon = _icon(True)
            icon.title = _tray_title(con, stopped=False, data_dir=ddir, paused=_paused())

    def stop_tracking(icon=None, _=None):
        if state["running"]:
            try:
                store.end_session(con, state["sid"], _now())
            except Exception:
                pass
            state["running"] = False
            if icon is not None:
                try:
                    icon.icon = _icon(False)
                    icon.title = _tray_title(con, stopped=True, data_dir=ddir, paused=_paused())
                except Exception:
                    pass

    def toggle_sync(icon=None, _=None):
        control = state["sync_control"]
        control.set_enabled(not control.is_enabled())
        if icon is not None:
            try:
                icon.title = _tray_title(con, stopped=not state["running"],
                                        data_dir=ddir, paused=_paused())
            except Exception:
                pass

    def on_quit(icon, _):
        stop_tracking(icon, _)
        stop.set()
        _close_flush(con, cfg, control=state["sync_control"])
        try:
            icon.stop()
        except Exception:
            pass

    menu = pystray.Menu(
        pystray.MenuItem("Launch", start),
        pystray.MenuItem("Land", stop_tracking),
        pystray.MenuItem(lambda icon: _sync_menu_label(state), toggle_sync),
        pystray.MenuItem("Quit", on_quit),
    )
    tray = pystray.Icon(brand.DISPLAY_NAME, _icon(False),
                        _tray_title(con, stopped=True, data_dir=ddir,
                                    paused=not state["sync_control"].is_enabled()), menu)

    def _quit(signum=None, frame=None):  # Ctrl+C / kill: break Xlib select, exit quietly
        stop_tracking()
        stop.set()
        _close_flush(con, cfg, control=state["sync_control"])
        try:
            tray.stop()
        except Exception:
            pass

    try:
        signal.signal(signal.SIGINT, _quit)
        signal.signal(signal.SIGTERM, _quit)
    except Exception:
        pass
    try:
        tray.run()
    except KeyboardInterrupt:
        pass  # backends that re-raise instead of swallowing
    finally:
        stop_tracking()
        stop.set()
        _close_flush(con, cfg, control=state["sync_control"])
        try:
            con.close()
        except Exception:
            pass


def main() -> None:
    ap = argparse.ArgumentParser(prog="moon-tracker")
    ap.add_argument("--once", action="store_true", help="print one poll and exit")
    ap.add_argument("--shot", action="store_true", help="take one screenshot and exit")
    ap.add_argument("--version", action="store_true", help="print version and exit")
    ap.add_argument("--data-dir", default=None,
                    help="isolated data dir for tracker.db + shots "
                         f"(or {config.DATA_DIR_ENV} env); default is the shared OS dir")
    a = ap.parse_args()
    if a.version:
        from . import version as _version

        print(_version.get_version())
        return
    ddir = config.data_dir(a.data_dir)
    print(f"data dir: {ddir}")
    if a.once:
        print(collect.poll())
    elif a.shot:
        print(shots.take(ddir))
    else:
        from . import ui

        lock = acquire_instance_lock(ddir)
        if lock is None:
            request_show(ddir)
            print(f"moon-tracker is already running on {ddir} (window brought to front)")
            return
        try:
            ui.run(ddir)
        finally:
            release_instance_lock(lock)


if __name__ == "__main__":
    main()
