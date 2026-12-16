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

> _Member 2 adds this section in commit 27c._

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
