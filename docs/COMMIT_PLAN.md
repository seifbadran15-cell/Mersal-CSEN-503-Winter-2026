# Commit plan — how the four of us put this code on GitHub fairly

The spec grades **each member's own commits** (none = 0%, suspiciously few = −50%) and an **oral defense** where anyone can lose up to 100%. So:

- Every file has an `Owner: Member N` line at the top. **You commit your own files from your own GitHub account.**
- **Before you commit a file, read all of it, run it, and explain it out loud to a teammate.** If you cannot explain a line, ask — don't commit it blind.
- Commit over **several days** (one round per day), not everything in one evening. Each commit below is small on purpose.
- Replace `Member 1…4` in the `Owner:` lines and in the README with your real names (that is a good first commit for everyone).

## 0. Setup (all together, ~1 hour)

1. Everyone: `git config --global user.name "Your Name"` and `git config --global user.email "<the email of YOUR GitHub account>"` (wrong email = commits don't count for you).
2. Member 4 creates the GitHub repo `mersal` (Public, **no** README, no .gitignore — we bring our own) and adds the other three as collaborators.
3. Everyone clones the empty repo. Unzip the **team package** (`mersal-team.zip`) somewhere else, e.g. your Desktop. Your folder `member-N/` has one sub-folder per commit, numbered in team order (e.g. `08_chat1-codec/`). Each contains the files in their repo paths plus a `COMMIT.txt` with the exact commands.
4. For every commit: `git pull` → copy **everything inside** that numbered folder (except `COMMIT.txt`) into your repo folder, keeping the sub-folders → `git add <the files listed in COMMIT.txt>` → `git commit -m "<message>"` → `git push`. Wait until all lower numbers are pushed by your teammates first.
   (Using branches + pull requests is even better: see section 12 of the team guide.)

## Round 1 — foundations (Day 1)

| # | Who | Files | Commit message |
|---|---|---|---|
| 1 | Member 4 | `requirements.txt`, `.gitignore`, `pytest.ini` | Add Python requirements and project config |
| 2 | Member 1 | `server/__init__.py`, `server/config.py` | Add server package and settings |
| 3 | Member 3 | `server/db/__init__.py`, `server/db/schema.sql` | Add database schema |
| 4 | Member 3 | `server/db/database.py` | Add data access layer with duplicate protection |
| 5 | Member 1 | `server/core/__init__.py`, `server/core/sessions.py`, `server/metrics/__init__.py`, `server/metrics/metrics.py` | Add session manager and metrics counters |
| 6 | Member 2 | `server/core/router.py` | Add protocol-agnostic message router (ACK, dedup, sync, receipts) |
| 7 | Member 4 | `public/index.html`, `public/icons/logo.svg` | Add app page, Phosphor icons and the Mersal logo |

## Round 2 — server protocols (Day 2)

| # | Who | Files | Commit message |
|---|---|---|---|
| 8 | Member 1 | `server/protocols/__init__.py`, `server/protocols/chat1_codec.py`, `tests/test_codec.py` | Add CHAT/1 encoder/decoder with tests |
| 9 | Member 1 | `server/protocols/ws_adapter.py` | Add Protocol A: CHAT/1 over WebSocket with heartbeat |
| 10 | Member 2 | `server/protocols/http_sse_adapter.py` | Add Protocol B: HTTP + Server-Sent Events |
| 11 | Member 3 | `server/features/__init__.py`, `server/features/auth.py`, `server/features/groups.py` | Add accounts and group chat API |
| 12 | Member 1 | `server/context.py`, `server/metrics/routes.py`, `server/app.py`, `server/__main__.py`, `start-server.bat` | Wire the server together, print IP + QR code |
| 13 | Member 2 | `tests/test_router.py` | Add router tests (no loss, no duplication, sync) |
| 14 | Member 3 | `tests/conftest.py`, `tests/test_api.py` | Add HTTP and WebSocket API tests |

**Checkpoint:** `pip install -r requirements.txt`, `python -m pytest` → 36 passed; `python -m server` starts.

## Round 3 — phone app (Day 3–4)

| # | Who | Files | Commit message |
|---|---|---|---|
| 15 | Member 4 | `public/css/style.css`, `public/fonts/manrope-latin.woff2`, `public/fonts/manrope-latin-ext.woff2`, `public/fonts/MANROPE-LICENSE.txt` | Add Nile Night design system and bundled Manrope font |
| 16 | Member 1 | `public/js/chat1.js` | Add CHAT/1 codec for the phone |
| 17 | Member 3 | `public/js/util.js`, `public/js/api.js` | Add helpers and REST client |
| 18 | Member 3 | `public/js/store.js` | Add local message store (history, outbox, lastSeq) |
| 19 | Member 2 | `public/js/transport/ws-client.js`, `public/js/transport/http-client.js` | Add WebSocket and HTTP/SSE transports |
| 20 | Member 2 | `public/js/transport/connection.js` | Add reliability layer: outbox, retry, reconnect, receipts |
| 21 | Member 4 | `public/js/ui.js` | Add chat list and message rendering |
| 22 | Member 4 | `public/js/app.js` | Add app controller: login, chats, groups, settings |

**Checkpoint:** two phones on the hotspot chat; test the offline trace (section 13 of the team guide).

## Round 4 — performance and documents (Day 5–7)

| # | Who | Files | Commit message |
|---|---|---|---|
| 23 | Member 1 | `public/dashboard.html`, `public/css/dashboard.css`, `public/js/dashboard.js` | Add live server dashboard |
| 24 | Member 3 | `public/js/bench.js`, `bench/load_test.py`, `bench/results/.gitkeep` | Add latency test and load-test script |
| 25 | Member 2 | `docs/PROTOCOL.md` | Add protocol specification |
| 26 | Member 4 | `docs/SETUP.md`, `docs/COMMIT_PLAN.md`, `docs/DESIGN.md` | Add setup guide and design system notes |
| 27a | Member 4 | `README.md` (skeleton with §1 and §8, empty places for the others) | Add design document skeleton |
| 27b | Member 1 | `README.md` — paste §2, §3, §4 | Write design document sections 2 to 4 |
| 27c | Member 2 | `README.md` — paste §5 | Write design document section 5 |
| 27d | Member 3 | `README.md` — paste §6 and §7 | Write design document sections 6 and 7 |
| 28 | Member 3 + 4 | `README.md` §7, `bench/results/*.csv` | Add performance measurements |

## What each member must be able to explain (oral defense)

**Member 1 — CHAT/1, WebSocket, sessions, metrics**
- Walk through `decode()` check by check. Why does `len` count bytes? (مرحبا = 10 bytes.)
- The AUTH → WELCOME → DELIVER… sequence. What happens if the first frame isn't AUTH?
- Why one queue + one writer task per connection? What does `finally:` in the WebSocket handler guarantee?
- How does the heartbeat detect a phone that switched Wi-Fi off (half-open TCP)?
- Why `0.0.0.0` and not `127.0.0.1`? How does `local_ip()` find the address?

**Member 2 — router, HTTP + SSE, phone reliability layer**
- The 4 steps of `handle_send`. What exactly happens on a re-send (same id)?
- Why is TCP not enough to guarantee "no loss"? What does the outbox do, and when does an item leave it?
- How does SSE reconnect by itself and how does `Last-Event-ID` give us sync?
- Backoff 1-2-4-8-10 s, and why we also reconnect on `visibilitychange` / `online`.
- Why does the HTTP phone POST `/api/ping` every 15 s?

**Member 3 — database, accounts, groups, local store, benchmarks**
- Every table and why `msg_id` is `UNIQUE`. The sync query in `messages_after()`.
- Why scrypt + salt? What is the token and where is it sent in each protocol?
- How is a group message saved once but delivered to everyone? How does ✓✓ work in a group?
- How the latency test measures on ONE clock (round trip ÷ 2), and what p95 means.
- How `store.js` prevents a duplicate bubble on the phone.

**Member 4 — phone UI, design**
- How `index.html`, `app.js` and `ui.js` split the work. Why `textContent` and not `innerHTML` (no script injection)?
- How the ✓ → ✓✓ tick is updated in place without redrawing the chat.
- The Nile Night design system: colour tokens for light and dark, the type and spacing scales, why only `transform`/`opacity` animate, the layout on phone vs laptop (one media query).
- Demo script: which screen proves which grading item.

**Everyone** must also be able to answer the shared questions in the team guide (section 15), e.g. "What happens if the ACK is lost?"
