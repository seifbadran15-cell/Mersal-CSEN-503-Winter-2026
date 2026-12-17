# Mersal (مرسال) — Real-Time Client-Server Messaging System

**CSEN 503 · Winter 2026 · Team:** Youssef · Seif · Gasser · Youssouf &nbsp;|&nbsp; **Repo:** https://github.com/seifbadran15-cell/Mersal-CSEN-503-Winter-2026

> This README is our design document (printed to PDF, 3 pages). Setup: [docs/SETUP.md](docs/SETUP.md) · Protocol spec: [docs/PROTOCOL.md](docs/PROTOCOL.md) · Visual design: [docs/DESIGN.md](docs/DESIGN.md)

## 1. Overview and architecture

- **Mersal** (مرسال) is Egyptian Arabic for *the messenger*: the one trusted to carry your words to the right person. Our server plays that role: it stores, acknowledges and delivers every message.
- One laptop runs the server (Python · FastAPI · SQLite); each phone opens a mobile web app at `http://<laptop-ip>:3000`. Nothing is installed on the phones.
- Two application-layer protocols feed **one protocol-agnostic router**, so a phone on WebSocket chats live with a phone on HTTP.
- Extra features: **(1) accounts + persistent database** (full history on any device) and **(2) group chat**.
- Design: "Nile Night" identity (ink-blue night, Nile teal, sand-gold ✓✓), Manrope font bundled offline, light and dark themes following the phone.
- Monitoring: a live dashboard at `/dashboard` (connections, message rate, bytes/s, round-trip time, latency tests).

```mermaid
flowchart LR
  A[Phone A<br>WebSocket] <--> PA[Protocol A<br>CHAT/1 over WebSocket]
  B[Phone B<br>HTTP + SSE] <--> PB[Protocol B<br>HTTP POST + SSE]
  PA <--> R[Core router<br>save → ACK → deliver → sync]
  PB <--> R
  R <--> DB[(SQLite<br>users · groups · messages · receipts)]
  R --> M[Metrics → /dashboard]
```

## 2. Network and link layer

- All devices join **one hotspot** (same subnet, e.g. 192.168.43.0/24). DHCP gives every device an IP address; ARP resolves IP → MAC inside the subnet.
- The server listens on **`0.0.0.0:3000`** (all network interfaces), not `127.0.0.1`, so other devices can reach it.
- At start the server finds its LAN IP (UDP-socket trick, no packet sent) and prints it with a **QR code**, so phones join by scanning.
- We avoid university Wi-Fi: it isolates clients from each other. The laptop firewall must allow Python on the *Private* network.

## 3. Transport layer

- Both protocols run on **TCP port 3000** (reliable, ordered byte stream). WebSocket upgrades one HTTP/TCP connection into a full-duplex channel; SSE keeps one HTTP response open.
- **Many simultaneous clients:** an `asyncio` event loop handles every socket; `SessionManager` maps each user to their open connections (several devices per user are allowed).
- **One outgoing queue + one writer task per connection:** the router never waits on the network, so a slow phone cannot block others, and events leave in `seq` order.
- **Graceful close:** every socket handler ends in `finally:` → remove the connection, update metrics, broadcast "offline". Bad input becomes an `ERR` frame, never a crash.
- **Dead-socket detection (half-open TCP):** a phone that turns Wi-Fi off never sends a FIN. The server sends `PING` every 15 s and closes a socket silent for 40 s; HTTP phones POST `/api/ping` every 15 s for the same reason. Phones close and reconnect after 40 s of silence.

## 4. Application layer — two protocols

| | **Protocol A: CHAT/1** (custom) | **Protocol B: HTTP + SSE** (standard) |
|---|---|---|
| Send | `SEND` frame on the open socket | `POST /api/messages` (JSON) |
| ACK | `ACK` frame (`id`, `seq`, `dup`) | the HTTP `201` response body |
| Receive | `DELIVER` frames pushed by the server | `GET /api/stream` (EventSource), `event: message` |
| Sync after reconnect | `AUTH last-seq: N` | `?lastSeq=N` or the automatic `Last-Event-ID` header |
| Heartbeat | `PING` / `PONG` frames | `POST /api/ping` + `: keep-alive` comments |
| Overhead per message | ~70–80 B frame text | ~330–670 B (all HTTP headers on every request) |

**CHAT/1 frame** — start line, `key: value` headers, empty line, body:

```
CHAT/1 SEND
id: 9f2c4a1be07d33a8c1d2e4f5
to: u:omar
len: 10

مرحبا
```

- **Encapsulation check:** `len` is the body size in **UTF-8 bytes** (here 5 Arabic letters = 10 bytes). The receiver rejects a frame whose body ≠ `len`, a bad start line, a header without `:`, an unknown type, or a missing required header — each with a specific `ERR` code.
- 10 frame types: `AUTH, WELCOME, SEND, ACK, DELIVER, RECEIPT, PRESENCE, PING, PONG, ERR` (table in `docs/PROTOCOL.md`).
- **Why two protocols:** CHAT/1 keeps one connection and tiny frames; HTTP + SSE uses only standard web features but repeats headers on every request. The phone can switch live in Settings.
- Other application protocols we use: REST/JSON for login, user list and groups.

## 5. Reliability — no loss, no duplication, instant sync

- **id** (phone-made, reused on every re-send) · **outbox** (phone, saved in `localStorage`) · **ACK** (server) · **seq** (server, database order).
- Trace — Seif sends "hi" to Omar, who is offline:
  1. Seif's phone saves the message in its outbox and sends it with id `a1b2…`. It shows 🕓.
  2. The server saves it as **seq 57** and returns `ACK a1b2 seq 57` → ✓. The phone removes it from the outbox.
  3. If the ACK is lost, the outbox re-sends `a1b2` after 5 s → the `UNIQUE msg_id` column blocks a second copy → the server re-ACKs **seq 57** (`dup: 1`).
  4. Omar reconnects with `last-seq 52` → the server immediately sends seq 53–57 (no refresh). His phone skips any id it already shows.
  5. Omar's phone sends `RECEIPT 57` → Seif sees ✓✓.
- Reconnect: backoff 1, 2, 4, 8, 10 s, and **immediately** when the screen wakes up or the network returns.
- "Register + sync" runs with no `await` in between, so no message can slip between "replay history" and "now online".

## 6. Additional features

**Feature 1 — accounts + persistent database (SQLite)**
- Tables: `users`, `sessions`, `chat_groups`, `group_members`, `messages`, `receipts`.
- Passwords stored as **scrypt(password, random salt)**, never in plain text; login returns a random token.
- Logging in on a new device syncs the **full history** (`last-seq 0`).
- *Known limits:* traffic is plain HTTP/WebSocket, so passwords and tokens are not encrypted in transit; tokens do not expire until logout; each phone keeps the newest 400 messages per chat locally (the server keeps all).

**Feature 2 — group chat**
- A group message is **saved once** (`to_group_id`) and pushed to every online member; offline members get it via normal sync.
- Creating a group posts a `system` message, so members learn about the group without a new frame type.
- ✓✓ in a group = delivered to **all** other members (`delivered` / `total`).
- *Known limits:* members cannot leave or be removed; a member added later whose phone is already synced does not fetch the group's older messages.

## 7. Performance evaluation

*Measured on our hotspot with `<laptop model>`; phone tests use Settings → Latency test (one-way ≈ round trip ÷ 2, measured on one clock). Load tests run against a separate database (`MERSAL_DB=bench.db`) so their test users never appear in the app.*

**Metric 1 — protocol comparison** (`python bench/load_test.py protocols --count 200`, run on the laptop)

| Protocol | Avg one-way (ms) | p95 (ms) | Bytes per request in |
|---|---|---|---|
| CHAT/1 over WebSocket | 2.63 | 5.08 | 86.4 |
| HTTP + SSE | 15.8 | 28.36 | 336.2 |

CHAT/1 delivered about 6× faster and used about 4× fewer bytes per message: it reuses one open connection, while every HTTP message opens a request and repeats all its headers.

**Metric 2 — network conditions** (phone latency test over Wi-Fi, HTTP + SSE, 50 messages each)

| Position | Avg one-way (ms) | p95 (ms) | Lost |
|---|---|---|---|
| Near the router (~1 m) | 23.1 | 35.5 | 0 |
| Another room | 73.4 | 387.5 | 0 |

In another room the average rose about 3× and the p95 about 11×: the weaker signal causes Wi-Fi retransmissions, so a few messages arrive much later. No message was lost in either position, thanks to TCP and our ACK + retry.

**Metric 3 — group fan-out and scalability (comparison for our additional functionality: group chat vs one-to-one)** (`python bench/load_test.py groups --sizes 2 5 20 50 --repeats 20`)

| Group size | Time until all members received (ms) | p95 (ms) |
|---|---|---|
| 2 (one-to-one) | 4.09 | 5.64 |
| 5 | 4.41 | 6.19 |
| 20 | 5.52 | 6.88 |
| 50 | 9.21 | 11.31 |

Reaching 49 receivers took only about 2.3× as long as reaching one, because a group message is saved once and the server only adds it to each member's outgoing queue.

## 8. Project structure and team

| Member | Owns |
|---|---|
| Youssef (YoussefOMansour) | `server/protocols/chat1_codec.py`, `ws_adapter.py`, `server/core/sessions.py`, `server/app.py`, metrics + dashboard, `public/js/chat1.js` |
| Seif (seifbadran15-cell) | `server/core/router.py`, `server/protocols/http_sse_adapter.py`, `public/js/transport/*` |
| Gasser (Gasser Sayed) | `server/db/*`, `server/features/*` (accounts, groups), `public/js/store.js`, `api.js`, `bench/` |
| Youssouf (youssoufamr) | Phone UI: `public/index.html`, `css/style.css`, `js/app.js`, `js/ui.js` |

Run: `pip install -r requirements.txt` → `python -m server` → open the printed address. Tests: `python -m pytest` (36 tests).
