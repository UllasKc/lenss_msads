-- Command Center and Explorer views. Same population and rules as the certified views; these only
-- regroup them for the screens. Each carries a description for Genie and Catalog Explorer.

-- The Explorer's base: one row per campaign, every filterable dimension and every measure input.
CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_explorer_base AS
SELECT *, spend * fx_to_eur AS spend_eur, revenue * fx_to_eur AS revenue_eur,
       revenue_opportunity * fx_to_eur AS revenue_opportunity_eur
FROM {{catalog}}.{{prefix}}_gold.qry_campaign_performance;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_explorer_base IS 'The Explorer''s base: qry_campaign_performance with EUR columns added. Internal to the app; ask qry_campaign_performance instead.';

-- Executive: the campaigns that matter most, across all accounts.
CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_cc_priority_campaigns AS
SELECT account_id, account_name, vertical, currency, campaign_id, campaign_name, campaign_type, constraint_label,
       revenue_opportunity, revenue_opportunity * fx_to_eur AS revenue_opportunity_eur, missed_impressions,
       impression_share_pct, lost_to_budget_pct, lost_to_rank_pct, spend, roas, finding_action, finding_severity
FROM {{catalog}}.{{prefix}}_gold.qry_campaign_performance
WHERE material_flag = 1 OR has_finding = 1;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_cc_priority_campaigns IS 'The campaigns that drive the portfolio''s missed opportunity (material to their account or with a pipeline finding), with their share of the revenue opportunity in the account currency and in EUR, what limits them and the recommended action. Answers "which campaigns should we fix first".';

-- Executive: performance by campaign type across the portfolio (EUR).
CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_cc_campaign_type AS
SELECT campaign_type, COUNT(*) AS campaigns, COUNT(DISTINCT account_id) AS accounts,
       SUM(spend * fx_to_eur) AS spend_eur, SUM(revenue * fx_to_eur) AS revenue_eur,
       SUM(revenue * fx_to_eur) / NULLIF(SUM(spend * fx_to_eur), 0) AS roas,
       SUM(impressions) AS impressions, SUM(missed_impressions) AS missed_impressions,
       SUM(impression_share_pct * eligible_impressions) / NULLIF(SUM(eligible_impressions), 0) AS impression_share_pct,
       SUM(conversions) AS conversions,
       SUM(revenue_opportunity * fx_to_eur) AS revenue_opportunity_eur
FROM {{catalog}}.{{prefix}}_gold.qry_campaign_performance
GROUP BY campaign_type;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_cc_campaign_type IS 'Portfolio performance by campaign type (Search, Shopping, Performance Max, Audience, Dynamic Search Ads): spend, revenue and ROAS in EUR, impressions, missed impressions, eligible-weighted impression share, conversions and revenue opportunity in EUR.';

-- Executive: where the portfolio's impression share goes (one row per account and loss reason).
CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_cc_share_loss AS
SELECT account_id, account_name, vertical, s.reason, s.share_pct
FROM {{catalog}}.{{prefix}}_gold.qry_account_summary
LATERAL VIEW STACK(3,
  'Won', impression_share_pct,
  'Lost to budget', lost_to_budget_pct,
  'Lost to rank', lost_to_rank_pct) s AS reason, share_pct;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_cc_share_loss IS 'For each account, how its eligible impressions split into won (impression share), lost to budget and lost to rank, in percent (eligible-weighted; the three add up to about 100).';

-- The account manager's email page: each account's full pipeline result (JSON), internal to the app.
CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_pipeline_results AS
SELECT account_id, pdf_file, model, generated_at, result_json
FROM {{catalog}}.{{prefix}}_silver.pipeline_accounts;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_pipeline_results IS 'Each account''s full recommendation-pipeline result as JSON (diagnosis, cards, market mapping, email copy, chart data), for the app''s email page. Internal to the app; ask qry_account_email, qry_recommendations or qry_market_support instead.';

-- The account manager's campaign email page: each campaign email's full result (JSON), internal to the app.
CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_campaign_pipeline_results AS
SELECT campaign_id, account_id, pdf_file, model, generated_at, result_json
FROM {{catalog}}.{{prefix}}_silver.pipeline_campaign_emails;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_campaign_pipeline_results IS 'Each campaign email''s full pipeline result as JSON, for the app''s campaign page. Internal to the app; ask qry_campaign_email instead.';
