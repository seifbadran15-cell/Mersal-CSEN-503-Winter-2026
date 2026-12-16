"""
test_router.py — no loss, no duplication, sync, receipts, groups.
Owner: Member 2
"""
import pytest

from server.core.router import MessageRouter, RouterError
from server.core.sessions import Connection, SessionManager
from server.db.database import Database
from server.metrics.metrics import Metrics


class FakeConn(Connection):
    """A connection that just records what it was sent."""
    protocol = "ws"

    def __init__(self, user):
        super().__init__(user, "test")
        self.got = []

    def push(self, event):
        self.got.append(event)


@pytest.fixture
def world():
    db = Database(":memory:")
    metrics = Metrics()
    sessions = SessionManager(db, metrics)
    router = MessageRouter(db, sessions, metrics)
    users = {name: db.create_user(name, name.title(), "hash", "00") for name in ("seif", "omar", "mariam")}
    return db, sessions, router, users


def messages(conn):
    return [e for e in conn.got if e["type"] == "message"]


def test_online_recipient_gets_message_and_sender_gets_ack(world):
    _, sessions, router, u = world
    omar = FakeConn(u["omar"]); sessions.add(omar)
    ack = router.handle_send(u["seif"], "msg000001", "u:omar", "hi")
    assert ack == {"id": "msg000001", "seq": 1, "sent": ack["sent"], "duplicate": False}
    assert [m["body"] for m in messages(omar)] == ["hi"]


def test_resend_with_same_id_is_not_saved_twice(world):
    db, sessions, router, u = world
    omar = FakeConn(u["omar"]); sessions.add(omar)
    first = router.handle_send(u["seif"], "msg000001", "u:omar", "hi")
    again = router.handle_send(u["seif"], "msg000001", "u:omar", "hi")
    assert again["duplicate"] is True and again["seq"] == first["seq"]
    assert len(messages(omar)) == 1                         # delivered once
    assert len(db.messages_after(u["omar"]["id"], 0, 100)) == 1   # stored once


def test_someone_else_cannot_reuse_an_id(world):
    _, _, router, u = world
    router.handle_send(u["seif"], "msg000001", "u:omar", "hi")
    with pytest.raises(RouterError):
        router.handle_send(u["mariam"], "msg000001", "u:omar", "hijack")


def test_offline_recipient_gets_everything_after_last_seq(world):
    _, _, router, u = world
    for i in range(5):
        router.handle_send(u["seif"], f"msg00000{i}", "u:omar", f"m{i}")
    synced = router.sync(u["omar"], last_seq=2)
    assert [m["seq"] for m in synced] == [3, 4, 5]          # nothing missing, in order
    assert router.sync(u["omar"], last_seq=5) == []


def test_receipt_turns_tick_into_double_tick(world):
    _, sessions, router, u = world
    seif = FakeConn(u["seif"]); sessions.add(seif)
    ack = router.handle_send(u["seif"], "msg000001", "u:omar", "hi")
    assert router.handle_receipts(u["omar"], [ack["seq"]]) == 1
    receipt = [e for e in seif.got if e["type"] == "receipt"][0]
    assert receipt["delivered"] == 1 and receipt["total"] == 1
    assert router.handle_receipts(u["omar"], [ack["seq"]]) == 0      # second time: ignored
    assert router.handle_receipts(u["mariam"], [ack["seq"]]) == 0    # not hers to confirm


def test_sender_sees_delivery_state_after_sync(world):
    _, _, router, u = world
    ack = router.handle_send(u["seif"], "msg000001", "u:omar", "hi")
    router.handle_receipts(u["omar"], [ack["seq"]])
    mine = router.sync(u["seif"], 0)[0]
    assert mine["delivered"] == 1 and mine["total"] == 1


def test_group_message_saved_once_delivered_to_all(world):
    db, sessions, router, u = world
    group = db.create_group("Team", u["seif"]["id"], [u["omar"]["id"], u["mariam"]["id"]])
    omar, mariam = FakeConn(u["omar"]), FakeConn(u["mariam"])
    sessions.add(omar); sessions.add(mariam)
    router.handle_send(u["seif"], "grp000001", f"g:{group['id']}", "hello team")
    assert messages(omar)[0]["body"] == messages(mariam)[0]["body"] == "hello team"
    seq = messages(omar)[0]["seq"]
    router.handle_receipts(u["omar"], [seq])
    router.handle_receipts(u["mariam"], [seq])
    assert router.sync(u["seif"], 0)[0]["delivered"] == 2


def test_non_member_cannot_post_to_group(world):
    db, _, router, u = world
    group = db.create_group("Duo", u["seif"]["id"], [u["omar"]["id"]])
    with pytest.raises(RouterError) as err:
        router.handle_send(u["mariam"], "grp000002", f"g:{group['id']}", "let me in")
    assert err.value.code == "not-member"


@pytest.mark.parametrize("msg_id, to, body, code", [
    ("short", "u:omar", "hi", "bad-id"),
    ("msg000001", "omar", "hi", "bad-target"),
    ("msg000001", "u:nobody", "hi", "unknown-user"),
    ("msg000001", "u:seif", "hi", "bad-target"),         # yourself
    ("msg000001", "u:omar", "   ", "empty-body"),
    ("msg000001", "u:omar", "x" * 5000, "too-long"),
])
def test_invalid_messages_are_rejected(world, msg_id, to, body, code):
    _, _, router, u = world
    with pytest.raises(RouterError) as err:
        router.handle_send(u["seif"], msg_id, to, body)
    assert err.value.code == code


def test_closing_one_connection_does_not_touch_others(world):
    _, sessions, router, u = world
    a, b = FakeConn(u["omar"]), FakeConn(u["mariam"])
    sessions.add(a); sessions.add(b)
    sessions.remove(a)
    sessions.remove(a)                       # closing twice is safe
    assert sessions.is_online(u["mariam"]["id"]) and not sessions.is_online(u["omar"]["id"])
    presence = [e for e in b.got if e["type"] == "presence"]
    assert presence[-1] == {"type": "presence", "user": "omar", "online": False,
                            "last_seen": presence[-1]["last_seen"]}
