# Bundle only licence-verified CC0 / CC BY 4.0 music

Decided: 2026-12-01
Because: the playlist ships inside a public repository, so every file must be
redistributable and attributable; archive.org subject tags proved unreliable,
and uploads of commercial releases were tagged with free licences.
Alternatives: CC0 only (too thin a pool for 20+ calm tracks), download on first
use (network at enable time, URL rot), procedural beds only (no real melody).
Consequence: `assets/music/catalog.toml` is the licence record, and
`tools/check_music.py`, run by the suite, fails on any bundled file without a
row, an allowed licence, a CREDITS entry or a mono 44.1 kHz 60-600 s encode.
New tracks go through the same hand verification.
