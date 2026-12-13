"""Live team presence and one-to-one calls: one poll, one state dict.

The UI owns the clock; this module answers "post my heartbeat", "ring this
teammate" and "what did my call do", and keeps `state["presence"]` as the only
thing the views read. A network or backend problem leaves the last good roster
in place instead of raising into the one-second tick that drives the window.
"""
from __future__ import annotations

import logging
import uuid

from . import api, store

log = logging.getLogger("moon_tracker.presence")

POLL_SEC = 5
JITSI_ROOM = "https://meet.jit.si/moon-tracker-{room}"

_EMPTY = {"online": False, "roster": [], "ring": None, "outgoing": None, "error": ""}


def _settings(con) -> dict:
    """Read fresh every cycle, so a settings Save applies without a restart."""
    s = store.get_settings_dict(con)
    return {
        "api_base": s.get("api_base", "").strip(),
        "token": s.get("api_token", "").strip(),
        "display_name": s.get("display_name", "").strip(),
        "meet_url": s.get("meet_url", "").strip(),
    }


def link_for_call(meet_url: str) -> str:
    """The caller's own Meet room, or a fresh Jitsi room when none is set."""
    meet = (meet_url or "").strip()
    return meet or JITSI_ROOM.format(room=uuid.uuid4().hex[:8])


def _blank(state) -> dict:
    state.setdefault("presence", dict(_EMPTY))
    return state["presence"]


class Poller:
    """One cycle: my heartbeat, then the state of the call I placed."""

    def __init__(self, con, state, post=api.post_object, emit=None):
        self._con = con
        self._state = state
        self._post = post
        self._emit = emit
        self._presence = _blank(state)

    def tick(self) -> None:
        s = _settings(self._con)
        if not s["api_base"] or not s["token"]:
            self._presence.clear()
            self._presence.update(_EMPTY)
            return
        res = self._post(
            "/v1/presence", s["api_base"], s["token"],
            {"display_name": s["display_name"],
             "tracking": bool(self._state.get("running"))},
            emit=self._emit,
        )
        if res.ok and isinstance(res.data, dict):
            self._presence["online"] = True
            self._presence["roster"] = res.data.get("roster") or []
            self._presence["ring"] = res.data.get("ring")
            self._presence["error"] = ""
            policy = res.data.get("policy")
            if isinstance(policy, dict) and "always_record" in policy:
                try:
                    store.set_policy_always_record(self._con, bool(policy["always_record"]))
                except Exception:
                    pass  # a cache write never breaks the heartbeat
        else:
            self._presence["online"] = False
            self._presence["error"] = res.error
        outgoing = self._presence.get("outgoing")
        if isinstance(outgoing, dict) and outgoing.get("state") == "ringing":
            self._read_outgoing(s, outgoing)

    def _read_outgoing(self, s: dict, outgoing: dict) -> None:
        """The caller's only way to learn the answer: polling the call."""
        res = self._post("/v1/calls", s["api_base"], s["token"],
                         {"action": "status", "id": outgoing.get("id")},
                         emit=self._emit)
        if res.ok and isinstance(res.data, dict) and isinstance(res.data.get("call"), dict):
            outgoing.update(res.data["call"])


def place_call(con, state, callee: str, post=api.post_object, emit=None):
    """Ring `callee`; remember the call so the next tick learns the answer."""
    s = _settings(con)
    p = _blank(state)
    if not s["api_base"] or not s["token"]:
        p["error"] = "no api_base"
        return None
    res = post("/v1/calls", s["api_base"], s["token"],
               {"action": "create", "callee": callee, "link": link_for_call(s["meet_url"])},
               emit=emit)
    call = res.data.get("call") if res.ok and isinstance(res.data, dict) else None
    if isinstance(call, dict):
        p["outgoing"] = dict(call)
        p["error"] = ""
        return p["outgoing"]
    p["error"] = res.error or "call failed"
    return None


def answer(con, state, action: str, call_id, post=api.post_object, emit=None) -> bool:
    """Accept or decline the ring I am holding; the next tick clears the roster view."""
    s = _settings(con)
    res = post("/v1/calls", s["api_base"], s["token"],
               {"action": action, "id": call_id}, emit=emit)
    if res.ok and isinstance(res.data, dict) and isinstance(res.data.get("call"), dict):
        _blank(state)["ring"] = None
        return True
    _blank(state)["error"] = res.error or f"{action} failed"
    return False


def loop(con, state, stop, interval: float = POLL_SEC, post=api.post_object, emit=None):
    """Poll until `stop` is set; the UI reads `state["presence"]` on its own tick."""
    if emit is None:
        try:
            from . import debuglog

            emit = debuglog.append
        except Exception:
            emit = None
    poller = Poller(con, state, post=post, emit=emit)
    while not stop.is_set():
        try:
            poller.tick()
        except Exception as exc:  # a poll must never kill the thread
            log.warning("presence poll failed: %s", exc)
        if stop.wait(interval):
            return
