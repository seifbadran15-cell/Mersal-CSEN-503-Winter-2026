"""
test_api.py — the real app through HTTP and WebSocket (FastAPI TestClient).
Owner: Member 3
"""
import pytest
from fastapi.testclient import TestClient

from server.app import app
from server.protocols.http_sse_adapter import format_sse


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def register(client, name):
    res = client.post("/api/register", json={"username": name, "password": "pass1234"})
    assert res.status_code == 201, res.text
    return res.json()["token"]


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_register_login_and_bad_password(client):
    register(client, "alice")
    assert client.post("/api/register", json={"username": "alice", "password": "x" * 5}).status_code == 409
    assert client.post("/api/login", json={"username": "alice", "password": "pass1234"}).status_code == 200
    assert client.post("/api/login", json={"username": "alice", "password": "wrong"}).status_code == 401
    assert client.post("/api/register", json={"username": "A!", "password": "pass1234"}).status_code == 400


def test_http_send_ack_and_duplicate(client):
    t = register(client, "bob")
    register(client, "carol")
    body = {"id": "httpmsg001", "to": "u:carol", "body": "hi carol"}
    first = client.post("/api/messages", json=body, headers=auth(t)).json()
    again = client.post("/api/messages", json=body, headers=auth(t)).json()
    assert first["seq"] == again["seq"] and again["duplicate"] is True
    bad = client.post("/api/messages", json={**body, "id": "httpmsg002", "to": "u:ghost"}, headers=auth(t))
    assert bad.status_code == 422 and bad.json()["error"] == "unknown-user"
    assert client.post("/api/messages", json=body).status_code == 401


def test_websocket_auth_sync_send_and_errors(client):
    dave = register(client, "dave")
    erin = register(client, "erin")
    client.post("/api/messages", json={"id": "offline0001", "to": "u:erin", "body": "while you were away"},
                headers=auth(dave))

    with client.websocket_connect("/ws") as ws:
        ws.send_text(f"CHAT/1 AUTH\ntoken: {erin}\nlast-seq: 0\n\n")
        welcome = ws.receive_text()
        assert welcome.startswith("CHAT/1 WELCOME") and "sync: 1" in welcome
        assert "while you were away" in ws.receive_text()          # instant sync

        ws.send_text("CHAT/1 SEND\nid: wsmsg00001\nto: u:dave\nlen: 10\n\nمرحبا")
        assert ws.receive_text().startswith("CHAT/1 ACK\nid: wsmsg00001")

        ws.send_text("CHAT/1 SEND\nid: wsmsg00002\nto: u:dave\nlen: 3\n\nمرحبا")
        assert "code: bad-length" in ws.receive_text()              # wrong len -> ERR, no crash

        ws.send_text("CHAT/1 PING\nt: 5\n\n")
        assert ws.receive_text().startswith("CHAT/1 PONG")


def test_websocket_rejects_bad_token(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_text("CHAT/1 AUTH\ntoken: nope\n\n")
        assert "code: unauthorized" in ws.receive_text()


def test_sse_event_format():
    text = format_sse({"type": "message", "seq": 57, "id": "x", "body": "hi\nthere"})
    assert text.startswith("id: 57\nevent: message\ndata: {")
    assert text.endswith("\n\n") and text.count("\n") == 4     # newline in body stays escaped in JSON
    assert format_sse({"type": "receipt", "seq": 1}).startswith("event: receipt\n")


def test_groups_and_metrics(client):
    frank = register(client, "frank")
    register(client, "gina")
    group = client.post("/api/groups", json={"name": "Team", "members": ["gina"]}, headers=auth(frank)).json()
    assert [m["username"] for m in group["members"]] == ["frank", "gina"]
    listed = client.get("/api/groups", headers=auth(frank)).json()
    assert listed[0]["key"] == f"g:{group['id']}"
    metrics = client.get("/api/metrics").json()
    assert metrics["totals"]["duplicates_blocked"] >= 1
