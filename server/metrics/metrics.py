"""
metrics.py — live numbers about the server, for monitoring and debugging.
Owner: Member 1

Other modules call small methods like `metrics.message_in("ws", 0.4)`.
Once per second `tick()` turns the running totals into per-second rates and
keeps the last 60 seconds of history for the dashboard's small charts.

GET /api/metrics returns snapshot(); public/dashboard.html polls it every second.
"""
import time
from collections import deque

PROTOCOLS = ("ws", "http")


class Metrics:
    def __init__(self):
        self.started = time.time()
        self.active = {p: 0 for p in PROTOCOLS}          # open connections now
        self.opened = {p: 0 for p in PROTOCOLS}          # total ever opened
        self.msgs_in = {p: 0 for p in PROTOCOLS}         # messages received, per protocol
        self.bytes_in = {p: 0 for p in PROTOCOLS}        # bytes received, per protocol
        self.bytes_out = {p: 0 for p in PROTOCOLS}       # bytes sent, per protocol
        self.frames_in = {p: 0 for p in PROTOCOLS}       # frames / requests received
        self.msgs_out = 0          # message deliveries pushed to phones
        self.receipts = 0          # delivery receipts (✓✓)
        self.duplicates = 0        # re-sent messages we refused to save twice
        self.errors = 0            # bad frames / rejected requests
        self.synced_msgs = 0       # messages replayed after reconnects
        self.auths = 0             # successful logins on a socket/stream (incl. reconnects)
        self.processing_ms = deque(maxlen=500)   # server time to save+route one message
        self.rtt_ms = deque(maxlen=200)          # WebSocket PING->PONG round trips
        self.bench_results = deque(maxlen=12)    # latency tests reported by phones

        # 60 seconds of history for the sparklines
        self.history = {"msgs_in": deque([0] * 60, maxlen=60),
                        "bytes": deque([0] * 60, maxlen=60)}
        self._last_tick = time.time()
        self.rate = {"msgs_in": 0.0, "msgs_out": 0.0, "bytes_in": 0.0, "bytes_out": 0.0}
        self._last_rate_totals = (0, 0, 0, 0)

    # ------------------------------------------------------------ recorders
    def connection_opened(self, protocol):
        self.active[protocol] += 1
        self.opened[protocol] += 1

    def connection_closed(self, protocol):
        self.active[protocol] = max(self.active[protocol] - 1, 0)

    def message_in(self, protocol, processing_ms):
        self.msgs_in[protocol] += 1
        self.processing_ms.append(processing_ms)

    def message_out(self):
        self.msgs_out += 1

    def frame_in(self, protocol, nbytes):
        self.frames_in[protocol] += 1
        self.bytes_in[protocol] += nbytes

    def bytes_sent(self, protocol, nbytes):
        self.bytes_out[protocol] += nbytes

    def receipt(self):
        self.receipts += 1

    def duplicate_blocked(self):
        self.duplicates += 1

    def error(self):
        self.errors += 1

    def synced(self, n):
        self.synced_msgs += n
        self.auths += 1

    def record_rtt(self, ms):
        self.rtt_ms.append(ms)

    def record_bench(self, result: dict):
        result["at"] = int(time.time() * 1000)
        self.bench_results.appendleft(result)

    # ---------------------------------------------------------------- tick
    def tick(self):
        """Called once per second by a background task in app.py."""
        now = time.time()
        elapsed = max(now - self._last_tick, 1e-6)
        self._last_tick = now
        totals = (sum(self.msgs_in.values()), self.msgs_out,
                  sum(self.bytes_in.values()), sum(self.bytes_out.values()))
        prev = self._last_rate_totals
        self.rate = {
            "msgs_in": (totals[0] - prev[0]) / elapsed,
            "msgs_out": (totals[1] - prev[1]) / elapsed,
            "bytes_in": (totals[2] - prev[2]) / elapsed,
            "bytes_out": (totals[3] - prev[3]) / elapsed,
        }
        self._last_rate_totals = totals
        self.history["msgs_in"].append(round(self.rate["msgs_in"], 2))
        self.history["bytes"].append(round(self.rate["bytes_in"] + self.rate["bytes_out"]))

    # ------------------------------------------------------------ snapshot
    @staticmethod
    def _avg(values):
        return round(sum(values) / len(values), 2) if values else None

    def snapshot(self, sessions) -> dict:
        per_protocol = {}
        for p in PROTOCOLS:
            frames = self.frames_in[p]
            per_protocol[p] = {
                "active": self.active[p],
                "opened": self.opened[p],
                "messages_in": self.msgs_in[p],
                "bytes_in": self.bytes_in[p],
                "bytes_out": self.bytes_out[p],
                "frames_in": frames,
                "avg_bytes_per_frame_in": round(self.bytes_in[p] / frames, 1) if frames else None,
            }
        return {
            "uptime_s": round(time.time() - self.started),
            "connections": {"total": sum(self.active.values()), **self.active},
            "users_online": len(sessions.online_user_ids()),
            "clients": sorted((c.info() for c in sessions.all_connections()),
                              key=lambda c: c["user"]),
            "totals": {
                "messages_in": sum(self.msgs_in.values()),
                "deliveries_out": self.msgs_out,
                "receipts": self.receipts,
                "duplicates_blocked": self.duplicates,
                "errors": self.errors,
                "synced_after_reconnect": self.synced_msgs,
                "logins_and_reconnects": self.auths,
            },
            "rates": {k: round(v, 2) for k, v in self.rate.items()},
            "history": {k: list(v) for k, v in self.history.items()},
            "per_protocol": per_protocol,
            "avg_processing_ms": self._avg(self.processing_ms),
            "avg_ws_rtt_ms": self._avg(self.rtt_ms),
            "bench": list(self.bench_results),
        }
