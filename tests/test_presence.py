"""The 5 s presence poll: settings, link fallback, one tick, the outgoing read."""
import threading

from moon_tracker import api, debuglog, presence, store


class FakePost:
    """Records each POST and answers from a queue of bodies."""

    def __init__(self, answers=()):
        self.calls = []
        self.answers = list(answers)

    def __call__(self, path, base, token, payload, emit=None):
        self.calls.append({"path": path, "base": base, "token": token, "payload": payload})
        body = self.answers.pop(0) if self.answers else {"ok": True}
        return api.ObjectResult(ok=True, data=body, status=200)


def seeded(tmp_path, **settings):
    con = store.connect(tmp_path / "t.db")
    store.set_setting(con, "api_base", "https://api.example")
    store.set_setting(con, "api_token", "tok")
    for key, value in settings.items():
        store.set_setting(con, key, value)
    return con


def test_the_two_new_keys_live_in_the_settings_snapshot(tmp_path):
    con = seeded(tmp_path)
    store.set_setting(con, "display_name", "Ana")
    store.set_setting(con, "meet_url", "https://meet.example/ana")
    s = store.get_settings_dict(con)
    assert s["display_name"] == "Ana"
    assert s["meet_url"] == "https://meet.example/ana"
    con.close()


def test_an_empty_meet_link_becomes_a_fresh_jitsi_room():
    first = presence.link_for_call("")
    second = presence.link_for_call("")
    assert first.startswith("https://meet.jit.si/moon-tracker-")
    assert first != second


def test_a_configured_meet_link_is_used_as_is():
    assert presence.link_for_call(" https://meet.google.com/abc ") == "https://meet.google.com/abc"


def test_one_tick_posts_the_heartbeat_and_keeps_the_roster(tmp_path):
    con = seeded(tmp_path, display_name="Ana")
    state = {"running": True}
    post = FakePost([{"ok": True, "ring": None,
                      "roster": [{"user_id": "bo", "display_name": "Bo", "me": False}]}])
    presence.Poller(con, state, post=post).tick()
    assert post.calls == [{
        "path": "/v1/presence",
        "base": "https://api.example",
        "token": "tok",
        "payload": {"display_name": "Ana", "tracking": True},
    }]
    assert state["presence"]["online"] is True
    assert state["presence"]["roster"][0]["display_name"] == "Bo"
    assert state["presence"]["ring"] is None
    assert state["presence"]["error"] == ""
    con.close()


def test_no_api_base_means_offline_and_no_request(tmp_path):
    con = store.connect(tmp_path / "t.db")
    state = {"running": True}
    post = FakePost()
    presence.Poller(con, state, post=post).tick()
    assert post.calls == []
    assert state["presence"] == {
        "online": False, "roster": [], "ring": None, "outgoing": None, "error": "",
    }
    con.close()


def test_a_stopped_tracker_reports_not_tracking(tmp_path):
    con = seeded(tmp_path)
    state = {"running": False}
    post = FakePost([{"ok": True, "roster": [], "ring": None}])
    presence.Poller(con, state, post=post).tick()
    assert post.calls[0]["payload"]["tracking"] is False
    con.close()


def test_placing_a_call_rings_with_my_meet_link(tmp_path):
    con = seeded(tmp_path, meet_url="https://meet.google.com/abc")
    state = {"running": True}
    post = FakePost([{"ok": True, "call": {"id": 7, "callee": "bo", "state": "ringing"}}])
    presence.place_call(con, state, "bo", post=post)
    assert post.calls == [{
        "path": "/v1/calls",
        "base": "https://api.example",
        "token": "tok",
        "payload": {"action": "create", "callee": "bo", "link": "https://meet.google.com/abc"},
    }]
    assert state["presence"]["outgoing"]["id"] == 7
    con.close()


def test_placing_a_call_without_a_meet_link_mints_a_jitsi_room(tmp_path):
    con = seeded(tmp_path)
    state = {"running": True}
    post = FakePost([{"ok": True, "call": {"id": 7, "state": "ringing"}}])
    presence.place_call(con, state, "bo", post=post)
    assert post.calls[0]["payload"]["link"].startswith("https://meet.jit.si/moon-tracker-")
    con.close()


def test_an_accepted_call_is_visible_to_the_caller(tmp_path):
    con = seeded(tmp_path)
    state = {"running": True, "presence": {"outgoing": {"id": 7, "state": "ringing"}}}
    post = FakePost([
        {"ok": True, "roster": [], "ring": None},
        {"ok": True, "call": {"id": 7, "state": "accepted", "link": "https://meet.example/abc"}},
    ])
    presence.Poller(con, state, post=post).tick()
    assert [c["path"] for c in post.calls] == ["/v1/presence", "/v1/calls"]
    assert post.calls[1]["payload"] == {"action": "status", "id": 7}
    assert state["presence"]["outgoing"]["state"] == "accepted"
    assert state["presence"]["outgoing"]["link"] == "https://meet.example/abc"
    con.close()


def test_an_answered_call_is_not_read_again(tmp_path):
    con = seeded(tmp_path)
    state = {"running": True, "presence": {"outgoing": {"id": 7, "state": "declined"}}}
    post = FakePost([{"ok": True, "roster": [], "ring": None}])
    presence.Poller(con, state, post=post).tick()
    assert [c["path"] for c in post.calls] == ["/v1/presence"]
    con.close()


def test_a_policy_in_the_presence_answer_is_cached(tmp_path):
    con = seeded(tmp_path)
    post = FakePost([{"ok": True, "roster": [], "ring": None,
                      "policy": {"always_record": True}}])
    presence.Poller(con, {"running": True}, post=post).tick()
    assert store.policy_always_record(con) is True
    con.close()


def test_the_backend_can_turn_the_policy_off(tmp_path):
    con = seeded(tmp_path)
    store.set_policy_always_record(con, True)
    post = FakePost([{"ok": True, "roster": [], "ring": None,
                      "policy": {"always_record": False}}])
    presence.Poller(con, {"running": True}, post=post).tick()
    assert store.policy_always_record(con) is False
    con.close()


def test_an_answer_without_policy_keeps_the_cache(tmp_path):
    con = seeded(tmp_path)
    store.set_policy_always_record(con, True)
    presence.Poller(con, {"running": True}, post=FakePost([{"ok": True}])).tick()
    assert store.policy_always_record(con) is True
    con.close()


def test_a_failed_poll_keeps_the_cached_policy(tmp_path):
    con = seeded(tmp_path)
    store.set_policy_always_record(con, True)

    def failing(path, base, token, payload, emit=None):
        return api.ObjectResult(ok=False, error="timeout")

    presence.Poller(con, {"running": True}, post=failing).tick()
    assert store.policy_always_record(con) is True
    con.close()


def test_no_api_base_keeps_the_cached_policy(tmp_path):
    con = store.connect(tmp_path / "t.db")
    store.set_policy_always_record(con, True)
    presence.Poller(con, {"running": True}, post=FakePost()).tick()
    assert store.policy_always_record(con) is True
    con.close()


def test_the_loop_feeds_the_debug_ring(tmp_path):
    con = seeded(tmp_path)
    state = {"running": True}
    stop = threading.Event()
    debuglog.clear()

    def post(path, base, token, payload, emit=None):
        if emit is not None:
            emit(api.ApiEvent(path=path, ok=True))
        stop.set()
        return api.ObjectResult(ok=True, data={"ok": True, "roster": [], "ring": None}, status=200)

    presence.loop(con, state, stop, interval=0.01, post=post)
    assert [e.path for e in debuglog.recent()] == ["/v1/presence"]
    con.close()
