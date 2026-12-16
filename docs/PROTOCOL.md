# Mersal protocol specification

> Owner: Member 1 (CHAT/1) and Member 2 (HTTP + SSE).
> Both protocols carry the **same message model** to the **same router**, so a phone on one protocol can chat with a phone on the other.

## Message model (shared by both protocols)

| Field | Set by | Meaning |
|---|---|---|
| `id` | phone | Random id made when the message is written (24 hex chars). Re-sends reuse it. |
| `seq` | server | Database row number: 1, 2, 3… Defines the global order. |
| `from` / `from_name` | server | Sender's username / display name. |
| `to` | phone | `u:<username>` for a person, `g:<group id>` for a group. |
| `body` | phone | The text (max 4000 UTF-8 bytes). |
| `kind` | phone/server | `text`, `system` (server notes like "X created the group") or `bench` (latency test, hidden). |
| `protocol` | server | `ws` or `http`: how the message reached the server. |
| `ts` / `sent` | phone / server | Phone clock when written / server clock when saved (ms since 1970). |

---

## Protocol A — CHAT/1 over WebSocket (custom)

Endpoint: `ws://<laptop-ip>:3000/ws`. Every WebSocket text message carries exactly one frame.

### Frame syntax

```
CHAT/1 <TYPE>\n          start line: version + type
<key>: <value>\n         zero or more headers (lowercase keys, no line breaks)
len: <N>\n               only when there is a body: body size in UTF-8 BYTES
\n                       empty line = end of headers
<body>                   exactly N bytes
```

Rules the receiver checks, in this order (a failure gives `ERR` with the code in brackets, never a crash):

1. Frame ≤ 8000 bytes `[too-large]`
2. First line is `CHAT/1 <TYPE>` `[bad-start-line]` and the type is known `[unknown-type]`
3. Every header line is `key: value` `[bad-header]`
4. If there is a body, `len` exists `[missing-len]` and equals the body's UTF-8 byte count `[bad-length]`
5. The type's required headers are present `[missing-header]`

Why bytes: `hello` = 5 bytes, `مرحبا` = 5 characters but **10 bytes**, 🎉 = 4 bytes.

### Frame types

| Type | Direction | Required headers | Optional | Body |
|---|---|---|---|---|
| `AUTH` | phone → server | `token` | `last-seq` | — |
| `WELCOME` | server → phone | `user` | `name`, `conn`, `sync` (missed messages that follow) | — |
| `SEND` | phone → server | `id`, `to` | `kind`, `ts` | message text |
| `ACK` | server → phone | `id`, `seq` | `sent`, `dup` (`1` = it was a re-send) | — |
| `DELIVER` | server → phone | `seq`, `id`, `from`, `to` | `from-name`, `kind`, `protocol`, `ts`, `sent`, `delivered`, `total` | message text |
| `RECEIPT` | both | `seq` (phone may send `57,58,59`) | `id`, `by`, `delivered`, `total` | — |
| `PRESENCE` | server → phone | `user`, `online` (`1`/`0`) | `last-seen` | — |
| `PING` / `PONG` | both | — | `t` (sender's clock, echoed back) | — |
| `ERR` | server → phone | `code` | `ref` (the message id it is about) | human-readable reason |

### Conversation rules

1. The first frame on a new socket **must** be `AUTH` within 10 s, otherwise the socket is closed.
2. The server answers `WELCOME` (with `sync: N`), then **N** `DELIVER` frames: everything with `seq > last-seq`, oldest first.
3. Every `SEND` is answered with exactly one `ACK` (or `ERR` with `ref: <id>`).
4. A `SEND` whose `id` was already saved gets the **original** `seq` and `dup: 1`; nothing is delivered again.
5. The phone answers every `DELIVER` (not its own, not `system`) with a `RECEIPT`; the server forwards it to the sender.
6. The server sends `PING` every 15 s; the phone answers `PONG`. A socket silent for 40 s is closed by the server. The phone closes and reconnects if it hears nothing for 40 s.

### Example session

```
→ CHAT/1 AUTH            token: 4f9e…    last-seq: 52
← CHAT/1 WELCOME         user: omar      sync: 1
← CHAT/1 DELIVER         seq: 53  id: a1b2c3…  from: seif  to: u:omar  len: 2      "hi"
→ CHAT/1 RECEIPT         seq: 53
→ CHAT/1 SEND            id: 9f2c4a…  to: u:seif  len: 10                          "مرحبا"
← CHAT/1 ACK             id: 9f2c4a…  seq: 54  dup: 0
← CHAT/1 PING            t: 81234.5
→ CHAT/1 PONG            t: 81234.5
```

---

## Protocol B — HTTP REST + Server-Sent Events (standard)

All bodies are JSON. Authentication: `Authorization: Bearer <token>` (the SSE stream uses `?token=` because `EventSource` cannot set headers).

| Method + path | Body | Response |
|---|---|---|
| `POST /api/messages` | `{id, to, body, kind?, ts?}` | `201 {id, seq, sent, duplicate}` = the ACK · `422 {error, reason, id}` |
| `POST /api/receipts` | `{seqs: [57, 58]}` | `{new: 2}` |
| `POST /api/ping` | `{rtt_ms?}` (every 15 s) | `{t}` |
| `GET /api/stream?token=…&lastSeq=52` | — | `text/event-stream` (below) |

Optional header `X-Conn-Id: <conn from welcome>` on POSTs: marks the SSE stream as alive and stops the server echoing your own message back to the same device.

### Event stream format

```
retry: 2000

event: welcome
data: {"user":"omar","name":"Omar","conn":7,"sync":1}

id: 53
event: message
data: {"seq":53,"id":"a1b2c3…","from":"seif","to":"u:omar","body":"hi",…}

event: receipt
data: {"seq":54,"id":"9f2c4a…","by":"seif","delivered":1,"total":1}

: keep-alive
```

- Only `message` events carry `id:`. After a drop the browser reconnects by itself and sends `Last-Event-ID: 53`; the server replays every message with `seq > max(Last-Event-ID, lastSeq)`.
- `: keep-alive` comment lines every 15 s keep idle connections open.
- A stream whose phone has sent nothing (no POST, no ping) for 40 s is closed by the server.

---

## Account and group API (plain REST, used by both)

| Method + path | Body | Response |
|---|---|---|
| `POST /api/register` | `{username, password, display_name?}` | `201 {token, user}` |
| `POST /api/login` | `{username, password}` | `{token, user}` |
| `POST /api/logout` | — | `{ok}` |
| `GET /api/me` / `GET /api/users` | — | me / everyone else with `online`, `last_seen` |
| `GET /api/groups` | — | my groups with members |
| `POST /api/groups` | `{name, members: [usernames]}` | the new group |
| `POST /api/groups/{id}/members` | `{username}` | the updated group |
| `GET /api/metrics` | — | live numbers for `/dashboard` |
| `POST /api/metrics/bench` | latency test result | `{ok}` |
