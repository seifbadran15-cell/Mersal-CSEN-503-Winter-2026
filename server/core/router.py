"""
router.py — the heart of the server. Protocol-agnostic message routing.
Owner: Member 2

Both protocol adapters (CHAT/1 over WebSocket, and HTTP + SSE) turn their own
wire format into plain Python values and call THIS code. The router never
knows or cares which protocol a phone uses — that is why a WebSocket phone
can chat with an HTTP phone.

The life of one message (see handle_send):
    1. validate      — is the target valid? is the text a sane size?
    2. save          — insert into SQLite, which gives it the next seq number.
                       If its msg_id was already saved -> it is a re-send:
                       answer with the ORIGINAL seq and deliver nothing again.
    3. deliver       — push it to every online connection of every recipient
                       (and to the sender's other devices).
                       Offline recipients get it later through sync().
    4. acknowledge   — return the ACK (id + seq) to the adapter, which sends it
                       to the sender's phone.
"""
import logging
import re
import secrets
import time

from server import config
from server.db.database import DuplicateMessage

log = logging.getLogger("mersal")

MSG_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,64}$")
CLIENT_KINDS = {"text", "bench"}   # 'system' messages can only be made by the server


class RouterError(Exception):
    """A message was rejected. `code` is short and machine-readable."""

    def __init__(self, code: str, reason: str):
        super().__init__(reason)
        self.code = code
        self.reason = reason


class MessageRouter:
    def __init__(self, db, sessions, metrics):
        self.db = db
        self.sessions = sessions
        self.metrics = metrics

    # ================================================================== SEND
    def handle_send(self, sender: dict, msg_id: str, to: str, body: str,
                    kind: str = "text", client_ts=None, protocol: str = "ws",
                    origin_conn_id=None) -> dict:
        """Validate, save, deliver. Returns the ACK as a dict."""
        started = time.perf_counter()

        # ---- 1. validate ------------------------------------------------
        if not isinstance(msg_id, str) or not MSG_ID_RE.match(msg_id):
            raise RouterError("bad-id", "id must be 6-64 letters, digits, '-' or '_'")
        if kind not in CLIENT_KINDS:
            raise RouterError("bad-kind", f"kind must be one of {sorted(CLIENT_KINDS)}")
        if not isinstance(body, str) or not body.strip():
            raise RouterError("empty-body", "message text is empty")
        if len(body.encode("utf-8")) > config.MAX_BODY_BYTES:
            raise RouterError("too-long", f"message is over {config.MAX_BODY_BYTES} bytes")
        to_user, group = self._resolve_target(sender, to)
        try:
            client_ts = int(client_ts) if client_ts is not None else None
        except (TypeError, ValueError):
            client_ts = None

        # ---- 2. save (or detect a re-send) -------------------------------
        try:
            row = self.db.insert_message(
                msg_id=msg_id, sender_id=sender["id"],
                to_user_id=to_user["id"] if to_user else None,
                to_group_id=group["id"] if group else None,
                body=body, kind=kind, protocol=protocol, client_ts=client_ts,
            )
        except DuplicateMessage as dup:
            existing = dup.existing
            if existing["sender_id"] != sender["id"]:
                # Someone else's id — never leak or overwrite their message.
                raise RouterError("bad-id", "this id is already used")
            self.metrics.duplicate_blocked()
            log.info("  duplicate %s from %s blocked (already seq %s)",
                     msg_id, sender["username"], existing["seq"])
            return self._ack(existing, duplicate=True)

        # ---- 3. deliver -------------------------------------------------
        event = self.to_event(row)
        recipients = [to_user["id"]] if to_user else self.db.group_member_ids(group["id"])
        for uid in set(recipients) | {sender["id"]}:
            for conn in self.sessions.connections_of(uid):
                if conn.id == origin_conn_id:
                    continue           # the sending device already has it (it gets the ACK)
                conn.push(event)
                self.metrics.message_out()

        self.metrics.message_in(protocol, (time.perf_counter() - started) * 1000)
        if kind != "bench":
            log.info("  #%s %s -> %s (%s): %s", row["seq"], sender["username"], event["to"],
                     protocol.upper(), body[:40].replace("\n", " "))

        # ---- 4. acknowledge ---------------------------------------------
        return self._ack(row, duplicate=False)

    def _resolve_target(self, sender: dict, to: str):
        """'u:omar' -> (omar_user, None);  'g:3' -> (None, group 3)."""
        if not isinstance(to, str) or ":" not in to:
            raise RouterError("bad-target", "to must look like u:<username> or g:<group id>")
        prefix, _, value = to.partition(":")
        if prefix == "u":
            user = self.db.get_user_by_username(value.lower())
            if not user:
                raise RouterError("unknown-user", f"no user called '{value}'")
            if user["id"] == sender["id"]:
                raise RouterError("bad-target", "you cannot message yourself")
            return user, None
        if prefix == "g":
            if not value.isdigit():
                raise RouterError("bad-target", "group id must be a number")
            group = self.db.get_group(int(value))
            if not group:
                raise RouterError("unknown-group", f"no group {value}")
            if sender["id"] not in [m["id"] for m in group["members"]]:
                raise RouterError("not-member", "you are not in this group")
            return None, group
        raise RouterError("bad-target", "to must start with u: or g:")

    @staticmethod
    def _ack(row: dict, duplicate: bool) -> dict:
        return {"id": row["msg_id"], "seq": row["seq"], "sent": row["server_ts"],
                "duplicate": duplicate}

    # =============================================================== RECEIPT
    def handle_receipts(self, user: dict, seqs) -> int:
        """
        The phone of `user` confirms it received these messages.
        We store it and tell the original sender, so their ✓ becomes ✓✓.
        Returns how many receipts were new.
        """
        new = 0
        for seq in seqs:
            try:
                seq = int(seq)
            except (TypeError, ValueError):
                continue
            msg = self.db.get_message(seq)
            if not msg or msg["sender_id"] == user["id"] or msg["kind"] == "system":
                continue
            if not self._can_see(user["id"], msg):
                continue
            if not self.db.add_receipt(seq, user["id"]):
                continue                       # we already knew -> nothing to do
            new += 1
            self.metrics.receipt()
            delivered, total = self.db.receipt_count(seq), self._recipient_total(msg)
            event = {"type": "receipt", "seq": seq, "id": msg["msg_id"],
                     "by": user["username"], "delivered": delivered, "total": total}
            for conn in self.sessions.connections_of(msg["sender_id"]):
                conn.push(event)
        return new

    def _can_see(self, user_id: int, msg: dict) -> bool:
        if msg["to_user_id"] is not None:
            return msg["to_user_id"] == user_id
        return user_id in self.db.group_member_ids(msg["to_group_id"])

    def _recipient_total(self, msg: dict) -> int:
        """How many receipts make this message 'delivered to everyone'."""
        if msg["to_user_id"] is not None:
            return 1
        return max(len(self.db.group_member_ids(msg["to_group_id"])) - 1, 0)

    # ================================================================== SYNC
    def sync(self, user: dict, last_seq: int) -> list[dict]:
        """
        Every message this user should have with seq > last_seq, oldest first.
        Called right after a phone (re)connects: this is "instant sync".
        """
        try:
            last_seq = max(int(last_seq), 0)
        except (TypeError, ValueError):
            last_seq = 0
        events = []
        while True:
            rows = self.db.messages_after(user["id"], last_seq, config.SYNC_BATCH)
            for row in rows:
                event = self.to_event(row)
                if row["sender_id"] == user["id"] and row["kind"] != "system":
                    # The sender also needs to know how far delivery got (✓ or ✓✓).
                    event["delivered"] = self.db.receipt_count(row["seq"])
                    event["total"] = self._recipient_total(row)
                events.append(event)
            if len(rows) < config.SYNC_BATCH:
                break
            last_seq = rows[-1]["seq"]
        self.metrics.synced(len(events))
        return events

    # ========================================================= SYSTEM POSTS
    def post_system_message(self, group: dict, text: str, actor: dict) -> dict:
        """A grey centred note inside a group, e.g. 'Seif created the group'."""
        row = self.db.insert_message(
            msg_id="sys-" + secrets.token_hex(8), sender_id=actor["id"], to_user_id=None,
            to_group_id=group["id"], body=text, kind="system", protocol="server",
            client_ts=None,
        )
        event = self.to_event(row)
        for uid in self.db.group_member_ids(group["id"]):
            for conn in self.sessions.connections_of(uid):
                conn.push(event)
        return event

    # =============================================================== HELPERS
    @staticmethod
    def to_event(row: dict) -> dict:
        """Database row -> the protocol-agnostic 'message' event sent to phones."""
        to = f"u:{row['to_name']}" if row["to_user_id"] is not None else f"g:{row['to_group_id']}"
        return {
            "type": "message",
            "seq": row["seq"],
            "id": row["msg_id"],
            "from": row["sender_name"],
            "from_name": row["sender_display"],
            "to": to,
            "body": row["body"],
            "kind": row["kind"],
            "protocol": row["protocol"],
            "ts": row["client_ts"],
            "sent": row["server_ts"],
        }
