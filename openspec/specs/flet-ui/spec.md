## Requirements

### Requirement: Today's total display

The system SHALL display the total tracked time for the local calendar day as `HH:MM:SS`, updated every second, under a muted `today` label. The total SHALL include the open session up to now, SHALL count a session that crosses local midnight only for the part that falls inside the day, and SHALL reset to `00:00:00` at local midnight.

#### Scenario: Total keeps climbing across a Launch

- **WHEN** 30 minutes are already tracked today and the user taps Launch
- **THEN** the number shows `00:30:00` and climbs, instead of resetting to `00:00:00` (within 1s tolerance)

#### Scenario: Total survives Land

- **WHEN** the user taps Land
- **THEN** the number keeps today's total and stops changing, the status shows Stopped, and the closed session's own duration shows in the first history row

#### Scenario: Total clips at local midnight

- **WHEN** a session started yesterday is still recording across local midnight
- **THEN** the number drops to the time recorded since midnight, not the whole session

#### Scenario: Total is restored on restart

- **WHEN** the app starts after a restart later the same day
- **THEN** the number shows the time already tracked today instead of `00:00:00`

### Requirement: Start and Stop controls

The system SHALL provide a single eclipse toggle (pill track with sliding moon knob) that creates and closes rows in the `sessions` table via the existing store functions, captioned "Tap to Launch" while stopped and "Tap to Land" while recording (with Start/Stop retained as tooltips). Launch additionally requires valid DB-backed settings (`api_base` an `http(s)` URL, `api_token` and `user_id` non-empty); tapping Launch with invalid settings refuses the session and directs the user to the gear-icon settings view.

#### Scenario: Launch creates a session

- **WHEN** settings are valid and the user taps Launch while stopped
- **THEN** a new `sessions` row is created with `started_at` set and `ended_at` NULL, and the status indicator shows Recording

#### Scenario: Land closes the session

- **WHEN** the user taps Land while recording
- **THEN** the current session row gets `ended_at` set and the status indicator shows Stopped

#### Scenario: Toggle dispatches on state, not disabled buttons

- **WHEN** the tracker is already recording
- **THEN** tapping the toggle lands (stops); and WHEN stopped, tapping launches (starts); no disabled-button states are shown

#### Scenario: Launch refused with invalid settings

- **WHEN** the user taps Launch while any of `api_base`, `api_token`, or `user_id` fails validation
- **THEN** no session row is created, recording does not start, and the UI directs the user to settings

### Requirement: Recent sessions history

The system SHALL show the 10 most recent sessions ordered newest-first, each with a moon-phase leading dot (full when uploaded/synced, crescent when pending), start, end (or "now" if running), and human duration (e.g. `1h 30m`, `45m`), refreshing after Launch/Land and at least every 5 seconds; with no sessions it SHALL show an empty state inviting the user to launch.

#### Scenario: History lists recent sessions

- **WHEN** three sessions exist and the user opens the window
- **THEN** all three appear newest-first with correct start/end/duration

#### Scenario: History updates after Land

- **WHEN** the user lands the current session
- **THEN** the just-ended session appears at the top of the list within 5 seconds

#### Scenario: Running session shows open end

- **WHEN** a session is currently recording
- **THEN** its history row shows start plus an open marker (e.g. `09:00 → now`) instead of a fixed end time

#### Scenario: Rows show sync state

- **WHEN** uploads are pending
- **THEN** unsynced rows show the crescent dot; and WHEN fully synced, rows show the full-moon dot

#### Scenario: Empty history invites launch

- **WHEN** no sessions exist
- **THEN** the list shows "No sessions yet — tap the moon to launch 🚀" instead of a blank area

### Requirement: Small resizable window

The system SHALL open a desktop window titled "Track Me to the Moon" defaulting to approximately 340x560 pixels that is freely resizable, showing the branded window icon and platform taskbar/dock identity when available (see `taskbar-icon`), with the history area scrolling when content overflows. WHEN running on a non-default data dir (see `dev-data-dir`), the title SHALL append a dev suffix `[🧪 <label>]` where `<label>` is the last two path components (full absolute path shown in the footer).

#### Scenario: Default size and resize

- **WHEN** the app launches
- **THEN** the window is approximately 340x560 with the branded title; and WHEN the user drags the window edge, the layout reflows and the history list scrolls instead of clipping

#### Scenario: Branded taskbar identity

- **WHEN** the app launches
- **THEN** the window titlebar and the platform taskbar/dock entry use the branded moon identity when available

#### Scenario: Dev title is labeled

- **WHEN** the app launches with `--data-dir dev-data`
- **THEN** the window title contains `[🧪` plus the short label while keeping the approximately 340x560 size and resize behavior

### Requirement: Unchanged background tracking

The system SHALL continue polling the active app every `poll_interval_sec`, flagging idle via `idle_after_sec`, taking screenshots every `screenshot_interval_sec` (with jitter), and queueing uploads offline — identical to current tray behavior.

#### Scenario: Activities still recorded

- **WHEN** a session is recording for 10 seconds with default 5s poll
- **THEN** at least one `activities` row exists for that session

### Requirement: Version footer in tracker window

The system SHALL display the runtime version string as a small footer/status line in the Flet tracker window. WHEN running on a non-default data dir, the footer SHALL append `· <absolute data-dir path>`.

#### Scenario: Footer shows current version

- **WHEN** the user opens the tracker window inside the repo
- **THEN** a footer line shows the version string (e.g. `main@a1b2c3d 2026-09-29`) without altering today's total, history, or settings behavior

#### Scenario: Footer degrades gracefully

- **WHEN** the version string is `unknown`
- **THEN** the footer shows `unknown` and all other UI functions work normally

#### Scenario: Dev footer shows data dir

- **WHEN** the user opens the tracker window with `--data-dir dev-data`
- **THEN** the footer line shows `<version> · <absolute path to dev-data>` without altering today's total, history, or settings behavior

### Requirement: URL recording toggle in settings

The system SHALL show a small URL-recording toggle button in the settings view (default ON) that persists immediately and takes effect on the next collector poll without restart, without changing today's total, toggle-launch, or history behavior.

#### Scenario: Toggle round-trips

- **WHEN** the user opens settings, flips URL recording OFF, closes, and reopens settings
- **THEN** the toggle still shows OFF and subsequent browser activity rows store `url = ""`

#### Scenario: Invalid settings still gate Launch independently

- **WHEN** URL recording is ON but `api_base`/`api_token`/`user_id` are invalid
- **THEN** Launch is still refused and directed to settings per existing rules; the URL toggle state does not bypass validation
