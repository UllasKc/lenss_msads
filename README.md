# LensS AdsOutreach

Decision intelligence for Microsoft Ads seller outreach, built on Databricks by the Concentrix Data & Analytics Practice and presented as **Concentrix LensS**. Three pilot advertiser accounts (Insurance in Germany, Retail in Greece, Travel in the UK) are analysed with their campaigns and joined with external market research to draft the recommendation email the account team sends to each customer.

Everything runs in Databricks: the data in Unity Catalog, the recommendation pipeline as a serverless job on Databricks model serving, the app as a Databricks App, chat history in Lakebase and the Assistant on a Genie space. No API keys.

| Tab | What it does |
|---|---|
| **Command Center** | Two personas, picked in the top bar. **Executive**: the pilot portfolio: spend, ROAS, impression share won and lost, the revenue opportunity, one card per account, why they aren't spending more, the campaigns to fix first and the market evidence. **Account manager**: pick an account (all its campaigns and its recommendation email laid out as a page, with PDF download and copy) or a campaign (that campaign alone, with its keywords, search terms, negative-keyword conflicts and ads) |
| **Explorer** | Drill down to any account or campaign: 8 filters, a dimension × measure workspace, keywords, queries, competitors and every campaign in the view |
| **Assistant** | Plain-language questions answered by the Genie space: Quick answer, Deep analysis or Auto, with routing, memory, charts, SQL and a quality score |
| **Observability** | Traces, answer quality and faithfulness, performance, drift, guardrails, evaluations, Responsible AI and Databricks cost |

## Repository layout

| Path | Contents |
|---|---|
| `app/` | The Databricks App. `app.py` (FastAPI + uvicorn) and `server/`: the Python backend, a port of the LensS Node/AppKit server (same routes, request and response shapes, Lakebase tables). `public/`: the LensS front end (static HTML/CSS/JS) |
| `pipeline/` | The ML + NLP + GenAI recommendation pipeline (`ads_pipeline.py`, from Ramesh's `05_analyze_and_generate_emails.py`), run as a Databricks job: inputs and outputs in Unity Catalog volumes, GenAI calls on Databricks model serving (`databricks-gpt-oss-120b`, fallback `databricks-llama-4-maverick`), and extra outputs for the app (deterministic rollup, chart data, flat tables) |
| `deploy/` | One-command deploy (`deploy.py`), the config, the SQL (silver, rules, certified and Command Center views), the Genie space as code, the Lakebase schema, evaluation cases and the smoke and routing tests |
| `lenss_adseller_outreach_synthetic_data/` | Ramesh's pilot package. Only the scripts are in git; the data (`input/`, `output/`, `misc/`) stays local and is uploaded by the deploy. The scripts regenerate it |

## Deploy

```bash
python -m venv .venv && .venv/Scripts/activate        # Windows; source .venv/bin/activate elsewhere
pip install -r deploy/requirements.txt pandas openpyxl psycopg2-binary
python deploy/deploy.py --config deploy/config/personal.json
```

Steps, in order (`--only a,b` or `--skip a` to run part):

| Step | What it does |
|---|---|
| `schemas` | `<catalog>.lenss_msads_{bronze,silver,gold,context}`, volumes `bronze.raw_files` and `gold.pipeline_outputs` |
| `carryover` | Only with config `copy_outputs_from_catalog`: copies the generated emails from an earlier catalog, so a catalog move makes no model calls |
| `ingest` | Uploads the 6 ads-data CSVs and 4 market PDFs, lands the CSVs as bronze tables and `misc/metadata.xlsx` as context tables |
| `pipeline` | Runs the recommendation pipeline (account emails) as a serverless job and loads its outputs (`lenss_*.jsonl`) as bronze tables. A full deploy reuses the last run's outputs; `--only pipeline` writes the emails again |
| `campaigns` | Campaign-level emails for config `pipeline_campaigns` (personal: one campaign, org: `"all"`). A full deploy generates only the missing ones; `--only campaigns` writes them again |
| `transform` | Silver tables, `gold.business_rules_config` / `qry_rules`, the certified views |
| `views` | Command Center and Explorer views |
| `summary` | The executive summary, written from the views (no LLM) |
| `genie` | The Genie space "LensS AdsOutreach Analytics": 19 certified sources, instructions, examples, benchmarks |
| `lakebase` | Database `chatappmsads`: chat history, usage log, answer cache, evaluations, memory |
| `app` | The Databricks App (`app_name` in the config, e.g. `lenss-adsoutreach`): resources, grants (including READ VOLUME on the email PDFs), sync and deploy |
| `smoke` | End-to-end test of the deployed URL (needs `LENSS_SMOKE_CLIENT_ID` / `LENSS_SMOKE_CLIENT_SECRET`) |

## Run the app locally

```bash
cd app
pip install -r requirements.txt
DATABRICKS_CONFIG_PROFILE=personal DATABRICKS_WAREHOUSE_ID=<id> LENSS_GOLD_SCHEMA=<catalog>.lenss_msads_gold \
LENSS_OUTPUTS_PATH=/Volumes/<catalog>/lenss_msads_gold/pipeline_outputs/latest DATABRICKS_APP_PORT=8000 python app.py
```

Add the `PG*` and `LAKEBASE_ENDPOINT` settings from `app/app.yaml` for chat history and the Assistant.

## Notes

- Every Command Center and Explorer figure comes from a certified gold view; no AI computes them. With no filters the Explorer reconciles exactly to the Command Center.
- The revenue opportunity and each campaign's share of it are computed in Python by the pipeline from the campaign data, never by the model; the email copy quotes them verbatim.
- Account and campaign money is in the account's currency (EUR or GBP); portfolio totals are in EUR at the fixed rate in `business_rules_config` (`fx_gbp_to_eur`).
- All data is synthetic for the pilot.
