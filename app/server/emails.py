"""Generated recommendation emails (Lakebase chatapp.generated_emails) and Generate / Regenerate.

Only the latest email per account or campaign is kept: the deploy stores the pipeline's emails, and pressing Generate or Regenerate on a
campaign starts the recommendation pipeline as a one-time serverless Databricks job (as the app's service
principal, on the same model serving endpoints as the deploy). While it runs, its row is "running"; the
first status check after the job finishes reads the campaign's result from the outputs volume and stores
it, replacing the older version. A failed run leaves the current email in place.
"""
from __future__ import annotations

import json
import math
import os

from . import dbx, lakebase

PIPELINE = json.loads(os.environ.get("LENSS_PIPELINE") or "{}")
STALE_MINUTES = 90      # a "running" row older than this is treated as failed (the job's own timeout is longer)


def _finite(o):
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, list):
        return [_finite(x) for x in o]
    if isinstance(o, dict):
        return {k: _finite(v) for k, v in o.items()}
    return o


def enabled() -> bool:
    return bool(PIPELINE.get("code_dir") and PIPELINE.get("input") and PIPELINE.get("output"))


async def latest_done(scope: str, target: str) -> dict | None:
    rows = (await lakebase.query(
        """SELECT result_json, pdf_file, requested_by, finished_at, source FROM chatapp.generated_emails
            WHERE scope = $1 AND target_id = $2 AND status = 'done' AND result_json IS NOT NULL
            ORDER BY finished_at DESC NULLS LAST LIMIT 1""", [scope, target]))["rows"]
    if not rows:
        return None
    r = rows[0]
    return {"result": _finite(r["result_json"]), "pdf_file": r["pdf_file"], "by": r["requested_by"], "at": r["finished_at"], "source": r["source"]}


async def targets_with_email(scope: str, account_id: str) -> list[str]:
    rows = (await lakebase.query(
        "SELECT DISTINCT target_id FROM chatapp.generated_emails WHERE scope = $1 AND account_id = $2 AND status = 'done'",
        [scope, account_id]))["rows"]
    return [r["target_id"] for r in rows]


async def versions(scope: str, target: str) -> int:
    rows = (await lakebase.query("SELECT COUNT(*)::int AS n FROM chatapp.generated_emails WHERE scope = $1 AND target_id = $2 AND status = 'done'",
                                 [scope, target]))["rows"]
    return rows[0]["n"] if rows else 0


async def start(scope: str, target: str, account_id: str, who: str) -> dict:
    """Starts a pipeline run for one campaign (one run at a time per campaign)."""
    if scope != "campaign":
        raise ValueError("only campaign emails can be generated from the app")
    if not enabled():
        raise RuntimeError("Email generation is not configured for this app (LENSS_PIPELINE)")
    await lakebase.query(
        """UPDATE chatapp.generated_emails SET status = 'failed', finished_at = now(), error = 'no result after ' || $3 || ' minutes'
            WHERE scope = $1 AND target_id = $2 AND status = 'running' AND requested_at < now() - make_interval(mins => $3)""",
        [scope, target, STALE_MINUTES])
    running = (await lakebase.query("SELECT 1 FROM chatapp.generated_emails WHERE scope = $1 AND target_id = $2 AND status = 'running'",
                                    [scope, target]))["rows"]
    if running:
        return await status(scope, target)
    p = PIPELINE
    body = {
        "run_name": f"{p.get('run_name', 'LensS recommendation pipeline')} ({target}, from the app)",
        "tasks": [{
            "task_key": "pipeline",
            "spark_python_task": {
                "python_file": f"{p['code_dir']}/ads_pipeline.py",
                "parameters": ["--input-dir", p["input"], "--output-dir", p["output"], "--model", p.get("model", ""),
                               "--fallback-model", p.get("fallback_model", ""), "--skip-accounts", "--campaigns", target],
            },
            "environment_key": "pipeline",
            "timeout_seconds": 3600,
        }],
        "environments": [{"environment_key": "pipeline", "spec": {"environment_version": "2", "dependencies": p.get("dependencies", [])}}],
    }
    sub = await dbx.api("POST", "/api/2.2/jobs/runs/submit", json_body=body)
    run_id = sub.get("run_id")
    await lakebase.query(
        """INSERT INTO chatapp.generated_emails (scope, target_id, account_id, status, job_run_id, requested_by, model, source)
           VALUES ($1, $2, $3, 'running', $4, $5, $6, 'app')""", [scope, target, account_id, run_id, who, p.get("model")])
    return await status(scope, target)


async def status(scope: str, target: str) -> dict:
    """The newest request for this target; a finished run is collected (its result stored) on the way."""
    rows = (await lakebase.query(
        """SELECT email_id, status, job_run_id, run_page_url, requested_by, requested_at, finished_at, error FROM chatapp.generated_emails
            WHERE scope = $1 AND target_id = $2 ORDER BY requested_at DESC LIMIT 1""", [scope, target]))["rows"]
    if not rows:
        return {"status": "none", "versions": 0}
    r = rows[0]
    if r["status"] == "running" and r["job_run_id"]:
        run = await dbx.api("GET", "/api/2.2/jobs/runs/get", params={"run_id": r["job_run_id"]})
        state = run.get("state") or {}
        r["run_page_url"] = run.get("run_page_url")
        if state.get("life_cycle_state") in ("TERMINATED", "SKIPPED", "INTERNAL_ERROR"):
            if state.get("result_state") == "SUCCESS":
                try:
                    raw = await dbx.download(f"/api/2.0/fs/files{PIPELINE['output']}/campaign_{target}_result.json")
                    result = _finite(json.loads(raw))
                    await lakebase.query(
                        """UPDATE chatapp.generated_emails SET status = 'done', finished_at = now(), result_json = $2::jsonb, pdf_file = $3,
                                  model = $4, run_page_url = $5 WHERE email_id = $1""",
                        [r["email_id"], json.dumps(result), result.get("pdf_file"), result.get("model"), r["run_page_url"]])
                    # Only the latest email is kept: the older versions of this target go.
                    await lakebase.query("DELETE FROM chatapp.generated_emails WHERE scope = $1 AND target_id = $2 AND email_id <> $3",
                                         [scope, target, r["email_id"]])
                    r["status"] = "done"
                except Exception as err:  # noqa: BLE001
                    await lakebase.query("UPDATE chatapp.generated_emails SET status = 'failed', finished_at = now(), error = $2 WHERE email_id = $1",
                                         [r["email_id"], f"the result could not be read: {err}"[:500]])
                    r["status"], r["error"] = "failed", str(err)
            else:
                msg = state.get("state_message") or state.get("result_state") or "the run did not succeed"
                await lakebase.query("UPDATE chatapp.generated_emails SET status = 'failed', finished_at = now(), error = $2, run_page_url = $3 "
                                     "WHERE email_id = $1", [r["email_id"], msg[:500], r["run_page_url"]])
                r["status"], r["error"] = "failed", msg
        else:
            r["phase"] = state.get("life_cycle_state")
    r["versions"] = await versions(scope, target)
    r.pop("email_id", None)
    return r
