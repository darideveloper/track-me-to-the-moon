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

Contributors: `uv sync --frozen --extra dev` then `uv run --frozen --extra dev pytest` to run the test suite.

Config, data, and shots dirs are auto-created on first start.

- Linux: `~/.config/moon-tracker/config.toml`, `~/.local/share/moon-tracker/tracker.db`, shots under `~/.local/share/moon-tracker/shots/YYYY-MM-DD/` (legacy `worktracker` dirs auto-migrate on first start)
- macOS: same as Linux (`~/.config/...`, `~/.local/share/...`)
- Windows: `%USERPROFILE%\.config\moon-tracker\config.toml`, `%USERPROFILE%\.local\share\moon-tracker\tracker.db`, shots under `%USERPROFILE%\.local\share\moon-tracker\shots\YYYY-MM-DD\`

`$XDG_CONFIG_HOME` / `$XDG_DATA_HOME` ( `%XDG_CONFIG_HOME%` / `%XDG_DATA_HOME%` on Windows) override the defaults when set.

## Settings

Identity and API settings (`api_base`, `api_token`, `user_id`) live in the
database (`settings` table in `tracker.db`) and are edited from the ⚙
settings screen in the Flet window (Save validates: `api_base` must be an
`http(s)` URL, token and employee ID non-empty; tracking can't Start until
valid). The token shows as `••••` after save and changes only via Change.
Leftover copies of those keys in old `config.toml` files are ignored.
Deleting `tracker.db` resets settings. Timing intervals stay in `config.toml`.

## Config keys

```toml
screenshot_interval_sec = 900
poll_interval_sec = 360
idle_after_sec = 180
pomodoro_focus_sec = 1500
pomodoro_short_break_sec = 300
pomodoro_long_break_sec = 900
pomodoro_long_break_every = 4
pomodoro_sound = true
pomodoro_flash = true
pomodoro_music = false
pomodoro_music_volume = 0.25
pomodoro_music_file = ""
```

> Sparse sampling: ~10 activities/hour, ~4 screenshots/hour. Idle/activity
> granularity is coarse (6-min buckets) by design. Configs still holding the
> previous defaults (`5` / `300`) auto-migrate to the new values on first
> start; customized values are left untouched.

If no `api_base` is stored in settings, uploader just keeps queue (offline mode).

## Pomodoro

A compact countdown under the main clock runs a session-only focus/break
cycle: click it to start the next focus (or break), click a running phase to
stop it. A focus phase starts tracking (Launch); when it expires the session
is landed, so **break time is never recorded as work**. Phases never advance
on their own. Closing the app forgets the cycle, and nothing new is uploaded:
focus time is ordinary tracked sessions and breaks are the gaps between them.

Durations are the four `pomodoro_*` keys above, edited in minutes from the ⚙
settings screen; changes apply from the next phase.

### Phase-end cue

A phase end is hard to miss even with the window covered:

- **Sound:** a short chime, falling for the end of a focus and rising for the
  end of a break. `pomodoro_sound = false` silences it. The tones are tiny
  generated WAVs under `assets/sounds/` (no licence, no download).
- **Flash:** the countdown line pulses three times and the header moon runs a
  short cycle, never moving the layout. `pomodoro_flash = false` turns it off.
- **Snack:** the toast carries a moon/sun icon and stays for 6 seconds.

The desktop notification is still attempted, but it depends on an OS backend
that many Linux desktops do not provide; the chime is what actually plays.

### Focus music

`pomodoro_music = true` plays a generated ambient drone (45 s seamless loop,
built once into `<data-dir>/ambient.wav`) while a phase runs: full volume in a
focus, ducked to 30% in a break, silent when nothing is counting down.
`pomodoro_music_volume` sets the focus level (0.25 by default), and
`pomodoro_music_file` points at your own track instead of the built-in bed.
Relative paths are resolved from the working directory; leave it blank to use
the generated loop. Music is off by default and never plays during plain
tracking (Launch without a pomodoro phase).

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
