"""Load/save TOML config with sane defaults."""
from __future__ import annotations

import os
from pathlib import Path

# NOTE: api_base/api_token/user_id moved to the DB settings table
# (see store.SETTINGS_KEYS); leftover keys in old config.toml files are
# loaded but never read.
DEFAULTS = {
    "screenshot_interval_sec": 900,
    "poll_interval_sec": 360,
    "idle_after_sec": 180,
    "ui_scale": 0.75,
    "pomodoro_focus_sec": 1500,
    "pomodoro_short_break_sec": 300,
    "pomodoro_long_break_sec": 900,
    "pomodoro_long_break_every": 4,
    "pomodoro_clock": True,
    "pomodoro_auto_break": True,
    "pomodoro_auto_focus": False,
    "pomodoro_sound": True,
    "pomodoro_flash": True,
    "pomodoro_ultra_focus": False,
    "music_enabled": False,
    "music_volume": 0.25,
    "music_dir": "",
    "always_record": False,
}

# Keys the music feature used while it was welded to the pomodoro phase.
_RENAMED = {
    "pomodoro_music": "music_enabled",
    "pomodoro_music_volume": "music_volume",
    "pomodoro_music_file": "music_dir",
}

# Previous defaults (pre reduce-capture-rates): migrated to new DEFAULTS on
# load when matched exactly; any other value is user-customized and kept.
_OLD_DEFAULTS = {
    "screenshot_interval_sec": 300,
    "poll_interval_sec": 5,
}


def merge(cfg: dict, changes: dict) -> tuple[dict, bool]:
    """Return (new config, whether any value actually changed).

    The settings screen writes config.toml only when this is True; without it a
    duration-only edit reported "Saved" and was silently dropped.
    """
    new = {**cfg, **changes}
    return new, any(cfg.get(k) != v for k, v in changes.items())


def forced_record(cfg: dict, backend_policy: bool) -> bool:
    """Recording is forced when the backend says so or the hidden local key is on.

    The local key can only add: editing config.toml never turns the backend
    policy off.
    """
    return bool(backend_policy or cfg.get("always_record", False))

DATA_DIR_ENV = "MOON_TRACKER_DATA_DIR"


def _migrate_dir(old: Path, new: Path) -> Path:
    """One-way move from legacy `worktracker` dirs (keeps sessions + settings)."""
    try:
        if not new.exists() and old.exists():
            old.rename(new)
    except Exception:
        pass  # ponytail: stale data never blocks startup; old dir simply stays
    return new


def config_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    p = _migrate_dir(base / "worktracker", base / "moon-tracker") / "config.toml"
    return p

def default_data_dir() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    d = _migrate_dir(base / "worktracker", base / "moon-tracker")
    d.mkdir(parents=True, exist_ok=True)
    (d / "shots").mkdir(exist_ok=True)
    return d.resolve()


def data_dir(override: str | Path | None = None) -> Path:
    """Resolve the data dir: flag > MOON_TRACKER_DATA_DIR env > default.

    Relative inputs resolve against cwd; result is absolute with `shots/` created.
    Zero-arg call keeps today's behavior (env > default).
    """
    raw = override if override not in (None, "") else os.environ.get(DATA_DIR_ENV, "")
    if raw not in (None, ""):
        d = Path(raw).expanduser()
        if not d.is_absolute():
            d = Path.cwd() / d
        d = d.resolve()
        d.mkdir(parents=True, exist_ok=True)
        (d / "shots").mkdir(exist_ok=True)
        return d
    return default_data_dir()


def is_default_dir(p: str | Path) -> bool:
    try:
        return Path(p).expanduser().resolve() == default_data_dir()
    except Exception:
        return False


def short_label(p: str | Path) -> str:
    """Compact label for window titles: last two path components."""
    try:
        parts = Path(p).expanduser().resolve().parts
        if len(parts) >= 2:
            return str(Path(*parts[-2:]))
        return Path(p).name or str(p)
    except Exception:
        return str(p)

def _toml_value(value) -> str:
    """TOML literal for int, float, bool and str (bool must be lowercase)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return repr(value)


def save(cfg: dict) -> None:
    """Write the whole config, same format `load()` has always produced."""
    p = config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w") as f:
        for k, v in cfg.items():
            f.write(f"{k} = {_toml_value(v)}\n")


def _migrate_keys(stored: dict) -> None:
    """Rename the music keys onto their standalone names, in place.

    The old single-file setting becomes the folder that holds it, so a user who
    pointed at one track keeps hearing that track (and its neighbours).
    """
    for old, new in _RENAMED.items():
        if old not in stored:
            continue
        value = stored.pop(old)
        if old == "pomodoro_music_file":
            path = Path(str(value)).expanduser()
            value = str(path.parent) if path.is_file() else ""
        stored.setdefault(new, value)


def load() -> dict:
    cfg = dict(DEFAULTS)
    p = config_path()
    if not p.exists():
        save(DEFAULTS)
        return cfg
    try:
        import tomllib
        with open(p, "rb") as f:
            stored = tomllib.load(f)
        _migrate_keys(stored)
        cfg.update(stored)
    except Exception:
        pass  # ponytail: corrupt config -> defaults, don't crash tracker
    migrated = False
    for k, old in _OLD_DEFAULTS.items():
        if cfg.get(k) == old:
            cfg[k] = DEFAULTS[k]
            migrated = True
    if migrated:
        try:
            save(cfg)
        except Exception:
            pass  # ponytail: rewrite failure never blocks startup; retried next start
    return cfg


def load_strict(path=None) -> dict | None:
    """The config as written on disk, or None while it cannot be read cleanly.

    load() falls back to defaults on a torn read; the live watchers (the
    tracker and the break screens re-reading while a sibling writes) must
    never adopt those defaults, so they skip this round and retry.
    """
    try:
        import tomllib

        with open(Path(path) if path else config_path(), "rb") as f:
            stored = tomllib.load(f)
    except Exception:
        return None
    _migrate_keys(stored)
    cfg = dict(DEFAULTS)
    cfg.update(stored)
    return cfg


def stamp(path=None) -> tuple[int, int] | None:
    """(mtime_ns, size) identity for load_strict watchers; None when absent."""
    try:
        st = (Path(path) if path else config_path()).stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None
