-- Business thresholds as data, not hardcoded logic. Every certified and Command Center view reads
-- them through gold.qry_rules ({{live:<name>}} is expanded by the deploy into a read of qry_rules),
-- so changing a value here and re-running the deploy's transform and views steps moves every figure.
CREATE OR REPLACE TABLE {{catalog}}.{{prefix}}_gold.business_rules_config (
  rule_name STRING COMMENT 'Name used by gold.qry_rules and the views',
  threshold_value DOUBLE COMMENT 'The value in force',
  notes STRING COMMENT 'What the rule means, where it comes from and which views use it'
) COMMENT 'Every business threshold the gold views use, with its meaning and source. Views read these values through gold.qry_rules; quote this table when asked how a figure is defined.';

INSERT INTO {{catalog}}.{{prefix}}_gold.business_rules_config VALUES
-- Campaign constraint labels (qry_campaign_performance.Constraint_Label)
('rank_limited_lost_pct', 25, 'A campaign is "Rank-limited" when it loses at least 25% of eligible impression share to ad rank (bid and quality) and more to rank than to budget. Used by qry_campaign_performance, qry_account_summary and qry_portfolio_kpis.'),
('budget_limited_lost_pct', 10, 'A campaign is "Budget-limited" when it loses at least 10% of eligible impression share to budget and more to budget than to rank. Below both thresholds the campaign is "Healthy".'),
-- Spend pacing
('underspend_utilization_pct', 60, 'A campaign is under-spending when its platform-reported budget utilisation (budget_utilization_pct) is below 60%: budget the account has already approved but is not buying. Used by qry_campaign_performance.underspend_flag.'),
-- Keyword quality (qry_keyword_performance)
('high_quality_score', 8, 'A keyword with quality score 8 or more is high quality: if it still has low impression share, the fix is bid or bid strategy, not quality.'),
('low_quality_score', 5, 'A keyword with quality score 5 or less is low quality: if it spends heavily, the fix is ad relevance and landing page, not more bid.'),
('low_keyword_share_pct', 20, 'A keyword below 20% impression share is losing most of the auctions it is eligible for.'),
-- Materiality (the pipeline's MATERIALITY_CUTOFF, quoted here so the views and the Assistant can name it)
('materiality_cutoff', 0.70, 'The pipeline ranks an account''s campaigns by missed impressions and keeps the smallest set covering 70% of the account''s missed opportunity: these are the "material" campaigns that get a share of the revenue opportunity and a card in the email.'),
-- Currency: the pilot has EUR (Germany, Greece) and GBP (UK) accounts. Portfolio money totals are in EUR.
('fx_gbp_to_eur', 1.17, 'Illustrative fixed rate for portfolio totals only: 1 GBP = 1.17 EUR. Account and campaign figures are always shown in the account''s own currency. Change this row to use a different rate.');

-- One row, one column per rule, for the views to read. Every column is the table's value.
CREATE OR REPLACE VIEW {{catalog}}.{{prefix}}_gold.qry_rules AS
SELECT
  MAX(CASE WHEN rule_name = 'rank_limited_lost_pct' THEN threshold_value END)      AS rank_limited_lost_pct,
  MAX(CASE WHEN rule_name = 'budget_limited_lost_pct' THEN threshold_value END)    AS budget_limited_lost_pct,
  MAX(CASE WHEN rule_name = 'underspend_utilization_pct' THEN threshold_value END) AS underspend_utilization_pct,
  MAX(CASE WHEN rule_name = 'high_quality_score' THEN threshold_value END)         AS high_quality_score,
  MAX(CASE WHEN rule_name = 'low_quality_score' THEN threshold_value END)          AS low_quality_score,
  MAX(CASE WHEN rule_name = 'low_keyword_share_pct' THEN threshold_value END)      AS low_keyword_share_pct,
  MAX(CASE WHEN rule_name = 'materiality_cutoff' THEN threshold_value END)         AS materiality_cutoff,
  MAX(CASE WHEN rule_name = 'fx_gbp_to_eur' THEN threshold_value END)              AS fx_gbp_to_eur
FROM {{catalog}}.{{prefix}}_gold.business_rules_config;
COMMENT ON TABLE {{catalog}}.{{prefix}}_gold.qry_rules IS 'Every business threshold as one row (one column per rule), read by the gold views. Values come from gold.business_rules_config, which explains each one.';
