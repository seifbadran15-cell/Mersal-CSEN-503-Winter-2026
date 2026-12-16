"""
database.py — all SQL lives here. No other file talks to SQLite directly.
Owner: Member 3

Why SQLite?  It is a single file (mersal.db), needs no separate database
server, and ships with Python (module `sqlite3`).

Every public method returns plain Python dicts, so the rest of the code
does not need to know anything about SQL.
"""
import sqlite3
import threading
import time
from pathlib import Path


def now_ms() -> int:
    """Current time in milliseconds (used for every timestamp we store)."""
    return int(time.time() * 1000)


class DuplicateMessage(Exception):
    """Raised when a phone re-sends a message whose msg_id is already saved."""

    def __init__(self, existing: dict):
        super().__init__(existing["msg_id"])
        self.existing = existing  # the row that was saved the first time


# Columns we read for a message, joined with the sender's and receiver's usernames.
_MESSAGE_SELECT = """
    SELECT m.seq, m.msg_id, m.body, m.kind, m.protocol, m.client_ts, m.server_ts,
           m.sender_id, m.to_user_id, m.to_group_id,
           su.username AS sender_name, su.display_name AS sender_display,
           tu.username AS to_name
    FROM messages m
    JOIN users su      ON su.id = m.sender_id
    LEFT JOIN users tu ON tu.id = m.to_user_id
"""


class Database:
    def __init__(self, path: str):
        self.path = path
        # check_same_thread=False: FastAPI may call us from different threads.
        # The lock makes sure only one thread uses the connection at a time.
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row          # rows behave like dicts
        self.conn.execute("PRAGMA foreign_keys = ON")
        if path != ":memory:":
            self.conn.execute("PRAGMA journal_mode = WAL")  # faster, safer writes
        self.lock = threading.Lock()
        schema = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
        with self.lock:
            self.conn.executescript(schema)
            self.conn.commit()

    # ------------------------------------------------------------------ users
    def create_user(self, username, display_name, pass_hash, salt) -> dict:
        with self.lock:
            cur = self.conn.execute(
                "INSERT INTO users (username, display_name, pass_hash, salt, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (username, display_name, pass_hash, salt, now_ms()),
            )
            self.conn.commit()
            return self._user_by_id(cur.lastrowid)

    def get_user_by_username(self, username) -> dict | None:
        with self.lock:
            row = self.conn.execute(
                "SELECT * FROM users WHERE username = ?", (username,)
            ).fetchone()
            return dict(row) if row else None

    def get_user(self, user_id) -> dict | None:
        with self.lock:
            return self._user_by_id(user_id)

    def _user_by_id(self, user_id) -> dict | None:
        row = self.conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return dict(row) if row else None

    def list_users(self) -> list[dict]:
        with self.lock:
            rows = self.conn.execute(
                "SELECT id, username, display_name, last_seen FROM users ORDER BY display_name"
            ).fetchall()
            return [dict(r) for r in rows]

    def touch_last_seen(self, user_id) -> int:
        ts = now_ms()
        with self.lock:
            self.conn.execute("UPDATE users SET last_seen = ? WHERE id = ?", (ts, user_id))
            self.conn.commit()
        return ts

    # --------------------------------------------------------------- sessions
    def create_session(self, token, user_id) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT INTO sessions (token, user_id, created_at) VALUES (?, ?, ?)",
                (token, user_id, now_ms()),
            )
            self.conn.commit()

    def get_user_by_token(self, token) -> dict | None:
        if not token:
            return None
        with self.lock:
            row = self.conn.execute(
                "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token = ?",
                (token,),
            ).fetchone()
            return dict(row) if row else None

    def delete_session(self, token) -> None:
        with self.lock:
            self.conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            self.conn.commit()

    # ----------------------------------------------------------------- groups
    def create_group(self, name, created_by, member_ids) -> dict:
        """Create a group. The creator is always added as a member."""
        members = set(member_ids) | {created_by}
        with self.lock:
            cur = self.conn.execute(
                "INSERT INTO chat_groups (name, created_by, created_at) VALUES (?, ?, ?)",
                (name, created_by, now_ms()),
            )
            gid = cur.lastrowid
            self.conn.executemany(
                "INSERT INTO group_members (group_id, user_id) VALUES (?, ?)",
                [(gid, uid) for uid in members],
            )
            self.conn.commit()
            return self._group(gid)

    def add_group_member(self, group_id, user_id) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT OR IGNORE INTO group_members (group_id, user_id) VALUES (?, ?)",
                (group_id, user_id),
            )
            self.conn.commit()

    def get_group(self, group_id) -> dict | None:
        with self.lock:
            return self._group(group_id)

    def _group(self, group_id) -> dict | None:
        row = self.conn.execute("SELECT * FROM chat_groups WHERE id = ?", (group_id,)).fetchone()
        if not row:
            return None
        group = dict(row)
        members = self.conn.execute(
            "SELECT u.id, u.username, u.display_name FROM group_members gm "
            "JOIN users u ON u.id = gm.user_id WHERE gm.group_id = ? ORDER BY u.display_name",
            (group_id,),
        ).fetchall()
        group["members"] = [dict(m) for m in members]
        return group

    def list_groups_for_user(self, user_id) -> list[dict]:
        with self.lock:
            ids = self.conn.execute(
                "SELECT group_id FROM group_members WHERE user_id = ? ORDER BY group_id",
                (user_id,),
            ).fetchall()
            return [self._group(r["group_id"]) for r in ids]

    def group_member_ids(self, group_id) -> list[int]:
        with self.lock:
            rows = self.conn.execute(
                "SELECT user_id FROM group_members WHERE group_id = ?", (group_id,)
            ).fetchall()
            return [r["user_id"] for r in rows]

    # --------------------------------------------------------------- messages
    def insert_message(self, msg_id, sender_id, to_user_id, to_group_id, body,
                       kind, protocol, client_ts) -> dict:
        """
        Save a new message and return it (with its new seq number).
        If msg_id was already saved, raise DuplicateMessage instead of saving
        a second copy. The UNIQUE constraint on msg_id guarantees this even if
        two copies arrive at exactly the same time.
        """
        with self.lock:
            try:
                cur = self.conn.execute(
                    "INSERT INTO messages (msg_id, sender_id, to_user_id, to_group_id, body, "
                    "kind, protocol, client_ts, server_ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (msg_id, sender_id, to_user_id, to_group_id, body, kind, protocol,
                     client_ts, now_ms()),
                )
                self.conn.commit()
                seq = cur.lastrowid
            except sqlite3.IntegrityError:
                self.conn.rollback()
                existing = self._message_where("m.msg_id = ?", (msg_id,))
                if existing is None:      # integrity error for another reason
                    raise
                raise DuplicateMessage(existing)
            return self._message_where("m.seq = ?", (seq,))

    def get_message(self, seq) -> dict | None:
        with self.lock:
            return self._message_where("m.seq = ?", (seq,))

    def _message_where(self, condition, params) -> dict | None:
        row = self.conn.execute(_MESSAGE_SELECT + " WHERE " + condition, params).fetchone()
        return dict(row) if row else None

    def messages_after(self, user_id, last_seq, limit) -> list[dict]:
        """
        Everything this user is allowed to see with seq > last_seq, oldest first:
        messages they sent, messages sent to them, and messages in their groups.
        This one query is the whole "sync after reconnect" feature.
        """
        with self.lock:
            rows = self.conn.execute(
                _MESSAGE_SELECT + """
                WHERE m.seq > ?
                  AND (m.sender_id = ?
                       OR m.to_user_id = ?
                       OR m.to_group_id IN (SELECT group_id FROM group_members WHERE user_id = ?))
                ORDER BY m.seq
                LIMIT ?
                """,
                (last_seq, user_id, user_id, user_id, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    # --------------------------------------------------------------- receipts
    def add_receipt(self, seq, user_id) -> bool:
        """Record that user_id's phone received message seq. True if it is new."""
        with self.lock:
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO receipts (seq, user_id, delivered_at) VALUES (?, ?, ?)",
                (seq, user_id, now_ms()),
            )
            self.conn.commit()
            return cur.rowcount == 1

    def receipt_count(self, seq) -> int:
        with self.lock:
            row = self.conn.execute(
                "SELECT COUNT(*) AS n FROM receipts WHERE seq = ?", (seq,)
            ).fetchone()
            return row["n"]

    def close(self) -> None:
        with self.lock:
            self.conn.close()
