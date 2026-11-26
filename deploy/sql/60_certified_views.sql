-- Certified gold views: the only objects the Command Center, the Explorer and the Assistant read.
-- Every threshold comes from gold.qry_rules ({{live:<rule>}}); every figure is a SQL aggregate of
-- silver, never a model's output. Pipeline outputs (diagnosis, recommendations, market evidence,
-- email copy) are joined in as text with their deterministic figures. Each view carries the
-- business question it answers and its grain; edit descriptions here, never in Catalog Explorer.

-- 1. Campaign grain: the base every other campaign figure comes from ---------------------------
CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_campaign_performance AS
WITH f AS (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY account_id, lower(trim(campaign_name)) ORDER BY severity_0_to_1 DESC) AS rn
  FROM {{catalog}}.{{prefix}}_silver.pipeline_findings
)
SELECT
  c.account_id, c.account_name, c.vertical, c.sub_vertical, c.country, c.country_code, c.currency,
  c.campaign_id, c.campaign_name, c.campaign_type, c.campaign_subtype, c.campaign_status, c.report_period,
  c.bid_strategy, c.network, c.device_targeting, c.location_targeting, c.delivery_method,
  c.daily_budget, c.monthly_budget_cap, c.budget_utilization_pct,
  c.spend, c.spend_prior_period, c.spend_qoq_change_pct, c.spend_yoy_change_pct,
  c.impressions, c.eligible_impressions, c.missed_impressions,
  c.search_impression_share_pct AS impression_share_pct,
  c.impression_share_lost_budget_pct AS lost_to_budget_pct,
  c.impression_share_lost_rank_pct AS lost_to_rank_pct,
  c.top_impression_share_pct, c.absolute_top_impression_share_pct,
  c.clicks, c.ctr_pct, c.avg_cpc, c.avg_cpc_qoq_change_pct,
  c.conversions, c.conversion_rate_pct, c.cost_per_conversion, c.revenue, c.roas, c.roas_prior_period,
  c.avg_quality_score, c.expected_ctr_rating, c.ad_relevance_rating, c.landing_page_experience_rating,
  c.keyword_count, c.negative_keyword_count, c.active_ad_count, c.disapproved_ad_count, c.ad_group_count, c.policy_issues_count,
  CASE
    WHEN c.impression_share_lost_rank_pct >= {{live:rank_limited_lost_pct}} AND c.impression_share_lost_rank_pct >= c.impression_share_lost_budget_pct THEN 'Rank-limited'
    WHEN c.impression_share_lost_budget_pct >= {{live:budget_limited_lost_pct}} THEN 'Budget-limited'
    WHEN c.impression_share_lost_rank_pct >= {{live:rank_limited_lost_pct}} THEN 'Rank-limited'
    ELSE 'Healthy' END                                                     AS constraint_label,
  CASE WHEN c.budget_utilization_pct < {{live:underspend_utilization_pct}} THEN 1 ELSE 0 END AS underspend_flag,
  CASE WHEN COALESCE(m.material, false) THEN 1 ELSE 0 END                  AS material_flag,
  m.anomaly_score, CASE WHEN COALESCE(m.is_statistical_outlier, false) THEN 1 ELSE 0 END AS outlier_flag, m.cluster_label,
  COALESCE(m.revenue_opportunity, 0)                                       AS revenue_opportunity,
  CASE WHEN f.campaign_name IS NOT NULL THEN 1 ELSE 0 END                  AS has_finding,
  f.diagnosis AS finding_diagnosis, f.primary_constraint AS finding_constraint,
  f.severity_0_to_1 AS finding_severity, f.recommended_action AS finding_action,
  CASE WHEN c.currency = 'GBP' THEN {{live:fx_gbp_to_eur}} ELSE 1.0 END   AS fx_to_eur
FROM {{catalog}}.{{prefix}}_silver.campaigns c
LEFT JOIN {{catalog}}.{{prefix}}_silver.pipeline_campaign_ml m
  ON m.account_id = c.account_id AND m.campaign_name = c.campaign_name
LEFT JOIN f ON f.account_id = c.account_id AND lower(trim(f.campaign_name)) = lower(trim(c.campaign_name)) AND f.rn = 1;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_campaign_performance IS 'One row per campaign (22 campaigns in 3 pilot accounts, report period Q3 2026). Answers: how is each campaign performing (spend, impressions, impression share and what it loses to budget vs rank, clicks, conversions, revenue, ROAS, quality), what limits it (constraint_label: Rank-limited, Budget-limited or Healthy, from gold.qry_rules), whether it is material to the account''s missed opportunity (material_flag), its share of the revenue opportunity (revenue_opportunity, in the account''s currency) and the pipeline''s finding and recommended action for it. Money is in the account''s own currency (column currency); multiply by fx_to_eur for EUR. Prefer this view for any campaign-level question.';

-- 2. Account grain ------------------------------------------------------------------------------
CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_account_summary AS
WITH c AS (
  SELECT account_id,
         MAX(account_name) AS account_name, MAX(vertical) AS vertical, MAX(country) AS country, MAX(country_code) AS country_code,
         MAX(currency) AS currency, MAX(fx_to_eur) AS fx_to_eur, MAX(report_period) AS report_period,
         COUNT(*) AS campaigns,
         SUM(CASE WHEN campaign_status = 'Active' THEN 1 ELSE 0 END) AS active_campaigns,
         SUM(material_flag) AS material_campaigns,
         SUM(CASE WHEN constraint_label = 'Rank-limited' THEN 1 ELSE 0 END) AS rank_limited_campaigns,
         SUM(CASE WHEN constraint_label = 'Budget-limited' THEN 1 ELSE 0 END) AS budget_limited_campaigns,
         SUM(CASE WHEN constraint_label = 'Healthy' THEN 1 ELSE 0 END) AS healthy_campaigns,
         SUM(underspend_flag) AS underspending_campaigns,
         SUM(daily_budget) AS daily_budget,
         SUM(budget_utilization_pct * daily_budget) / NULLIF(SUM(daily_budget), 0) AS budget_utilization_pct,
         SUM(spend) AS spend, SUM(spend_prior_period) AS spend_prior_period,
         SUM(impressions) AS impressions, SUM(eligible_impressions) AS eligible_impressions, SUM(missed_impressions) AS missed_impressions,
         SUM(impression_share_pct * eligible_impressions) / NULLIF(SUM(eligible_impressions), 0) AS impression_share_pct,
         SUM(lost_to_budget_pct * eligible_impressions) / NULLIF(SUM(eligible_impressions), 0) AS lost_to_budget_pct,
         SUM(lost_to_rank_pct * eligible_impressions) / NULLIF(SUM(eligible_impressions), 0) AS lost_to_rank_pct,
         SUM(clicks) AS clicks,
         SUM(ctr_pct * impressions) / NULLIF(SUM(impressions), 0) AS ctr_pct,
         SUM(conversions) AS conversions, SUM(revenue) AS revenue,
         SUM(avg_quality_score * impressions) / NULLIF(SUM(impressions), 0) AS avg_quality_score
  FROM {{catalog}}.{{prefix}}_gold.qry_campaign_performance
  GROUP BY account_id
), k AS (
  SELECT account_id, MAX(CASE WHEN card_number = 1 THEN title END) AS top_recommendation,
         SUM(CASE WHEN priority = 'high' THEN 1 ELSE 0 END) AS high_priority_recommendations
  FROM {{catalog}}.{{prefix}}_silver.pipeline_cards GROUP BY account_id
)
SELECT c.*,
  100.0 * (c.spend - c.spend_prior_period) / NULLIF(c.spend_prior_period, 0) AS spend_qoq_change_pct,
  c.revenue / NULLIF(c.spend, 0) AS roas,
  c.spend / NULLIF(c.conversions, 0) AS cost_per_conversion,
  c.spend * c.fx_to_eur AS spend_eur, c.revenue * c.fx_to_eur AS revenue_eur,
  p.primary_constraint, p.confidence, p.urgency, p.diagnosis, p.notable_patterns, p.already_working, p.why_now_summary,
  p.revenue_opportunity, p.revenue_opportunity * c.fx_to_eur AS revenue_opportunity_eur,
  p.benchmark_impression_share_pct, p.target_impression_share_pct, p.additional_impressions, p.additional_clicks,
  p.recommendation_count, k.high_priority_recommendations, k.top_recommendation,
  p.email_subject, p.email_headline, p.model AS pipeline_model, p.generated_at AS pipeline_generated_at
FROM c
LEFT JOIN {{catalog}}.{{prefix}}_silver.pipeline_accounts p ON p.account_id = c.account_id
LEFT JOIN k ON k.account_id = c.account_id;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_account_summary IS 'One row per pilot advertiser account (DE-INS-001 Insurance Germany, GR-RET-001 Retail Greece, UK-TRV-001 Travel UK). Answers: how is each account performing and why (spend vs prior period, impression share and losses to budget and rank weighted by eligible impressions, clicks, conversions, revenue, ROAS), what limits it (primary_constraint from the pipeline: rank-constrained, budget-constrained or healthy-demand-surge; campaign counts by constraint_label), how big the opportunity is (revenue_opportunity this quarter in the account currency and in EUR, additional impressions and clicks at the vertical-benchmark impression share), how urgent (urgency 0-1 from the market evidence) and the top recommendation. Money is in the account currency; *_eur columns use gold.qry_rules.fx_gbp_to_eur.';

-- 3. Portfolio (one row) -----------------------------------------------------------------------
CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_portfolio_kpis AS
SELECT
  COUNT(*) AS accounts, SUM(campaigns) AS campaigns, COUNT(DISTINCT vertical) AS verticals, COUNT(DISTINCT country) AS countries,
  MAX(report_period) AS report_period,
  SUM(material_campaigns) AS material_campaigns, SUM(rank_limited_campaigns) AS rank_limited_campaigns,
  SUM(budget_limited_campaigns) AS budget_limited_campaigns, SUM(healthy_campaigns) AS healthy_campaigns,
  SUM(underspending_campaigns) AS underspending_campaigns,
  SUM(spend_eur) AS spend_eur, SUM(spend_prior_period * fx_to_eur) AS spend_prior_period_eur,
  100.0 * (SUM(spend_eur) - SUM(spend_prior_period * fx_to_eur)) / NULLIF(SUM(spend_prior_period * fx_to_eur), 0) AS spend_qoq_change_pct,
  SUM(daily_budget * fx_to_eur) AS daily_budget_eur,
  SUM(impressions) AS impressions, SUM(eligible_impressions) AS eligible_impressions, SUM(missed_impressions) AS missed_impressions,
  SUM(impression_share_pct * eligible_impressions) / NULLIF(SUM(eligible_impressions), 0) AS impression_share_pct,
  SUM(lost_to_budget_pct * eligible_impressions) / NULLIF(SUM(eligible_impressions), 0) AS lost_to_budget_pct,
  SUM(lost_to_rank_pct * eligible_impressions) / NULLIF(SUM(eligible_impressions), 0) AS lost_to_rank_pct,
  SUM(clicks) AS clicks, SUM(conversions) AS conversions,
  SUM(revenue_eur) AS revenue_eur, SUM(revenue_eur) / NULLIF(SUM(spend_eur), 0) AS roas,
  SUM(revenue_opportunity_eur) AS revenue_opportunity_eur,
  SUM(additional_impressions) AS additional_impressions, SUM(additional_clicks) AS additional_clicks,
  SUM(recommendation_count) AS recommendations, SUM(high_priority_recommendations) AS high_priority_recommendations,
  SUM(CASE WHEN primary_constraint = 'rank-constrained' THEN 1 ELSE 0 END) AS rank_constrained_accounts,
  SUM(CASE WHEN primary_constraint = 'budget-constrained' THEN 1 ELSE 0 END) AS budget_constrained_accounts,
  SUM(CASE WHEN primary_constraint = 'healthy-demand-surge' THEN 1 ELSE 0 END) AS healthy_accounts,
  AVG(urgency) AS avg_urgency, MAX(urgency) AS max_urgency
FROM {{catalog}}.{{prefix}}_gold.qry_account_summary;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_portfolio_kpis IS 'One row: the whole pilot portfolio (3 accounts, 22 campaigns). Answers executive questions: total spend and revenue in EUR, change vs the prior quarter, impression share and what is lost to budget vs rank, clicks, conversions, ROAS, the total revenue opportunity in EUR, recommendations, and how many accounts are rank-constrained, budget-constrained or healthy. EUR totals convert GBP with gold.qry_rules.fx_gbp_to_eur.';

-- 4. Recommendations and findings (pipeline output, one row per card / per finding) ------------
CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_recommendations AS
SELECT a.account_id, a.account_name, a.vertical, a.country, a.currency,
       r.card_number, r.title, r.affects, r.priority, r.timeframe, r.what_data_shows, r.recommended_steps,
       r.what_to_watch, r.market_fact_count, r.market_check
FROM {{catalog}}.{{prefix}}_silver.pipeline_cards r
JOIN {{catalog}}.{{prefix}}_gold.qry_account_summary a ON a.account_id = r.account_id;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_recommendations IS 'One row per recommendation card in an account''s email (3-5 per account), in the email''s order (card_number). Answers: what should each account do, how urgently (priority high/medium/low, timeframe), what the data shows (with the specific numbers), the steps (recommended_steps, " | " separated), what to watch, and whether external market research backs it (market_fact_count, market_check: the account''s number against the market''s). affects: bid, quality_score, budget_allocation or negative_keywords.';

CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_campaign_findings AS
SELECT c.account_id, c.account_name, c.vertical, c.currency, c.campaign_id, c.campaign_name, c.campaign_type,
       c.constraint_label, c.finding_constraint, c.finding_severity, c.finding_diagnosis, c.finding_action,
       c.revenue_opportunity, c.missed_impressions, c.impression_share_pct, c.lost_to_budget_pct, c.lost_to_rank_pct
FROM {{catalog}}.{{prefix}}_gold.qry_campaign_performance c
WHERE c.has_finding = 1;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_campaign_findings IS 'The campaigns the pipeline found materially worth acting on, one row each: its diagnosis, the constraint (rank, budget or balanced), severity 0-1, the recommended action and its share of the revenue opportunity. Campaigns not listed here were judged not material.';

-- 5. Market research evidence --------------------------------------------------------------------
CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_market_support AS
SELECT s.account_id, a.account_name, a.vertical, s.scope, s.card_number, s.card_title,
       s.vendor, s.fact, s.relevance_to_recommendation, s.account_vs_market
FROM {{catalog}}.{{prefix}}_silver.pipeline_market_support s
JOIN {{catalog}}.{{prefix}}_gold.qry_account_summary a ON a.account_id = s.account_id;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_market_support IS 'The market-research facts the pipeline matched to each account: scope why_now (the account-level "why act now" case) or recommendation (backing one recommendation card, card_number). account_vs_market puts the account''s own number against the market''s. Vendors: Ashcroft Research Partners (vertical ad trends), Vantage Media Metrics (media mix), SignalWatch Competitive Intelligence (competitor spend), QueryScope Insights (search demand). All vendor data is synthetic for the pilot.';

CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_market_evidence AS
SELECT vendor, source_file, source_page, table_name, verticals, fact_text, row_json
FROM {{catalog}}.{{prefix}}_silver.pipeline_market_facts;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_market_evidence IS 'Every table row extracted from the 4 market research PDFs (Q3 2026), one row each: vendor, page, the table it came from, the verticals the page covers (Insurance, Retail, Travel) and the row as text (fact_text). Use for questions about market trends, CPC benchmarks, search demand, competitor spend or media mix. Filter verticals with LIKE ''%Insurance%''. Synthetic pilot data.';

-- 6. Keyword, query, ad and auction grain -------------------------------------------------------
CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_keyword_performance AS
SELECT k.*, c.account_name, c.vertical, c.currency,
  CASE WHEN k.quality_score >= {{live:high_quality_score}} AND k.impression_share_pct < {{live:low_keyword_share_pct}} THEN 1 ELSE 0 END AS high_quality_low_share_flag,
  CASE WHEN k.quality_score <= {{live:low_quality_score}} THEN 1 ELSE 0 END AS low_quality_flag
FROM {{catalog}}.{{prefix}}_silver.keywords k
LEFT JOIN {{catalog}}.{{prefix}}_silver.campaigns c ON c.campaign_id = k.campaign_id;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_keyword_performance IS 'Keyword grain: quality score, match type, eligible and served impressions, impression share and loss to rank, clicks, CTR, CPC, spend, conversions and cost per conversion. high_quality_low_share_flag = quality score >= qry_rules.high_quality_score but impression share < low_keyword_share_pct (a bid problem, not quality); low_quality_flag = quality score <= low_quality_score.';

CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_search_terms AS
SELECT s.*, c.account_name, c.vertical,
  CASE WHEN s.is_competitor_brand_term AND s.clicks = 0 THEN 1 ELSE 0 END AS zero_click_competitor_flag
FROM {{catalog}}.{{prefix}}_silver.search_terms s
LEFT JOIN {{catalog}}.{{prefix}}_silver.campaigns c ON c.campaign_id = s.campaign_id;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_search_terms IS 'The search queries that triggered ads: impressions, clicks, CTR, conversions, the keyword matched and whether the query is a competitor''s brand. zero_click_competitor_flag marks competitor-brand queries that showed ads but got no clicks (wasted impressions).';

CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_negative_keyword_conflicts AS
SELECT n.*, a.account_name, a.vertical
FROM {{catalog}}.{{prefix}}_silver.negative_keyword_conflicts n
LEFT JOIN (SELECT DISTINCT account_id, account_name, vertical FROM {{catalog}}.{{prefix}}_silver.campaigns) a ON a.account_id = n.account_id;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_negative_keyword_conflicts IS 'Negative keywords blocking the account''s own active keywords: the negative, its match type, the keyword and campaign it blocks, and the estimated impressions blocked.';

CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_ad_strength AS
SELECT d.*, a.account_name, a.vertical
FROM {{catalog}}.{{prefix}}_silver.ads d
LEFT JOIN (SELECT DISTINCT account_id, account_name, vertical FROM {{catalog}}.{{prefix}}_silver.campaigns) a ON a.account_id = d.account_id;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_ad_strength IS 'One row per ad: ad strength rating (Excellent, Good, Average, Poor) and how many headlines and descriptions it has.';

CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_auction_insights AS
SELECT x.*, a.account_name, a.vertical
FROM {{catalog}}.{{prefix}}_silver.auction_insights x
LEFT JOIN (SELECT DISTINCT account_id, account_name, vertical FROM {{catalog}}.{{prefix}}_silver.campaigns) a ON a.account_id = x.account_id;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_auction_insights IS 'Competitive position per account and named competitor: the competitor''s impression share, overlap rate, how often they rank above this account, top-of-page rates for both, and this account''s outranking share.';

-- 7. Trend and device mix -----------------------------------------------------------------------
CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_monthly_trend AS
SELECT account_id, account_name, vertical, currency, campaign_id, campaign_name, campaign_type, t.month_number, t.month_label,
       t.spend, t.impressions, t.conversions
FROM {{catalog}}.{{prefix}}_silver.campaigns
LATERAL VIEW STACK(3,
  1, 'Jul 2026', spend_m1, impressions_m1, conversions_m1,
  2, 'Aug 2026', spend_m2, impressions_m2, conversions_m2,
  3, 'Sep 2026', spend_m3, impressions_m3, conversions_m3) t AS month_number, month_label, spend, impressions, conversions;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_monthly_trend IS 'Spend, impressions and conversions per campaign for each month of the report period (Jul, Aug, Sep 2026), in the account currency.';

CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_device_mix AS
SELECT account_id, account_name, campaign_id, campaign_name, d.device, d.impressions_pct, d.clicks_pct, d.spend_pct
FROM {{catalog}}.{{prefix}}_silver.campaigns
LATERAL VIEW STACK(3,
  'Mobile', impressions_mobile_pct, clicks_mobile_pct, spend_mobile_pct,
  'Desktop', impressions_desktop_pct, clicks_desktop_pct, spend_desktop_pct,
  'Tablet', impressions_tablet_pct, clicks_tablet_pct, spend_tablet_pct) d AS device, impressions_pct, clicks_pct, spend_pct;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_device_mix IS 'Share of impressions, clicks and spend by device (Mobile, Desktop, Tablet) per campaign, in percent.';

-- 8. The email ------------------------------------------------------------------------------------
CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_account_email AS
SELECT account_id, account_name, vertical, country, email_subject, email_headline, email_hook, email_why_now,
       email_call_to_action, pdf_file, model, generated_at
FROM {{catalog}}.{{prefix}}_silver.pipeline_accounts;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_account_email IS 'The recommendation email drafted for each account: subject, banner headline, opening hook, the "why now" bullets (" | " separated), the call to action, the PDF file name, the model that wrote the copy and when.';

CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_campaign_email AS
SELECT e.campaign_id, e.account_id, e.campaign_name, c.vertical, c.currency, e.primary_constraint, e.urgency,
       e.revenue_opportunity, e.recommendation_count, e.email_subject, e.email_headline, e.email_hook, e.email_why_now,
       e.email_call_to_action, e.pdf_file, e.model, e.generated_at
FROM {{catalog}}.{{prefix}}_silver.pipeline_campaign_emails e
LEFT JOIN {{catalog}}.{{prefix}}_silver.campaigns c ON c.campaign_id = e.campaign_id;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_campaign_email IS 'Campaign-level recommendation emails, one row per campaign that has one (which campaigns get one is a deploy setting): the campaign diagnosis (primary_constraint), urgency, revenue opportunity (the campaign''s share of the account opportunity when material, else sized for the campaign alone), number of recommendations, subject, headline, hook, why-now bullets (" | " separated), call to action, PDF file, model and when it was drafted.';
