# Presence by heartbeat and a caller-built call link

Decided: 2026-12-05
Because: the app could not show who is working or call them, and the backend cannot read the caller's local settings, so the room has to travel with the call.
Alternatives: a socket per user (more moving parts for a 10 s target); presence rows with no staleness cut (a crashed app stays listed forever); the backend minting the Jitsi room (needs a fallback URL in server config); one fixed room for the team (everyone lands in the same call).
Consequence: `Presence` keeps one row per token owner, live 15 s; `Call` carries the caller's link and a 45 s expiry; a client with no Meet link sends a fresh `meet.jit.si/moon-tracker-8hex` room and both sides open whatever the call stores. Rows key on the username like every other ingest table.
