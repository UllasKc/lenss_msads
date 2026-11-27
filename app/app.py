"""LensS Microsoft Ads: the Databricks App's server (FastAPI + uvicorn).

Serves the static UI in public/ and the /api routes. A Python port of the LensS Node/AppKit server:
the same routes, request and response shapes, Lakebase tables and behaviour. The app calls Genie, the
SQL warehouse, Lakebase and model serving as its own service principal; users need only CAN_USE on
the app. Databricks Apps sets DATABRICKS_APP_PORT; locally it defaults to 8000.
"""
from __future__ import annotations

import asyncio
import os
import re
import sys
import traceback
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from server.idle_stop import start_idle_stop, track_end, track_start
from server.routes import chat, cost, dashboard, evals, explorer

PUBLIC = Path(__file__).resolve().parent / "public"

# Only messages that mean a service is down or unreachable; an ordinary SQL or Postgres error stays a 500.
UNAVAILABLE = re.compile(r"endpoint has been disabled|ECONNREFUSED|ECONNRESET|ETIMEDOUT|ENOTFOUND|connection refused|connection terminated|"
                         r"too many (clients|connections)|password authentication failed|Cannot create the resource|RESOURCE_EXHAUSTED|"
                         r"TEMPORARILY_UNAVAILABLE|Service Unavailable|warehouse (is )?(stopped|starting|not running)|PoolTimeout|"
                         r"couldn't get a connection", re.I)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    start_idle_stop()
    chat.start_background_jobs()     # answer-cache pre-warm (when on)
    dashboard.start_warmup()         # Command Center ready before the first visitor
    yield


app = FastAPI(title="LensS Microsoft Ads", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


class TrackUse:
    """Every request from a signed-in caller counts as use (idle stop); a streamed answer counts until it ends."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.inner(scope, receive, send)
        email = dict(scope.get("headers") or []).get(b"x-forwarded-email", b"").decode() or None
        if not track_start(email):
            return await self.inner(scope, receive, send)
        ended = False

        async def wrapped_send(message):
            nonlocal ended
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body") and not ended:
                ended = True
                track_end()
        try:
            await self.inner(scope, receive, wrapped_send)
        finally:
            if not ended:
                track_end()


app.add_middleware(TrackUse)


@app.exception_handler(Exception)
async def error_handler(request: Request, err: Exception):
    """A failed request gets a clean JSON error instead of crashing the server."""
    message = str(err)
    print(f"[error] {request.method} {request.url.path}: {message}\n{''.join(traceback.format_exception(err))}")
    unavailable = bool(UNAVAILABLE.search(message) or UNAVAILABLE.search(type(err).__name__))
    return JSONResponse(status_code=503 if unavailable else 500, content={
        "error": "A data service LensS depends on (its chat database or SQL warehouse) is unavailable. Please try again shortly."
        if unavailable else "Something went wrong handling this request."})


for r in (chat.router, dashboard.router, explorer.router, evals.router, cost.router):
    app.include_router(r)


@app.get("/")
async def index():
    return FileResponse(PUBLIC / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/", StaticFiles(directory=PUBLIC, html=True), name="public")


if __name__ == "__main__":
    config = uvicorn.Config(app, host="0.0.0.0", port=int(os.environ.get("DATABRICKS_APP_PORT", "8000")), log_level="info",
                            timeout_keep_alive=75)
    if sys.platform == "win32":
        # Local runs on Windows: async psycopg (Lakebase) needs a selector event loop, and uvicorn would pick the
        # proactor loop. Databricks Apps runs Linux, where uvicorn.run is used as is.
        server = uvicorn.Server(config)
        asyncio.run(server.serve(), loop_factory=asyncio.SelectorEventLoop)
    else:
        uvicorn.Server(config).run()
