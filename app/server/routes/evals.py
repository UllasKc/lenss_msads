"""Evals tab (cases, runs, results) and the Responsible AI page's live facts."""
from __future__ import annotations

import asyncio
import json
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from .. import lakebase
from ..ai_config import AI, ai_config_summary
from ..evals import CATEGORIES, eval_running, start_eval_run
from ..settings import AS_OF, GOLD
from ..sql import run_sql
from .common import current_user_email, json_body

router = APIRouter()

# Gold objects the assistant does not answer from: the app's own internals.
NOT_SOURCES = {"qry_rules", "qry_explorer_base", "qry_platform_cost", "qry_pipeline_results", "qry_campaign_pipeline_results"}
_sources_memo: dict = {}


async def data_sources() -> list[dict]:
    """The certified views the assistant answers from (cached for an hour)."""
    if _sources_memo.get("at") and time.time() - _sources_memo["at"] < 3600:
        return _sources_memo["rows"]
    catalog, schema = GOLD.split(".")
    rows = await run_sql(f"SELECT table_name, table_type, comment FROM {catalog}.information_schema.tables "
                         f"WHERE table_schema = '{schema.replace(chr(39), '')}' ORDER BY table_name")
    out = []
    for r in rows:
        name = str(r["table_name"])
        if (name.startswith(("qry_", "mv_")) or name == "business_rules_config") and name not in NOT_SOURCES:
            out.append({"name": name, "kind": "Metric view" if name.startswith("mv_") else "Business rules" if name == "business_rules_config"
                        else "Certified view", "comment": r.get("comment")})
    _sources_memo.update({"at": time.time(), "rows": out})
    return out


@router.get("/api/evals")
async def evals_index():
    if not AI["evals"]:
        return {"enabled": False}
    cases, runs = await asyncio.gather(
        lakebase.query("""SELECT case_id, category, question, mode, expected, expected_sql IS NOT NULL AS has_ground_truth, source, notes, enabled
                            FROM chatapp.eval_cases ORDER BY category, source, created_at"""),
        lakebase.query("""SELECT run_id, started_by, categories, status, total, completed, config, summary, started_at, finished_at
                            FROM chatapp.eval_runs ORDER BY started_at DESC LIMIT 20"""))
    return {"enabled": True, "maxAccuracyCases": AI["evals"]["maxAccuracyCases"], "judge": ai_config_summary()["judge"],
            "guardrailsOn": bool(AI["guardrails"]), "running": eval_running(), "cases": cases["rows"], "runs": runs["rows"]}


@router.post("/api/evals/runs")
async def start_run(req: Request):
    body = await json_body(req)
    cats = [str(c) for c in body["categories"]] if isinstance(body.get("categories"), list) else list(CATEGORIES)
    try:
        run_id = await start_eval_run(cats, current_user_email(req))
        return JSONResponse({"runId": run_id}, status_code=202)
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": str(err)}, status_code=409)


@router.get("/api/evals/runs/{run_id}")
async def get_run(run_id: str):
    run, results = await asyncio.gather(
        lakebase.query("""SELECT run_id, started_by, categories, status, total, completed, config, summary, started_at, finished_at
                            FROM chatapp.eval_runs WHERE run_id = $1""", [run_id]),
        lakebase.query("""SELECT result_id, case_id, category, question, expected, passed, scores, outcome, details, latency_ms
                            FROM chatapp.eval_results WHERE run_id = $1 ORDER BY category, created_at""", [run_id]))
    if not run["rows"]:
        return JSONResponse({"error": "run not found"}, status_code=404)
    return {"run": run["rows"][0], "results": results["rows"]}


@router.patch("/api/evals/cases/{case_id}")
async def toggle_case(case_id: str, req: Request):
    body = await json_body(req)
    rows = (await lakebase.query("UPDATE chatapp.eval_cases SET enabled = $2 WHERE case_id = $1 RETURNING case_id, enabled",
                                 [case_id, body.get("enabled") is not False]))["rows"]
    return rows[0] if rows else JSONResponse({"error": "case not found"}, status_code=404)


@router.get("/api/ai/transparency")
async def transparency():
    async def safe(coro, default):
        try:
            return await coro
        except Exception:  # noqa: BLE001
            return default

    async def latest():
        rows = (await lakebase.query("SELECT run_id, summary, finished_at FROM chatapp.eval_runs WHERE status = 'done' "
                                     "ORDER BY finished_at DESC LIMIT 1"))["rows"]
        return rows[0] if rows else None

    async def guard_counts():
        return (await lakebase.query(
            """SELECT COUNT(*) FILTER (WHERE guard_action = 'blocked')::int AS blocked,
                      COUNT(*) FILTER (WHERE guard_action = 'redacted')::int AS redacted,
                      COUNT(*) FILTER (WHERE faithfulness IS NOT NULL)::int AS judged,
                      ROUND(AVG(faithfulness)::numeric, 3) AS avg_faithfulness,
                      COUNT(*) FILTER (WHERE feedback = -1)::int AS thumbs_down,
                      COUNT(*) FILTER (WHERE feedback = -1 AND review_status IN ('fixed','dismissed','added_to_evals'))::int AS reviewed
                 FROM chatapp.usage_log"""))["rows"][0]

    async def totals():
        return (await lakebase.query("SELECT COUNT(*)::int AS questions, MIN(created_at) AS since FROM chatapp.usage_log"))["rows"][0]

    sources, last, counts, tot = await asyncio.gather(safe(data_sources(), []), safe(latest(), None), safe(guard_counts(), None),
                                                      safe(totals(), None))
    return {"config": ai_config_summary(), "sources": sources, "latestEval": last, "guardCounts": counts, "totals": tot, "asOf": AS_OF}
