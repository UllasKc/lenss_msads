"""Command Center APIs: the executive (portfolio) view, the account manager's account and campaign
pages with the recommendation email, the email PDF, and the campaigns behind each figure.

Every figure comes from a certified gold view; nothing is computed here beyond picking rows. The
data only changes when deploy.py reloads gold, so each result is kept in memory for the current data
version (from Lakebase): every visitor gets it instantly and the warehouse isn't queried again.
"""
from __future__ import annotations

import asyncio
import json
import math
import re
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from .. import dbx, emails
from .common import current_user_email
from ..answer_cache import current_versions
from ..settings import AS_OF, GOLD, OUTPUTS_PATH
from ..sql import run_sql

router = APIRouter()

FALLBACK_TTL_S = 600     # keep results this long if the data version can't be read
WARM_EVERY_S = 300

_entries: dict[str, dict] = {}
_inflight: dict[str, asyncio.Future] = {}


async def cached(name: str, compute) -> tuple[object, bool]:
    try:
        version = (await current_versions())["data"]
    except Exception:  # noqa: BLE001
        version = None
    e = _entries.get(name)
    if e and ((e["version"] == version) if version and e["version"] else time.time() - e["at"] < FALLBACK_TTL_S):
        return e["value"], True
    key = f"{name}|{version}"
    fut = _inflight.get(key)
    if fut is None:
        fut = asyncio.get_running_loop().create_task(compute())
        _inflight[key] = fut

        def done(f, name=name, version=version, key=key):
            _inflight.pop(key, None)
            if not f.cancelled() and f.exception() is None:
                if len(_entries) > 300:
                    _entries.clear()
                _entries[name] = {"version": version, "at": time.time(), "value": f.result()}
        fut.add_done_callback(done)
    return await asyncio.shield(fut), False


async def send(name: str, compute):
    try:
        value, hit = await cached(name, compute)
        return JSONResponse(value, headers={"X-Cache": "hit" if hit else "miss"})
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": str(err)}, status_code=500)


async def q(sql: str) -> list[dict]:
    """A panel that fails comes back empty rather than failing the page."""
    try:
        return await run_sql(sql)
    except Exception as err:  # noqa: BLE001
        print(f"[dashboard] panel failed: {err}")
        return []


def sql_str(v: str) -> str:
    return "'" + v.replace("'", "''") + "'"


def _finite(o):
    """NaN and infinity (e.g. cost per conversion of a keyword with no conversions) become null: not valid JSON."""
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, list):
        return [_finite(x) for x in o]
    if isinstance(o, dict):
        return {k: _finite(v) for k, v in o.items()}
    return o


# --- executive ----------------------------------------------------------------------------------

async def compute_summary() -> dict:
    portfolio, narrative, rules = await asyncio.gather(
        q(f"SELECT * FROM {GOLD}.qry_portfolio_kpis"),
        q(f"SELECT narrative, CAST(generated_at AS STRING) AS narrative_generated_at, CAST(data_refreshed_at AS STRING) AS data_refreshed_at "
          f"FROM {GOLD}.exec_summary LIMIT 1"),
        q(f"SELECT * FROM {GOLD}.qry_rules"))
    return {**(portfolio[0] if portfolio else {}), **(narrative[0] if narrative else {"narrative": None}),
            "rules": rules[0] if rules else {}, "asOf": AS_OF}


async def compute_overview() -> dict:
    (portfolio, accounts, campaigns, recommendations, findings, support, share_loss, types, priority, trend, rules) = await asyncio.gather(
        q(f"SELECT * FROM {GOLD}.qry_portfolio_kpis"),
        q(f"SELECT * EXCEPT (diagnosis, notable_patterns, already_working) FROM {GOLD}.qry_account_summary ORDER BY revenue_opportunity_eur DESC"),
        q(f"SELECT * FROM {GOLD}.qry_explorer_base ORDER BY account_id, campaign_id"),
        q(f"SELECT * FROM {GOLD}.qry_recommendations ORDER BY account_id, card_number"),
        q(f"SELECT * FROM {GOLD}.qry_campaign_findings ORDER BY revenue_opportunity DESC"),
        q(f"SELECT * FROM {GOLD}.qry_market_support WHERE scope = 'why_now' ORDER BY account_id"),
        q(f"SELECT * FROM {GOLD}.qry_cc_share_loss ORDER BY account_id"),
        q(f"SELECT * FROM {GOLD}.qry_cc_campaign_type ORDER BY spend_eur DESC"),
        q(f"SELECT * FROM {GOLD}.qry_cc_priority_campaigns ORDER BY revenue_opportunity_eur DESC"),
        q(f"SELECT account_id, month_number, MAX(month_label) AS month_label, SUM(spend) AS spend, SUM(impressions) AS impressions, "
          f"SUM(conversions) AS conversions FROM {GOLD}.qry_monthly_trend GROUP BY account_id, month_number ORDER BY account_id, month_number"),
        q(f"SELECT * FROM {GOLD}.qry_rules"))
    # The figures behind chapter 3's issues and chapter 4's steps (certified views, no AI).
    kw, neg, terms, by_constraint = await asyncio.gather(
        q(f"SELECT COUNT(*) AS keywords, SUM(high_quality_low_share_flag) AS high_quality_low_share, SUM(low_quality_flag) AS low_quality "
          f"FROM {GOLD}.qry_keyword_performance"),
        q(f"SELECT COUNT(*) AS conflicts, SUM(estimated_blocked_impressions) AS blocked_impressions, COUNT(DISTINCT account_id) AS accounts "
          f"FROM {GOLD}.qry_negative_keyword_conflicts"),
        q(f"SELECT SUM(zero_click_competitor_flag) AS zero_click_terms, SUM(CASE WHEN zero_click_competitor_flag = 1 THEN impressions ELSE 0 END) "
          f"AS zero_click_impressions, SUM(impressions) AS term_impressions FROM {GOLD}.qry_search_terms"),
        q(f"SELECT constraint_label, COUNT(*) AS campaigns, SUM(revenue_opportunity_eur) AS revenue_opportunity_eur "
          f"FROM {GOLD}.qry_cc_priority_campaigns GROUP BY constraint_label"))
    return {"asOf": AS_OF, "portfolio": portfolio[0] if portfolio else None, "accounts": accounts, "campaigns": campaigns,
            "issues": {"keywords": kw[0] if kw else {}, "negatives": neg[0] if neg else {}, "searchTerms": terms[0] if terms else {},
                       "fixByConstraint": by_constraint},
            "recommendations": recommendations, "findings": findings, "whyNow": support, "shareLoss": share_loss,
            "campaignTypes": types, "priority": priority, "trend": trend, "rules": rules[0] if rules else {}}


@router.get("/api/dashboard/summary")
async def summary():
    return await send("summary", compute_summary)


@router.get("/api/dashboard/overview")
async def overview():
    return await send("overview", compute_overview)


# --- account manager ------------------------------------------------------------------------------

_ID = re.compile(r"[A-Z]{2}-[A-Z]{3}-\d{3}")
_CAMPAIGN_ID = re.compile(r"[A-Z]{2}-[A-Z]{3}-\d{3}-C\d{2}")


async def _account_ids() -> list[str]:
    value, _ = await cached("ids:accounts", lambda: q(f"SELECT account_id FROM {GOLD}.qry_account_summary"))
    return [r["account_id"] for r in value]


async def _campaign_ids() -> list[str]:
    value, _ = await cached("ids:campaigns", lambda: q(f"SELECT campaign_id FROM {GOLD}.qry_campaign_performance"))
    return [r["campaign_id"] for r in value]


_EMAIL_KEYS = ("scope", "account_id", "campaign_id", "campaign_name", "model", "models_used", "generated_at", "pdf_file",
               "account", "rollup", "charts", "opportunity_sizing", "ads_analysis", "market_mapping", "email_copy",
               "campaign_ids", "campaign_names", "notes")


def _pick(r: dict) -> dict:
    return {k: r.get(k) for k in _EMAIL_KEYS}


def _email_of(result: list[dict]) -> dict | None:
    """The email and its evidence from a pipeline result row (not the pipeline's intermediate EDA tables)."""
    if not result or not result[0].get("result_json"):
        return None
    try:
        r = _finite(json.loads(result[0]["result_json"]))
    except (json.JSONDecodeError, TypeError):
        return None
    return _pick(r)


async def compute_account(account_id: str) -> dict:
    a = sql_str(account_id)
    (summary_rows, campaigns, recs, support, findings, keywords, terms, negatives, ads, auction, trend, result, camp_emails) = await asyncio.gather(
        q(f"SELECT * FROM {GOLD}.qry_account_summary WHERE account_id = {a}"),
        q(f"SELECT * FROM {GOLD}.qry_explorer_base WHERE account_id = {a} ORDER BY revenue_opportunity DESC, spend DESC"),
        q(f"SELECT * FROM {GOLD}.qry_recommendations WHERE account_id = {a} ORDER BY card_number"),
        q(f"SELECT * FROM {GOLD}.qry_market_support WHERE account_id = {a} ORDER BY scope DESC, card_number"),
        q(f"SELECT * FROM {GOLD}.qry_campaign_findings WHERE account_id = {a} ORDER BY revenue_opportunity DESC"),
        q(f"SELECT * FROM {GOLD}.qry_keyword_performance WHERE account_id = {a} ORDER BY spend DESC"),
        q(f"SELECT * FROM {GOLD}.qry_search_terms WHERE account_id = {a} ORDER BY impressions DESC"),
        q(f"SELECT * FROM {GOLD}.qry_negative_keyword_conflicts WHERE account_id = {a} ORDER BY estimated_blocked_impressions DESC"),
        q(f"SELECT * FROM {GOLD}.qry_ad_strength WHERE account_id = {a} ORDER BY campaign_name, ad_id"),
        q(f"SELECT * FROM {GOLD}.qry_auction_insights WHERE account_id = {a} ORDER BY competitor_impression_share_pct DESC"),
        q(f"SELECT month_number, MAX(month_label) AS month_label, SUM(spend) AS spend, SUM(impressions) AS impressions, "
          f"SUM(conversions) AS conversions FROM {GOLD}.qry_monthly_trend WHERE account_id = {a} GROUP BY month_number ORDER BY month_number"),
        q(f"SELECT result_json, pdf_file, model, CAST(generated_at AS STRING) AS generated_at FROM {GOLD}.qry_pipeline_results WHERE account_id = {a}"),
        q(f"SELECT campaign_id FROM {GOLD}.qry_campaign_pipeline_results WHERE account_id = {a}"))
    email = _email_of(result)
    return {"asOf": AS_OF, "account": summary_rows[0] if summary_rows else None, "campaigns": campaigns, "recommendations": recs,
            "marketSupport": support, "findings": findings, "keywords": keywords, "searchTerms": terms, "negatives": negatives,
            "ads": ads, "auction": auction, "trend": trend, "email": email, "pdfAvailable": bool(OUTPUTS_PATH and result),
            "campaignEmails": [r["campaign_id"] for r in camp_emails]}


@router.get("/api/dashboard/account/{account_id}")
async def account(account_id: str):
    if not _ID.fullmatch(account_id) or account_id not in await _account_ids():
        return JSONResponse({"error": "unknown account"}, status_code=404)
    try:
        d, hit = await cached(f"account:{account_id}", lambda: compute_account(account_id))
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": str(err)}, status_code=500)
    d = dict(d)
    # The newest stored email versions (Lakebase): generated from the app after the data was loaded.
    try:
        stored = await emails.latest_done("account", account_id)
        if stored:
            d["email"] = _pick(stored["result"])
            d["emailMeta"] = {k: stored[k] for k in ("by", "at", "source")}
        d["campaignEmails"] = sorted(set(d.get("campaignEmails") or []) | set(await emails.targets_with_email("campaign", account_id)))
        # One email for campaigns the account manager chose (the latest per account), and its generation state.
        d["canGenerate"] = emails.enabled()
        sel = await emails.latest_done("selection", account_id)
        if sel:
            d["selectionEmail"] = _pick(sel["result"])
            d["selectionMeta"] = {"by": sel["by"], "at": sel["at"], "source": sel["source"], "notes": sel["notes"],
                                  "campaignIds": sel["campaign_ids"] or (sel["result"] or {}).get("campaign_ids")}
        d["selectionGeneration"] = await emails.status("selection", account_id)
    except Exception as err:  # noqa: BLE001 -- Lakebase down: the loaded data still shows
        print(f"[emails] {err}")
    return JSONResponse(d, headers={"X-Cache": "hit" if hit else "miss"})


async def _notes_of(req: Request) -> dict:
    try:
        body = await req.json()
    except Exception:  # noqa: BLE001 -- no body: generate without notes
        body = {}
    return body if isinstance(body, dict) else {}


@router.post("/api/dashboard/account/{account_id}/generate-selection")
async def generate_selection_email(account_id: str, req: Request):
    """One email for several campaigns of this account, chosen by the account manager (with optional notes)."""
    if not _ID.fullmatch(account_id) or account_id not in await _account_ids():
        return JSONResponse({"error": "unknown account"}, status_code=404)
    body = await _notes_of(req)
    known = set(await _campaign_ids())
    wanted = sorted({str(x) for x in (body.get("campaigns") or []) if isinstance(x, str)})
    if len(wanted) < 2 or any(not _CAMPAIGN_ID.fullmatch(x) or x not in known or not x.startswith(account_id + "-") for x in wanted):
        return JSONResponse({"error": "choose at least two campaigns of this account"}, status_code=400)
    try:
        return await emails.start("selection", account_id, account_id, current_user_email(req), wanted, body.get("notes") or "")
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": str(err)}, status_code=502)


@router.get("/api/dashboard/account/{account_id}/selection-generation")
async def selection_email_generation(account_id: str):
    if not _ID.fullmatch(account_id):
        return JSONResponse({"error": "unknown account"}, status_code=404)
    try:
        return await emails.status("selection", account_id)
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": str(err)}, status_code=502)


@router.get("/api/dashboard/pdf/selection/{account_id}")
async def selection_pdf(account_id: str):
    """The email for the selected campaigns of an account, as the pipeline rendered it."""
    if not OUTPUTS_PATH or not _ID.fullmatch(account_id) or account_id not in await _account_ids():
        return JSONResponse({"error": "unknown account"}, status_code=404)
    stored = await emails.latest_done("selection", account_id)
    return await _send_pdf(stored["pdf_file"] if stored else None, f"{account_id}_selected")


async def compute_campaign(campaign_id: str) -> dict:
    c = sql_str(campaign_id)
    rows = await q(f"SELECT * FROM {GOLD}.qry_explorer_base WHERE campaign_id = {c}")
    if not rows:
        return {"campaign": None}
    camp = rows[0]
    a, name = sql_str(camp["account_id"]), sql_str(camp["campaign_name"])
    keywords, terms, negatives, ads, trend, devices, account_rows, result = await asyncio.gather(
        q(f"SELECT * FROM {GOLD}.qry_keyword_performance WHERE campaign_id = {c} ORDER BY spend DESC"),
        q(f"SELECT * FROM {GOLD}.qry_search_terms WHERE campaign_id = {c} ORDER BY impressions DESC"),
        q(f"SELECT * FROM {GOLD}.qry_negative_keyword_conflicts WHERE account_id = {a} AND blocked_campaign_name = {name} "
          f"ORDER BY estimated_blocked_impressions DESC"),
        q(f"SELECT * FROM {GOLD}.qry_ad_strength WHERE account_id = {a} AND campaign_name = {name} ORDER BY ad_id"),
        q(f"SELECT * FROM {GOLD}.qry_monthly_trend WHERE campaign_id = {c} ORDER BY month_number"),
        q(f"SELECT * FROM {GOLD}.qry_device_mix WHERE campaign_id = {c}"),
        q(f"SELECT account_id, account_name, vertical, country, currency, primary_constraint, revenue_opportunity, campaigns "
          f"FROM {GOLD}.qry_account_summary WHERE account_id = {a}"),
        q(f"SELECT result_json FROM {GOLD}.qry_campaign_pipeline_results WHERE campaign_id = {c}"))
    return {"asOf": AS_OF, "campaign": camp, "account": account_rows[0] if account_rows else None, "keywords": keywords,
            "searchTerms": terms, "negatives": negatives, "ads": ads, "trend": trend, "devices": devices,
            "email": _email_of(result), "pdfAvailable": bool(OUTPUTS_PATH and result)}


@router.get("/api/dashboard/campaign/{campaign_id}")
async def campaign(campaign_id: str):
    if not _CAMPAIGN_ID.fullmatch(campaign_id) or campaign_id not in await _campaign_ids():
        return JSONResponse({"error": "unknown campaign"}, status_code=404)
    try:
        d, hit = await cached(f"campaign:{campaign_id}", lambda: compute_campaign(campaign_id))
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": str(err)}, status_code=500)
    d = dict(d)
    d["canGenerate"] = emails.enabled()
    try:
        stored = await emails.latest_done("campaign", campaign_id)
        if stored:
            d["email"] = _pick(stored["result"])
            d["pdfAvailable"] = bool(OUTPUTS_PATH and stored["pdf_file"])
            d["emailMeta"] = {k: stored[k] for k in ("by", "at", "source", "notes")}
        d["generation"] = await emails.status("campaign", campaign_id)
    except Exception as err:  # noqa: BLE001
        print(f"[emails] {err}")
    return JSONResponse(d, headers={"X-Cache": "hit" if hit else "miss"})


@router.post("/api/dashboard/campaign/{campaign_id}/generate")
async def generate_campaign_email(campaign_id: str, req: Request):
    """Generate (or regenerate) this campaign's email: starts the recommendation pipeline as a Databricks job."""
    if not _CAMPAIGN_ID.fullmatch(campaign_id) or campaign_id not in await _campaign_ids():
        return JSONResponse({"error": "unknown campaign"}, status_code=404)
    body = await _notes_of(req)
    try:
        return await emails.start("campaign", campaign_id, campaign_id.rsplit("-C", 1)[0], current_user_email(req),
                                  notes=body.get("notes") or "")
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": str(err)}, status_code=502)


@router.get("/api/dashboard/campaign/{campaign_id}/generation")
async def campaign_email_generation(campaign_id: str):
    if not _CAMPAIGN_ID.fullmatch(campaign_id):
        return JSONResponse({"error": "unknown campaign"}, status_code=404)
    try:
        return await emails.status("campaign", campaign_id)
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": str(err)}, status_code=502)


@router.get("/api/dashboard/pdf/campaign/{campaign_id}")
async def campaign_pdf(campaign_id: str):
    """A campaign's recommendation email as the pipeline rendered it."""
    if not OUTPUTS_PATH or not _CAMPAIGN_ID.fullmatch(campaign_id) or campaign_id not in await _campaign_ids():
        return JSONResponse({"error": "unknown campaign"}, status_code=404)
    stored = await emails.latest_done("campaign", campaign_id)
    if stored and stored["pdf_file"]:
        return await _send_pdf(stored["pdf_file"], campaign_id)
    rows = await q(f"SELECT pdf_file FROM {GOLD}.qry_campaign_pipeline_results WHERE campaign_id = {sql_str(campaign_id)}")
    return await _send_pdf(rows[0]["pdf_file"] if rows else None, campaign_id)


@router.get("/api/dashboard/pdf/{account_id}")
async def pdf(account_id: str):
    """The recommendation email as the pipeline rendered it (PDF in the pipeline_outputs volume)."""
    if not OUTPUTS_PATH or not _ID.fullmatch(account_id) or account_id not in await _account_ids():
        return JSONResponse({"error": "unknown account"}, status_code=404)
    rows = await q(f"SELECT pdf_file FROM {GOLD}.qry_pipeline_results WHERE account_id = {sql_str(account_id)}")
    return await _send_pdf(rows[0]["pdf_file"] if rows else None, account_id)


async def _send_pdf(fname: str | None, prefix: str):
    if not fname or not re.fullmatch(r"[\w.-]+\.pdf", fname):
        return JSONResponse({"error": "no email PDF for this account or campaign"}, status_code=404)
    try:
        data = await dbx.download(f"/api/2.0/fs/files{OUTPUTS_PATH}/{fname}")
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": f"the PDF could not be read: {err}"}, status_code=502)
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{prefix}_{fname}"'})


# --- the campaigns behind a figure ------------------------------------------------------------------
# Lists are fixed here; a request only picks one, plus an account, campaign type or vertical where the
# list needs it (checked against the data, so nothing typed reaches the SQL).

LISTS = {
    "all": ("TRUE", "revenue_opportunity_eur DESC, spend_eur DESC", None),
    "account": ("account_id = {v}", "revenue_opportunity DESC, spend DESC", "account"),
    "vertical": ("vertical = {v}", "revenue_opportunity DESC, spend DESC", "vertical"),
    "type": ("campaign_type = {v}", "revenue_opportunity_eur DESC, spend_eur DESC", "type"),
    "rank_limited": ("constraint_label = 'Rank-limited'", "lost_to_rank_pct DESC", None),
    "budget_limited": ("constraint_label = 'Budget-limited'", "lost_to_budget_pct DESC", None),
    "healthy": ("constraint_label = 'Healthy'", "spend_eur DESC", None),
    "material": ("material_flag = 1 OR has_finding = 1", "revenue_opportunity_eur DESC", None),
    "underspend": ("underspend_flag = 1", "budget_utilization_pct", None),
    "with_finding": ("has_finding = 1", "finding_severity DESC", None),
}
COLUMNS = ("account_id, account_name, vertical, currency, campaign_id, campaign_name, campaign_type, campaign_subtype, bid_strategy, "
           "constraint_label, daily_budget, budget_utilization_pct, spend, spend_qoq_change_pct, impressions, missed_impressions, "
           "impression_share_pct, lost_to_budget_pct, lost_to_rank_pct, clicks, ctr_pct, avg_cpc, conversions, cost_per_conversion, "
           "revenue, roas, avg_quality_score, material_flag, has_finding, revenue_opportunity, revenue_opportunity_eur, spend_eur, "
           "finding_action")


async def _allowed(kind: str) -> list[str]:
    col = {"account": "account_id", "vertical": "vertical", "type": "campaign_type"}[kind]
    value, _ = await cached(f"values:{kind}", lambda: q(f"SELECT DISTINCT {col} AS v FROM {GOLD}.qry_explorer_base WHERE {col} IS NOT NULL"))
    return [str(r["v"]) for r in value]


@router.get("/api/dashboard/campaigns")
async def campaigns(req: Request):
    name = str(req.query_params.get("list") or "")
    if name not in LISTS:
        return JSONResponse({"error": "unknown list"}, status_code=400)
    where, order, needs = LISTS[name]
    value = ""
    if needs:
        v = str(req.query_params.get("value") or "")
        if v not in await _allowed(needs):
            return JSONResponse({"error": f"unknown {needs}"}, status_code=400)
        value = sql_str(v)
    cond = where.format(v=value)

    async def compute():
        totals, rows = await asyncio.gather(
            q(f"SELECT COUNT(*) AS campaigns, SUM(spend_eur) AS spend_eur, SUM(revenue_opportunity_eur) AS revenue_opportunity_eur, "
              f"SUM(missed_impressions) AS missed_impressions FROM {GOLD}.qry_explorer_base WHERE {cond}"),
            q(f"SELECT {COLUMNS} FROM {GOLD}.qry_explorer_base WHERE {cond} ORDER BY {order} LIMIT 500"))
        return {"totals": totals[0] if totals else {}, "rows": rows, "truncated": False}
    return await send(f"campaigns:{name}:{value}", compute)


def start_warmup() -> None:
    """Have the Command Center ready before anyone asks: when the app starts, then whenever the data
    version changes (a quick Lakebase read every few minutes; the warehouse only when something changed)."""
    async def loop() -> None:
        await asyncio.sleep(3)
        while True:
            try:
                await asyncio.gather(cached("summary", compute_summary), cached("overview", compute_overview))
            except Exception as err:  # noqa: BLE001
                print(f"[dashboard] warm-up failed: {err}")
            await asyncio.sleep(WARM_EVERY_S)
    asyncio.get_running_loop().create_task(loop())
