# Track Me to the Moon (moon-tracker v1)

Simple team work tracker (Apploye-like): Start/Stop timer, pomodoro focus/break timer, active app + window title every 6 min, JPEG screenshot every ~15 min, offline SQLite queue, background upload to proprietary API.

Title-only (no browser URLs). X11 recommended on Linux (Wayland blocks global window info).

## Quickstart

```bash
pip install -e .
python -m moon_tracker --help
python -m moon_tracker --once        # one poll print, no UI
python -m moon_tracker               # Flet window: live timer, Launch/Land, last 10 sessions
```

## Portable run (no install, easy update)

Clone and double-click — no build step, tracks `main`:

```bash
git clone <repo-url> moon-tracker
cd moon-tracker
```

- Windows: double-click `run.vbs` (no terminal); `run.bat` remains available for diagnostics
- Linux: `./run.sh` (make executable once: `chmod +x run.sh`)

The launcher checks git + Python 3.10+, installs `uv` if missing
(`uv python install 3.12` fallback), syncs exact deps from `uv.lock`,
warns if you're not on `main`, then opens the tracker. On Windows, normal
starts run in the background and write one log per launch to
`%LOCALAPPDATA%\moon-tracker\logs\YYYY-MM-DD_HH-mm-ss-fff.log`. On Linux, graphical launches
detach from the terminal and write output to
`$XDG_STATE_HOME/moon-tracker/launcher.log` (default:
`~/.local/state/moon-tracker/launcher.log`). Commands such as `--once`,
`--shot`, and `--version` keep their terminal output. Set
`MOON_TRACKER_FOREGROUND=1` before `run.bat` to troubleshoot a normal Windows
launch in the terminal.

First run downloads ~100MB (Flet/Flutter) — looks stuck, isn't.
Windows may show a firewall prompt for the tracker window; that's expected.
On Linux Wayland, window titles are best-effort (X11 recommended).

First-time setup: open the ⚙ settings screen and paste the
`api_base` / `user_id` / `api_token` sent via chat, then Save.
Settings live in `tracker.db`, so updates never wipe them.

Update anytime (seconds, data preserved):

```bash
git pull --ff-only
```

then re-run `run.bat` / `run.sh` (re-syncs deps automatically).
If the tree is dirty the pull aborts — commit or stash first.
No separate updater script. The footer shows your version
(`main@<hash> <date>`) — quote it in bug reports.

Diagnostics: `run.sh --once` (one poll, no UI), `run.sh --version`.

Dev while tracking: `./run.sh --data-dir dev-data` (or `MOON_TRACKER_DATA_DIR=dev-data`)
uses `<repo>/dev-data/tracker.db` + `<repo>/dev-data/shots/` with its own settings triple
(enter the dev `api_base` / `user_id` / `api_token` in ⚙ once — remembered per dir).
The window title + footer show `[🧪 …]` plus the path so prod and dev are unmistakable.
`dev-data/` is git-ignored; never run `git clean -fdx` without `-n` first (it deletes ignored dirs).

Contributors: `uv sync --frozen --extra dev --extra notifications` then `uv run --frozen --extra dev pytest` to run the test suite.

Config, data, and shots dirs are auto-created on first start.

- Linux: `~/.config/moon-tracker/config.toml`, `~/.local/share/moon-tracker/tracker.db`, shots under `~/.local/share/moon-tracker/shots/YYYY-MM-DD/` (legacy `worktracker` dirs auto-migrate on first start)
- macOS: same as Linux (`~/.config/...`, `~/.local/share/...`)
- Windows: `%USERPROFILE%\.config\moon-tracker\config.toml`, `%USERPROFILE%\.local\share\moon-tracker\tracker.db`, shots under `%USERPROFILE%\.local\share\moon-tracker\shots\YYYY-MM-DD\`

`$XDG_CONFIG_HOME` / `$XDG_DATA_HOME` ( `%XDG_CONFIG_HOME%` / `%XDG_DATA_HOME%` on Windows) override the defaults when set.

## Settings

Identity and API settings (`api_base`, `api_token`, `user_id`, `display_name`,
`meet_url`) live in the database (`settings` table in `tracker.db`) and are
edited from the ⚙ settings screen in the Flet window (Save validates:
`api_base` must be an `http(s)` URL, token and employee ID non-empty, the Meet
link empty or `http(s)`; tracking can't Start until valid). The token shows as
`••••` after save and changes only via Change.
Leftover copies of those keys in old `config.toml` files are ignored.
Deleting `tracker.db` resets settings. Timing intervals stay in `config.toml`.

## Team

The 👥 button lists who is tracking right now. Every app posts a heartbeat with
its display name every 5 s, and a teammate drops off 15 s after the last one, so
a stopped or closed app leaves the list on its own. Pressing the call icon rings
the other app with a dialog, a toast and a repeating chime until it is accepted,
declined, or 45 s pass; accepting opens the same room in both browsers.

The Meet link in ⚙ is the room a call **from you** opens: put your own Meet link
(`https://meet.google.com/...`) there and whoever you call joins that same room.
Leave it blank and each call mints a fresh Jitsi room
(`https://meet.jit.si/moon-tracker-<random>`) instead. The backend side is
`POST /v1/presence` and `POST /v1/calls`, on the same `api_base` and token as the
rest of the tracker.

## Config keys

```toml
screenshot_interval_sec = 900
poll_interval_sec = 360
idle_after_sec = 180
pomodoro_focus_sec = 1500
pomodoro_short_break_sec = 300
pomodoro_long_break_sec = 900
pomodoro_long_break_every = 4
pomodoro_clock = true
pomodoro_auto_break = true
pomodoro_auto_focus = false
pomodoro_sound = true
pomodoro_flash = true
pomodoro_ultra_focus = false
music_enabled = false
music_volume = 0.25
music_dir = ""
```

> Sparse sampling: ~10 activities/hour, ~4 screenshots/hour. Idle/activity
> granularity is coarse (6-min buckets) by design. Configs still holding the
> previous defaults (`5` / `300`) auto-migrate to the new values on first
> start; customized values are left untouched.

If no `api_base` is stored in settings, uploader just keeps queue (offline mode).

## Pomodoro

`pomodoro_clock = true` (the default) makes the moon switch **the** cycle
control, and the countdown line under the clock does exactly the same thing:

| State | Knob | Caption | Press |
|---|---|---|---|
| idle | left | `Tap to Launch` | starts tracking **and** a focus |
| focus | right, sky | `Tap to Land` | lands the session, cancels the focus |
| focus ended | left | `Tap for a break` | starts the break, nothing is recorded |
| break | right, amber, moon turned 180° | `Tap to end break` | ends the break, back to idle |

Phases advance only as far as the two auto settings allow
(`pomodoro_auto_break`, default on, and `pomodoro_auto_focus`, default
off): with auto-break on a focus expiry starts the break, and with
auto-focus off a finished break parks in idle until you Launch, so the app
never records time you did not start. A focus expiry lands the session,
which is what keeps **break time out of your report**. Closing the app
forgets the cycle, and nothing new is uploaded: focus time is ordinary
tracked sessions and breaks are the gaps between them.

`pomodoro_clock = false` hides the countdown line and the whole cycle with it:
the switch is a plain tracking toggle again and the window shrinks by the
line's height. Durations and the phase-end cue are inert in that mode.

Durations are the four `pomodoro_*` keys above, edited in minutes from the ⚙
settings screen; changes apply from the next phase.

Auto-start after a break (`pomodoro_auto_focus`) can also be flipped
without the settings screen: the header ⋯ menu has an instant
**Auto-start focus** toggle, and during an Ultra focus break every break
screen shows a centered **Start the next focus automatically** switch
with its outcome line ("Break ends → focus starts on its own" / "Break
ends → waits for your Launch"). Flipping it mid-break — whatever monitor
you are looking at — saves the setting at once, every screen follows
within a tick, and the tracker honors it for that very break, whether it
ends by countdown, End break, or Esc. Leaving the desk? Flip it off on
the break screen and the next focus waits for your Launch instead of
recording your empty chair.

### Phase-end cue

A phase end is hard to miss even with the window covered:

- **Sound:** a short chime, falling for the end of a focus and rising for the
  end of a break. `pomodoro_sound = false` silences it. The tones are tiny
  generated WAVs under `assets/sounds/` (no licence, no download).
- **Flash:** the countdown line pulses three times and the header moon runs a
  short cycle, never moving the layout. `pomodoro_flash = false` turns it off.
- **Snack:** the toast carries a moon/sun icon and stays for 6 seconds.

### Desktop notification

A phase end and a sync failure also try a real OS toast, from the optional
`notifications` extra that the launchers sync by default:

```
uv sync --frozen --extra notifications
# or, from pip:
pip install -e '.[notifications]'
```

Without the extra the app runs normally and the chime plus the snack are the
cue. What the desktop needs varies:

- **Linux** — a notification daemon. GNOME, KDE and most desktops have one; a
  bare window manager or an SSH session does not.
- **macOS** — a signed Python or app bundle. A homebrew Python cannot show
  notifications; the python.org framework can.
- **Windows** — 10 build 10240 or newer, with the `winrt` wheels the extra
  pulls in.

## Background music

Independent of the pomodoro: with `music_enabled = true` music starts when you
Launch and stops when you Land, so breaks and idle time are silent.

Shuffle is taken from, in order:

1. `music_dir` — a folder (or a single file) of your own `.ogg`, `.mp3`,
   `.flac` or `.wav` tracks. Relative paths resolve from the working
   directory.
2. `assets/music/` — 25 bundled CC0 / CC BY space-ambient tracks (see
   `assets/music/CREDITS.md` for authors, sources and licences, and
   `assets/music/catalog.toml` for the machine-readable licence record).
3. a generated drone, if neither of the above has anything playable.

The catalogue is enforced: `python tools/check_music.py` proves that every file
has a row, an allowed licence, a credit and a mono 44.1 kHz encode, and the
test suite runs it.

Tracks are shuffled with no back-to-back repeat and reshuffle when the list is
exhausted; a file that will not decode is skipped. `music_volume` (0-1, default
0.25) sets the level. Upgrading from the earlier `pomodoro_music*` keys is
automatic: the old single file becomes the folder that contains it.

## Permissions

- macOS: allow Screen Recording + Accessibility on first run.
- Linux: needs X11 session + `python3-xlib` deps (auto via PyWinCtl). Wayland = best-effort.
- Windows: no special perms.

## Taskbar icon

On launch the app sets its own taskbar/dock identity (moon icon) instead of
the generic Flet logo. On Linux it also installs a user-scope desktop entry
plus icon, which provides the app-menu launcher:

- `~/.local/share/applications/moon-tracker.desktop`
- `~/.local/share/icons/hicolor/256x256/apps/moon-tracker.png`

Limitation: the prebuilt Flet client pins its window class, so on Wayland
the *running* window icon needs a packaged build (`flet pack`/`flet build`);
the dev entry covers the launcher.

This is idempotent and re-applied every start (self-heals across Flet
upgrades). To remove: delete both files. To skip: set
`MOON_TRACKER_NO_DESKTOP_ENTRY=1`. A future packaged install reuses the same
app id and supersedes the dev entry. Permanent route: `flet build` reads
`assets/icon_linux.png`, `flet pack --icon assets/moon-icon.ico` stamps the
Windows exe (also needed for the pinned-taskbar group icon).
`assets/moon-icon.icns` is generated from `assets/moon-icon.png`
(`ic07`/`ic08`/`ic09` PNG elements); on macOS regenerate with
`iconutil` from a `moon-icon.iconset`.

## Features in progress

Browser **domain** capture (active tab hostname only) is developed on the
`web-extension` branch, not on `main`. See
[`docs/browser-extension-urls.md`](docs/browser-extension-urls.md) for the
feature description, privacy model, and settings toggle.

## Package

```bash
bash tools/build.sh
```

## Legal

Employee monitoring tool. Show Start/Stop state, get consent before rollout.

---

## Contact

Developed by [Dari Dev Team](https://darideveloper.com)

- 🌐 [darideveloper.com](https://darideveloper.com)
- 💬 [WhatsApp](https://api.whatsapp.com/send?phone=5214493402622)
- 📂 [View project in portfolio](https://darideveloper.com/work/track-me-to-the-moon)

---

## Contacto

Desarrollado por [Dari Dev Team](https://darideveloper.com)

- 🌐 [darideveloper.com](https://darideveloper.com)
- 💬 [WhatsApp](https://api.whatsapp.com/send?phone=5214493402622)
- 📂 [Ver proyecto en el portafolio](https://darideveloper.com/work/track-me-to-the-moon)
