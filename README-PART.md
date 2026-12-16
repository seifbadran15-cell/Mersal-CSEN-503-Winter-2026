## 6. Additional features

**Feature 1 — accounts + persistent database (SQLite)**
- Tables: `users`, `sessions`, `chat_groups`, `group_members`, `messages`, `receipts`.
- Passwords stored as **scrypt(password, random salt)**, never in plain text; login returns a random token.
- Logging in on a new device syncs the **full history** (`last-seq 0`).

**Feature 2 — group chat**
- A group message is **saved once** (`to_group_id`) and pushed to every online member; offline members get it via normal sync.
- Creating a group posts a `system` message, so members learn about the group without a new frame type.
- ✓✓ in a group = delivered to **all** other members (`delivered` / `total`).

## 7. Performance evaluation

*Measured on our hotspot with `<laptop model>`; phone tests use Settings → Latency test (one-way ≈ round trip ÷ 2, measured on one clock).*

**Metric 1 — protocol comparison** (`python bench/load_test.py protocols` + phone latency test)

| Protocol | Avg one-way (ms) | p95 (ms) | Bytes per request in |
|---|---|---|---|
| CHAT/1 over WebSocket | | | |
| HTTP + SSE | | | |

**Metric 2 — network conditions** (phone latency test, 50 messages)

| Position | Avg one-way (ms) | p95 (ms) | Lost |
|---|---|---|---|
| Near the hotspot (~1 m) | | | |
| Far (another room) | | | |

**Metric 3 — group fan-out and scalability (extra-feature comparison)** (`python bench/load_test.py groups` / `connections`)

| Group size | Time until all members received (ms) |
|---|---|
| 2 (one-to-one) | |
| 5 | |
| 20 | |
| 50 | |

