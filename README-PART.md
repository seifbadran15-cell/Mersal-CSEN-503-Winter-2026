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

