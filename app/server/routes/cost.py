"""What this project has cost on Databricks since its first day, by service, from gold.qry_platform_cost
(the billing system tables priced at list price; the deploy creates the view, which runs with its owner's
access, so the app needs no grant on the system catalog). Billing data arrives a few hours late, so
results are kept for 30 minutes."""
from __future__ import annotations

import asyncio
import re
import time

from fastapi import APIRouter, Request

from ..settings import GOLD
from ..sql import run_sql

router = APIRouter()
VIEW = f"{GOLD}.qry_platform_cost"
TTL_S = 30 * 60
_cached: dict = {}


def _n(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


@router.get("/api/cost")
async def cost(req: Request):
    if _cached.get("at") and time.time() - _cached["at"] < TTL_S and req.query_params.get("refresh") != "1":
        return _cached["body"]
    try:
        mine = "scope <> 'other'"
        daily, services, skus, meta_rows = await asyncio.gather(
            run_sql(f"SELECT usage_date AS day, product, SUM(cost * project_share) AS cost FROM {VIEW} WHERE {mine} GROUP BY 1, 2 ORDER BY 1, 2"),
            run_sql(f"""SELECT product, SUM(cost * project_share) AS cost,
                              SUM(CASE WHEN scope = 'shared' THEN cost * project_share END) / NULLIF(SUM(CASE WHEN scope = 'shared' THEN cost END), 0) AS shared_share,
                              SUM(CASE WHEN sku LIKE '%FREE%' THEN quantity * project_share ELSE 0 END) AS free_quantity,
                              SUM(quantity * project_share) AS quantity
                         FROM {VIEW} WHERE {mine} GROUP BY 1"""),
            run_sql(f"""SELECT sku, product, unit, SUM(quantity * project_share) AS quantity, SUM(cost * project_share) AS cost
                         FROM {VIEW} WHERE {mine} AND cost > 0 GROUP BY 1, 2, 3 ORDER BY cost DESC LIMIT 12"""),
            run_sql(f"""SELECT MIN(CASE WHEN scope = 'project' THEN usage_date END) AS first_day, MAX(usage_date) AS last_day,
                              MAX(currency) AS currency, MAX(data_through) AS data_through,
                              SUM(cost) AS workspace_cost, SUM(cost * project_share) AS project_cost,
                              SUM(CASE WHEN scope = 'shared' THEN cost * project_share END) / NULLIF(SUM(CASE WHEN scope = 'shared' THEN cost END), 0) AS shared_share
                         FROM {VIEW}"""))
        meta = meta_rows[0] if meta_rows else {}
        body = {"available": True, **meta, "workspace_cost": _n(meta.get("workspace_cost")), "project_cost": _n(meta.get("project_cost")),
                "shared_share": None if meta.get("shared_share") is None else _n(meta["shared_share"]),
                "daily": [{"day": r["day"], "product": r["product"], "cost": _n(r["cost"])} for r in daily],
                "services": [{"product": r["product"], "cost": _n(r["cost"]), "quantity": _n(r["quantity"]), "free_quantity": _n(r["free_quantity"]),
                              "shared_share": None if r["shared_share"] is None else _n(r["shared_share"])} for r in services],
                "skus": [{**r, "quantity": _n(r["quantity"]), "cost": _n(r["cost"])} for r in skus]}
        _cached.update({"at": time.time(), "body": body})
        return body
    except Exception as err:  # noqa: BLE001
        message = str(err)
        # A missing view or no access to billing is a setup step, not an error in the app.
        setup = bool(re.search(r"PERMISSION_DENIED|INSUFFICIENT_PERMISSIONS|does not have|TABLE_OR_VIEW_NOT_FOUND|not found", message, re.I))
        return {"available": False, "reason": "access" if setup else "error", **({} if setup else {"message": message})}
