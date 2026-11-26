"""Small helpers shared by the routers."""
from __future__ import annotations

import asyncio

from fastapi import Request

_background: set = set()


def current_user_email(req: Request) -> str:
    email = req.headers.get("x-forwarded-email")
    # Local dev has no reverse proxy setting this header.
    return email or "local-dev@localhost"


def spawn(coro) -> asyncio.Task:
    """Fire-and-forget work that must outlive the request (kept referenced so it isn't collected)."""
    task = asyncio.get_running_loop().create_task(coro)
    _background.add(task)
    task.add_done_callback(_background.discard)
    return task


async def json_body(req: Request) -> dict:
    try:
        body = await req.json()
        return body if isinstance(body, dict) else {}
    except Exception:  # noqa: BLE001
        return {}
