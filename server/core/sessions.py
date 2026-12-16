"""
sessions.py — who is online right now, and on which protocol.
Owner: Member 1

Two classes:

* Connection      — one open link to one phone (a WebSocket OR an SSE stream).
                    Each connection has its own outgoing queue and ONE writer task
                    that sends queued events to the phone, in order.
* SessionManager  — maps every user to their open connections (a user can be
                    online on several devices at once).

Why a queue per connection?
    The router only does `connection.push(event)`, which never waits for the
    network. So:
      1. a slow phone can never slow down the others, and
      2. events reach each phone in exactly the order they were pushed
         (seq order), which the "sync after reconnect" logic relies on.
"""
import asyncio
import itertools
import logging
import time

log = logging.getLogger("mersal")

_conn_ids = itertools.count(1)   # gives every connection a unique number


class Connection:
    """Base class. Protocol adapters (ws_adapter, http_sse_adapter) subclass it."""

    protocol = "?"   # 'ws' or 'http', set by the subclass

    def __init__(self, user: dict, address: str):
        self.id = next(_conn_ids)
        self.user = user                    # dict with id, username, display_name
        self.address = address              # phone's IP address
        self.connected_at = time.time()
        self.queue: asyncio.Queue = asyncio.Queue()
        self.rtt_ms: float | None = None    # last measured round-trip time (WS only)
        self.closed = False

    def push(self, event: dict) -> None:
        """Queue an event for this phone. Never blocks."""
        if not self.closed:
            self.queue.put_nowait(event)

    def info(self) -> dict:
        """Short description used by the metrics dashboard."""
        return {
            "conn_id": self.id,
            "user": self.user["username"],
            "protocol": self.protocol,
            "address": self.address,
            "connected_for_s": round(time.time() - self.connected_at),
            "rtt_ms": None if self.rtt_ms is None else round(self.rtt_ms, 1),
            "queued": self.queue.qsize(),
        }


class SessionManager:
    def __init__(self, db, metrics):
        self.db = db
        self.metrics = metrics
        self.by_user: dict[int, set[Connection]] = {}

    # -------------------------------------------------------------- add/remove
    def add(self, conn: Connection) -> None:
        uid = conn.user["id"]
        first_device = uid not in self.by_user or not self.by_user[uid]
        self.by_user.setdefault(uid, set()).add(conn)
        self.metrics.connection_opened(conn.protocol)
        log.info("+ %s connected via %s from %s  (%d online)",
                 conn.user["username"], conn.protocol.upper(), conn.address, self.count())
        if first_device:
            self._broadcast_presence(conn.user, online=True, last_seen=None)

    def remove(self, conn: Connection) -> None:
        """Called when a socket/stream closes for ANY reason. Safe to call twice."""
        if conn.closed:
            return
        conn.closed = True
        uid = conn.user["id"]
        conns = self.by_user.get(uid, set())
        conns.discard(conn)
        self.metrics.connection_closed(conn.protocol)
        log.info("- %s disconnected (%s)  (%d online)",
                 conn.user["username"], conn.protocol.upper(), self.count())
        if not conns:
            self.by_user.pop(uid, None)
            last_seen = self.db.touch_last_seen(uid)
            self._broadcast_presence(conn.user, online=False, last_seen=last_seen)

    # ------------------------------------------------------------------ lookup
    def connections_of(self, user_id: int) -> set[Connection]:
        return set(self.by_user.get(user_id, set()))

    def is_online(self, user_id: int) -> bool:
        return bool(self.by_user.get(user_id))

    def online_user_ids(self) -> list[int]:
        return [uid for uid, conns in self.by_user.items() if conns]

    def get(self, conn_id: int) -> Connection | None:
        for conn in self.all_connections():
            if conn.id == conn_id:
                return conn
        return None

    def all_connections(self) -> list[Connection]:
        return [c for conns in self.by_user.values() for c in conns]

    def count(self) -> int:
        return len(self.all_connections())

    # ---------------------------------------------------------------- presence
    def _broadcast_presence(self, user: dict, online: bool, last_seen) -> None:
        """Tell every other online user that `user` came online / went offline."""
        event = {"type": "presence", "user": user["username"],
                 "online": online, "last_seen": last_seen}
        for conn in self.all_connections():
            if conn.user["id"] != user["id"]:
                conn.push(event)
