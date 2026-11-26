-- Silver: typed, keyed copies of the bronze landing tables (the six ads-data CSVs and the
-- pipeline's outputs). Column names are the source files' own (see the data dictionary in
-- context.metadata_*). Derived columns are only arithmetic on the same row.

CREATE OR REPLACE TABLE {{catalog}}.{{prefix}}_silver.campaigns AS
SELECT
  *,
  CAST(eligible_impressions AS BIGINT) - CAST(impressions AS BIGINT)  AS missed_impressions
FROM {{catalog}}.{{prefix}}_bronze.campaigns;
ALTER TABLE {{catalog}}.{{prefix}}_silver.campaigns ALTER COLUMN campaign_id SET NOT NULL;
ALTER TABLE {{catalog}}.{{prefix}}_silver.campaigns ADD CONSTRAINT campaigns_pk PRIMARY KEY (campaign_id) RELY;
COMMENT ON TABLE {{catalog}}.{{prefix}}_silver.campaigns IS 'One row per campaign for the report period (Q3 2026): settings, budget, spend, impressions, impression share and its losses to budget and rank, clicks, conversions, revenue, quality and audience mix. missed_impressions = eligible_impressions - impressions (the pipeline''s definition). budget_utilization_pct is the platform-reported budget pacing, used as given.';

CREATE OR REPLACE TABLE {{catalog}}.{{prefix}}_silver.keywords AS
SELECT * FROM {{catalog}}.{{prefix}}_bronze.keywords;
COMMENT ON TABLE {{catalog}}.{{prefix}}_silver.keywords IS 'Keyword grain for the campaigns the analysts dig into: match type, quality score, eligible and served impressions, impression share and loss to rank, clicks, cost, conversions.';

CREATE OR REPLACE TABLE {{catalog}}.{{prefix}}_silver.search_terms AS
SELECT * FROM {{catalog}}.{{prefix}}_bronze.search_terms;
COMMENT ON TABLE {{catalog}}.{{prefix}}_silver.search_terms IS 'The literal search queries that triggered the ads, with the keyword they matched, impressions, clicks, conversions and whether the query is a competitor brand.';

CREATE OR REPLACE TABLE {{catalog}}.{{prefix}}_silver.negative_keyword_conflicts AS
SELECT * FROM {{catalog}}.{{prefix}}_bronze.negative_keyword_conflicts;
COMMENT ON TABLE {{catalog}}.{{prefix}}_silver.negative_keyword_conflicts IS 'Negative keywords that block the account''s own active keywords, with the estimated impressions blocked.';

CREATE OR REPLACE TABLE {{catalog}}.{{prefix}}_silver.ads AS
SELECT * FROM {{catalog}}.{{prefix}}_bronze.ads;
COMMENT ON TABLE {{catalog}}.{{prefix}}_silver.ads IS 'Responsive search ads with their ad strength rating and number of headlines and descriptions.';

CREATE OR REPLACE TABLE {{catalog}}.{{prefix}}_silver.auction_insights AS
SELECT * FROM {{catalog}}.{{prefix}}_bronze.auction_insights;
COMMENT ON TABLE {{catalog}}.{{prefix}}_silver.auction_insights IS 'Head-to-head auction position against named competitors: their impression share, overlap, position-above and top-of-page rates, and this account''s outranking share.';

-- Pipeline outputs (deploy step "pipeline": the ML + NLP + GenAI pipeline run as a Databricks job)
CREATE OR REPLACE TABLE {{catalog}}.{{prefix}}_silver.pipeline_accounts AS
SELECT * FROM {{catalog}}.{{prefix}}_bronze.pipeline_accounts;
CREATE OR REPLACE TABLE {{catalog}}.{{prefix}}_silver.pipeline_cards AS
SELECT * FROM {{catalog}}.{{prefix}}_bronze.pipeline_cards;
CREATE OR REPLACE TABLE {{catalog}}.{{prefix}}_silver.pipeline_findings AS
SELECT * FROM {{catalog}}.{{prefix}}_bronze.pipeline_findings;
CREATE OR REPLACE TABLE {{catalog}}.{{prefix}}_silver.pipeline_market_support AS
SELECT * FROM {{catalog}}.{{prefix}}_bronze.pipeline_market_support;
CREATE OR REPLACE TABLE {{catalog}}.{{prefix}}_silver.pipeline_market_facts AS
SELECT * FROM {{catalog}}.{{prefix}}_bronze.pipeline_market_facts;
CREATE OR REPLACE TABLE {{catalog}}.{{prefix}}_silver.pipeline_campaign_ml AS
SELECT * FROM {{catalog}}.{{prefix}}_bronze.pipeline_campaign_ml;
CREATE OR REPLACE TABLE {{catalog}}.{{prefix}}_silver.pipeline_campaign_emails AS
SELECT * FROM {{catalog}}.{{prefix}}_bronze.pipeline_campaign_emails;
