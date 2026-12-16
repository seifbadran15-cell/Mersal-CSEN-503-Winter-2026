-- schema.sql — the database tables of Mersal (SQLite).
-- Owner: Member 3
--
-- Run automatically by server/db/database.py at startup.
-- "IF NOT EXISTS" makes it safe to run every time.

-- One row per account.
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT    NOT NULL UNIQUE,      -- login name, lowercase, unique
    display_name  TEXT    NOT NULL,             -- name shown in the app
    pass_hash     TEXT    NOT NULL,             -- scrypt hash (hex), never the plain password
    salt          TEXT    NOT NULL,             -- random salt (hex) used for the hash
    created_at    INTEGER NOT NULL,             -- unix time in milliseconds
    last_seen     INTEGER                       -- when the user was last connected
);

-- Login tokens. A phone sends its token to prove who it is.
CREATE TABLE IF NOT EXISTS sessions (
    token       TEXT    PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id),
    created_at  INTEGER NOT NULL
);

-- Group chats.
CREATE TABLE IF NOT EXISTS chat_groups (   -- ("groups" is an SQL keyword, so we avoid it)
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL,
    created_by  INTEGER NOT NULL REFERENCES users(id),
    created_at  INTEGER NOT NULL
);

-- Who is in which group (many-to-many).
CREATE TABLE IF NOT EXISTS group_members (
    group_id  INTEGER NOT NULL REFERENCES chat_groups(id),
    user_id   INTEGER NOT NULL REFERENCES users(id),
    PRIMARY KEY (group_id, user_id)
);

-- Every chat message ever sent.
-- seq    = the server's sequence number (1, 2, 3 ...). Phones remember the
--          biggest seq they have seen and ask for "everything after it" on reconnect.
-- msg_id = the id the PHONE generated. UNIQUE means the same message can never
--          be saved twice, even if the phone re-sends it  ->  no duplication.
CREATE TABLE IF NOT EXISTS messages (
    seq          INTEGER PRIMARY KEY AUTOINCREMENT,
    msg_id       TEXT    NOT NULL UNIQUE,
    sender_id    INTEGER NOT NULL REFERENCES users(id),
    to_user_id   INTEGER REFERENCES users(id),     -- set for a one-to-one message
    to_group_id  INTEGER REFERENCES chat_groups(id),    -- set for a group message
    body         TEXT    NOT NULL,
    kind         TEXT    NOT NULL DEFAULT 'text',  -- 'text' | 'system' | 'bench'
    protocol     TEXT    NOT NULL,                 -- 'ws' or 'http': how it reached the server
    client_ts    INTEGER,                          -- phone's clock when sent (ms)
    server_ts    INTEGER NOT NULL,                 -- server's clock when saved (ms)
    CHECK ((to_user_id IS NULL) <> (to_group_id IS NULL))  -- exactly one target
);

-- Delivery receipts: "user X's phone received message seq N"  ->  the ✓✓ ticks.
CREATE TABLE IF NOT EXISTS receipts (
    seq          INTEGER NOT NULL REFERENCES messages(seq),
    user_id      INTEGER NOT NULL REFERENCES users(id),
    delivered_at INTEGER NOT NULL,
    PRIMARY KEY (seq, user_id)
);

-- Indexes make the sync queries fast.
CREATE INDEX IF NOT EXISTS idx_messages_to_user  ON messages(to_user_id, seq);
CREATE INDEX IF NOT EXISTS idx_messages_to_group ON messages(to_group_id, seq);
CREATE INDEX IF NOT EXISTS idx_messages_sender   ON messages(sender_id, seq);
CREATE INDEX IF NOT EXISTS idx_members_user      ON group_members(user_id);
