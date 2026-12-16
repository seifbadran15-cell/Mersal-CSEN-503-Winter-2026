"""
config.py — every tunable setting of the server in one place.
Owner: Member 1

Values can be overridden with environment variables, e.g.
    PORT=4000 python -m server
"""
import os
from pathlib import Path

# Folder that contains this file's parent (the project root).
ROOT_DIR = Path(__file__).resolve().parent.parent

# Folder with the HTML/CSS/JS files that phones download.
PUBLIC_DIR = ROOT_DIR / "public"

# Network: 0.0.0.0 means "accept connections on every network card",
# so phones on the hotspot can reach us (127.0.0.1 would only allow this laptop).
HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "3000"))

# SQLite database file (created automatically on first start).
DB_PATH = os.environ.get("MERSAL_DB", str(ROOT_DIR / "mersal.db"))

# CHAT/1 heartbeat: the server sends PING every HEARTBEAT_INTERVAL seconds.
# A WebSocket that sends nothing for HEARTBEAT_TIMEOUT seconds is treated as dead.
HEARTBEAT_INTERVAL = float(os.environ.get("HEARTBEAT_INTERVAL", "15"))
HEARTBEAT_TIMEOUT = float(os.environ.get("HEARTBEAT_TIMEOUT", "40"))

# A new WebSocket must send its AUTH frame within this many seconds.
AUTH_TIMEOUT = float(os.environ.get("AUTH_TIMEOUT", "10"))

# SSE keep-alive comment interval (keeps proxies/phones from closing an idle stream).
SSE_KEEPALIVE = float(os.environ.get("SSE_KEEPALIVE", "15"))

# Limits that protect the server from huge or abusive input.
MAX_BODY_BYTES = 4000          # max size of one chat message text, in UTF-8 bytes
MAX_FRAME_BYTES = 8000         # max size of one whole CHAT/1 frame
SYNC_BATCH = 500               # max messages loaded per sync query
