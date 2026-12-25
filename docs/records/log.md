# Log

## today-total-counter — 2026-12-01
Shipped: the hero counter shows today's tracked time (`HH:MM:SS`, local midnight clipped, open session counted to now) instead of the loop timer; the per-loop duration stays in the first history row.

## retire-openspec — 2026-12-01
Shipped: folded 70 requirements into `docs/records/spec.md` (75 bullets, 17 capabilities) plus the pomodoro section OpenSpec never covered, removed `openspec/` and its 10 agent shims, and anchored the repo with the daridev block — `c05d2ed`, merged to `main`, 113 tests green.
Decided: docs/decisions/0001-retire-openspec.md

## focus-audio-toasts — 2026-12-01
Shipped: 25 hand-verified CC0 / CC BY focus tracks behind a checked catalogue, the missing-extra warning for real OS toasts, and the clock-off settings gate — `1d2d82e`, merged to `main`, 161 tests green, re-review passed locally.
Decided: docs/decisions/0002-bundled-music-licensing.md

## team-presence-calls — 2026-12-05
Shipped: live presence (5 s heartbeat, 15 s roster) and one-to-one calls (45 s ring, 1 s chime loop, one Meet or Jitsi link opened on both sides) — backend `08014b5` on master, desktop `b655ffb` on main, 48 + 177 tests, 8 probes re-run against main before review.
Decided: docs/decisions/0003-presence-and-call-links.md


## frozen-clock-ticker-guard — 2026-12-06
Shipped: the ring dialog is rebuilt per call and the UI ticker logs instead of dying, so neither a second call nor an unexpected UI error can freeze the day total or the pomodoro — `29915ea`, 178 tests green; the in-app two-ring probe is still pending.
Decided: docs/decisions/0004-ring-dialog-and-ticker-guard.md

## break-knob-cue — 2026-12-06
Shipped: the break knob rests at the right end with the waning crescent turned 180° on the knob and in the header, and every cue keeps its device open 0.8 s past the file so a suspended or Bluetooth sink is heard; a cue that cannot play now logs its reason — `8bc9c41` on main, 180 tests green, the break-end chime confirmed on the merged build.

## ultra-focus — 2026-12-09
Shipped: the break screen is its own disposable process — full-desktop coverage, self-undecorated, keyboard held with Esc read from the grab, pointer free so End break clicks — plus `pomodoro_auto_break` (on) and `pomodoro_auto_focus` (off) in the Pomodoro card — `fc550fe` on main, 210 tests green, self-review pass · local — prod unproven.
Decided: docs/decisions/0005-break-screen-process.md

## break-screen-respawn — 2026-12-13
Shipped: a break screen whose client dies at startup (GL resize race) exits (4) instead of masquerading as a finished break, and the tracker respawns it up to 3 times with 2/4/8 s backoff inside the same break — `64bda68`+`3ab8ba5` on main, 216 tests green, self-review changes-requested on the first single-retry version then fixed; a race-hit recovery is unit-proven, not yet live-proven.

## break-screen-natural-expiry — 2026-12-13
Shipped: break screens now open on every break — spawn state clears when a break ends naturally (long break included), a skipped spawn logs instead of vanishing, and user exits name their source (button/Esc/orphan) — `915f1c3` on main, 38 break/pomodoro tests green plus a 4-cycle drive, self-review pass · local — prod unproven; p5 manual-confirmed by you with live log labels, no screenshot.

## pomodoro-hero-swap — 2026-12-14
Shipped: the pomodoro countdown takes the hero slot while a focus or break runs and today's total drops to the small line as `today <total>` — `15525ea` on main, 257 tests green, self-review pass · local — prod unproven, screenshots p2/p3.

## stale-session-sweep — 2026-12-25
Shipped: startup closes previous-run orphan sessions at their last activity/screenshot timestamp so a stale open session never counts toward today's total — `272ed9f` on daridev, 259 tests green, self-review pass · local — prod unproven, session 425 corrected in prod and local DBs.
