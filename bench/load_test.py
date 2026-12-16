"""
load_test.py — performance measurements for the report (run on the laptop).
Owner: Member 3

We cannot bring 100 phones, so this script opens many FAKE clients that speak
CHAT/1 (or HTTP) exactly like the phones do. All fake clients live in this one
program, so every time is measured on ONE clock -> the subtraction is valid.

Start the server first (python -m server), then in a second terminal:

    python bench/load_test.py groups       --sizes 2 5 20 50 100 --repeats 20
    python bench/load_test.py protocols    --count 200
    python bench/load_test.py connections  --sizes 10 50 100 200 --count 50

Each run prints a table and saves a CSV file in bench/results/.
Real phone-to-phone numbers (near vs far from the hotspot) come from the
"Latency test" button in the app instead; they appear on /dashboard.
"""
import argparse
import asyncio
import csv
import json
import secrets
import statistics
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import websockets  # noqa: E402  (pip install websockets)

from server.protocols.chat1_codec import Frame, decode, encode  # noqa: E402

RESULTS = ROOT / "bench" / "results"
RUN = secrets.token_hex(3)            # unique prefix so repeated runs don't clash


def now_ms() -> float:
    return time.perf_counter() * 1000


# ------------------------------------------------------------------ REST
def post(server, path, body, token=None):
    req = urllib.request.Request(server + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=10) as res:
        return json.loads(res.read())


async def make_user(server, name):
    data = await asyncio.to_thread(post, server, "/api/register",
                                   {"username": name, "password": "bench1234", "display_name": name})
    return {"username": name, "token": data["token"]}


# ------------------------------------------------------------ fake phone
class FakePhone:
    """One CHAT/1 WebSocket client. Records when each message id arrives."""

    def __init__(self, server, user):
        self.ws_url = server.replace("http", "ws", 1) + "/ws"
        self.user = user
        self.arrived = {}                 # message id -> arrival time (ms)
        self.waiters = {}                 # message id -> asyncio.Event
        self.acks = {}

    async def connect(self):
        self.ws = await websockets.connect(self.ws_url, max_size=None, ping_interval=None)
        await self.ws.send(encode(Frame("AUTH", {"token": self.user["token"], "last-seq": 10**9})))
        welcome = decode(await self.ws.recv())
        assert welcome.type == "WELCOME", welcome
        self.reader = asyncio.create_task(self._read())

    async def _read(self):
        try:
            async for text in self.ws:
                f = decode(text)
                if f.type == "DELIVER":
                    mid = f.headers["id"]
                    self.arrived[mid] = now_ms()
                    if mid in self.waiters:
                        self.waiters[mid].set()
                elif f.type == "ACK":
                    self.acks[f.headers["id"]] = now_ms()
                elif f.type == "PING":
                    await self.ws.send(encode(Frame("PONG", {"t": f.headers.get("t")})))
        except websockets.ConnectionClosed:
            pass

    def expect(self, mid):
        self.waiters[mid] = asyncio.Event()
        return self.waiters[mid]

    async def send(self, mid, to, body="benchmark"):
        await self.ws.send(encode(Frame("SEND", {"id": mid, "to": to, "kind": "bench"}, body)))

    async def close(self):
        self.reader.cancel()
        await self.ws.close()


def summary(values):
    values = sorted(values)
    if not values:
        return {"avg": None, "p95": None, "min": None, "max": None}
    p95 = values[min(len(values) - 1, max(0, int(round(0.95 * len(values))) - 1))]
    return {"avg": round(statistics.mean(values), 2), "p95": round(p95, 2),
            "min": round(values[0], 2), "max": round(values[-1], 2)}


def save(mode, rows):
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{mode}-{time.strftime('%Y%m%d-%H%M%S')}.csv"
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nsaved {path.relative_to(ROOT)}")


def print_table(rows):
    keys = list(rows[0].keys())
    widths = {k: max(len(k), *(len(str(r[k])) for r in rows)) for k in keys}
    print("  ".join(k.ljust(widths[k]) for k in keys))
    for r in rows:
        print("  ".join(str(r[k]).ljust(widths[k]) for k in keys))


# ============================================================== 1. groups
async def bench_groups(args):
    """Time until EVERY member of a group of size N has a message (fan-out)."""
    rows = []
    for size in args.sizes:
        users = [await make_user(args.server, f"b{RUN}g{size}u{i}") for i in range(size)]
        sender = users[0]
        members = [u["username"] for u in users[1:]]
        group = await asyncio.to_thread(post, args.server, "/api/groups",
                                        {"name": f"bench {size}", "members": members}, sender["token"])
        phones = [FakePhone(args.server, u) for u in users]
        await asyncio.gather(*(p.connect() for p in phones))
        times = []
        for r in range(args.repeats):
            mid = f"b{RUN}g{size}r{r}"
            events = [p.expect(mid) for p in phones[1:]]
            t0 = now_ms()
            await phones[0].send(mid, f"g:{group['id']}")
            await asyncio.wait_for(asyncio.gather(*(e.wait() for e in events)), timeout=15)
            times.append(max(p.arrived[mid] for p in phones[1:]) - t0)
            await asyncio.sleep(0.05)
        await asyncio.gather(*(p.close() for p in phones))
        s = summary(times)
        rows.append({"group_size": size, "receivers": size - 1, "repeats": args.repeats,
                     "avg_ms_until_all": s["avg"], "p95_ms": s["p95"], "min_ms": s["min"], "max_ms": s["max"]})
        print(f"group of {size:>4}: all members had it after {s['avg']} ms on average")
    print()
    print_table(rows)
    save("groups", rows)


# =========================================================== 2. protocols
async def bench_protocols(args):
    """Same message, two protocols: CHAT/1 SEND vs HTTP POST. Receiver is the same."""
    a = await make_user(args.server, f"b{RUN}pa")
    b = await make_user(args.server, f"b{RUN}pb")
    sender, receiver = FakePhone(args.server, a), FakePhone(args.server, b)
    await asyncio.gather(sender.connect(), receiver.connect())
    rows = []

    for protocol in ("ws", "http"):
        latency, ack = [], []
        for i in range(args.count):
            mid = f"b{RUN}{protocol}{i}"
            event = receiver.expect(mid)
            t0 = now_ms()
            if protocol == "ws":
                await sender.send(mid, f"u:{b['username']}", "hello from the benchmark")
                await asyncio.wait_for(event.wait(), 10)
                while mid not in sender.acks:
                    await asyncio.sleep(0.001)
                ack.append(sender.acks[mid] - t0)
            else:
                await asyncio.to_thread(post, args.server, "/api/messages",
                                        {"id": mid, "to": f"u:{b['username']}", "kind": "bench",
                                         "body": "hello from the benchmark"}, a["token"])
                ack.append(now_ms() - t0)               # the POST response is the ACK
                await asyncio.wait_for(event.wait(), 10)
            latency.append(receiver.arrived[mid] - t0)
        s, sa = summary(latency), summary(ack)
        rows.append({"protocol": "CHAT/1 over WebSocket" if protocol == "ws" else "HTTP POST (+SSE)",
                     "messages": args.count, "avg_delivery_ms": s["avg"], "p95_delivery_ms": s["p95"],
                     "avg_ack_ms": sa["avg"], "p95_ack_ms": sa["p95"]})

    # bytes on the wire for one message, as the server's metrics count them
    metrics = json.loads(urllib.request.urlopen(args.server + "/api/metrics").read())
    for row, key in zip(rows, ("ws", "http")):
        row["avg_bytes_per_request_in"] = metrics["per_protocol"][key]["avg_bytes_per_frame_in"]
    await asyncio.gather(sender.close(), receiver.close())
    print_table(rows)
    print("\nNote: HTTP bytes include all request headers; CHAT/1 bytes are the frame text "
          "(the WebSocket header adds 2-14 bytes per frame).")
    save("protocols", rows)


# ========================================================= 3. connections
async def bench_connections(args):
    """Does 1-to-1 latency change when many other clients are connected?"""
    rows = []
    a = await make_user(args.server, f"b{RUN}ca")
    b = await make_user(args.server, f"b{RUN}cb")
    sender, receiver = FakePhone(args.server, a), FakePhone(args.server, b)
    await asyncio.gather(sender.connect(), receiver.connect())
    idle = []
    made = 0
    for size in args.sizes:
        while len(idle) < size:
            user = await make_user(args.server, f"b{RUN}idle{made}")
            made += 1
            phone = FakePhone(args.server, user)
            await phone.connect()
            idle.append(phone)
        times = []
        for i in range(args.count):
            mid = f"b{RUN}c{size}m{i}"
            event = receiver.expect(mid)
            t0 = now_ms()
            await sender.send(mid, f"u:{b['username']}")
            await asyncio.wait_for(event.wait(), 10)
            times.append(receiver.arrived[mid] - t0)
        s = summary(times)
        rows.append({"other_connections": size, "total_connections": size + 2, "messages": args.count,
                     "avg_ms": s["avg"], "p95_ms": s["p95"], "max_ms": s["max"]})
        print(f"{size + 2:>4} connections: {s['avg']} ms average")
    await asyncio.gather(*(p.close() for p in idle + [sender, receiver]))
    print()
    print_table(rows)
    save("connections", rows)


def main():
    parser = argparse.ArgumentParser(description="Mersal performance tests")
    parser.add_argument("mode", choices=["groups", "protocols", "connections"])
    parser.add_argument("--server", default="http://localhost:3000")
    parser.add_argument("--sizes", type=int, nargs="+", default=[2, 5, 20, 50])
    parser.add_argument("--repeats", type=int, default=20)
    parser.add_argument("--count", type=int, default=100)
    args = parser.parse_args()
    runner = {"groups": bench_groups, "protocols": bench_protocols, "connections": bench_connections}
    asyncio.run(runner[args.mode](args))


if __name__ == "__main__":
    main()
