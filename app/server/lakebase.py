"""Lakebase Postgres (chat history, usage log, answer cache, evaluations, conversation memory).

The app connects as its service principal with a short-lived OAuth token from
POST /api/2.0/postgres/credentials (the same API AppKit's Lakebase plugin uses), fetched for
each new connection and cached until shortly before it expires. Connections are recycled well
inside the token's lifetime.

query(text, values) takes Postgres-style $1, $2 ... placeholders, like node-postgres, and returns
{"rows": [dict, ...]} with JSON-ready values: timestamps as ISO strings, numerics as floats,
UUIDs as strings, json/jsonb already parsed.
"""
from __future__ import annotations

import asyncio
import os
import re
import time
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from . import dbx

_token: tuple[str, float] | None = None
_token_lock = asyncio.Lock()
_pool: AsyncConnectionPool | None = None
_pool_lock = asyncio.Lock()


async def _password() -> str:
    """A cached OAuth token for Postgres (refreshed 2 minutes before it expires)."""
    global _token
    async with _token_lock:
        if _token and time.time() < _token[1] - 120:
            return _token[0]
        endpoint = os.environ.get("LAKEBASE_ENDPOINT", "")
        if not endpoint:
            raise RuntimeError("LAKEBASE_ENDPOINT is not configured")
        cred = await dbx.api("POST", "/api/2.0/postgres/credentials", json_body={"endpoint": endpoint})
        expires = datetime.fromisoformat(str(cred["expire_time"]).replace("Z", "+00:00")).timestamp()
        _token = (cred["token"], expires)
        return _token[0]


async def _username() -> str:
    user = os.environ.get("PGUSER") or os.environ.get("DATABRICKS_CLIENT_ID")
    if user:
        return user
    me = await dbx.api("GET", "/api/2.0/preview/scim/v2/Me")
    return me.get("userName", "")


class _TokenConnection(psycopg.AsyncConnection):
    @classmethod
    async def connect(cls, conninfo: str = "", **kwargs: Any):  # type: ignore[override]
        kwargs["password"] = await _password()
        return await super().connect(conninfo, **kwargs)


async def pool() -> AsyncConnectionPool:
    global _pool
    async with _pool_lock:
        if _pool is None:
            if not os.environ.get("PGHOST") or not os.environ.get("PGDATABASE"):
                raise RuntimeError("Lakebase is not configured (PGHOST / PGDATABASE)")
            kwargs = {
                "host": os.environ.get("PGHOST", ""), "port": int(os.environ.get("PGPORT", "5432")),
                "dbname": os.environ.get("PGDATABASE", ""), "user": await _username(),
                "sslmode": os.environ.get("PGSSLMODE", "require"), "autocommit": True, "row_factory": dict_row,
                "connect_timeout": 15,
            }
            _pool = AsyncConnectionPool(kwargs=kwargs, connection_class=_TokenConnection, min_size=0, max_size=10,
                                        max_lifetime=40 * 60, max_idle=10 * 60, open=False, timeout=30)
            await _pool.open()
        return _pool


_PLACEHOLDER = re.compile(r"\$(\d+)")


def _convert(text: str) -> str:
    # psycopg's paramstyle is %(name)s, so a literal % must be doubled first.
    return _PLACEHOLDER.sub(lambda m: f"%(p{m.group(1)})s", text.replace("%", "%%"))


def _jsonable(v: Any) -> Any:
    if isinstance(v, datetime):
        if v.tzinfo is None:
            v = v.replace(tzinfo=timezone.utc)
        return v.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, list):
        return [_jsonable(x) for x in v]
    return v


async def query(text: str, values: list | tuple | None = None) -> dict[str, list[dict[str, Any]]]:
    params = {f"p{i + 1}": v for i, v in enumerate(values or [])}
    p = await pool()
    async with p.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(_convert(text), params if values else None)
            rows = await cur.fetchall() if cur.description else []
    return {"rows": [{k: _jsonable(v) for k, v in r.items()} for r in rows]}
