"""
ws_adapter.py — Protocol A transport: CHAT/1 frames over a WebSocket at /ws.
Owner: Member 1

The conversation on one WebSocket, step by step:

    phone                                   server
    ----- open WebSocket ws://<ip>:3000/ws ------>
    CHAT/1 AUTH  token, last-seq  ------------->   check token (10 s limit)
                 <-------------  CHAT/1 WELCOME   user, sync = N
                 <-------------  CHAT/1 DELIVER   x N  (missed messages, oldest first)
    CHAT/1 SEND  id, to, body  ---------------->   router.handle_send()
                 <-------------  CHAT/1 ACK       id, seq
    CHAT/1 RECEIPT seq  ----------------------->   router.handle_receipts()
                 <-------------  CHAT/1 PING      every 15 s
    CHAT/1 PONG  t  --------------------------->   measures round-trip time

Robustness rules (graded: "server handles closed sockets gracefully"):
    * a bad frame gets an ERR frame back — it never crashes the server;
    * every exit path (normal close, crash, timeout) runs `finally:` which
      removes the connection, so the other phones are never affected;
    * a phone that silently vanished (Wi-Fi off) is detected by the
      heartbeat and closed after HEARTBEAT_TIMEOUT seconds.
"""
import asyncio
import contextlib
import logging
import time

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from server import config
from server.context import db, metrics, router, sessions
from server.core.router import RouterError
from server.core.sessions import Connection
from server.protocols.chat1_codec import Chat1Error, Frame, decode, encode

log = logging.getLogger("mersal")
api = APIRouter()


class WSConnection(Connection):
    protocol = "ws"

    def __init__(self, ws: WebSocket, user: dict, address: str):
        super().__init__(user, address)
        self.ws = ws
        self.last_heard = time.monotonic()   # updated on every frame we receive

    def push_frame(self, frame: Frame) -> None:
        """Queue a ready-made frame (ACK, ERR, PING...) behind earlier events."""
        self.push({"type": "frame", "frame": frame})

    async def writer(self) -> None:
        """The ONLY place that writes to this socket: takes events from the
        queue one by one, turns them into CHAT/1 text and sends them."""
        try:
            while True:
                event = await self.queue.get()
                text = encode(event_to_frame(event))
                await self.ws.send_text(text)
                metrics.bytes_sent("ws", len(text.encode("utf-8")))
        except asyncio.CancelledError:
            raise
        except Exception:
            # The socket broke while sending. Close it so the read loop
            # ends too and the `finally:` clean-up runs.
            with contextlib.suppress(Exception):
                await self.ws.close(code=1011)


def event_to_frame(event: dict) -> Frame:
    """Protocol-agnostic router event -> CHAT/1 frame."""
    kind = event["type"]
    if kind == "frame":
        return event["frame"]
    if kind == "message":
        headers = {"seq": event["seq"], "id": event["id"], "from": event["from"],
                   "from-name": event["from_name"], "to": event["to"], "kind": event["kind"],
                   "protocol": event["protocol"], "ts": event["ts"], "sent": event["sent"]}
        if "delivered" in event:
            headers["delivered"] = event["delivered"]
            headers["total"] = event["total"]
        return Frame("DELIVER", headers, event["body"])
    if kind == "receipt":
        return Frame("RECEIPT", {"seq": event["seq"], "id": event["id"], "by": event["by"],
                                 "delivered": event["delivered"], "total": event["total"]})
    if kind == "presence":
        return Frame("PRESENCE", {"user": event["user"],
                                  "online": "1" if event["online"] else "0",
                                  "last-seen": event["last_seen"]})
    raise ValueError(f"unknown event type {kind}")


def error_frame(code: str, reason: str, ref: str | None = None) -> Frame:
    return Frame("ERR", {"code": code, "ref": ref}, reason)


# ======================================================================
@api.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    address = ws.client.host if ws.client else "?"

    # ---- step 1: the first frame must be a valid AUTH -----------------
    try:
        text = await asyncio.wait_for(ws.receive_text(), timeout=config.AUTH_TIMEOUT)
        metrics.frame_in("ws", len(text.encode("utf-8")))
        frame = decode(text)
        if frame.type != "AUTH":
            raise Chat1Error("auth-required", "the first frame must be AUTH")
        user = db.get_user_by_token(frame.headers["token"])
        if not user:
            raise Chat1Error("unauthorized", "unknown or expired token")
        last_seq = int(frame.headers.get("last-seq", "0") or 0)
    except (asyncio.TimeoutError, WebSocketDisconnect):
        with contextlib.suppress(Exception):
            await ws.close(code=1008)
        return
    except (Chat1Error, ValueError) as err:
        metrics.error()
        code = getattr(err, "code", "bad-auth")
        reason = getattr(err, "reason", str(err))
        with contextlib.suppress(Exception):
            await ws.send_text(encode(error_frame(code, reason)))
            await ws.close(code=1008)
        return

    # ---- step 2: register + sync (no `await` in between, so no message
    #      can slip through the gap between "sync" and "online")  ------------
    conn = WSConnection(ws, user, address)
    sessions.add(conn)
    missed = router.sync(user, last_seq)
    conn.push_frame(Frame("WELCOME", {"user": user["username"], "name": user["display_name"],
                                      "conn": conn.id, "sync": len(missed)}))
    for event in missed:
        conn.push(event)

    writer = asyncio.create_task(conn.writer())
    heartbeat = asyncio.create_task(heartbeat_loop(conn))

    # ---- step 3: read frames until the socket closes --------------------
    try:
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                break
            text = message.get("text")
            conn.last_heard = time.monotonic()
            if text is None:
                metrics.error()
                conn.push_frame(error_frame("binary-not-supported", "send CHAT/1 text frames"))
                continue
            metrics.frame_in("ws", len(text.encode("utf-8")))
            handle_frame(conn, text)
    except WebSocketDisconnect:
        pass
    except Exception:                                  # never let one phone crash the server
        log.exception("unexpected error on %s's socket", user["username"])
    finally:
        # ---- step 4: clean up, whatever happened ------------------------
        heartbeat.cancel()
        writer.cancel()
        sessions.remove(conn)
        with contextlib.suppress(Exception):
            await ws.close()


def handle_frame(conn: WSConnection, text: str) -> None:
    """Decode one incoming frame and act on it. Errors become ERR frames."""
    ref = None
    try:
        frame = decode(text)
        ref = frame.headers.get("id")
        if frame.type == "SEND":
            ack = router.handle_send(
                sender=conn.user, msg_id=frame.headers["id"], to=frame.headers["to"],
                body=frame.body, kind=frame.headers.get("kind", "text"),
                client_ts=frame.headers.get("ts"), protocol="ws", origin_conn_id=conn.id)
            conn.push_frame(Frame("ACK", {"id": ack["id"], "seq": ack["seq"], "sent": ack["sent"],
                                          "dup": "1" if ack["duplicate"] else "0"}))
        elif frame.type == "RECEIPT":
            seqs = [s for s in frame.headers["seq"].split(",") if s.strip()]
            router.handle_receipts(conn.user, seqs)
        elif frame.type == "PING":
            conn.push_frame(Frame("PONG", {"t": frame.headers.get("t")}))
        elif frame.type == "PONG":
            sent_at = frame.headers.get("t")
            if sent_at:
                conn.rtt_ms = (time.monotonic() * 1000) - float(sent_at)
                metrics.record_rtt(conn.rtt_ms)
        else:
            raise Chat1Error("unexpected-type", f"a phone may not send {frame.type}")
    except (Chat1Error, RouterError) as err:
        metrics.error()
        conn.push_frame(error_frame(err.code, err.reason, ref))
    except ValueError as err:
        metrics.error()
        conn.push_frame(error_frame("bad-value", str(err), ref))


async def heartbeat_loop(conn: WSConnection) -> None:
    """Every HEARTBEAT_INTERVAL seconds: PING the phone. If we have heard
    nothing for HEARTBEAT_TIMEOUT seconds, the phone is gone -> close."""
    while True:
        await asyncio.sleep(config.HEARTBEAT_INTERVAL)
        silent_for = time.monotonic() - conn.last_heard
        if silent_for > config.HEARTBEAT_TIMEOUT:
            log.info("  heartbeat: %s silent for %.0f s -> closing", conn.user["username"], silent_for)
            with contextlib.suppress(Exception):
                await conn.ws.close(code=1001)
            return
        conn.push_frame(Frame("PING", {"t": f"{time.monotonic() * 1000:.1f}"}))
