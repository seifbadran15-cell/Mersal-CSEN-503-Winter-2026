"""
app.py — builds the FastAPI application: plugs every part together.
Owner: Member 1

    /ws                 Protocol A  (CHAT/1 over WebSocket)    protocols/ws_adapter.py
    /api/stream ...     Protocol B  (HTTP + SSE)               protocols/http_sse_adapter.py
    /api/register ...   accounts                               features/auth.py
    /api/groups ...     group chat                             features/groups.py
    /api/metrics        monitoring                             metrics/routes.py
    /dashboard          the live metrics page
    /                   the chat app itself (files in public/)
"""
import asyncio
import contextlib
import logging

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from server import config
from server.context import metrics
from server.features import auth, groups
from server.metrics import routes as metrics_routes
from server.protocols import http_sse_adapter, ws_adapter

log = logging.getLogger("mersal")


async def _tick_metrics():
    """Turn running totals into per-second rates, once per second."""
    while True:
        await asyncio.sleep(1)
        metrics.tick()


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    task = asyncio.create_task(_tick_metrics())
    yield
    task.cancel()


class NoCache:
    """ASGI middleware: tell phones not to cache our HTML/JS/CSS, so they
    always load the newest version after we change the code."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"].startswith("/api/"):
            return await self.app(scope, receive, send)

        async def send_no_cache(message):
            if message["type"] == "http.response.start":
                message.setdefault("headers", [])
                message["headers"] = list(message["headers"]) + [(b"cache-control", b"no-cache")]
            await send(message)

        await self.app(scope, receive, send_no_cache)


def create_app() -> FastAPI:
    app = FastAPI(title="Mersal", lifespan=lifespan)

    app.include_router(auth.api)
    app.include_router(groups.api)
    app.include_router(http_sse_adapter.api)
    app.include_router(ws_adapter.api)
    app.include_router(metrics_routes.api)

    @app.get("/dashboard", include_in_schema=False)
    async def dashboard():
        return FileResponse(config.PUBLIC_DIR / "dashboard.html")

    # Everything else: the phone app's static files (index.html, css, js).
    # Mounted LAST so it never hides the routes above.
    app.mount("/", StaticFiles(directory=config.PUBLIC_DIR, html=True), name="public")

    app.add_middleware(NoCache)
    app.add_middleware(http_sse_adapter.HTTPByteCounter)
    return app


app = create_app()
