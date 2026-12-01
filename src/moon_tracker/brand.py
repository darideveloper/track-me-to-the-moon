"""Shared branding: display name, Lunar Minimal + Paper Moon tokens, eclipse helpers.

C×E coherence layer: window pill, tray icon, and history dots all read the
same helpers so recording/sync state speaks one visual language.
"""
from __future__ import annotations

from pathlib import Path

DISPLAY_NAME = "Track Me to the Moon"
PACKAGE_NAME = "moon_tracker"
DIST_NAME = "moon-tracker"

# Lunar Minimal (dark) + Paper Moon (light). Single sky accent in both.
DARK_BG = "#0E0E12"
DARK_SURFACE = "#1A1A20"
DARK_TEXT = "#F5F5F4"
DARK_MUTED = "#A1A1AA"
LIGHT_BG = "#FAFAF8"
LIGHT_SURFACE = "#FFFFFF"
LIGHT_TEXT = "#18181B"
LIGHT_MUTED = "#71717A"
ACCENT_SKY = "#7DD3FC"
MOON_WHITE = "#E8E6DF"

# Night-sky header stays deep navy in both modes (brand anchor).
NIGHT_SKY = "#14141C"
NIGHT_STAR = "#3A3A4A"

# Moon glyphs (text, no image deps in Flet views).
MOON_STOPPED = "\U0001F318"  # 🌘 waning crescent
MOON_RECORDING = "\U0001F315"  # 🌕 full moon
MOON_SYNCED = MOON_RECORDING
MOON_PENDING = MOON_STOPPED
# A phase end runs this cycle; the UI restores the real glyph afterwards.
MOON_PULSE = ("\U0001F312", "\U0001F315", "\U0001F316")  # 🌒 🌕 🌖

# UI scale: 1.0 = original 340x560 design. 0.75 = 75% of the original size.
UI_SCALE = 0.75


def px(v: float) -> int:
    """Scaled box/padding/radius/icon size."""
    return max(1, int(v * UI_SCALE + 0.5))


def fs(v: float) -> int:
    """Scaled font size, floored so muted labels stay legible."""
    return max(9, int(v * UI_SCALE + 0.5))


def set_scale(v) -> None:
    """Clamp to 0.6-1.2 and set the process-wide scale; junk keeps current."""
    global UI_SCALE
    try:
        UI_SCALE = min(1.2, max(0.6, float(v)))
    except (TypeError, ValueError):
        pass


LAUNCH_LABEL = "Tap to Launch"
LAND_LABEL = "Tap to Land"
LAUNCH_TOOLTIP = "Start tracking"
LAND_TOOLTIP = "Stop tracking"


def asset_path(name: str = "moon-icon.png") -> Path:
    return Path(__file__).resolve().parent.parent.parent / "assets" / name


def pending_total(counts: dict) -> int:
    return int(counts.get("sessions", 0) + counts.get("activities", 0) + counts.get("screenshots", 0))


def sync_state(total_pending: int, last_error: str | None) -> str:
    """One of: pending | failed | synced | idle (shared by header, tray, history)."""
    if total_pending > 0:
        return "pending"
    if last_error:
        return "failed"
    if last_error is None:
        return "idle"
    return "synced"


def paused_label(total_pending: int) -> str:
    """Single paused-status string for the Flet header and tray title.

    Kept distinct from the auth-pause "unauthorized" hint on purpose:
    different cause, different remedy.
    """
    if total_pending > 0:
        return f"\u23f8 paused \u00b7 {total_pending} pending"
    return "\u23f8 paused"


def header_moon(running: bool) -> str:
    return MOON_RECORDING if running else MOON_STOPPED


def row_moon(uploaded: bool | None, any_pending: bool) -> str:
    """Per-row dot: uploaded flag when known, else global pending fallback."""
    if uploaded is True:
        return MOON_SYNCED
    if uploaded is False:
        return MOON_PENDING
    return MOON_PENDING if any_pending else MOON_SYNCED


def dev_suffix(data_dir=None) -> str:
    """Dev badge suffix for titles, e.g. ` [🧪 dev-data]`; empty on default dir."""
    if data_dir is None:
        return ""
    try:
        from . import config as _config

        if _config.is_default_dir(data_dir):
            return ""
        return f" [🧪 {_config.short_label(data_dir)}]"
    except Exception:
        return ""


def tray_title(stopped: bool, total_pending: int, synced: bool, suffix: str = "") -> str:
    base = f"{DISPLAY_NAME} [{'Stopped' if stopped else 'Recording'}]"
    if total_pending > 0:
        return f"{base} \u00b7 {total_pending} pending{suffix}"
    if synced:
        return f"{base} \u00b7 synced{suffix}"
    return f"{base}{suffix}"


def page_themes():
    """Return (light_theme, dark_theme) for Lunar Minimal + Paper Moon.

    Sizes are scaled by `UI_SCALE` for Material widgets that don't take an
    explicit size (button labels, field labels). Plain `ft.Text` keeps its
    default colors from the color scheme — overriding `text_theme` here made
    default-colored text render white — so those sizes are set per control.
    """
    import flet as ft

    button_style = ft.ButtonStyle(
        text_style=ft.TextStyle(size=fs(14)),
        padding=ft.Padding.symmetric(horizontal=px(10), vertical=px(6)),
        icon_size=px(18),
        visual_density=ft.VisualDensity.COMPACT,
    )

    def theme() -> "ft.Theme":
        return ft.Theme(
            color_scheme_seed=ACCENT_SKY,
            text_button_theme=ft.TextButtonTheme(style=button_style),
            outlined_button_theme=ft.OutlinedButtonTheme(style=button_style),
            filled_button_theme=ft.FilledButtonTheme(style=button_style),
            icon_button_theme=ft.IconButtonTheme(style=button_style),
        )

    return theme(), theme()
