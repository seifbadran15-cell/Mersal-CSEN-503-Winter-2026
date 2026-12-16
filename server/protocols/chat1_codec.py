"""
chat1_codec.py — Protocol A: "CHAT/1", our own application-layer protocol.
Owner: Member 1

A CHAT/1 frame is plain UTF-8 text, carried inside one WebSocket message:

    CHAT/1 SEND                 <- start line: version + frame type
    id: 7f3a9c2b                <- header lines, "key: value"
    to: u:omar
    ts: 1764000000123
    len: 11                     <- body size in BYTES (UTF-8), not characters
                                <- one empty line = end of headers
    hello omar!                 <- body (exactly `len` bytes)

Why `len` counts bytes: "hello" is 5 bytes, but the Arabic word "مرحبا" is
5 characters and 10 bytes. Counting bytes lets the receiver detect a frame
that was cut or corrupted — that is our "correct encapsulation" check.

encode(Frame) -> str     turns a Frame into wire text
decode(str)   -> Frame   parses wire text, raising Chat1Error if anything is wrong
"""
from dataclasses import dataclass, field

from server import config

VERSION = "CHAT/1"

# Every frame type and the headers it MUST carry.
REQUIRED_HEADERS = {
    "AUTH":     ["token"],                 # phone -> server: log in (+ optional last-seq)
    "WELCOME":  ["user"],                  # server -> phone: login OK (+ how many to sync)
    "SEND":     ["id", "to"],              # phone -> server: a new message (body = text)
    "ACK":      ["id", "seq"],             # server -> phone: "saved your message as seq N"
    "DELIVER":  ["seq", "id", "from", "to"],  # server -> phone: a message for you
    "RECEIPT":  ["seq"],                   # both ways: "message seq N was delivered"
    "PRESENCE": ["user", "online"],        # server -> phone: someone came online / left
    "PING":     [],                        # heartbeat (either side)
    "PONG":     [],                        # heartbeat answer
    "ERR":      ["code"],                  # server -> phone: what was wrong (body = reason)
}
FRAME_TYPES = set(REQUIRED_HEADERS)


class Chat1Error(Exception):
    """A frame broke the CHAT/1 rules. `code` goes into the ERR frame."""

    def __init__(self, code: str, reason: str):
        super().__init__(reason)
        self.code = code
        self.reason = reason


@dataclass
class Frame:
    type: str
    headers: dict = field(default_factory=dict)
    body: str = ""


def byte_length(text: str) -> int:
    return len(text.encode("utf-8"))


# ----------------------------------------------------------------- encode
def encode(frame: Frame) -> str:
    """Frame -> wire text. `len` is always computed here, never trusted from the caller."""
    if frame.type not in FRAME_TYPES:
        raise ValueError(f"unknown frame type {frame.type}")
    lines = [f"{VERSION} {frame.type}"]
    for key, value in frame.headers.items():
        if key == "len" or value is None:
            continue
        key = str(key).lower()
        value = str(value)
        if "\n" in key or ":" in key or "\n" in value or "\r" in value:
            raise ValueError(f"header {key!r} contains a forbidden character")
        lines.append(f"{key}: {value}")
    if frame.body:
        lines.append(f"len: {byte_length(frame.body)}")
    return "\n".join(lines) + "\n\n" + frame.body


# ----------------------------------------------------------------- decode
def decode(text: str) -> Frame:
    """Wire text -> Frame. Checks, in order:
        1. size limit          2. start line "CHAT/1 <TYPE>"
        3. header syntax       4. body length == len header
        5. required headers for this type
    """
    if byte_length(text) > config.MAX_FRAME_BYTES:
        raise Chat1Error("too-large", f"frame is over {config.MAX_FRAME_BYTES} bytes")

    head, separator, body = text.partition("\n\n")
    if not separator:            # a frame without a body may omit the final blank line
        head, body = text.rstrip("\n"), ""

    lines = head.split("\n")
    start = lines[0].strip().split(" ")
    if len(start) != 2 or start[0] != VERSION:
        raise Chat1Error("bad-start-line", "first line must be 'CHAT/1 <TYPE>'")
    frame_type = start[1].upper()
    if frame_type not in FRAME_TYPES:
        raise Chat1Error("unknown-type", f"unknown frame type '{start[1]}'")

    headers = {}
    for line in lines[1:]:
        key, colon, value = line.partition(":")
        if not colon or not key.strip():
            raise Chat1Error("bad-header", f"header line without 'key: value': {line[:40]!r}")
        headers[key.strip().lower()] = value.strip()

    declared = headers.pop("len", None)
    if body or declared is not None:
        if declared is None:
            raise Chat1Error("missing-len", "a frame with a body needs a 'len' header")
        if not declared.isdigit():
            raise Chat1Error("bad-length", "'len' must be a whole number")
        actual = byte_length(body)
        if actual != int(declared):
            raise Chat1Error("bad-length",
                             f"len says {declared} bytes but the body has {actual} bytes")

    missing = [h for h in REQUIRED_HEADERS[frame_type] if not headers.get(h)]
    if missing:
        raise Chat1Error("missing-header", f"{frame_type} needs header(s): {', '.join(missing)}")

    return Frame(frame_type, headers, body)
