# moon-tracker spec

What the product does now, one bullet per behavior. Grouped by capability; the
slug of each section is the vocabulary used by the interface, the code and the
docs. Append or replace one bullet when a story changes behavior.

Extracted from the OpenSpec specs retired on 2026-12-01; the full scenarios stay
in git history at commit `0b7c971` (`git show 0b7c971:openspec/specs/<domain>/spec.md`).

## background-sync

- **Ten-minute chunked sync cadence** — The system SHALL run background sync every 600 seconds with ±30s jitter, draining in order sessions → activities → screenshots, with at most 100 JSON rows per POST and 1 screenshot per POST, bounding each run to ~120s or 10 chunks with leftovers deferred to the next tick.
- **Close flush with user message** — The system SHALL, on app close/quit, stop the collector first then run a blocking flush of up to 30 seconds showing a user-visible "Syncing…" message with remaining count, then exit regardless of remainder. When the sync-pause gate is engaged at close time, the system SHALL skip the flush entirely, keep all rows pending, and show a user-visible "paused — N items kept for next start" message instead.
- **Offline queueing** — The system SHALL keep queueing locally without error when `api_base` is empty or network is unavailable.
- **Activities payload carries url** — The system SHALL include additive `url` (domain, `"(private)"`, or `""`, ≤200 chars) in every `POST /v1/activities` item, keeping sessions → activities → screenshots order, ≤100 rows per POST, and existing ack semantics unchanged.

## browser-extension

- **Single MV3 codebase for Chromium and Firefox** — The extension SHALL ship one MV3 `manifest.json` (with `browser_specific_settings.gecko.id`, ignored by Chrome) and one `background.js` that works unpacked in Chromium-family browsers and Firefox.
- **Domain extraction and privacy marker** — The extension SHALL derive the domain via hostname parsing (lowercased, full hostname with `www.` preserved, ≤200 chars) and substitute `"(private)"` for incognito contexts.

## browser-url-capture

- **Domain-only capture via extension and loopback** — The system SHALL capture the active tab domain (hostname only, never path/query) from a browser extension via a localhost listener and attach it to activity rows.
- **URL recording toggle** — The system SHALL provide a small on/off toggle button for URL recording in the settings UI, defaulting to ON, persisted and honored without restart.
- **Loopback listener behavior** — The system SHALL expose `POST http://127.0.0.1:42813/url` on the loopback interface only, accepting JSON `{domain, ts, browser}` and rejecting malformed input without affecting tracking.

## capture-intervals

- **Activity capture cadence** — The system SHALL record 10 activity rows per hour of continuous running (±1 for boundary timing; one `collect.poll()` + `store.add_activity` per `poll_interval_sec`, default 360s).
- **Screenshot capture cadence** — The system SHALL capture at most 4 screenshots per hour of continuous active (non-idle) running (one `shots.take()` per `screenshot_interval_sec`, default 900s, plus jitter).
- **Screenshot jitter** — The system SHALL add a uniform random delay of 0-120s to each screenshot interval so captures are not wall-clock predictable.
- **First-run defaults for new installs** — The system SHALL create `config.toml` with `poll_interval_sec = 360` and `screenshot_interval_sec = 900` when no config file exists.
- **Existing-install migration to sparse rates** — The system SHALL migrate existing `config.toml` files that still hold the previous defaults (`poll_interval_sec = 5`, `screenshot_interval_sec = 300`) to the new defaults on load and persist the rewritten file.

## debug-panel

- **Debug entry in header** — The system SHALL provide a brand-styled debug button in the Flet header (next to the settings gear) that toggles a full third debug view (same show/hide pattern as settings, not an overlay dialog) and preserves timer, toggle, history, and settings behavior.
- **Manual screenshot now** — The system SHALL provide a Take-screenshot action that captures via the existing screenshot pipeline, attaches to the active session when recording otherwise to the most recent session, queues the row in the outbox, and triggers an immediate screenshots-stage drain, working even when tracking is Stopped; when no session exists yet it SHALL refuse with a hint and queue nothing.
- **Per-type manual send** — The system SHALL provide per-type Send actions (Sessions, Activities, Screenshots, Send all) that run the existing chunked drain with ack-only marking for the selected tables and `reason="manual"`, working even when Stopped; with no `api_base` configured the action SHALL log a skipped entry and leave rows pending.
- **Connection ping** — The system SHALL provide a Test connection action that first attempts `GET {api_base}/health` and on non-2xx/network fallback sends an empty `POST /v1/sessions` probe, logging the HTTP status or error independently of outbox contents without marking any rows uploaded.
- **Live API call log** — The system SHALL maintain a session-only in-memory ring of the last 200 API calls, rendered newest-first as compact rows with tap-to-expand truncated payload/response, updated at least every 2 seconds while the debug view is visible.
- **Token redaction and truncation** — The system SHALL never include the raw API token or Authorization header in any log entry, preview, or copied bundle, and SHALL truncate request previews to 2KB and response previews to 1KB with an explicit truncated marker.
- **Copy bundle and clear** — The system SHALL provide Copy debug bundle (version + pending counts + last sync summary + last 20 log lines, token stripped, via clipboard) and Clear log (empties the ring only, never the outbox).

## dev-data-dir

- **Data-dir override selection** — The system SHALL resolve the data directory (containing `tracker.db` and `shots/`) with precedence `--data-dir` flag > `MOON_TRACKER_DATA_DIR` env > default (`$XDG_DATA_HOME or ~/.local/share` + `/moon-tracker`), normalizing relative inputs against cwd to absolute paths and creating the dir plus `shots/` on start.
- **Per-dir isolation of DB, shots, and settings** — The system SHALL keep `tracker.db` (sessions, activities, screenshots, settings) and `shots/YYYY-MM-DD/HH-MM-SS.jpg` fully inside the resolved data dir, so two processes on different dirs never share rows, credentials, or files; timing intervals remain shared via the global `config.toml`.
- **Dev-mode badge (Flet title + footer, tray title)** — The system SHALL display a dev indicator whenever the resolved data dir differs from the default (after symlink normalization): Flet window title gains suffix `[🧪 <label>]` where `<label>` is the last two path components, the version footer gains `· <absolute path>`, and the tray title gains the same suffix; default runs show no badge.
- **Dev skips OS launcher rewrite** — The system SHALL skip rewriting `~/.local/share/applications/moon-tracker.desktop` and patching the Flet client icon when running on a non-default data dir.
- **Dev-data ignored by git** — The system SHALL ignore the conventional `dev-data/` directory so a repo-local dev environment never pollutes `git status` or gets committed.
- **Debug bundle identifies data dir** — The system SHALL include the resolved absolute data-dir path in the debug `Copy bundle` output so dev vs prod bug reports are distinguishable.

## flet-ui

- **Today's total display** — The system SHALL display the total tracked time for the local calendar day as `HH:MM:SS`, updated every second, under a muted `today` label. The total SHALL include the open session up to now, SHALL count a session that crosses local midnight only for the part that falls inside the day, and SHALL reset to `00:00:00` at local midnight.
- **Stale sessions closed at startup** — The system SHALL end sessions left open by a previous run at their last activity/screenshot timestamp (never at startup time) before background threads start, so a previous run's orphan never counts toward today's total.
- **Start and Stop controls** — The system SHALL provide a single eclipse toggle (pill track with sliding moon knob) that creates and closes rows in the `sessions` table via the existing store functions, captioned "Tap to Launch" while stopped and "Tap to Land" while recording (with Start/Stop retained as tooltips). Launch additionally requires valid DB-backed settings (`api_base` an `http(s)` URL, `api_token` and `user_id` non-empty); tapping Launch with invalid settings refuses the session and directs the user to the gear-icon settings view.
- **Recent sessions history** — The system SHALL show the 10 most recent sessions ordered newest-first, each with a moon-phase leading dot (full when uploaded/synced, crescent when pending), start, end (or "now" if running), and human duration (e.g. `1h 30m`, `45m`), refreshing after Launch/Land and at least every 5 seconds; with no sessions it SHALL show an empty state inviting the user to launch.
- **Small resizable window** — The system SHALL open a desktop window titled "Track Me to the Moon" defaulting to approximately 340x560 pixels that is freely resizable, showing the branded window icon and platform taskbar/dock identity when available (see `taskbar-icon`), with the history area scrolling when content overflows. WHEN running on a non-default data dir (see `dev-data-dir`), the title SHALL append a dev suffix `[🧪 <label>]` where `<label>` is the last two path components (full absolute path shown in the footer).
- **Unchanged background tracking** — The system SHALL continue polling the active app every `poll_interval_sec`, flagging idle via `idle_after_sec`, taking screenshots every `screenshot_interval_sec` (with jitter), and queueing uploads offline — identical to current tray behavior.
- **Version footer in tracker window** — The system SHALL display the runtime version string as a small footer/status line in the Flet tracker window. WHEN running on a non-default data dir, the footer SHALL append `· <absolute data-dir path>`.
- **URL recording toggle in settings** — The system SHALL show a small URL-recording toggle button in the settings view (default ON) that persists immediately and takes effect on the next collector poll without restart, without changing today's total, toggle-launch, or history behavior.
- **Ticker resilience** — A failing UI tick SHALL be logged and SHALL NOT stop the one-second ticker, so the day total and the pomodoro keep updating.

## module-rename

- **Renamed package and distribution** — The system SHALL be distributed as `moon-tracker` with Python package `moon_tracker`, exposing `moon-tracker` and `worktracker` (compatibility alias) console scripts and a `moon-tracker` argparse program name; `import worktracker` SHALL NOT resolve.
- **Renamed config and data directories with migration** — The system SHALL store config under a `moon-tracker` directory and data (database, screenshots) under a `moon-tracker` directory, one-way auto-migrating legacy `worktracker` directories on first use; migration failure SHALL NOT block startup.

## moon-branding

- **Product display name** — The system SHALL present itself as "Track Me to the Moon" in the desktop window title, tray titles, toast notifications, and package description, while the Python package is `moon_tracker` (the display string is never used as an import name).
- **Lunar Minimal and Paper Moon themes** — The system SHALL define a Lunar Minimal dark theme and a Paper Moon light theme sharing one sky-blue accent, applied via `page.theme` / `page.dark_theme`, defaulting to `ThemeMode.SYSTEM` with a manual override button cycling dark and light.
- **Night-sky header** — The system SHALL render a fixed deep-navy header in both themes containing a moon-phase glyph, a monospace elapsed timer, recording status, a sync line, and a star row, with all glyphs pinned to explicit light colors so they stay visible in light mode.
- **Eclipse toggle control** — The system SHALL provide a single pill-track toggle with a sliding moon knob (animated position) and a caption reading "Tap to Launch" when stopped and "Tap to Land" when recording, preserving the existing settings-gate (invalid settings redirect to the settings view without starting) and session create/close semantics.
- **Moon icon assets** — The system SHALL ship a geometric crescent-on-disc moon icon (`assets/moon-icon.png` plus 256px, `.ico`, and `.icns` variants) used for the tray icon (with a sky ring overlay while recording), the per-platform taskbar/dock identity (Flet window icon via `.ico` on Windows; cached-client icon patch plus `FLET_APP_ID` and an auto-installed `.desktop` entry on Linux; cached-bundle icon patch on macOS, best-effort), and the PyInstaller `--icon` build flag, with a drawn fallback if an asset is missing. All icon-identity work is best-effort and SHALL never prevent the window from opening.
- **Shared recording/sync glyph language** — The system SHALL derive header moon, toggle knob, tray title suffix, and history-row dots from one shared helper module so all surfaces agree on recording and sync state.

## pomodoro

- **Tappable pomodoro line** — The system SHALL show a compact countdown line under the main clock that previews the next phase as `▸ Focus MM:SS` or `▸ Break MM:SS`, and shows a running phase as `Focus MM:SS` / `Break MM:SS` with the remaining time of the focus, short-break or long-break phase.
- **Focus starts and lands tracking** — Starting a focus SHALL start a tracking session through the same gate as Launch, and a focus expiry SHALL land it, so break time is never recorded as work.
- **Auto advance** — A phase end SHALL follow two settings in the Pomodoro card: `pomodoro_auto_break` (default on) starts the break when a focus expires, entering the break screen when Ultra focus is on, and `pomodoro_auto_focus` (default off) starts the next focus through the Launch gate when a break ends. With auto-break off a finished focus SHALL park as a pending `▸ Break` line that one tap starts; with auto-focus off a break that ends SHALL return the cycle to idle and record nothing until Launch. Tapping a running focus still aborts it, and starting tracking still ends a break.
- **Ultra focus break screen** — With `pomodoro_ultra_focus` on (default off, and surfaced only while `pomodoro_clock` is on) a break SHALL start a separate break-screen process, about half a second after the phase cue, that covers every monitor with one top-most undecorated window showing the break countdown as the hero, the day's tracked total and the next focus, centred on the primary monitor, and that holds the keyboard on that window while leaving the pointer free, so the screen's own End break button stays clickable; the tracker's own window SHALL NOT be resized, moved or redecorated, and the same setting SHALL be reachable from a header lock that is amber while on and a settings switch that greys out with the clock. Every break screen SHALL also show a centered "Start the next focus automatically" switch with an outcome line naming how the break ends; flipping it on any monitor SHALL persist `pomodoro_auto_focus` at once, all screens SHALL follow within a tick via the shared config file, and the tracker SHALL adopt the flip before deciding at natural expiry and at an early end alike, with a torn config read during a sibling write skipped and retried rather than defaulted. The header menu SHALL carry an instant Auto-start focus toggle mirroring the same setting, visible only while the pomodoro clock is on.
- **Break screen exit** — The break screen SHALL end on `End break`, on tapping the pomodoro line, on holding Esc for three seconds, when its countdown reaches zero, and when the tracker itself exits, and every exit SHALL start the next focus with the input grab released by the process going away; a session that cannot take a global grab (Wayland) SHALL show the screen without claiming a lock, and a screen that cannot start SHALL leave the phase to its snack and chime; a session whose client dies before the countdown ends SHALL be respawned by the tracker a few times with backoff inside the same break, and only when the retries run out, or the break is nearly over, does a death end the break.
- **Long-break cadence** — Every `pomodoro_long_break_every` completed focus phases (default 4) the next break SHALL use `pomodoro_long_break_sec` (default 900) instead of `pomodoro_short_break_sec` (default 300).
- **Break screen after a natural end** — A break SHALL start its screens afresh even when the previous break expired on its own; spawn state SHALL NOT carry across breaks, and a spawn that cannot happen SHALL be logged instead of skipped silently.
- **Durations apply from the next phase** — The four `pomodoro_*` keys (defaults 1500 / 300 / 900 / 4) SHALL be edited in minutes from the settings screen and apply from the next phase; nothing is persisted, so closing the app forgets the cycle, and each phase end SHALL show an in-app toast plus a desktop notification when the optional `notifications` extra is installed.
- **Clock-off gate** — With `pomodoro_clock` off, the settings screen SHALL hide the four duration fields and their hint, SHALL disable the sound and flash switches with a muted note, and SHALL save without validating or persisting the hidden values.
- **One control for the cycle** — With `pomodoro_clock` on (default) the moon switch and the countdown line SHALL perform the same action, the knob SHALL rest left when idle and right through both a break and a focus, its moon turning half a turn while the break runs, and the caption SHALL name the next step (`Tap to Launch`, `Tap to Land`, `Tap to end break`); with it off the countdown line SHALL be hidden, the height budget SHALL drop by the line, and the switch SHALL be a plain tracking toggle.
- **Phase-end cue** — A phase end SHALL play a generated two-note chime (falling for a focus, rising for a break), pulse the countdown line and cycle the header moon for about 1.3 s, and show a six-second snack with an icon; `pomodoro_sound` and `pomodoro_flash` SHALL silence only their own layer.
- **Hero swap** — While a focus or break phase runs, the countdown SHALL take the hero slot at display size and today's total SHALL drop to the small line as `today <total>`; in every other state the total SHALL stay hero, and turning `pomodoro_clock` off SHALL restore it.

## music

- **Background music follows recording** — With `music_enabled` on, music SHALL play while a tracking session runs and stop when it lands, independent of the pomodoro clock, at `music_volume` (default 0.25); breaks and idle SHALL be silent.
- **Playlist order and failure** — Tracks SHALL come from `music_dir` (a folder or a single file) when it has playable audio, else from 25 bundled CC0 / CC BY space-ambient tracks catalogued in `assets/music/catalog.toml` and credited in `assets/music/CREDITS.md`, else from a generated drone; they SHALL shuffle without a back-to-back repeat, reshuffle when exhausted, and skip a file that will not decode.
- **Catalogue is verified** — Every bundled `.ogg` SHALL have a `catalog.toml` row carrying an allowed licence (CC0-1.0 or CC-BY-4.0) and a `CREDITS.md` entry, and SHALL decode as mono 44.1 kHz audio between 60 and 600 seconds; `tools/check_music.py` SHALL fail on any mismatch and the test suite SHALL run it.
- **Legacy music keys** — The earlier `pomodoro_music`, `pomodoro_music_volume` and `pomodoro_music_file` keys SHALL load into `music_enabled`, `music_volume` and the folder containing that file.

## portable-launchers

- **Windows double-click launcher** — The system SHALL provide a `run.bat` at repo root that bootstraps and starts the tracker with no manual venv steps. All CLI arguments SHALL be forwarded to the app, so `run.bat --data-dir dev-data` selects an isolated data dir.
- **Linux launcher with session warning** — The system SHALL provide an executable `run.sh` at repo root with the same bootstrap flow plus Linux-specific checks. All CLI arguments SHALL be forwarded to the app (`python -m moon_tracker "$@"`), so `./run.sh --data-dir dev-data` selects an isolated data dir.
- **Pull-to-update flow** — The system SHALL support updating by `git pull --ff-only` followed by launcher re-sync, with user data preserved.
- **Reproducible lockfile** — The system SHALL commit a `uv.lock` generated from `pyproject.toml` so teammate machines resolve identical dependency versions.

## settings-screen

- **Gear-icon entry to settings** — The system SHALL show a gear icon at the top-left of the home view that navigates to a settings view, which provides a Back action returning to home. Field values are repopulated from the database on every navigation to settings.
- **Editable identity fields with strict validation** — The settings view SHALL provide editable `api_base`, `user_id`, `display_name` and `meet_url` fields plus a single Save that commits atomically, enforcing on Save that `api_base` is an `http(s)` URL, `user_id` is non-empty after trimming, and `meet_url` is empty or an `http(s)` URL; invalid input blocks the entire save (no field is written) and shows which field failed.
- **Masked token with Change flow** — The `api_token` field SHALL render as a non-revealing password input showing only bullets after a value is saved, with editing disabled until the user taps an explicit Change action that clears it to an empty input; saving from the Change state overwrites the stored token, and empty-token saves are rejected.
- **Incomplete-settings hint on home** — The home view SHALL show a persistent "settings incomplete" hint whenever any of the required identity keys fails validation, pointing at the gear icon, until settings become valid.

## settings-storage

- **Settings singleton table** — The system SHALL persist exactly the keys `api_base`, `api_token`, `user_id`, `display_name`, `meet_url`, and `record_urls` in a `settings(key TEXT PRIMARY KEY, value TEXT)` table inside `tracker.db`, auto-created on connect alongside existing tables. `record_urls` holds `"1"` (on) or `"0"` (off) and defaults to `"1"` when never written; `display_name` and `meet_url` are optional and read as `""`.
- **Settings accessors** — The system SHALL provide `get_setting(con, key)`, `set_setting(con, key, value)`, and `get_settings_dict(con)` helpers where missing keys read as `""` (except `record_urls`, which reads as `"1"`), written values are stored trimmed, and every write commits immediately. `set_setting(con, "record_urls", value)` SHALL reject values other than `"1"`/`"0"` (and boolean-equivalent trimmed inputs mapped by the UI layer) with an error.
- **Readers observe latest saved values** — Background upload and collector cycles SHALL read settings from the database on each cycle rather than relying on a cached dict, so a UI save is visible to the next cycle without restart.

## sync-pause

- **Pause gate blocks automatic uploads** — The system SHALL provide a runtime sync-pause gate that, while engaged, prevents the scheduled background loop from starting any new upload run and prevents an in-flight run from issuing new POSTs beyond the current chunk boundary.
- **Resume triggers an immediate drain** — The system SHALL, on transitioning from paused to enabled, start one drain run immediately rather than waiting for the next scheduled tick.
- **Pause is runtime-only and resets on start** — The system SHALL initialize the pause gate to enabled on every app start and SHALL NOT persist the paused state across restarts.
- **Manual sends are an explicit override** — The system SHALL treat Debug-panel manual actions (per-table send, send-all, manual screenshot upload, connection test) as explicit user intent that bypasses the pause gate, and the UI SHALL NOT present them as blocked.
- **Pause control and status in both frontends** — The system SHALL expose a pause/resume toggle in the Flet window and in the tray menu backed by the same shared gate instance, and both frontends SHALL display an explicit paused status (including pending count) that takes precedence over the normal pending/synced/failed text.

## sync-reliability

- **Outbox tracking per row** — The system SHALL persist `uploaded`, `upload_attempts`, `last_error`, `uploaded_at` on sessions, activities, and screenshots, query pending rows as `WHERE uploaded=0 ORDER BY id ASC`, and fix the current newest-first/broken-`synced_activities` behavior.
- **Ack-only marking with idempotency** — The system SHALL send `client_id` (`{table}:{id}`) with every row, and mark rows `uploaded=1` with `uploaded_at` timestamp only for ids listed in a valid ack body (`200` + `ok:true` + `accepted` list); partial acks mark only accepted ids and anything else marks nothing. Fallback: `200` + `ok:true` with no `accepted` list (all-or-nothing backend) marks the whole chunk uploaded.
- **Retry forever with failure classification** — The system SHALL retry unsent rows forever across restarts, treat 5xx/timeout/429 as retryable, treat other 4xx as auth/config pauses (no hot retry, surface settings hint), and write one `sync_runs` ledger row per run with counts and error.
- **Throttled failure notification** — The system SHALL raise an OS-level notification on sync failure at most once per calendar day per failure kind, mirrored in-app when the window is open.
- **Screenshot retention and cleanup** — The system SHALL keep uploaded screenshot JPEGs for 7 days after ack, then a daily cleanup pass deletes the files and their rows; unsent rows and files are never auto-deleted. The daily cleanup pass SHALL run on its own daily gate independent of upload activity, including while the sync-pause gate is engaged.
- **Thread-safe store access** — The system SHALL serialize all SQLite access through a shared lock so collector inserts and sync reads/marks cannot interleave corruptly.

## taskbar-icon

- **Linux X11 taskbar icon** — The system SHALL, on Linux, copy `assets/moon-icon-256.png` over the resolved Flet desktop client's `data/app_icon.png` before `ft.run`, so the client's `gtk_window_set_default_icon` renders the moon icon. Resolution MUST go through `flet_desktop.ensure_client_cached()` (no hardcoded client version or flavor). The step is best-effort and SHALL never prevent the window from opening.
- **Linux desktop identity with auto-installed entry** — The system SHALL, on Linux GUI launches, set `FLET_APP_ID=moon-tracker` before `ft.run` and auto-install a matching user-scope desktop entry plus icon: `~/.local/share/applications/moon-tracker.desktop` (`Name=Track Me to the Moon`, `Exec` pointing at the repo `run.sh`, `Path` the repo root, `Icon=moon-tracker`, `StartupWMClass=moon-tracker`) and `~/.local/share/icons/hicolor/256x256/apps/moon-tracker.png`, followed by best-effort `update-desktop-database` and `gtk-update-icon-cache` runs. Installation is idempotent, skipped in CLI modes (`--once`, `--shot`, `--version`), suppressed by `MOON_TRACKER_NO_DESKTOP_ENTRY=1`, and SHALL never prevent the window from opening. Known limitation (verified against flet-desktop-light-1.0.1): the prebuilt client pins its WM_CLASS/app id, so `FLET_APP_ID` names the process but the entry matches the app-menu launcher, not the running window; a Wayland running-window icon requires a packaged build.
- **Windows window icon** — The system SHALL pass `assets/moon-icon.ico` (not the PNG) to `page.window.icon` on Windows.
- **macOS dock icon (best-effort)** — The system SHALL attempt, on macOS, to replace the recognized icon resource inside the cached Flet client `.app` bundle with the moon `.icns` before `ft.run`; if the bundle layout is unrecognized the step is skipped silently. The step SHALL never prevent the window from opening.

## team-presence

- **Live presence heartbeat and roster** — While the app runs it SHALL post a presence heartbeat every 5 seconds carrying its display name and whether it is tracking; the roster SHALL list only users who are tracking and whose last heartbeat is at most 15 seconds old, so a stopped or closed app leaves the list without any cleanup pass.
- **Team view** — The system SHALL provide a Team view reached from a people icon in the header that lists the roster with each teammate's display name and a call action, marks the caller's own row, and shows an offline note when the heartbeat cannot be sent.
- **One-to-one call ring** — A call SHALL be created against another token owner with the caller's link, ring the callee with an in-app dialog, a toast and a looping chime until it is accepted, declined or the 45-second expiry passes, and then open the same link in both browsers only on accept; declined, expired and unanswered calls SHALL open nothing.
- **Ring dialog per call** — Every new call SHALL show its own ring dialog, even when an earlier call in the same session was already accepted or closed.
- **Same link for both sides** — The caller SHALL send its stored Meet link and, when it has none, a freshly minted Jitsi room, so the invitation carries one room URL that both sides open.
- **Authenticated presence and call endpoints** — The backend SHALL serve `/v1/presence` (heartbeat, roster and my pending ring) and `/v1/calls` (create, accept, decline, status) behind the same Bearer token as ingest, deriving the caller from the token owner and ignoring any identity in the body.

## version-identity

- **Runtime version string** — The system SHALL expose a version string of the form `<branch>@<short-hash> <date>` derived from git at runtime, falling back to `unknown` outside a git checkout.
- **CLI exposes version** — The system SHALL support `python -m moon_tracker --version` printing the version string and exiting zero.
