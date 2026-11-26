"""Genie space definition for LensS Microsoft Ads, as code.

`build_serialized_space(gold, rules)` returns the dict that goes (JSON-encoded, as a string) into the
`serialized_space` field of POST /api/2.0/genie/spaces or `databricks genie update-space`. Constraints
the API enforces:
  - every `id` is a 32-char lowercase hex UUID with no hyphens
  - data_sources.tables sorted by `identifier`; every other list sorted by `id`
  - every benchmark needs >= 1 answer; answer format enum is the bare "SQL"
"""
import re
import uuid

TABLES = [
    "business_rules_config",
    "qry_portfolio_kpis", "qry_account_summary", "qry_campaign_performance",
    "qry_recommendations", "qry_campaign_findings", "qry_market_support", "qry_market_evidence", "qry_account_email", "qry_campaign_email",
    "qry_keyword_performance", "qry_search_terms", "qry_negative_keyword_conflicts", "qry_ad_strength", "qry_auction_insights",
    "qry_monthly_trend", "qry_device_mix",
    "qry_cc_priority_campaigns", "qry_cc_campaign_type", "qry_cc_share_loss",
]

INSTRUCTIONS_TEXT = """PAID-SEARCH ADVERTISING ANALYTICS — RULES AND GUARDRAILS

Scope: three pilot advertiser accounts on a paid-search platform and their campaigns for the report period Q3 2026
(Jul-Sep 2026, data as of 3 Oct 2026): DE-INS-001 (Insurance, Germany, EUR), GR-RET-001 (Retail, Greece, EUR) and
UK-TRV-001 (Travel, United Kingdom, GBP). Plus the recommendation emails drafted for each account and four synthetic
market-research reports (Ashcroft Research Partners: vertical ad trends; Vantage Media Metrics: media mix; SignalWatch
Competitive Intelligence: competitor spend; QueryScope Insights: search demand). The users are the ad seller's account
team preparing outreach to these advertisers.

CURRENCY AND FORMAT
- Account and campaign money is in the account's own currency (column currency): show € for EUR and £ for GBP,
  e.g. €198.5K, £254,019. Never add EUR and GBP amounts together: for totals across accounts use the *_eur columns
  (qry_account_summary.spend_eur, revenue_eur, revenue_opportunity_eur; qry_portfolio_kpis; qry_cc_* views), which convert
  GBP at the fixed rate in business_rules_config (fx_gbp_to_eur, {{rule:fx_gbp_to_eur}}), and say the total is in EUR.
- Percentages in the data are already in percent (impression_share_pct = 37.8 means 37.8%); never multiply them by 100.
- ROAS is revenue / spend, shown as e.g. 6.9x.

CALCULATION RULES
- Account and portfolio impression share, lost-to-budget and lost-to-rank shares are weighted by eligible impressions:
  SUM(impression_share_pct * eligible_impressions) / SUM(eligible_impressions). Never average campaign percentages.
  qry_account_summary and qry_portfolio_kpis already do this: prefer them for account-level and portfolio questions.
- CTR and quality score at account level are weighted by impressions (as in qry_account_summary).
- missed_impressions = eligible_impressions - impressions.
- constraint_label (campaign): "Rank-limited" when it loses at least {{rule:rank_limited_lost_pct}}% of impression share to rank
  (and more to rank than to budget), "Budget-limited" when it loses at least {{rule:budget_limited_lost_pct}}% to budget, else "Healthy".
- primary_constraint (account, from the recommendation pipeline): rank-constrained, budget-constrained or healthy-demand-surge.
  Rank-constrained means the account has budget but loses auctions on bid and quality, so the fix is bids and quality,
  not more budget; budget-constrained means the daily budget caps it before demand is exhausted.
- revenue_opportunity is the pipeline's deterministic sizing for the quarter: the additional impressions at the vertical's
  benchmark impression share, at the account's own click rate, conversion rate and order value, split across the
  material campaigns (material_flag = 1: the smallest set covering {{pct:materiality_cutoff}} of missed impressions). Call it an
  opportunity or an estimate, never a forecast or a guarantee.
- A high-quality, low-share keyword has quality_score >= {{rule:high_quality_score}} and impression_share_pct < {{rule:low_keyword_share_pct}}
  (high_quality_low_share_flag): a bid problem, not a quality problem.
- Use COUNT(*) on campaign views for campaign counts and COUNT(DISTINCT account_id) for account counts.

RECOMMENDATIONS, EMAILS AND MARKET EVIDENCE
- Recommendations come from qry_recommendations (one row per card, card_number is the email's order; recommended_steps
  and market_check are " | " separated lists). Campaign findings come from qry_campaign_findings.
- Market evidence matched to an account comes from qry_market_support (scope why_now or recommendation). The full set
  of extracted report rows is in qry_market_evidence; filter it with verticals LIKE '%Insurance%' (etc.).
- When comparing an account with the market, always state the account's own number next to the market's.
- The email copy (qry_account_email) was drafted by a model from these figures; quote it, don't rewrite its numbers.

GUARDRAILS
- Never forecast future spend or results, and never state a probability of success.
- Do not claim a change WILL deliver a specific uplift; say what closing a gap is worth as an estimate.
- There is no personal data in this space; do not invent customer names or contacts.
- All data is synthetic for the pilot; say so if asked about sources."""

SAMPLE_QUESTIONS = [
    "How is each account performing this quarter?",
    "Which campaigns lose the most impression share to ad rank?",
    "Which campaigns are budget-limited?",
    "What is the revenue opportunity for each account?",
    "What are the recommendations for the Insurance account?",
    "Which keywords have high quality scores but low impression share?",
    "How does each account compare with its competitors in auctions?",
    "What does the market research say about search demand for travel?",
]


def examples(g: str):
    return [
        ("How is each account performing this quarter? / Account performance summary",
         f"SELECT account_id, account_name, vertical, country, currency, spend, spend_qoq_change_pct, revenue, roas, impression_share_pct, lost_to_budget_pct, lost_to_rank_pct, primary_constraint, revenue_opportunity FROM {g}.qry_account_summary ORDER BY revenue_opportunity_eur DESC;"),
        ("What is the total spend, revenue and revenue opportunity across the portfolio?",
         f"SELECT spend_eur, revenue_eur, roas, impression_share_pct, lost_to_budget_pct, lost_to_rank_pct, revenue_opportunity_eur, recommendations FROM {g}.qry_portfolio_kpis;"),
        ("Which campaigns lose the most impression share to ad rank?",
         f"SELECT account_id, campaign_name, campaign_type, currency, lost_to_rank_pct, impression_share_pct, missed_impressions, spend, revenue_opportunity FROM {g}.qry_campaign_performance WHERE constraint_label = 'Rank-limited' ORDER BY lost_to_rank_pct DESC;"),
        ("Which campaigns are budget-limited?",
         f"SELECT account_id, campaign_name, campaign_type, currency, lost_to_budget_pct, budget_utilization_pct, daily_budget, spend, revenue_opportunity FROM {g}.qry_campaign_performance WHERE constraint_label = 'Budget-limited' ORDER BY lost_to_budget_pct DESC;"),
        ("What are the recommendations for the Insurance account? / What should we tell DE-INS-001?",
         f"SELECT card_number, title, priority, timeframe, what_data_shows, recommended_steps, what_to_watch, market_check FROM {g}.qry_recommendations WHERE vertical = 'Insurance' ORDER BY card_number;"),
        ("Why should the Travel account act now? / What market evidence backs the Travel email?",
         f"SELECT scope, card_title, vendor, fact, account_vs_market FROM {g}.qry_market_support WHERE vertical = 'Travel' ORDER BY scope DESC, card_number;"),
        ("Which keywords have high quality scores but low impression share?",
         f"SELECT account_id, campaign_name, keyword_text, match_type, quality_score, impression_share_pct, impression_share_lost_rank_pct, spend, currency FROM {g}.qry_keyword_performance WHERE high_quality_low_share_flag = 1 ORDER BY impression_share_pct;"),
        ("How does each account compare with its competitors in auctions?",
         f"SELECT account_id, competitor_name, competitor_impression_share_pct, overlap_rate_pct, position_above_rate_pct, top_of_page_rate_pct_self, top_of_page_rate_pct_competitor, outranking_share_pct_self FROM {g}.qry_auction_insights ORDER BY account_id, competitor_impression_share_pct DESC;"),
        ("Which negative keywords block the accounts' own keywords?",
         f"SELECT account_id, negative_keyword, negative_match_type, blocked_keyword_text, blocked_campaign_name, estimated_blocked_impressions FROM {g}.qry_negative_keyword_conflicts ORDER BY estimated_blocked_impressions DESC;"),
        ("What does the market research say about search demand for travel?",
         f"SELECT vendor, table_name, fact_text, source_page FROM {g}.qry_market_evidence WHERE verticals LIKE '%Travel%' AND vendor = 'QueryScope Insights' ORDER BY source_page;"),
        ("How did spend move month by month for each account?",
         f"SELECT account_id, month_number, month_label, SUM(spend) AS spend, SUM(impressions) AS impressions, SUM(conversions) AS conversions FROM {g}.qry_monthly_trend GROUP BY account_id, month_number, month_label ORDER BY account_id, month_number;"),
        ("What is the email subject and headline for each account?",
         f"SELECT account_id, vertical, email_subject, email_headline, email_call_to_action FROM {g}.qry_account_email ORDER BY account_id;"),
    ]


def benchmarks(g: str):
    return [
        ("What is the revenue opportunity for each account?",
         f"SELECT account_id, currency, revenue_opportunity, revenue_opportunity_eur FROM {g}.qry_account_summary ORDER BY revenue_opportunity_eur DESC;"),
        ("Which campaigns lose the most impression share to ad rank?",
         f"SELECT account_id, campaign_name, lost_to_rank_pct FROM {g}.qry_campaign_performance WHERE constraint_label = 'Rank-limited' ORDER BY lost_to_rank_pct DESC;"),
        ("What is the portfolio impression share?",
         f"SELECT impression_share_pct, lost_to_budget_pct, lost_to_rank_pct FROM {g}.qry_portfolio_kpis;"),
        ("How many recommendations are high priority?",
         f"SELECT account_id, COUNT(*) AS high_priority FROM {g}.qry_recommendations WHERE priority = 'high' GROUP BY account_id ORDER BY account_id;"),
        ("Which account is budget-constrained?",
         f"SELECT account_id, account_name, primary_constraint, lost_to_budget_pct FROM {g}.qry_account_summary WHERE primary_constraint = 'budget-constrained';"),
    ]


def _id() -> str:
    return uuid.uuid4().hex


def instructions(rules: dict) -> str:
    """INSTRUCTIONS_TEXT with every threshold filled in from gold.business_rules_config.
    {{rule:x}} = the value; {{pct:x}} = a share as a percentage (70%). A missing rule stops the deploy."""
    def value(kind: str, name: str) -> str:
        if name not in rules:
            raise KeyError(f"business rule '{name}' is not in business_rules_config")
        v = float(rules[name])
        if kind == "pct":
            return f"{v * 100:g}%"
        return str(int(v)) if v.is_integer() else f"{v:g}"
    return re.sub(r"\{\{(rule|pct):([a-z_]+)\}\}", lambda m: value(m.group(1), m.group(2)), INSTRUCTIONS_TEXT)


def build_serialized_space(gold_schema: str, rules: dict) -> dict:
    """gold_schema is '<catalog>.<schema>', e.g. 'cnx_automl_dev.lenss_msads_gold'."""
    return {
        "version": 2,
        "config": {"sample_questions": sorted(({"id": _id(), "question": [q]} for q in SAMPLE_QUESTIONS), key=lambda x: x["id"])},
        "data_sources": {"tables": sorted(({"identifier": f"{gold_schema}.{t}"} for t in TABLES), key=lambda x: x["identifier"])},
        "instructions": {
            "text_instructions": [{"id": _id(), "content": [instructions(rules)]}],
            "example_question_sqls": sorted(({"id": _id(), "question": [q], "sql": [s]} for q, s in examples(gold_schema)),
                                            key=lambda x: x["id"]),
        },
        "benchmarks": {"questions": sorted(({"id": _id(), "question": [q], "answer": [{"format": "SQL", "content": [s]}]}
                                            for q, s in benchmarks(gold_schema)), key=lambda x: x["id"])},
    }
