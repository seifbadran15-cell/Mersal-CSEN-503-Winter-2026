# Mersal (مرسال) — Real-Time Client-Server Messaging System

**CSEN 503 · Winter 2026 · Team:** Member 1 · Member 2 · Member 3 · Member 4 &nbsp;|&nbsp; **Repo:** `<github link>`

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

> _Member 1 adds this section in commit 27b._

## 3. Transport layer

> _Member 1 adds this section in commit 27b._

## 4. Application layer — two protocols

> _Member 1 adds this section in commit 27b._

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

> _Member 3 adds this section in commit 27d._

## 7. Performance evaluation

> _Member 3 adds this section in commit 27d._

## 8. Project structure and team

| Member | Owns |
|---|---|
| Member 1 | `server/protocols/chat1_codec.py`, `ws_adapter.py`, `server/core/sessions.py`, `server/app.py`, metrics + dashboard, `public/js/chat1.js` |
| Member 2 | `server/core/router.py`, `server/protocols/http_sse_adapter.py`, `public/js/transport/*` |
| Member 3 | `server/db/*`, `server/features/*` (accounts, groups), `public/js/store.js`, `api.js`, `bench/` |
| Member 4 | Phone UI: `public/index.html`, `css/style.css`, `js/app.js`, `js/ui.js` |

Run: `pip install -r requirements.txt` → `python -m server` → open the printed address. Tests: `python -m pytest` (36 tests).
