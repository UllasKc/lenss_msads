"""Runs a SQL statement on the configured warehouse (as the app's service principal) and returns
rows as dicts keyed by column name, every value a string or None (the warehouse's JSON_ARRAY
format). Only for small, fast aggregate queries (dashboard tiles and tables)."""
from __future__ import annotations

import asyncio

from . import dbx
from .settings import WAREHOUSE_ID


async def run_sql(statement: str) -> list[dict[str, str | None]]:
    if not WAREHOUSE_ID:
        raise RuntimeError("DATABRICKS_WAREHOUSE_ID is not configured")
    resp = await dbx.api("POST", "/api/2.0/sql/statements", json_body={
        "warehouse_id": WAREHOUSE_ID, "statement": statement, "wait_timeout": "30s",
        "disposition": "INLINE", "format": "JSON_ARRAY",
    }, timeout=90)
    while (resp.get("status") or {}).get("state") in ("PENDING", "RUNNING"):
        await asyncio.sleep(0.5)
        resp = await dbx.api("GET", f"/api/2.0/sql/statements/{resp['statement_id']}")
    status = resp.get("status") or {}
    if status.get("state") != "SUCCEEDED":
        raise RuntimeError((status.get("error") or {}).get("message") or f"SQL statement did not succeed: {status.get('state')}")
    columns = ((resp.get("manifest") or {}).get("schema") or {}).get("columns") or []
    rows = (resp.get("result") or {}).get("data_array") or []
    names = [c.get("name") or f"col{i}" for i, c in enumerate(columns)]
    return [{n: (row[i] if i < len(row) else None) for i, n in enumerate(names)} for row in rows]
