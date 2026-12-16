"""
http_sse_adapter.py — Protocol B: standard HTTP (REST) + Server-Sent Events.
Owner: Member 2

Sending   POST /api/messages      JSON {id, to, body, kind?, ts?}
          -> 201 {id, seq, sent, duplicate}      (this response IS the ACK)
Receipts  POST /api/receipts      JSON {seqs: [57, 58]}
Heartbeat POST /api/ping          every 15 s (SSE is one-way, so this proves the phone is alive)
Receiving GET  /api/stream?token=...&lastSeq=52
          -> one long HTTP response (Content-Type: text/event-stream)
             that the server keeps writing events into:

                 id: 57
                 event: message
                 data: {"seq":57,"from":"seif","to":"u:omar","body":"hi",...}
                                                   <- blank line ends the event

Auto-reconnect for free: when the stream drops, the browser's EventSource
reconnects by itself and sends the header  Last-Event-ID: 57  (the last `id:`
it saw). We replay everything after it -> "instant sync" without extra code.
Only message events carry an `id:`, so Last-Event-ID is always a message seq.
"""
import asyncio
import json
import logging
import time

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from server import config
from server.context import metrics, router, sessions
from server.core.router import RouterError
from server.core.sessions import Connection
from server.features.auth import current_user

log = logging.getLogger("mersal")
api = APIRouter(prefix="/api", tags=["protocol B: HTTP + SSE"])


class SSEConnection(Connection):
    protocol = "http"

    def __init__(self, user: dict, address: str):
        super().__init__(user, address)
        # SSE only flows server -> phone, so a vanished phone is invisible to us.
        # The phone therefore POSTs /api/ping every 15 s; silence = gone.
        self.last_heard = time.monotonic()

    async def stream(self, request: Request, last_seq: int):
        """Async generator: every `yield` is written into the open HTTP response.
        Registration happens INSIDE the try, so `finally` always un-registers."""
        try:
            # Register + sync with no `await` in between (same reason as in ws_adapter.py).
            sessions.add(self)
            missed = router.sync(self.user, last_seq)
            self.push({"type": "welcome", "user": self.user["username"],
                       "name": self.user["display_name"], "conn": self.id, "sync": len(missed)})
            for event in missed:
                self.push(event)

            yield "retry: 2000\n\n"     # tells EventSource: reconnect 2 s after a drop
            while True:
                try:
                    event = await asyncio.wait_for(self.queue.get(), timeout=config.SSE_KEEPALIVE)
                except asyncio.TimeoutError:
                    if await request.is_disconnected():
                        break
                    text = ": keep-alive\n\n"          # a comment line; browsers ignore it
                else:
                    text = format_sse(event)
                if time.monotonic() - self.last_heard > config.HEARTBEAT_TIMEOUT:
                    log.info("  heartbeat: %s (HTTP) silent -> closing stream",
                             self.user["username"])
                    break
                metrics.bytes_sent("http", len(text.encode("utf-8")))
                yield text
        finally:
            sessions.remove(self)       # runs on normal end, disconnect or cancellation


def format_sse(event: dict) -> str:
    """Router event -> one SSE event block."""
    kind = event["type"]
    data = json.dumps({k: v for k, v in event.items() if k != "type"}, ensure_ascii=False)
    if kind == "message":
        return f"id: {event['seq']}\nevent: message\ndata: {data}\n\n"
    return f"event: {kind}\ndata: {data}\n\n"


# ------------------------------------------------------------------ receive
@api.get("/stream")
async def stream(request: Request, lastSeq: int = 0, user: dict = Depends(current_user)):
    # Take the larger of ?lastSeq= (first connect) and Last-Event-ID (auto-reconnect).
    last_event_id = request.headers.get("last-event-id", "")
    last_seq = max(lastSeq, int(last_event_id) if last_event_id.isdigit() else 0)

    address = request.client.host if request.client else "?"
    conn = SSEConnection(user, address)
    return StreamingResponse(conn.stream(request, last_seq), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# --------------------------------------------------------------------- send
class SendBody(BaseModel):
    id: str
    to: str
    body: str
    kind: str = "text"
    ts: int | None = None


def _touch(request: Request, user: dict) -> int | None:
    """Mark the phone's SSE stream as alive (it identifies it with X-Conn-Id)."""
    origin = request.headers.get("x-conn-id", "")
    if not origin.isdigit():
        return None
    conn = sessions.get(int(origin))
    if conn is not None and conn.user["id"] == user["id"] and isinstance(conn, SSEConnection):
        conn.last_heard = time.monotonic()
    return int(origin)


@api.post("/messages", status_code=201)
async def send_message(msg: SendBody, request: Request, user: dict = Depends(current_user)):
    origin = _touch(request, user)
    try:
        ack = router.handle_send(
            sender=user, msg_id=msg.id, to=msg.to, body=msg.body, kind=msg.kind,
            client_ts=msg.ts, protocol="http", origin_conn_id=origin)
    except RouterError as err:
        metrics.error()
        return JSONResponse({"error": err.code, "reason": err.reason, "id": msg.id},
                            status_code=422)
    return ack


class ReceiptBody(BaseModel):
    seqs: list[int]


@api.post("/receipts")
async def receipts(body: ReceiptBody, request: Request, user: dict = Depends(current_user)):
    _touch(request, user)
    return {"new": router.handle_receipts(user, body.seqs[:500])}


class PingBody(BaseModel):
    rtt_ms: float | None = None    # the phone's measurement of its PREVIOUS ping


@api.post("/ping")
async def ping(body: PingBody, request: Request, user: dict = Depends(current_user)):
    """Heartbeat for Protocol B (phone -> server, every 15 s)."""
    origin = _touch(request, user)
    conn = sessions.get(origin) if origin else None
    if conn is not None and body.rtt_ms is not None and 0 <= body.rtt_ms < 60_000:
        conn.rtt_ms = body.rtt_ms
    return {"t": int(time.time() * 1000)}


# ============================================================ byte counter
class HTTPByteCounter:
    """
    Tiny ASGI middleware that measures the REAL size of Protocol B traffic
    (request line + headers + body, and the response) for the endpoints
    that carry chat traffic. Used for the "bytes per message" comparison with
    CHAT/1. (The SSE stream counts its own bytes in SSEConnection.stream.)
    """
    COUNTED = ("/api/messages", "/api/receipts", "/api/ping")

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] not in self.COUNTED:
            return await self.app(scope, receive, send)

        # request line + headers (+2 bytes for each CRLF)
        size_in = len(f"{scope['method']} {scope['path']} HTTP/1.1\r\n")
        size_in += sum(len(k) + len(v) + 4 for k, v in scope["headers"]) + 2

        async def counting_receive():
            nonlocal size_in
            message = await receive()
            if message["type"] == "http.request":
                size_in += len(message.get("body", b""))
            return message

        size_out = 0

        async def counting_send(message):
            nonlocal size_out
            if message["type"] == "http.response.start":
                size_out += 17 + sum(len(k) + len(v) + 4 for k, v in message.get("headers", [])) + 2
            elif message["type"] == "http.response.body":
                size_out += len(message.get("body", b""))
            await send(message)

        await self.app(scope, counting_receive, counting_send)
        metrics.frame_in("http", size_in)
        metrics.bytes_sent("http", size_out)
