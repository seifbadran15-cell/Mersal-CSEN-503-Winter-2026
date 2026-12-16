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

