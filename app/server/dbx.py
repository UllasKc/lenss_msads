"""Calls to the Databricks REST API as the app's service principal.

In Databricks Apps the platform sets DATABRICKS_HOST, DATABRICKS_CLIENT_ID and
DATABRICKS_CLIENT_SECRET; locally the SDK's default auth chain is used (for example
DATABRICKS_CONFIG_PROFILE). The SDK refreshes the OAuth token; requests go through one
shared async HTTP client so streaming (Genie Agent mode) and timeouts work the same way.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any, AsyncIterator

import httpx
from databricks.sdk.core import Config

_config: Config | None = None
_client: httpx.AsyncClient | None = None


def config() -> Config:
    global _config
    if _config is None:
        _config = Config()
    return _config


def host() -> str:
    h = config().host or ""
    return h if h.startswith("http") else f"https://{h}"


def client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=15.0))
    return _client


async def auth_headers() -> dict[str, str]:
    # Config.authenticate() may refresh the token over HTTP: keep it off the event loop.
    return await asyncio.to_thread(config().authenticate)


class ApiError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(f"{status}: {message}")
        self.status = status


def _error_message(r: httpx.Response) -> str:
    try:
        body = r.json()
        return str(body.get("message") or body.get("error") or body)[:1000]
    except Exception:  # noqa: BLE001
        return r.text[:1000]


async def api(method: str, path: str, *, json_body: Any = None, params: dict | None = None,
              timeout: float = 60.0) -> Any:
    """One REST call; the parsed JSON body ({} when empty). Raises ApiError on an HTTP error."""
    headers = {**(await auth_headers()), "Content-Type": "application/json", "Accept": "application/json"}
    r = await client().request(method, host() + path, json=json_body, params=params, headers=headers, timeout=timeout)
    if r.status_code >= 400:
        raise ApiError(r.status_code, _error_message(r))
    if not r.content:
        return {}
    try:
        return r.json()
    except json.JSONDecodeError:
        return r.text


async def download(path: str, timeout: float = 60.0) -> bytes:
    """Raw bytes of a GET (e.g. a file in a volume through the Files API)."""
    headers = await auth_headers()
    r = await client().get(host() + path, headers=headers, timeout=timeout)
    if r.status_code >= 400:
        raise ApiError(r.status_code, _error_message(r))
    return r.content


async def stream_sse(path: str, json_body: Any, timeout: float = 600.0) -> AsyncIterator[dict]:
    """POSTs and yields server-sent events as {"type": event, "data": parsed JSON or text}."""
    headers = {**(await auth_headers()), "Content-Type": "application/json", "Accept": "text/event-stream"}
    async with client().stream("POST", host() + path, json=json_body, headers=headers,
                               timeout=httpx.Timeout(timeout, connect=15.0)) as r:
        if r.status_code >= 400:
            await r.aread()
            raise ApiError(r.status_code, _error_message(r))
        buffer = ""
        async for chunk in r.aiter_text():
            buffer += chunk.replace("\r\n", "\n")
            parts = buffer.split("\n\n")
            buffer = parts.pop()
            for part in parts:
                event_type, data_lines = "message", []
                for line in part.split("\n"):
                    if line.startswith("event:"):
                        event_type = line[6:].strip()
                    elif line.startswith("data:"):
                        data_lines.append(line[5:].strip())
                raw = "\n".join(data_lines)
                if not raw:
                    continue
                try:
                    yield {"type": event_type, "data": json.loads(raw)}
                except json.JSONDecodeError:
                    yield {"type": event_type, "data": raw}
