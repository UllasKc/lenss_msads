"""Explorer APIs: filter values, the filtered figures and breakdowns, and the campaigns behind any
chart item. Every measure uses the same formula as the certified views (impression share and its
losses weighted by eligible impressions, CTR and quality score by impressions), so with no filters the
Explorer reconciles exactly to the Command Center. Money is in EUR (GBP converted at the business
rule's rate), since a filtered view can span accounts in different currencies."""
from __future__ import annotations

import asyncio
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from ..answer_cache import current_versions
from ..settings import AS_OF, GOLD
from ..sql import run_sql

router = APIRouter()
BASE = f"{GOLD}.qry_explorer_base"

# Filterable dimensions: query parameter -> column of qry_explorer_base.
DIMS = {"account": "account_id", "vertical": "vertical", "country": "country", "type": "campaign_type",
        "subtype": "campaign_subtype", "bid": "bid_strategy", "constraint": "constraint_label", "device": "device_targeting"}

MEASURES = """
  COUNT(*) AS campaigns,
  COUNT(DISTINCT account_id) AS accounts,
  SUM(spend_eur) AS spend_eur,
  SUM(revenue_eur) AS revenue_eur,
  SUM(revenue_eur) / NULLIF(SUM(spend_eur), 0) AS roas,
  SUM(impressions) AS impressions,
  SUM(eligible_impressions) AS eligible_impressions,
  SUM(missed_impressions) AS missed_impressions,
  SUM(impression_share_pct * eligible_impressions) / NULLIF(SUM(eligible_impressions), 0) AS impression_share_pct,
  SUM(lost_to_budget_pct * eligible_impressions) / NULLIF(SUM(eligible_impressions), 0) AS lost_to_budget_pct,
  SUM(lost_to_rank_pct * eligible_impressions) / NULLIF(SUM(eligible_impressions), 0) AS lost_to_rank_pct,
  SUM(clicks) AS clicks,
  SUM(ctr_pct * impressions) / NULLIF(SUM(impressions), 0) AS ctr_pct,
  SUM(spend_eur) / NULLIF(SUM(clicks), 0) AS avg_cpc_eur,
  SUM(conversions) AS conversions,
  100.0 * SUM(conversions) / NULLIF(SUM(clicks), 0) AS conversion_rate_pct,
  SUM(spend_eur) / NULLIF(SUM(conversions), 0) AS cost_per_conversion_eur,
  SUM(avg_quality_score * impressions) / NULLIF(SUM(impressions), 0) AS avg_quality_score,
  SUM(revenue_opportunity_eur) AS revenue_opportunity_eur,
  SUM(material_flag) AS material_campaigns,
  SUM(CASE WHEN constraint_label = 'Rank-limited' THEN 1 ELSE 0 END) AS rank_limited,
  SUM(CASE WHEN constraint_label = 'Budget-limited' THEN 1 ELSE 0 END) AS budget_limited,
  SUM(CASE WHEN constraint_label = 'Healthy' THEN 1 ELSE 0 END) AS healthy,
  SUM(underspend_flag) AS underspending"""

_entries: dict[str, dict] = {}


async def cached(key: str, compute):
    """Cached per data version, like the Command Center; filters are part of the key."""
    try:
        version = (await current_versions())["data"]
    except Exception:  # noqa: BLE001
        version = None
    e = _entries.get(key)
    if e and ((e["version"] == version) if version and e["version"] else time.time() - e["at"] < 600):
        return e["value"]
    value = await compute()
    if len(_entries) > 300:
        _entries.clear()
    _entries[key] = {"version": version, "at": time.time(), "value": value}
    return value


def sql_str(v: str) -> str:
    return "'" + v.replace("'", "''") + "'"


async def q(sql: str) -> list[dict]:
    try:
        return await run_sql(sql)
    except Exception as err:  # noqa: BLE001
        print(f"[explorer] query failed: {err}")
        return []


async def options() -> dict:
    async def compute():
        lists = await asyncio.gather(*(run_sql(f"SELECT {col} AS v FROM {BASE} WHERE {col} IS NOT NULL GROUP BY {col} ORDER BY {col}")
                                       for col in DIMS.values()))
        names = await run_sql(f"SELECT DISTINCT account_id, account_name, vertical, country, currency FROM {BASE} ORDER BY account_id")
        return {"dims": {k: [str(r["v"]) for r in rows] for k, rows in zip(DIMS, lists)}, "accounts": names, "asOf": AS_OF}
    return await cached("options", compute)


class BadRequest(Exception):
    pass


async def filters_from(params, alias: str = "") -> tuple[str, dict]:
    """Only values that exist in the data are accepted, so nothing user-typed reaches the SQL."""
    opts = await options()
    clauses, applied = [], {}
    for k, col in DIMS.items():
        v = params.get(k) or ""
        if not v:
            continue
        if v not in opts["dims"].get(k, []):
            raise BadRequest(f"Unknown {k}: {v}")
        clauses.append(f"{alias}{col} = {sql_str(v)}")
        applied[k] = v
    return ("WHERE " + " AND ".join(clauses)) if clauses else "", applied


@router.get("/api/explorer/options")
async def explorer_options():
    try:
        return await options()
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": str(err)}, status_code=500)


CAMPAIGN_COLUMNS = ("account_id, account_name, vertical, country, currency, campaign_id, campaign_name, campaign_type, campaign_subtype, "
                    "bid_strategy, device_targeting, constraint_label, daily_budget, budget_utilization_pct, spend, spend_eur, "
                    "spend_qoq_change_pct, impressions, eligible_impressions, missed_impressions, impression_share_pct, lost_to_budget_pct, "
                    "lost_to_rank_pct, clicks, ctr_pct, avg_cpc, conversions, conversion_rate_pct, cost_per_conversion, revenue, revenue_eur, "
                    "roas, avg_quality_score, material_flag, has_finding, underspend_flag, revenue_opportunity, revenue_opportunity_eur, "
                    "anomaly_score, cluster_label, finding_action")


@router.get("/api/explorer/campaigns")
async def explorer_campaigns(req: Request):
    """The campaigns behind any Explorer chart item: the current filters plus the item's own (sent as one more filter)."""
    try:
        where, applied = await filters_from(req.query_params)

        async def compute():
            totals, rows = await asyncio.gather(
                q(f"SELECT COUNT(*) AS campaigns, SUM(spend_eur) AS spend_eur, SUM(revenue_opportunity_eur) AS revenue_opportunity_eur, "
                  f"SUM(missed_impressions) AS missed_impressions FROM {BASE} {where}"),
                q(f"SELECT {CAMPAIGN_COLUMNS} FROM {BASE} {where} ORDER BY revenue_opportunity_eur DESC, spend_eur DESC LIMIT 500"))
            return {"totals": totals[0] if totals else {}, "rows": rows, "truncated": False}
        return await cached("campaigns:" + repr(sorted(applied.items())), compute)
    except BadRequest as err:
        return JSONResponse({"error": str(err)}, status_code=400)


@router.get("/api/explorer/data")
async def explorer_data(req: Request):
    """One round trip for the whole Explorer: filtered measures (and the whole portfolio for comparison),
    breakdowns by every dimension, the campaigns, the monthly trend, keywords, search terms and competitors."""
    try:
        where, applied = await filters_from(req.query_params)
        in_scope = f"campaign_id IN (SELECT campaign_id FROM {BASE} {where})"
        accounts_in_scope = f"account_id IN (SELECT account_id FROM {BASE} {where})"

        async def compute():
            # The totals and every breakdown in one statement (GROUPING SETS): a small warehouse runs few queries at once.
            cols = list(DIMS.values())
            dim_case = " ".join(f"WHEN GROUPING({c}) = 0 THEN '{c}'" for c in cols)
            key_case = " ".join(f"WHEN GROUPING({c}) = 0 THEN {c}" for c in cols)
            sets = ", ".join(["()"] + [f"({c})" for c in cols])
            grouped_sql = (f"SELECT CASE {dim_case} ELSE 'total' END AS dim, CASE {key_case} END AS k, {MEASURES} "
                           f"FROM {BASE} {where} GROUP BY GROUPING SETS ({sets})")
            (grouped, portfolio, campaigns, trend, keywords, terms, auction) = await asyncio.gather(
                q(grouped_sql),
                cached("portfolio", lambda: q(f"SELECT {MEASURES} FROM {BASE}")),
                q(f"SELECT {CAMPAIGN_COLUMNS} FROM {BASE} {where} ORDER BY revenue_opportunity_eur DESC, spend_eur DESC"),
                q(f"SELECT t.month_number, MAX(t.month_label) AS month_label, "
                  f"SUM(t.spend * CASE WHEN t.currency = 'GBP' THEN (SELECT fx_gbp_to_eur FROM {GOLD}.qry_rules) ELSE 1 END) AS spend_eur, "
                  f"SUM(t.impressions) AS impressions, SUM(t.conversions) AS conversions "
                  f"FROM {GOLD}.qry_monthly_trend t WHERE {in_scope} GROUP BY t.month_number ORDER BY t.month_number"),
                q(f"SELECT account_id, campaign_name, ad_group_name, keyword_text, match_type, quality_score, impression_share_pct, "
                  f"impression_share_lost_rank_pct, clicks, spend, conversions, cost_per_conversion, currency, "
                  f"high_quality_low_share_flag, low_quality_flag FROM {GOLD}.qry_keyword_performance WHERE {in_scope} ORDER BY spend DESC"),
                q(f"SELECT account_id, campaign_name, search_term, matched_keyword_text, impressions, clicks, ctr_pct, conversions, "
                  f"is_competitor_brand_term, zero_click_competitor_flag FROM {GOLD}.qry_search_terms WHERE {in_scope} ORDER BY impressions DESC"),
                q(f"SELECT * FROM {GOLD}.qry_auction_insights WHERE {accounts_in_scope} ORDER BY account_id, competitor_impression_share_pct DESC"))
            totals = next((r for r in grouped if r["dim"] == "total"), None)
            order = {"constraint_label": "campaigns"}
            by = {}
            for k, col in DIMS.items():
                rows = [{kk: vv for kk, vv in r.items() if kk != "dim"} for r in grouped if r["dim"] == col]
                key = order.get(col, "spend_eur")
                by[k] = sorted(rows, key=lambda r: -float(r.get(key) or 0))
            return {"asOf": AS_OF, "applied": applied, "totals": totals and {kk: vv for kk, vv in totals.items() if kk not in ("dim", "k")},
                    "portfolio": portfolio[0] if portfolio else None, "by": by,
                    "campaigns": campaigns, "trend": trend, "keywords": keywords, "searchTerms": terms, "auction": auction}
        return await cached("data:" + repr(sorted(applied.items())), compute)
    except BadRequest as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": str(err)}, status_code=500)
