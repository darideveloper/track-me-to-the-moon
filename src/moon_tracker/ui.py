"""Flet desktop UI: Track Me to the Moon — night-sky header, eclipse toggle, history."""
from __future__ import annotations

import asyncio
import logging
import math
import os
import sys
import threading
import time
import subprocess
import webbrowser
from datetime import datetime, timezone

import flet as ft

from . import ambient, brand, config, debuglog, desktop_entry, music, notify, pomodoro
from . import app, breakwin, focuslock, presence, sound, store, sync
from . import version as _version
from .app import _now, start_background_threads

log = logging.getLogger("moon_tracker.ui")

# One seam for the break screen process: tests stand in here, nothing else does.
_popen = subprocess.Popen


def version_footer_text() -> str:
    """Footer string for the tracker window (runtime version, `unknown` fallback)."""
    return _version.get_version()


def format_hms(total_seconds: int) -> str:
    total_seconds = max(0, int(total_seconds))
    h, rem = divmod(total_seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def format_mmss(total_seconds: int) -> str:
    """Countdown clock: minutes may pass 59 (a 90-minute focus), still MM:SS."""
    s = max(0, int(total_seconds))
    m, sec = divmod(s, 60)
    return f"{m:02d}:{sec:02d}"


def format_duration(total_seconds: float) -> str:
    s = max(0, int(total_seconds))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h:
        return f"{h}h {m}m"
    if m:
        return f"{m}m"
    return f"{sec}s"


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def format_session_row(started_at: str, ended_at: str | None) -> tuple[str, str]:
    """Return (title, subtitle) for a history row. Local times, open end as now."""
    now = datetime.now(timezone.utc)
    start = _parse(started_at)
    end = _parse(ended_at) if ended_at else now
    s_local = start.astimezone().strftime("%H:%M")
    e_local = end.astimezone().strftime("%H:%M") if ended_at else "now"
    day = start.astimezone().strftime("%Y-%m-%d")
    title = f"{s_local} → {e_local}"
    subtitle = f"{day} · {format_duration((end - start).total_seconds())}"
    return title, subtitle


async def _run_ticker_until_closed(closing: threading.Event, on_tick,
                                   sleep_fn=asyncio.sleep) -> None:
    """Run UI ticks until shutdown, never ticking after the close signal."""
    tick = 0
    while not closing.is_set():
        await sleep_fn(1)
        if closing.is_set():
            return
        tick += 1
        try:
            on_tick(tick)
        except Exception:
            # ponytail: one bad tick must never kill the only task that
            # refreshes the day total and the pomodoro; log and keep ticking.
            log.exception("ui tick failed")


def _begin_close(closing: threading.Event, lock: threading.Lock, lifecycle: dict) -> bool:
    """Mark shutdown once; return whether this caller owns the close sequence."""
    with lock:
        if lifecycle["close_started"]:
            return False
        lifecycle["close_started"] = True
    closing.set()
    return True


def _snack(page, message: str, icon=None) -> None:
    """Best-effort SnackBar (window may already be closing).

    `icon` opts into the phase-end look: brand colour, an icon, a close button
    and a longer stay. Everything else keeps the plain 4-second bar.
    """
    try:
        import flet as ft

        if icon is None:
            bar = ft.SnackBar(content=ft.Text(message))
        else:
            bar = ft.SnackBar(
                content=ft.Row([ft.Icon(icon, color=brand.ACCENT_SKY, size=brand.px(18)),
                                ft.Text(message)], spacing=brand.px(8), tight=True),
                bgcolor=brand.NIGHT_SKY,
                duration=6000,
                show_close_icon=True,
                behavior=ft.SnackBarBehavior.FLOATING,
                margin=brand.px(8),
            )
        page.snack_bar = bar
        page.snack_bar.open = True
        page.update()
    except Exception:
        pass


def _paint(page) -> None:
    """Page update that cannot kill a background task on a closing window."""
    try:
        page.update()
    except Exception:
        pass


PULSE_HOLD = 0.22  # seconds per tint; the whole flash lasts about 1.3 s
PULSE_TINT = "#1B3A4B"  # sky at low alpha, safe over the night-sky header
ROSTER_SCALE = 1.3  # the Team roster reads too small on a large monitor


async def pulse_pomodoro(page, line, label, moon, restore, sleep_fn=asyncio.sleep):
    """Tint the pomodoro line and cycle the moon, then re-render the phase.

    Colour and glyph only: no size, padding or layout property is touched, so
    the flex list never re-measures during the flash.
    """
    tint, color = line.bgcolor, label.color
    try:
        for glyph in brand.MOON_PULSE:
            line.bgcolor = PULSE_TINT
            label.color = brand.MOON_WHITE
            moon.value = glyph
            _paint(page)
            await sleep_fn(PULSE_HOLD)
            line.bgcolor = tint
            label.color = color
            _paint(page)
            await sleep_fn(PULSE_HOLD)
    finally:
        restore()


def clock_view(running: bool, phase: str, last_event: str | None = None,
               clock_on: bool = True) -> dict:
    """What the pill and the countdown line show for the current cycle state.

    One table for both handles, so a Land can never leave the line or the music
    behind: the pill, the caption, the status dot and the line all read this.
    """
    if phase == pomodoro.FOCUS:
        return {"kind": "focus", "knob": "right", "caption": brand.LAND_LABEL,
                "tooltip": brand.LAND_TOOLTIP, "status": "Recording", "tone": "focus"}
    if phase in (pomodoro.SHORT_BREAK, pomodoro.LONG_BREAK):
        return {"kind": "break", "knob": "right", "caption": "Tap to end break",
                "tooltip": "Click to end the break", "status": "On break", "tone": "break"}
    if clock_on and last_event == pomodoro.FOCUS_DONE:
        # auto-break off: the finished focus parks here until one tap starts the break
        return {"kind": "break_next", "knob": "left", "caption": "Tap for a break",
                "tooltip": "Click to start the break", "status": "Stopped", "tone": "idle"}
    if running:
        return {"kind": "tracking", "knob": "right", "caption": brand.LAND_LABEL,
                "tooltip": brand.LAND_TOOLTIP, "status": "Recording", "tone": "focus"}
    return {"kind": "idle", "knob": "left", "caption": brand.LAUNCH_LABEL,
            "tooltip": brand.LAUNCH_TOOLTIP, "status": "Stopped", "tone": "idle"}


def counters_swapped(phase: str) -> bool:
    """Hero shows the countdown only while a phase runs; idle keeps the day total."""
    return phase in (pomodoro.FOCUS, pomodoro.SHORT_BREAK, pomodoro.LONG_BREAK)


def phase_end_plan(event: str | None, ultra_focus: bool, clock_on: bool,
                   auto_break: bool = True, auto_focus: bool = False) -> dict:
    """What a phase end does by itself: the next phase, and whether it takes the screen.

    Both advances are settings now (`pomodoro_auto_break`, `pomodoro_auto_focus`); a
    phase that does not advance simply parks, waiting for a tap. The overlay follows
    the break, so it can only appear when the break itself starts by itself or by a tap.
    """
    idle = {"start_break": False, "start_focus": False, "overlay": False}
    if not clock_on or event is None:
        return idle
    if event == pomodoro.FOCUS_DONE:
        return {"start_break": bool(auto_break), "start_focus": False,
                "overlay": bool(auto_break and ultra_focus)}
    if event == pomodoro.BREAK_DONE:
        return {"start_break": False, "start_focus": bool(auto_focus), "overlay": False}
    return idle



def track_geometry() -> dict:
    """Scaled eclipse-toggle geometry; the knob always stays inside the track."""
    tw, th, pd = brand.px(280), brand.px(42), brand.px(3)
    kn = th - 2 * pd
    return {"track_w": tw, "track_h": th, "knob": kn, "pad": pd,
            "knob_left": pd, "knob_mid": (tw - kn) // 2, "knob_right": tw - kn - pd}


def pomodoro_fields_state(clock_on: bool) -> dict:
    """Settings gate: clock off hides the timings and greys the cue switches.

    The four duration fields are inert in that mode and their values are not
    validated on save, so they must not be on screen where an error could be
    shown next to a field the user cannot see.
    """
    return {
        "durations_visible": clock_on,
        "hint_visible": clock_on,
        "cues_disabled": not clock_on,
        "off_note_visible": not clock_on,
    }


def layout_metrics(pomodoro: bool = True) -> dict:
    """Vertical budget in current-scale px. Call after brand.set_scale().

    Heights are measured from the rendered window; `core` must equal the
    already-scaled sum, so it is never wrapped in px() a second time.
    `pomodoro` adds the countdown line and its gap, so hiding the clock
    returns the height budget the app had before the line existed.
    """
    return {
        "row": brand.px(66),     # one history row (title + subtitle, dense)
        "sync": brand.px(16),    # pending/sync line + gap
        "hint": brand.px(34),    # settings-incomplete warning + gap
        "footer": brand.px(30),  # version footer + gap
        "label": brand.px(50),   # divider + section label + gap
        "core": brand.px(232) + (brand.px(18) if pomodoro else 0),
    }


def default_height(m: dict) -> int:
    """Window height for a resting 3-row layout (no settings hint)."""
    return int(m["core"] + m["sync"] + m["footer"] + m["label"] + 3 * m["row"])


def min_window_height(metrics: dict | None = None) -> int:
    """Smallest allowed window: core plus one row, so the flex list always exists."""
    m = metrics or layout_metrics()
    return m["core"] + m["row"]


def blocks_visible(h: float, hint_needed: bool = False, metrics=None) -> dict:
    """Which blocks fit at window height `h` (whole rows only).

    Shrinking eats the decorations first (sync line, then hint, then footer),
    then the history label, then the rows themselves. Every condition keeps
    one whole row alive, so the last thing to go is the history, and the
    counter + switch core never moves.
    """
    m = metrics or layout_metrics()
    row = m["row"]
    avail = max(0.0, float(h) - m["core"])
    sync = avail >= m["sync"] + row
    avail -= m["sync"] if sync else 0
    hint = hint_needed and avail >= m["hint"] + row
    # The footer never reclaims the hint's space, or it reappears while shrinking.
    footer = (avail - (m["hint"] if hint_needed else 0)) >= m["footer"] + row
    avail -= m["hint"] if hint else 0
    avail -= m["footer"] if footer else 0
    label = avail >= m["label"] + row
    avail -= m["label"] if label else 0
    rows = max(0, min(10, int(avail // row)))
    return {"sync": sync, "hint": hint, "footer": footer,
            "history_header": label and rows > 0, "history": rows > 0,
            "rows": rows, "fill": avail - rows * row}


def main(page: ft.Page, data_dir=None) -> None:
    ddir = config.data_dir(data_dir)
    dev = not config.is_default_dir(ddir)
    label = config.short_label(ddir) if dev else ""
    cfg = config.load()
    # Stamp of the config file as loaded; break screens flipping
    # pomodoro_auto_focus write the same file, and reload_cfg_if_changed()
    # adopts their flip from a moved stamp (see the ultra-focus section).
    cfg_watch: dict = {"stamp": config.stamp()}
    brand.set_scale(cfg.get("ui_scale", brand.UI_SCALE))

    def clock_on() -> bool:
        """Whether the pomodoro cycle exists at all (settings, live-updatable)."""
        return bool(cfg.get("pomodoro_clock", True))

    def forced() -> bool:
        """Managed recording: the backend policy or the hidden local key."""
        return config.forced_record(cfg, store.policy_always_record(con))

    tray_state: dict = {"show": False, "icon": None}

    def ensure_tray(on: bool):
        """Start or stop the tray icon; None when no tray is available."""
        icon = tray_state["icon"]
        if on and icon is None:
            try:
                from . import app

                icon = app.start_tray(lambda: tray_state.update(show=True))
            except Exception:
                icon = None
            tray_state["icon"] = icon
        elif not on and icon is not None:
            try:
                icon.stop()
            except Exception:
                pass
            tray_state["icon"] = None
        return tray_state["icon"]

    def hide_to_tray() -> None:
        """Close hides the window - only when the tray can bring it back."""
        if page.window is None or ensure_tray(True) is None:
            return
        page.window.visible = False
        page.update()

    def on_window_event(e) -> None:
        """A forced window close hides to the tray instead of ending the run."""
        if getattr(e, "type", None) == ft.WindowEventType.CLOSE and forced():
            hide_to_tray()

    metrics = layout_metrics(clock_on())
    con = store.connect(ddir / "tracker.db")
    store.close_stale_sessions(con)  # orphans from a previous run must not count today
    state = {"running": False, "sid": None, "sync_control": sync.SyncControl()}
    pom = pomodoro.Pomodoro(
        focus_sec=cfg.get("pomodoro_focus_sec", pomodoro.DEFAULT_FOCUS_SEC),
        short_break_sec=cfg.get("pomodoro_short_break_sec", pomodoro.DEFAULT_SHORT_BREAK_SEC),
        long_break_sec=cfg.get("pomodoro_long_break_sec", pomodoro.DEFAULT_LONG_BREAK_SEC),
        long_break_every=cfg.get("pomodoro_long_break_every", pomodoro.DEFAULT_LONG_BREAK_EVERY),
    )
    tracks = music.resolve(cfg.get("music_dir", ""), brand.asset_path("music"))
    audio = sound.Audio(tracks=tracks, fallback=ddir / "ambient.wav")
    if cfg.get("music_enabled", False) and not tracks:
        threading.Thread(target=ambient.ensure, args=(ddir / "ambient.wav",),
                         daemon=True, name="moon-ambient").start()
    stop = threading.Event()
    closing = threading.Event()
    close_lock = threading.Lock()
    lifecycle = {"close_started": False}
    ticker_task = None
    start_background_threads(con, cfg, state, stop, ddir)

    page.title = brand.DISPLAY_NAME + (f" [🧪 {label}]" if dev else "")
    page.theme, page.dark_theme = brand.page_themes()
    page.theme_mode = ft.ThemeMode.SYSTEM
    page.padding = brand.px(10)
    if page.window is not None:
        page.window.width = brand.px(340)
        page.window.height = default_height(metrics)
        page.window.resizable = True
        page.window.min_height = min_window_height(metrics)  # no dead band: one row stays
        try:
            page.window.icon = str(brand.asset_path(desktop_entry.platform_icon_name()))
        except Exception:
            pass  # ponytail: icon is decoration, never break startup
        page.window.on_event = on_window_event

    # --- Quiet sheet: the clock is the hero; chrome lives in one menu ---
    header_moon = ft.Text(brand.MOON_STOPPED, size=brand.fs(18), color=brand.MOON_WHITE,
                          text_align=ft.TextAlign.CENTER)
    timer_label = ft.Text(format_hms(store.worked_seconds_today(con)),
                          size=brand.fs(38), weight=ft.FontWeight.BOLD,
                          color=brand.MOON_WHITE, font_family="monospace",
                          text_align=ft.TextAlign.LEFT,
                          tooltip="Total tracked today")
    today_label = ft.Text("today", size=brand.fs(14), color=brand.DARK_MUTED,
                          text_align=ft.TextAlign.LEFT)
    pom_label = ft.Text("", size=brand.fs(15), font_family="monospace",
                        color=brand.DARK_MUTED, text_align=ft.TextAlign.RIGHT,
                        tooltip="Click to start or stop the pomodoro")
    pomodoro_line = ft.Container(
        content=pom_label,
        padding=ft.Padding.symmetric(horizontal=brand.px(6), vertical=brand.px(1)),
        border_radius=brand.px(6),
        visible=clock_on(),
        animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT),
    )
    status_dot = ft.Container(width=brand.px(7), height=brand.px(7),
                              border_radius=brand.px(4), bgcolor=ft.Colors.GREY)
    status_text = ft.Text("Stopped", color=brand.DARK_MUTED, size=brand.fs(14))
    sync_text = ft.Text("", size=brand.fs(14), color=brand.DARK_MUTED,
                        text_align=ft.TextAlign.RIGHT)
    rule = ft.Container(height=1, bgcolor=brand.NIGHT_STAR,
                        animate=ft.Animation(250, ft.AnimationCurve.EASE_OUT))

    gear_item = ft.PopupMenuItem(content="Settings", icon=ft.Icons.SETTINGS)
    debug_item = ft.PopupMenuItem(content="Debug", icon=ft.Icons.BUG_REPORT)
    team_item = ft.PopupMenuItem(content="Team", icon=ft.Icons.GROUPS)
    sync_item = ft.PopupMenuItem(content="Sync on", icon=ft.Icons.SYNC)
    lock_item = ft.PopupMenuItem(content="Ultra focus", icon=ft.Icons.LOCK_OPEN,
                                 tooltip="Ultra focus: block the screen on breaks")
    auto_item = ft.PopupMenuItem(content="Auto-start focus off",
                                 icon=ft.Icons.PLAY_ARROW,
                                 tooltip="Start the next focus automatically after a break")
    theme_item = ft.PopupMenuItem(content="Light / dark", icon=ft.Icons.DARK_MODE)
    menu_btn = ft.PopupMenuButton(
        icon=ft.Icons.MORE_HORIZ, icon_color=brand.DARK_MUTED,
        icon_size=brand.px(20), tooltip="Settings, debug, team, sync, theme",
        padding=brand.px(2), menu_position=ft.PopupMenuPosition.UNDER,
        items=[gear_item, debug_item, team_item, sync_item, lock_item, auto_item,
               theme_item],
    )
    hero_row = ft.Row([timer_label, header_moon], spacing=brand.px(8),
                      vertical_alignment=ft.CrossAxisAlignment.END)
    today_row = ft.Row([], spacing=brand.px(5),
                       vertical_alignment=ft.CrossAxisAlignment.END)
    sub_row = ft.Row([today_label, pomodoro_line],
                     alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                     vertical_alignment=ft.CrossAxisAlignment.END)
    header = ft.Container(
        bgcolor=brand.NIGHT_SKY,
        padding=ft.Padding.symmetric(horizontal=brand.px(12), vertical=brand.px(10)),
        content=ft.Column([
            ft.Row(
                [ft.Text("Track Me…", size=brand.fs(14), color=brand.DARK_MUTED),
                 ft.Row([sync_text, menu_btn], spacing=brand.px(4),
                        vertical_alignment=ft.CrossAxisAlignment.CENTER)],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER),
            hero_row,
            sub_row,
            rule,
            ft.Row([status_dot, status_text], spacing=brand.px(5),
                   vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ], spacing=brand.px(4), horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
    )

    # --- Eclipse toggle (C): sliding moon knob on a pill track ---
    geo = track_geometry()
    knob_label = ft.Text(brand.MOON_STOPPED, size=brand.fs(22), color=brand.MOON_WHITE,
                          text_align=ft.TextAlign.CENTER)
    knob = ft.Container(width=geo["knob"], height=geo["knob"], left=geo["knob_left"],
                        top=geo["pad"], shape=ft.BoxShape.CIRCLE, bgcolor=ft.Colors.GREY_700,
                        alignment=ft.Alignment.CENTER, content=knob_label,
                        animate_position=300, ignore_interactions=True)
    toggle_caption = ft.Text(brand.LAUNCH_LABEL, size=brand.fs(11),
                             tooltip=brand.LAUNCH_TOOLTIP,
                             text_align=ft.TextAlign.CENTER)
    caption_box = ft.Container(alignment=ft.Alignment.CENTER, content=toggle_caption,
                               ignore_interactions=True)
    track = ft.Container(width=geo["track_w"], height=geo["track_h"],
                         border_radius=brand.px(24),
                         border=ft.Border.all(1, ft.Colors.OUTLINE),
                         content=ft.Stack([caption_box, knob]))

    settings_hint = ft.Text("Settings incomplete — open ⋯ to finish setup.",
                            size=brand.fs(12), visible=False, color=ft.Colors.AMBER)
    history_label = ft.Text("Last tracked times", size=brand.fs(14))
    history_divider = ft.Divider()
    history = ft.ListView(expand=True, spacing=brand.px(4))
    footer_text = version_footer_text() + (f" · {ddir}" if dev else "")
    version_footer = ft.Text(footer_text, size=brand.fs(10),
                             color=brand.DARK_MUTED,
                             text_align=ft.TextAlign.CENTER)

    # Height-driven layout state: what the app wants vs what the window allows.
    layout_state = {"hint": True, "hint_needed": False}

    def current_settings() -> dict:
        return store.get_settings_dict(con)

    def set_hint(needed: bool) -> None:
        """Show the warning only if it is needed AND the height leaves room."""
        layout_state["hint_needed"] = bool(needed)
        settings_hint.visible = bool(needed) and layout_state["hint"]

    def refresh_hint() -> None:
        set_hint(bool(store.validate_settings(current_settings())))

    def refresh_sync_status() -> None:
        """Pending / failure only: silence is the healthy state."""
        try:
            total = brand.pending_total(store.pending_counts(con))
            if not state["sync_control"].is_enabled():
                sync_text.value = f"paused · {total} pending" if total else "paused"
                sync_text.color = brand.DARK_MUTED
                sync_text.tooltip = None
                return
            last = store.last_sync(con)
            err = last[6] if last else None
            st = brand.sync_state(total, err)
            if st == "pending":
                sync_text.value = f"{total} pending"
                sync_text.color = brand.DARK_MUTED
                sync_text.tooltip = None
            elif st == "failed":
                sync_text.value = "sync failed"
                sync_text.color = ft.Colors.AMBER
                sync_text.tooltip = (err or "")[:120]
            else:
                sync_text.value = ""
                sync_text.color = brand.DARK_MUTED
                sync_text.tooltip = None
        except Exception:
            sync_text.value = ""

    placed = {"swapped": False}

    def place_counters(swapped: bool) -> None:
        """Hero slot for the countdown or the day total; restyle both for their slot.

        `pomodoro_line` keeps its container (padding/radius dropped as hero), so
        the phase-end flash still has a surface to tint.
        """
        if placed["swapped"] == swapped:
            return
        placed["swapped"] = swapped
        if swapped:
            hero_row.controls = [pomodoro_line, header_moon]
            today_row.controls = [today_label, timer_label]
            sub_row.controls = [today_row]
            sub_row.alignment = ft.MainAxisAlignment.END
            pom_label.size = brand.fs(38)
            pom_label.weight = ft.FontWeight.BOLD
            pom_label.text_align = ft.TextAlign.LEFT
            pomodoro_line.padding = ft.Padding.symmetric(
                horizontal=brand.px(0), vertical=brand.px(0))
            pomodoro_line.border_radius = brand.px(0)
            timer_label.size = brand.fs(15)
            timer_label.weight = None
            timer_label.text_align = ft.TextAlign.RIGHT
            timer_label.color = brand.DARK_MUTED
            today_label.text_align = ft.TextAlign.RIGHT
        else:
            hero_row.controls = [timer_label, header_moon]
            sub_row.controls = [today_label, pomodoro_line]
            sub_row.alignment = ft.MainAxisAlignment.SPACE_BETWEEN
            timer_label.size = brand.fs(38)
            timer_label.weight = ft.FontWeight.BOLD
            timer_label.text_align = ft.TextAlign.LEFT
            timer_label.color = brand.MOON_WHITE
            pom_label.size = brand.fs(15)
            pom_label.weight = None
            pom_label.text_align = ft.TextAlign.RIGHT
            pomodoro_line.padding = ft.Padding.symmetric(
                horizontal=brand.px(6), vertical=brand.px(1))
            pomodoro_line.border_radius = brand.px(6)
            today_label.text_align = ft.TextAlign.LEFT

    def refresh_clock() -> None:
        """Single render for the cycle: header, pill, line and music."""
        view = clock_view(state["running"], pom.phase, pom.last_event, clock_on())
        kind = view["kind"]
        place_counters(counters_swapped(pom.phase))
        header_moon.value = brand.header_moon(state["running"])
        knob_label.value = brand.header_moon(state["running"])
        flipped = ft.Rotate(math.pi) if kind == "break" else None
        header_moon.rotate = flipped
        knob_label.rotate = flipped
        knob.left = {"left": geo["knob_left"], "middle": geo["knob_mid"],
                     "right": geo["knob_right"]}[view["knob"]]
        tone = {"focus": brand.ACCENT_SKY, "break": ft.Colors.AMBER,
                "idle": ft.Colors.GREY_700}[view["tone"]]
        knob.bgcolor = tone
        status_dot.bgcolor = tone
        status_text.value = ("Stopped" if view["tone"] == "idle" else view["status"])
        rule.bgcolor = {"focus": brand.ACCENT_SKY, "break": ft.Colors.AMBER}.get(
            view["tone"], brand.NIGHT_STAR)
        if forced():
            status_dot.bgcolor = brand.ACCENT_SKY
            status_text.value = "Bg Recording"
        toggle_caption.value = view["caption"]
        toggle_caption.tooltip = view["tooltip"]
        if kind == "focus":
            pom_label.value = f"Focus {format_mmss(pom.remaining())}"
            pom_label.color = brand.ACCENT_SKY
        elif kind == "break":
            pom_label.value = f"Break {format_mmss(pom.remaining())}"
            pom_label.color = brand.ACCENT_SKY
        elif kind == "break_next":
            pom_label.value = f"▸ Break {format_mmss(pom.next_break_sec())}"
            pom_label.color = brand.DARK_MUTED
        else:
            pom_label.value = f"▸ Focus {format_mmss(pom.focus_sec)}"
            pom_label.color = brand.DARK_MUTED
        audio.level(music_level())
        refresh_lock()
        try:
            page.update()
        except Exception:
            pass

    def refresh_sync_control() -> None:
        enabled = state["sync_control"].is_enabled()
        sync_item.content = "Sync on" if enabled else "Sync paused"
        sync_item.icon = ft.Icons.SYNC if enabled else ft.Icons.SYNC_DISABLED

    def on_toggle_sync(_=None) -> None:
        if forced():
            _snack(page, "Sync is managed by your team.")
            return
        control = state["sync_control"]
        control.set_enabled(not control.is_enabled())
        refresh_sync_control()
        refresh_sync_status()
        try:
            page.update()
        except Exception:
            pass

    base_field = ft.TextField(label="API base URL", hint_text="https://api.example.com",
                              dense=True)
    user_field = ft.TextField(label="Employee ID", dense=True)
    team_name_field = ft.TextField(label="Display name", hint_text="Ana", dense=True)
    meet_field = ft.TextField(label="Meet link (blank = a fresh Jitsi room)", dense=True)
    token_field = ft.TextField(label="API token", password=True,
                               can_reveal_password=False, dense=True)
    _SCALE_KEYS = ("70", "75", "80", "85", "90", "100")
    scale_dd = ft.Dropdown(dense=True, text_size=brand.fs(14), label="UI scale",
                           options=[ft.DropdownOption(key=k, text=f"{k}%")
                                    for k in _SCALE_KEYS])
    scale_hint = ft.Text("Applies after restart", size=brand.fs(11),
                         color=brand.DARK_MUTED)
    clock_sw = ft.Switch(label="Pomodoro clock", value=clock_on())
    focus_field = ft.TextField(label="Focus (min)", dense=True)
    short_field = ft.TextField(label="Short break (min)", dense=True)
    long_field = ft.TextField(label="Long break (min)", dense=True)
    every_field = ft.TextField(label="Long break every (focuses)", dense=True)
    sound_sw = ft.Switch(label="Sound at phase end", value=bool(cfg.get("pomodoro_sound", True)))
    flash_sw = ft.Switch(label="Flash the timer", value=bool(cfg.get("pomodoro_flash", True)))
    ultra_sw = ft.Switch(label="Ultra focus — block the screen on breaks",
                         value=bool(cfg.get("pomodoro_ultra_focus", False)))
    auto_break_sw = ft.Switch(label="Start breaks automatically",
                              value=bool(cfg.get("pomodoro_auto_break", True)))
    auto_focus_sw = ft.Switch(label="Start the next focus automatically",
                              value=bool(cfg.get("pomodoro_auto_focus", False)))
    music_sw = ft.Switch(label="Background music", value=bool(cfg.get("music_enabled", False)))
    music_slider = ft.Slider(min=0, max=100, divisions=20, label="{value}%",
                             value=round(float(cfg.get("music_volume", 0.25)) * 100))
    music_field = ft.TextField(label="Music folder (blank = bundled tracks)", dense=True)
    pomodoro_hint = ft.Text("Durations apply from the next phase · the rest is immediate",
                            size=brand.fs(11), color=brand.DARK_MUTED)
    off_note = ft.Text("Clock off — durations and cues are inactive",
                       size=brand.fs(11), color=brand.DARK_MUTED, visible=False)
    durations_box = (focus_field, short_field, long_field, every_field)
    cues_box = (sound_sw, flash_sw, ultra_sw, auto_break_sw, auto_focus_sw)
    token_change_btn = ft.OutlinedButton("Change")
    save_btn = ft.FilledButton("Save")
    back_btn = ft.TextButton("‹ Back")
    settings_msg = ft.Text("", size=brand.fs(12))
    token_state = {"editing": True}

    def refresh_auto_item() -> None:
        """Auto-start header item: mirrors the setting, clock on only."""
        auto_item.content = ("Auto-start focus on" if auto_focus()
                             else "Auto-start focus off")
        auto_item.visible = clock_on()

    def refresh_lock() -> None:
        """Ultra focus: present only while the clock is on."""
        on = ultra_focus()
        lock_item.icon = ft.Icons.LOCK if on else ft.Icons.LOCK_OPEN
        lock_item.visible = clock_on()
        refresh_auto_item()

    def on_toggle_ultra(_=None) -> None:
        """Flip Ultra focus from the header; the settings screen needs no Save."""
        new_cfg, changed = config.merge(cfg, {"pomodoro_ultra_focus": not ultra_focus()})
        if changed:
            try:
                config.save(new_cfg)
                cfg.clear()
                cfg.update(new_cfg)  # worker threads hold this dict; mutate in place
            except Exception:
                _snack(page, "Not saved (config write failed).")
                return
        ultra_sw.value = ultra_focus()
        auto_break_sw.value = auto_break()
        auto_focus_sw.value = auto_focus()
        refresh_lock()
        try:
            page.update()
        except Exception:
            pass

    lock_item.on_click = on_toggle_ultra

    def on_toggle_auto(_=None) -> None:
        """Flip auto-start from the header; the settings screen needs no Save."""
        new_cfg, changed = config.merge(cfg, {"pomodoro_auto_focus": not auto_focus()})
        if changed:
            try:
                config.save(new_cfg)
                cfg.clear()
                cfg.update(new_cfg)  # worker threads hold this dict; mutate in place
                cfg_watch["stamp"] = config.stamp()  # our own write is not news
            except Exception:
                _snack(page, "Not saved (config write failed).")
                return
        ultra_sw.value = ultra_focus()
        auto_break_sw.value = auto_break()
        auto_focus_sw.value = auto_focus()
        refresh_auto_item()
        try:
            page.update()
        except Exception:
            pass

    auto_item.on_click = on_toggle_auto

    def scale_pct() -> str:
        """Stored scale as a dropdown key, snapped to the nearest preset."""
        try:
            raw = int(round(float(cfg.get("ui_scale", brand.UI_SCALE)) * 100))
        except (TypeError, ValueError):
            raw = round(brand.UI_SCALE * 100)
        return min(_SCALE_KEYS, key=lambda k: abs(int(k) - raw))

    def apply_pomodoro_gate() -> None:
        """Match the form to the gate: hidden timings, greyed cues, one note."""
        state = pomodoro_fields_state(bool(clock_sw.value))
        for field in durations_box:
            field.visible = state["durations_visible"]
        for cue in cues_box:
            cue.disabled = state["cues_disabled"]
        pomodoro_hint.visible = state["hint_visible"]
        off_note.visible = state["off_note_visible"]

    def refresh_settings() -> None:
        s = current_settings()
        base_field.value = s["api_base"]
        base_field.error_text = None
        user_field.value = s["user_id"]
        user_field.error_text = None
        team_name_field.value = s["display_name"]
        team_name_field.error_text = None
        meet_field.value = s["meet_url"]
        meet_field.error_text = None
        token_field.error_text = None
        scale_dd.value = scale_pct()
        focus_field.value = str(pom.focus_sec // 60)
        short_field.value = str(pom.short_break_sec // 60)
        long_field.value = str(pom.long_break_sec // 60)
        every_field.value = str(pom.long_break_every)
        clock_sw.value = clock_on()
        apply_pomodoro_gate()
        sound_sw.value = bool(cfg.get("pomodoro_sound", True))
        flash_sw.value = bool(cfg.get("pomodoro_flash", True))
        ultra_sw.value = ultra_focus()
        auto_break_sw.value = auto_break()
        auto_focus_sw.value = auto_focus()
        refresh_auto_item()
        music_sw.value = bool(cfg.get("music_enabled", False))
        music_slider.value = round(float(cfg.get("music_volume", 0.25)) * 100)
        music_field.value = str(cfg.get("music_dir") or "")
        for field in (focus_field, short_field, long_field, every_field):
            field.error_text = None
        if s["api_token"]:
            token_state["editing"] = False
            token_field.value = "•" * 8
            token_field.disabled = True
            token_change_btn.visible = True
        else:
            token_state["editing"] = True
            token_field.value = ""
            token_field.disabled = False
            token_change_btn.visible = False
        if forced():
            base_field.disabled = user_field.disabled = token_field.disabled = True
            token_change_btn.visible = False
        else:
            base_field.disabled = user_field.disabled = False
        settings_msg.value = ""

    forced_state: dict = {"on": None}

    def refresh_forced() -> None:
        """Apply a policy change live: locks, auto-start, status line."""
        on = forced()
        if on == forced_state["on"]:
            return
        forced_state["on"] = on
        sync_item.visible = not on
        if page.window is not None:
            # The native close is only intercepted where the tray can return:
            # pystray needs the main thread on macOS, which Flet holds.
            page.window.prevent_close = on and sys.platform != "darwin"
            if not on and not page.window.visible:
                page.window.visible = True
        ensure_tray(on)
        if not dev:
            desktop_entry.ensure_autostart(on=on)
        refresh_settings()
        if on and not state["running"]:
            on_start()  # a policy that turns on mid-run starts recording too
        refresh_clock()

    def show(view) -> None:
        """Exactly one view visible, so a new screen can never leave two open."""
        for v in (home_view, settings_view, debug_view, team_view):
            v.visible = v is view
        page.update()

    def show_settings(_=None) -> None:
        refresh_settings()
        show(settings_view)

    def show_home(_=None) -> None:
        refresh_hint()
        show(home_view)

    def show_debug(_=None) -> None:
        refresh_debug_log()
        show(debug_view)

    def show_team(_=None) -> None:
        refresh_team()
        show(team_view)

    def _team_row(row) -> ft.Row:
        me = bool(row.get("me"))
        name = row.get("display_name") or row.get("user_id") or "?"
        btn = ft.IconButton(icon=ft.Icons.CALL, tooltip="Call this teammate", disabled=me,
                            icon_size=brand.px(16 * ROSTER_SCALE))
        btn.on_click = lambda _e, uid=row.get("user_id"): on_call(uid)
        return ft.Row(
            [ft.Text(brand.MOON_RECORDING, size=brand.fs(12 * ROSTER_SCALE),
                     color=brand.ACCENT_SKY),
             ft.Column([ft.Text(name, size=brand.fs(12 * ROSTER_SCALE)),
                        ft.Text("you" if me else row.get("user_id", ""),
                                size=brand.fs(10 * ROSTER_SCALE), color=brand.DARK_MUTED)],
                       spacing=0, tight=True),
             ft.Container(expand=True), btn],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

    def refresh_team() -> None:
        """Roster rows are rebuilt only when the list actually changed."""
        p = state.get("presence") or {}
        roster = p.get("roster") or []
        signature = tuple((r.get("user_id"), r.get("display_name"), bool(r.get("me")))
                          for r in roster)
        if signature != team_state["signature"]:
            team_state["signature"] = signature
            team_list.controls = [_team_row(r) for r in roster]
        team_empty.visible = not roster
        out = p.get("outgoing") or {}
        note = {
            "ringing": f"Ringing {out.get('callee')}…",
            "accepted": f"{out.get('callee')} accepted",
            "declined": f"{out.get('callee')} declined",
            "expired": "No answer",
        }.get(out.get("state"), "")
        if not note and not p.get("online"):
            note = "Offline — check the API settings"
        team_note.value = note
        team_note.visible = bool(note)

    def on_call(user_id: str) -> None:
        """Ring off the UI thread: the POST must never freeze the window."""
        if not user_id:
            return
        threading.Thread(target=presence.place_call, args=(con, state, user_id),
                         daemon=True, name="moon-call").start()
        _snack(page, f"Ringing {user_id}…", icon=ft.Icons.CALL)

    def _close_ring() -> None:
        held = team_state["ring"] or {}
        if held.get("id") is not None:
            # The poll keeps reporting this ring for up to 5 s after we answer
            # it; remembering the id stops the dialog from popping back up.
            team_state["ignored"] = held["id"]
        team_state["ring"] = None
        team_state["deadline"] = None
        audio.stop_ring()
        try:
            page.pop_dialog()
        except Exception:
            pass

    def _ring_deadline(ring: dict):
        """Local guard so a dead poll can never ring past the server's expiry."""
        try:
            return _parse(ring.get("expires_at", ""))
        except Exception:
            return None

    def _answer_ring(action: str) -> None:
        held = team_state["ring"] or {}
        link = held.get("link") or ""
        _close_ring()
        if held.get("id") is None:
            return
        threading.Thread(target=presence.answer, args=(con, state, action, held["id"]),
                         daemon=True, name="moon-answer").start()
        if action == "accept" and link:
            webbrowser.open(link)

    def _ring_dialog(caller: str) -> ft.AlertDialog:
        """Fresh dialog per ring: Flet keeps a shown dialog in its stack, so
        showing the same instance twice raises 'Dialog is already opened'."""
        return ft.AlertDialog(
            modal=True,
            title=ft.Text("Incoming call"),
            content=ft.Text(f"{caller} is calling", size=brand.fs(13)),
            actions=[
                ft.OutlinedButton("Decline", on_click=lambda _e: _answer_ring("decline")),
                ft.FilledButton("Accept", on_click=lambda _e: _answer_ring("accept")),
            ],
        )

    def check_presence() -> None:
        """Ring once per new call, and follow my outgoing call to its answer."""
        p = state.get("presence") or {}
        ring = p.get("ring") or {}
        held = team_state["ring"] or {}
        deadline = team_state.get("deadline")
        if held and deadline is not None and datetime.now(timezone.utc) > deadline:
            _close_ring()  # the poll failed or stalled: stop ringing, close the dialog
            held = {}
        if (ring.get("id") is not None and not held
                and ring.get("id") != team_state.get("ignored")):
            caller = ring.get("caller") or "Someone"
            page.show_dialog(_ring_dialog(caller))  # show first: a raise leaves it unheld
            team_state["ring"] = dict(ring)
            team_state["deadline"] = _ring_deadline(ring)
            _snack(page, f"{caller} is calling", icon=ft.Icons.PHONE)
            if cfg.get("pomodoro_sound", True):
                audio.start_ring()
        elif held and ring.get("id") != held.get("id"):
            _close_ring()  # declined, expired or answered elsewhere
        out = p.get("outgoing") or {}
        call_id = out.get("id")
        state_name = out.get("state")
        if call_id is not None and state_name in ("accepted", "declined", "expired") \
                and call_id not in team_state["opened"]:
            team_state["opened"].add(call_id)
            if state_name == "accepted":
                _snack(page, f"{out.get('callee')} accepted — opening the room",
                       icon=ft.Icons.CALL)
                if out.get("link"):
                    webbrowser.open(out["link"])
            else:
                _snack(page, "Call declined" if state_name == "declined" else "No answer")

    def on_clock_toggle(_=None) -> None:
        """Preview the gate immediately, without waiting for Save."""
        apply_pomodoro_gate()
        page.update()

    def on_token_change(_=None) -> None:
        token_state["editing"] = True
        token_field.value = ""
        token_field.disabled = False
        token_field.error_text = None
        token_change_btn.visible = False
        page.update()

    def on_save(_=None) -> None:
        nonlocal metrics
        base = (base_field.value or "").strip()
        user = (user_field.value or "").strip()
        display_name = (team_name_field.value or "").strip()
        meet = (meet_field.value or "").strip()
        token = ((token_field.value or "").strip() if token_state["editing"]
                 else store.get_setting(con, "api_token"))
        errors = store.validate_settings(
            {"api_base": base, "api_token": token, "user_id": user, "meet_url": meet})
        base_field.error_text = errors.get("api_base")
        user_field.error_text = errors.get("user_id")
        token_field.error_text = errors.get("api_token")
        meet_field.error_text = errors.get("meet_url")
        if errors:
            settings_msg.value = "Fix the highlighted fields."
            page.update()
            return

        def checked(field, low: int, high: int) -> int | None:
            try:
                value = int((field.value or "").strip())
            except ValueError:
                value = None
            ok = value is not None and low <= value <= high
            field.error_text = None if ok else f"{low}-{high}"
            return value

        if bool(clock_sw.value):
            focus_min = checked(focus_field, 1, 180)
            short_min = checked(short_field, 1, 60)
            long_min = checked(long_field, 1, 120)
            every = checked(every_field, 2, 8)
            if None in (focus_min, short_min, long_min, every):
                settings_msg.value = "Fix the highlighted fields."
                page.update()
                return
            durations = {
                "pomodoro_focus_sec": focus_min * 60,
                "pomodoro_short_break_sec": short_min * 60,
                "pomodoro_long_break_sec": long_min * 60,
                "pomodoro_long_break_every": every,
            }
        else:
            # The fields are hidden and inert; a value left in them must never
            # reach the config or block the save.
            for field in durations_box:
                field.error_text = None
            durations = {
                "pomodoro_focus_sec": pom.focus_sec,
                "pomodoro_short_break_sec": pom.short_break_sec,
                "pomodoro_long_break_sec": pom.long_break_sec,
                "pomodoro_long_break_every": pom.long_break_every,
            }

        new_scale = int(scale_dd.value or "75") / 100
        scale_changed = new_scale != cfg.get("ui_scale")
        values = {
            "ui_scale": new_scale,
            "pomodoro_clock": bool(clock_sw.value),
            **durations,
            "pomodoro_sound": bool(sound_sw.value),
            "pomodoro_flash": bool(flash_sw.value),
            "pomodoro_ultra_focus": bool(ultra_sw.value),
            "pomodoro_auto_break": bool(auto_break_sw.value),
            "pomodoro_auto_focus": bool(auto_focus_sw.value),
            "music_enabled": bool(music_sw.value),
            "music_volume": round(float(music_slider.value or 0) / 100, 2),
            "music_dir": (music_field.value or "").strip(),
        }
        new_cfg, config_changed = config.merge(cfg, values)
        if config_changed:
            try:
                config.save(new_cfg)
                cfg.clear()
                cfg.update(new_cfg)  # worker threads hold this dict; mutate in place
            except Exception:
                settings_msg.value = "Not saved (config write failed)."
                page.update()
                return
        pom.configure(values["pomodoro_focus_sec"], values["pomodoro_short_break_sec"],
                      values["pomodoro_long_break_sec"], values["pomodoro_long_break_every"])
        pomodoro_line.visible = clock_on()
        if not clock_on():
            place_counters(False)
        if not clock_on() and pom.phase != pomodoro.IDLE:
            pom.stop()  # a hidden line may not leave a phase counting
            stop_break_overlay()  # nor a locked screen behind a clock that is off
        new_metrics = layout_metrics(clock_on())
        if new_metrics != metrics:
            metrics = new_metrics
            if page.window is not None:
                page.window.height = default_height(metrics)
                page.window.min_height = min_window_height(metrics)
            apply_layout(page.height)
        apply_music_dir(values["music_dir"])
        refresh_clock()
        store.set_setting(con, "api_base", base)
        store.set_setting(con, "user_id", user)
        store.set_setting(con, "display_name", display_name)
        store.set_setting(con, "meet_url", meet)
        if token_state["editing"]:
            store.set_setting(con, "api_token", token)
        refresh_settings()
        refresh_hint()
        settings_msg.value = ("Saved ✓ — restart to apply the new size"
                              if scale_changed else "Saved ✓")
        page.update()

    gear_item.on_click = show_settings
    back_btn.on_click = show_home
    token_change_btn.on_click = on_token_change
    save_btn.on_click = on_save
    clock_sw.on_change = on_clock_toggle
    apply_pomodoro_gate()  # the tree is consistent before the first show_settings

    def on_theme_toggle(_=None) -> None:
        if page.theme_mode == ft.ThemeMode.DARK:
            page.theme_mode = ft.ThemeMode.LIGHT
            theme_item.icon = ft.Icons.DARK_MODE
        else:
            page.theme_mode = ft.ThemeMode.DARK
            theme_item.icon = ft.Icons.LIGHT_MODE
        page.update()

    theme_item.on_click = on_theme_toggle

    # --- Debug view: manual actions + live API log (session-only ring) ---
    debug_log = ft.ListView(expand=True, spacing=brand.px(2))
    debug_msg = ft.Text("", size=brand.fs(12))
    debug_count = ft.Text("", size=brand.fs(11), color=brand.DARK_MUTED)
    debug_bundle_field = ft.TextField(label="Debug bundle (copy manually if clipboard fails)",
                                      multiline=True, read_only=True, visible=False,
                                      min_lines=4, max_lines=8, dense=True)
    debug_back_btn = ft.TextButton("‹ Back")
    debug_busy = {"on": False}
    debug_result = {"msg": None}
    debug_show_all = {"on": False}

    shot_btn = ft.FilledButton("📸 Screenshot")
    sess_btn = ft.OutlinedButton("Sessions")
    act_btn = ft.OutlinedButton("Activities")
    shots_btn = ft.OutlinedButton("Screenshots")
    send_all_btn = ft.OutlinedButton("Send all")
    ping_btn = ft.OutlinedButton("🧪 Test")
    copy_btn = ft.TextButton("Copy bundle")
    clear_btn = ft.TextButton("Clear")
    show_more_btn = ft.TextButton("Show more")
    _debug_buttons = [shot_btn, sess_btn, act_btn, shots_btn, send_all_btn, ping_btn]

    def _set_debug_busy(busy: bool) -> None:
        debug_busy["on"] = busy
        for b in _debug_buttons:
            b.disabled = busy
        try:
            page.update()
        except Exception:
            pass

    def refresh_debug_log() -> None:
        """Render newest-first log rows (ticker-polled, page-loop only)."""
        try:
            events = debuglog.recent(200)
        except Exception:
            events = []
        debug_count.value = f"API calls this session: {len(events)}" if events else "No API calls yet"
        debug_log.controls.clear()
        visible = events if debug_show_all["on"] else events[:60]
        for e in visible:
            try:
                title = debuglog.compact(e)
            except Exception:
                title = "api event"
            req = str(getattr(e, "req_preview", "") or "")
            res = str(getattr(e, "res_preview", "") or "")
            details = []
            if req:
                details.append(ft.Text(f"req: {req}", size=brand.fs(10), selectable=True))
            if res:
                details.append(ft.Text(f"res: {res}", size=brand.fs(10), selectable=True))
            if not details:
                details.append(ft.Text("no payload", size=brand.fs(10)))
            dot = "🟢" if getattr(e, "ok", False) else ("⚪" if getattr(e, "status", None) is None else "🔴")
            debug_log.controls.append(ft.ExpansionTile(
                title=ft.Text(f"{dot} {title}", size=brand.fs(11)),
                controls=details, dense=True))
        show_more_btn.visible = len(events) > 60 and not debug_show_all["on"]
        if debug_result["msg"] is not None:
            debug_msg.value = debug_result["msg"]
            debug_result["msg"] = None
            _set_debug_busy(False)
            refresh_sync_status()
            try:
                page.update()
            except Exception:
                pass

    def _run_manual(kind: str, tables=None):
        if debug_busy["on"]:
            return
        _set_debug_busy(True)
        debug_msg.value = "Working…"
        try:
            page.update()
        except Exception:
            pass

        def work() -> None:
            try:
                from . import sync as _sync

                if kind == "shot":
                    _status, msg, _stats = _sync.manual_screenshot(con, cfg, state,
                                                                   data_dir=ddir)
                elif kind == "ping":
                    res = _sync.test_connection(con)
                    label = res.status if res.status is not None else res.error
                    msg = f"Ping: {label}" if res.ok else f"Ping failed: {label}"
                else:
                    stats = _sync.manual_send(con, cfg, tables)
                    msg = (f"Sent sessions/activities/shots="
                           f"{stats['sent_sessions']}/{stats['sent_activities']}/"
                           f"{stats['sent_screenshots']}")
                    if stats.get("skipped"):
                        msg += " (skipped: no api_base)"
                    elif stats.get("error"):
                        msg += f" — {stats['error'][:80]}"
                debug_result["msg"] = msg
            except Exception as ex:  # never kill the worker on UI errors
                debug_result["msg"] = f"Failed: {ex}"

        threading.Thread(target=work, daemon=True).start()

    def on_shot(_=None) -> None:
        _run_manual("shot")

    def on_send_sessions(_=None) -> None:
        _run_manual("sessions", ("sessions",))

    def on_send_activities(_=None) -> None:
        _run_manual("activities", ("activities",))

    def on_send_shots(_=None) -> None:
        _run_manual("shots", ("screenshots",))

    def on_send_all(_=None) -> None:
        _run_manual("all", ("sessions", "activities", "screenshots"))

    def on_ping(_=None) -> None:
        _run_manual("ping")

    def on_show_more(_=None) -> None:
        debug_show_all["on"] = True
        refresh_debug_log()
        try:
            page.update()
        except Exception:
            pass

    async def on_copy(_=None) -> None:
        try:
            bundle = debuglog.format_bundle(
                version_footer_text(), store.pending_counts(con),
                store.last_sync(con), debuglog.recent(), ddir)
        except Exception as ex:
            _snack(page, f"Bundle failed: {ex}")
            return
        copied = False
        try:
            svc = getattr(page, "clipboard", None)
            if svc is not None:
                await svc.set(bundle)
                copied = True
        except Exception:
            copied = False
        if copied:
            _snack(page, "Debug bundle copied ✓")
        else:
            debug_bundle_field.value = bundle
            debug_bundle_field.visible = True
            _snack(page, "Clipboard unavailable — bundle shown below, select & copy")
        try:
            page.update()
        except Exception:
            pass

    def on_clear(_=None) -> None:
        debuglog.clear()
        debug_show_all["on"] = False
        debug_bundle_field.visible = False
        refresh_debug_log()
        _snack(page, "Log cleared (outbox untouched)")
        try:
            page.update()
        except Exception:
            pass

    debug_back_btn.on_click = show_home
    debug_item.on_click = show_debug
    shot_btn.on_click = on_shot
    sess_btn.on_click = on_send_sessions
    act_btn.on_click = on_send_activities
    shots_btn.on_click = on_send_shots
    send_all_btn.on_click = on_send_all
    ping_btn.on_click = on_ping
    copy_btn.on_click = on_copy
    clear_btn.on_click = on_clear
    show_more_btn.on_click = on_show_more

    # --- Pomodoro: one tappable line under the clock; tracking follows focus ---
    def music_level() -> float:
        """Background music follows recording: on while tracking, off otherwise."""
        if not cfg.get("music_enabled", False) or not state["running"]:
            return 0.0
        try:
            return max(0.0, min(1.0, float(cfg.get("music_volume", 0.25))))
        except (TypeError, ValueError):
            return 0.25

    def apply_music_dir(value: str) -> None:
        """Re-scan the configured folder; the generated bed is the fallback."""
        found = music.resolve(value, brand.asset_path("music"))
        audio.set_tracks(found, fallback=ddir / "ambient.wav")
        if not found and not (ddir / "ambient.wav").exists():
            threading.Thread(target=ambient.ensure, args=(ddir / "ambient.wav",),
                             daemon=True, name="moon-ambient").start()

    def flash_phase_end() -> None:
        """Visual twin of the cue: a tint pulse and a moon cycle."""
        if not cfg.get("pomodoro_flash", True):
            return

        def restore() -> None:
            refresh_clock()

        try:
            page.run_task(pulse_pomodoro, page, pomodoro_line, pom_label,
                          header_moon, restore)
        except Exception:
            pass

    def on_pomodoro_click(_=None) -> None:
        if not clock_on():
            return  # the line is hidden; no cycle exists
        if pom.phase in (pomodoro.SHORT_BREAK, pomodoro.LONG_BREAK):
            end_break_now()  # one meaning for "end break": work resumes
            return
        if pom.phase == pomodoro.FOCUS:
            on_stop()  # a manual Land aborts the focus; no break is owed
            pom.stop()
        elif pom.last_event == pomodoro.FOCUS_DONE:
            if state["running"]:
                on_stop()
            pom.start_break()
            if ultra_focus():
                spawn_break_overlay()
        else:
            on_start()
            if state["running"]:  # the settings gate may have refused the start
                pom.start_focus()
        refresh_clock()

    pomodoro_line.on_click = on_pomodoro_click

    # --- Ultra focus: a disposable process owns the screens through a break ---
    overlay_state: dict = {"procs": {}, "rects": [], "clock": 0,
                           "attempts": {}, "retry": {}, "born": {}}
    # Early-death respawns: backoff in ticker seconds (the poll runs every 1s).
    # ponytail: 3 retries max; a client that dies deterministically every time
    # still loses the break — the log says (4) per attempt, so it is visible.
    RETRY_BACKOFF = (2, 4, 8)

    def ultra_focus() -> bool:
        """Whether a break takes the screen (config, live-updatable)."""
        return bool(cfg.get("pomodoro_ultra_focus", False))

    def auto_break() -> bool:
        """Whether a finished focus enters its break without a tap."""
        return bool(cfg.get("pomodoro_auto_break", True))

    def auto_focus() -> bool:
        """Whether a finished break starts the next focus without a tap."""
        return bool(cfg.get("pomodoro_auto_focus", False))

    def reload_cfg_if_changed() -> bool:
        """Adopt a break screen's switch flip from the config file, if any.

        The screens write config.toml directly; the stamp moves on their
        write. A torn read (a sibling mid-write) is skipped without moving
        the stamp, so the next tick retries. Returns True when adopted.
        """
        stamp = config.stamp()
        if stamp is None or stamp == cfg_watch["stamp"]:
            return False
        fresh = config.load_strict()
        if fresh is None:
            return False
        cfg_watch["stamp"] = stamp
        cfg.clear()
        cfg.update(fresh)  # worker threads hold this dict; mutate in place
        ultra_sw.value = ultra_focus()
        auto_break_sw.value = auto_break()
        auto_focus_sw.value = auto_focus()
        refresh_auto_item()
        return True

    def overlay_argv(until: float, rect: dict, primary: bool) -> list[str]:
        """One child's whole input: its monitor rect, never the database or settings."""
        reload_cfg_if_changed()  # a respawn starts from the latest switch state
        try:
            today = format_hms(store.worked_seconds_today(con))
        except Exception:
            today = format_hms(0)
        argv = [sys.executable, "-m", "moon_tracker.breakwin",
                "--until", f"{until:.3f}",
                "--phase", pom.phase,
                "--focus-sec", str(pom.focus_sec),
                "--index", str(pom.completed_focus + 1),
                "--every", str(pom.long_break_every),
                "--today", today,
                "--left", str(rect["left"]), "--top", str(rect["top"]),
                "--width", str(rect["width"]), "--height", str(rect["height"]),
                "--auto-focus" if auto_focus() else "--no-auto-focus"]
        if primary:
            argv.append("--primary")
        return argv

    def _spawn_one(index: int) -> None:
        rect = overlay_state["rects"][index]
        until = time.time() + pom.remaining()
        try:
            overlay_state["born"][index] = time.time()
            overlay_state["procs"][index] = _popen(
                overlay_argv(until, rect, index == overlay_state["clock"]),
                stdin=subprocess.PIPE,  # held open: EOF tells the child we are gone
                stdout=subprocess.DEVNULL, stderr=None,  # its errors land in our log
                start_new_session=True,  # one group to kill: the child and its client
            )
        except Exception:
            log.exception("break screen could not start")

    def spawn_break_overlay(fresh: bool = True) -> None:
        """Start one screen per monitor, each its own process (snapshot for this break).

        The primary child comes up first and owns the keyboard grab; the rest
        follow one per tick so their Flet clients don't collide at startup.
        """
        if overlay_state["rects"]:
            print("break screen: spawn skipped (screens already up)",
                  file=sys.stderr, flush=True)
            return  # this break already has its screens (or its stagger pending)
        geom = focuslock.overlay_geometry()
        if geom is None:
            print("break screen: spawn skipped (no monitor geometry)",
                  file=sys.stderr, flush=True)
            return
        if fresh:  # a new break gets its early-death retries back
            overlay_state.update({"attempts": {}, "retry": {}})
        overlay_state["rects"] = geom["monitors"]
        overlay_state["clock"] = geom["clock_index"]
        until = time.time() + pom.remaining()
        print(f"break screen: spawning for {until - time.time():.1f}s "
              f"x{len(geom['monitors'])}", file=sys.stderr, flush=True)
        _spawn_one(geom["clock_index"])
        order = 1
        for i in range(len(geom["monitors"])):
            if i == geom["clock_index"]:
                continue
            overlay_state["retry"][i] = order + 1  # +1: this tick's poll already ran
            order += 1

    def _kill_overlay(proc) -> None:
        """Close the pipe the child watches, then take its whole group down.

        The Flet client is a child of that process and outlives a bare terminate():
        it would leave the fullscreen window behind with nothing to close it.
        """
        if proc is None:
            return
        try:
            if proc.stdin is not None:
                proc.stdin.close()
        except Exception:
            pass
        # The Flet client lives in its own session, so it survives a killpg of the
        # child: take its process tree down first (every platform), then the
        # X11 window lookup as the fallback handle.
        focuslock.kill_descendants(proc.pid)
        focuslock.kill_windows_of(proc.pid)
        if proc.poll() is not None:
            return
        try:
            import signal

            if os.getpgid(proc.pid) == proc.pid:  # ours, and its own group leader
                os.killpg(proc.pid, signal.SIGTERM)
            else:
                proc.terminate()
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass

    def stop_break_overlay() -> None:
        """End every screen now, however it went."""
        procs = overlay_state["procs"]
        overlay_state["procs"] = {}
        overlay_state["rects"] = []
        overlay_state["retry"] = {}  # no respawn may outlive the break
        for proc in procs.values():
            _kill_overlay(proc)

    def start_focus_now() -> None:
        """The cycle's own next step; the Launch gate still decides tracking."""
        on_start()
        if state["running"]:
            pom.start_focus()

    def end_break_now() -> None:
        """The break is over early: End break, Esc, a tap on the line, or a lost child."""
        if pom.phase not in (pomodoro.SHORT_BREAK, pomodoro.LONG_BREAK):
            return
        reload_cfg_if_changed()  # a flip in the last second still counts
        stop_break_overlay()
        if auto_focus():
            start_focus_now()
        else:
            pom.stop()  # the next focus waits for a Launch
        refresh_clock()

    def poll_break_overlay() -> None:
        """Per-monitor screen health: respawn the dead, end the break for the primary.

        An early session death (EXIT_EARLY, the client died before the
        countdown did) is respawned a few times with backoff inside the same
        break — the deaths cluster in the focus-end load burst, so the retry
        waits it out. A secondary that exhausts its retries just leaves that
        screen uncovered; the primary (grab owner) giving up ends the break,
        as does End-break pressed on any screen. Timers set this tick start
        counting next tick.
        """
        if pom.phase in (pomodoro.SHORT_BREAK, pomodoro.LONG_BREAK):
            reload_cfg_if_changed()
        timers = dict(overlay_state["retry"])
        for i, proc in list(overlay_state["procs"].items()):
            code = proc.poll()
            if code is None:
                continue
            del overlay_state["procs"][i]
            print(f"break screen[{i}]: exited ({code}) after "
                  f"{time.time() - overlay_state['born'].get(i, time.time()):.1f}s",
                  file=sys.stderr, flush=True)
            _kill_overlay(proc)  # a dead child still holds the pipe we opened
            if pom.phase not in (pomodoro.SHORT_BREAK, pomodoro.LONG_BREAK):
                continue
            if code == breakwin.EXIT_USER:
                end_break_now()
                return
            attempts = overlay_state["attempts"].get(i, 0) + 1
            overlay_state["attempts"][i] = attempts
            if (code == breakwin.EXIT_EARLY and attempts <= len(RETRY_BACKOFF)
                    and pom.remaining() > 20):
                overlay_state["retry"][i] = RETRY_BACKOFF[attempts - 1]
            elif i == overlay_state["clock"]:
                end_break_now()
                return
        if pom.phase in (pomodoro.SHORT_BREAK, pomodoro.LONG_BREAK):
            for i, left in timers.items():
                left -= 1
                if left <= 0:
                    overlay_state["retry"].pop(i, None)
                    if i not in overlay_state["procs"] and i < len(overlay_state["rects"]):
                        _spawn_one(i)
                else:
                    overlay_state["retry"][i] = left

    home_view = ft.Column([], visible=True)
    settings_view = ft.Column([], visible=False)
    debug_view = ft.Column([], visible=False)
    team_view = ft.Column([], visible=False)

    # --- Team: roster rows, plus the ring dialog and its chime ---
    team_back_btn = ft.TextButton("‹ Back")
    team_note = ft.Text("", size=brand.fs(11 * ROSTER_SCALE), color=brand.DARK_MUTED,
                        visible=False)
    team_empty = ft.Text("No one else is tracking right now.",
                         size=brand.fs(11 * ROSTER_SCALE), color=brand.DARK_MUTED)
    team_list = ft.ListView(expand=True, spacing=brand.px(4 * ROSTER_SCALE))
    team_state = {"signature": None, "ring": None, "deadline": None,
                  "ignored": None, "opened": set()}

    def refresh_history() -> None:
        if closing.is_set():
            return
        history.controls.clear()
        rows = store.list_sessions(con, 10)
        try:
            any_pending = brand.pending_total(store.pending_counts(con)) > 0
        except Exception:
            any_pending = False
        if not rows:
            history.controls.append(ft.Text("No sessions yet — tap the moon to launch 🚀",
                                           size=brand.fs(13), text_align=ft.TextAlign.CENTER))
        for row in rows:
            _sid, started_at, ended_at = row[0], row[1], row[2]
            uploaded = row[3] if len(row) > 3 else None
            title, subtitle = format_session_row(started_at, ended_at)
            glyph = brand.row_moon(bool(uploaded) if uploaded is not None else None,
                                   any_pending)
            history.controls.append(ft.ListTile(
                leading=ft.Text(glyph, size=brand.fs(20)),
                title=ft.Text(title, size=brand.fs(14)),
                subtitle=ft.Text(subtitle, size=brand.fs(12)),
                dense=True, min_height=brand.px(48)))
        refresh_hint()
        refresh_sync_status()
        refresh_clock()
        try:
            page.update()
        except Exception:
            pass  # ponytail: window already closed, ticker thread exits on stop event

    def set_ui(running: bool) -> None:
        refresh_clock()

    def on_start(_=None) -> None:
        if state["running"]:
            return
        if not forced() and store.validate_settings(current_settings()):
            status_text.value = "Set up settings first (⋯ menu)"
            show_settings()
            return
        ts = _now()
        state["sid"] = store.start_session(con, ts)
        state["running"] = True
        if pom.phase in (pomodoro.SHORT_BREAK, pomodoro.LONG_BREAK):
            pom.stop()  # working through a break ends the cycle: tracking wins
            stop_break_overlay()
        set_ui(True)
        refresh_history()

    def _end_session() -> None:
        """Close the open session. Internal exits only - the policy does not veto them."""
        if not state["running"]:
            return
        try:
            store.end_session(con, state["sid"], _now())
        except Exception:
            pass
        state["running"] = False
        set_ui(False)
        refresh_history()

    def on_stop(_=None) -> None:
        if not state["running"]:
            return
        if forced():
            _snack(page, "Recording is managed by your team.")
            return
        if pom.phase == pomodoro.FOCUS:
            pom.stop()  # manual Land aborts the focus; expiry already left idle
        _end_session()

    def on_toggle(_=None) -> None:
        if state["running"]:
            on_stop()
        else:
            on_start()

    def on_pillar(_=None) -> None:
        """One handle for the whole cycle; the line calls the same action."""
        if not clock_on():
            on_toggle()
        elif state["running"] and pom.phase == pomodoro.IDLE:
            on_stop()  # tracking with no phase: the pill is still Land
        else:
            on_pomodoro_click()

    track.on_click = on_pillar
    sync_item.on_click = on_toggle_sync

    def on_tick(tick: int) -> None:
        # ponytail: single UI-update point on the page event loop (Flet 1.x
        # page.run_task). Raw threads + page.update() queue/delay updates.
        if closing.is_set():
            return
        refresh_forced()
        if tray_state["show"] or app.consume_show_request(ddir):
            tray_state["show"] = False
            if page.window is not None:
                page.window.visible = True
                page.update()
        text = format_hms(store.worked_seconds_today(con))
        if text != timer_label.value:  # idle ticks: one cheap query, no repaint
            timer_label.value = text
            page.update()
        event = pom.tick()
        if event == pomodoro.FOCUS_DONE:
            _snack(page, "Focus done — take a break", icon=ft.Icons.BEDTIME)
            notify.send(con, "pomodoro", brand.DISPLAY_NAME,
                        "Focus done — take a break", force=True)
            if cfg.get("pomodoro_sound", True):
                audio.play(sound.CUE_FOCUS)
            if not forced():
                on_stop()  # closing the session is what keeps break time out of reports
        elif event == pomodoro.BREAK_DONE:
            _snack(page, "Break over — start the next focus", icon=ft.Icons.PLAY_ARROW)
            notify.send(con, "pomodoro", brand.DISPLAY_NAME,
                        "Break over — start the next focus", force=True)
            if cfg.get("pomodoro_sound", True):
                audio.play(sound.CUE_BREAK)
        if event:
            flash_phase_end()
            if event == pomodoro.BREAK_DONE:
                reload_cfg_if_changed()  # honor a last-second flip before deciding
            advance = phase_end_plan(event, ultra_focus(), clock_on(),
                                     auto_break(), auto_focus())
            if advance["start_break"]:
                pom.start_break()
                if advance["overlay"]:
                    spawn_break_overlay()
            elif advance["start_focus"]:
                start_focus_now()
            if event == pomodoro.BREAK_DONE:
                stop_break_overlay()  # natural end: clear spawn state for the next break
        poll_break_overlay()
        if event or pom.phase != pomodoro.IDLE:
            refresh_clock()
        if tick % 5 == 0:
            refresh_history()
        check_presence()
        if team_view.visible:
            refresh_team()
            _paint(page)
        if tick % 2 == 0:
            try:
                if debug_view.visible:
                    refresh_debug_log()
                    page.update()
            except Exception:
                pass

    async def ticker() -> None:
        await _run_ticker_until_closed(closing, on_tick)

    def on_close(_=None) -> None:
        nonlocal ticker_task
        if not _begin_close(closing, close_lock, lifecycle):
            return
        stop_break_overlay()  # never leave a screen behind a closing app
        if ticker_task is not None:
            try:
                ticker_task.cancel()
            except Exception:
                pass
        _end_session()
        audio.stop_ring()
        audio.stop()
        stop.set()
        try:
            from . import sync as _sync

            try:
                total = brand.pending_total(store.pending_counts(con))
            except Exception:
                total = -1
            kept = _sync.kept_while_paused(con, state["sync_control"])
            if kept is not None:
                sync_text.value = f"\u23f8 Sync paused \u2014 {kept} items kept for next start"
                _snack(page, f"Sync paused: {kept} items will retry next start")
                remaining = kept
            else:
                if total > 0:
                    sync_text.value = f"Syncing… {total} items"
                    try:
                        page.update()
                    except Exception:
                        pass
                remaining = _sync.flush(con, cfg, timeout=30, reason="close",
                                        control=state["sync_control"])
                if remaining > 0:
                    sync_text.value = f"{remaining} items remain, retry next start"
                    _snack(page, f"Sync incomplete: {remaining} items will retry next start")
                elif remaining == 0:
                    sync_text.value = f"{brand.MOON_SYNCED} synced"
            try:
                last = store.last_sync(con)
                if last and last[6] and ("http 401" in last[6] or "http 403" in last[6]):
                    settings_hint.value = "Sync unauthorized — check settings (⋯ menu)."
                    set_hint(True)
            except Exception:
                pass
            try:
                page.update()
            except Exception:
                pass
        except Exception:
            pass
        try:
            con.close()
        except Exception:
            pass

    page.on_close = on_close
    home_view.controls = [
        header,
        track,
        settings_hint,
        history_divider,
        history_label,
        history,
        version_footer,
    ]
    home_view.horizontal_alignment = ft.CrossAxisAlignment.CENTER
    home_view.scroll = None  # the list scrolls; the column owns the window height
    home_view.expand = True
    home_view.spacing = brand.px(6)
    settings_view.controls = [
        ft.Row([back_btn, ft.Text("Settings", size=brand.fs(14), weight=ft.FontWeight.BOLD)],
               alignment=ft.MainAxisAlignment.START),
        ft.Card(content=ft.Container(
            padding=brand.px(12),
            content=ft.Column([base_field, user_field, team_name_field, meet_field,
                               token_field,
                               ft.Row([token_change_btn],
                                      alignment=ft.MainAxisAlignment.END),
                               scale_dd, scale_hint,
                               ft.Divider(),
                               ft.Text("Pomodoro", size=brand.fs(12),
                                       weight=ft.FontWeight.BOLD),
                               clock_sw,
                               focus_field, short_field, long_field, every_field,
                               sound_sw, flash_sw, ultra_sw,
                               auto_break_sw, auto_focus_sw,
                               pomodoro_hint,
                               off_note,
                               ft.Divider(),
                               ft.Text("Music", size=brand.fs(12),
                                       weight=ft.FontWeight.BOLD),
                               music_sw, music_slider, music_field,
                               ft.Row([save_btn],
                                      alignment=ft.MainAxisAlignment.CENTER),
                               settings_msg], spacing=brand.px(8)),
        )),
    ]
    settings_view.horizontal_alignment = ft.CrossAxisAlignment.STRETCH
    settings_view.scroll = ft.ScrollMode.ADAPTIVE
    settings_view.expand = True
    debug_view.controls = [
        ft.Row([debug_back_btn, ft.Text("Debug: API + manual send", size=brand.fs(14),
                                        weight=ft.FontWeight.BOLD)],
               alignment=ft.MainAxisAlignment.START),
        ft.Card(content=ft.Container(
            padding=brand.px(12),
            content=ft.Column([
                ft.Row([shot_btn, ping_btn],
                       alignment=ft.MainAxisAlignment.CENTER),
                ft.Row([sess_btn, act_btn],
                       alignment=ft.MainAxisAlignment.CENTER),
                ft.Row([shots_btn, send_all_btn],
                       alignment=ft.MainAxisAlignment.CENTER),
                debug_msg,
            ], spacing=brand.px(8)),
        )),
        ft.Row([debug_count,
                ft.Row([copy_btn, clear_btn],
                       alignment=ft.MainAxisAlignment.END)],
               alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
        debug_log,
        show_more_btn,
        debug_bundle_field,
    ]
    debug_view.horizontal_alignment = ft.CrossAxisAlignment.STRETCH
    debug_view.scroll = ft.ScrollMode.ADAPTIVE
    debug_view.expand = True
    team_view.controls = [
        ft.Row([team_back_btn,
                ft.Text("Team", size=brand.fs(14 * ROSTER_SCALE), weight=ft.FontWeight.BOLD)],
               alignment=ft.MainAxisAlignment.START),
        team_note,
        team_empty,
        team_list,
    ]
    team_view.horizontal_alignment = ft.CrossAxisAlignment.STRETCH
    team_view.scroll = ft.ScrollMode.ADAPTIVE
    team_view.expand = True
    team_item.on_click = show_team
    team_back_btn.on_click = show_home
    page.add(home_view, settings_view, debug_view, team_view)

    def apply_layout(h: float) -> None:
        """Show/hide optional blocks so the counter+switch core always fits.

        Only flips `.visible` (and trims history rows on change); controls are
        never rebuilt, so this is safe to run on every resize frame.
        """
        try:
            h = float(h or 0)
        except (TypeError, ValueError):
            h = 0.0
        if h < 100:
            h = default_height(metrics)  # first frame reports 0; assume the default
        b = blocks_visible(h, layout_state["hint_needed"], metrics)
        sync_text.visible = b["sync"]
        layout_state["hint"] = b["hint"]
        settings_hint.visible = layout_state["hint_needed"] and b["hint"]
        version_footer.visible = b["footer"]
        history_divider.visible = b["history_header"]
        history_label.visible = b["history_header"]
        history.visible = b["history"]
        # The list is the flex child: it absorbs every leftover pixel and scrolls
        # internally, so the footer always lands on the bottom edge.
        try:
            page.update()
        except Exception:
            pass

    page.on_resize = lambda e: apply_layout(e.height)

    refresh_forced()
    refresh_clock()
    refresh_sync_control()
    refresh_hint()
    refresh_history()
    apply_layout(page.height)
    ticker_task = page.run_task(ticker)


def run(data_dir=None) -> None:
    import functools

    ddir = config.data_dir(data_dir)
    dev = not config.is_default_dir(ddir)
    if sys.platform == "linux":
        try:
            os.environ.setdefault("FLET_APP_ID", desktop_entry.APP_ID)
            if not dev:
                desktop_entry.patch_client_icon()
                desktop_entry.ensure_installed(desktop_entry.repo_root())
        except Exception:
            pass  # ponytail: icon is decoration, never break startup
    elif sys.platform == "darwin":
        try:
            if not dev:
                desktop_entry.ensure_macos_bundle_icon()
        except Exception:
            pass  # ponytail: icon is decoration, never break startup
    ft.run(functools.partial(main, data_dir=ddir))


if __name__ == "__main__":
    run()
