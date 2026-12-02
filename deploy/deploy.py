#!/usr/bin/env python3
"""One-command deploy of LensS AdsOutreach into a Databricks workspace.

    python deploy/deploy.py --config deploy/config/personal.json

Creates/updates, idempotently and in order:
  schemas    catalog (optional) + bronze/silver/gold/context schemas + raw_files and pipeline_outputs volumes
  ingest     uploads the ads-data CSVs and market PDFs, lands the CSVs as bronze tables (and the
             data dictionary workbook, when present, as context tables)
  carryover  when config copy_outputs_from_catalog names an earlier catalog: copies its pipeline outputs (the
             generated emails, PDFs and results) into this catalog's volume, so moving catalogs makes no LLM calls
  pipeline   runs the ML + NLP + GenAI recommendation pipeline (account emails) as a serverless Databricks job
             (model serving, no API keys) and loads its outputs as bronze tables. A full deploy
             reuses the last run's outputs when they exist; name it in --only to run it again.
  campaigns  campaign-level emails for config pipeline_campaigns ("all" or a list); a full deploy makes only
             the missing ones, --only campaigns writes them again
  transform  silver typed tables, gold rules config, certified views
  views      Command Center and Explorer views
  summary    writes the Command Center's executive summary to gold.exec_summary (no LLM)
  genie      Genie space: sources, instructions, examples, benchmarks
  lakebase   Postgres project/database + chat-history/usage schema
  app        Databricks App (create/update, bind resources, grants, deploy)
  smoke      end-to-end test of the deployed URL (needs LENSS_SMOKE_CLIENT_ID/SECRET)

Run a subset with --only ingest,transform or --skip smoke. Everything goes
through the `databricks` CLI, so it uses whatever auth the CLI profile has
(the VS Code extension's OAuth login, or DATABRICKS_HOST/DATABRICKS_TOKEN).
"""
from __future__ import annotations

import argparse
from datetime import date, timedelta
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

DEPLOY_DIR = Path(__file__).resolve().parent
REPO_DIR = DEPLOY_DIR.parent
STEPS = ["schemas", "carryover", "ingest", "pipeline", "campaigns", "transform", "views", "summary", "genie", "lakebase", "app", "smoke", "routing"]
# Run only when named in --only: the live routing test takes 10-15 minutes and real engine calls.
ON_REQUEST = {"routing"}

# The ads data (Ramesh's synthetic pilot package): CSV -> bronze table.
CSV_FILES = {
    "campaigndata-campaigns.csv": "campaigns",
    "campaigndata-keywords.csv": "keywords",
    "campaigndata-search_terms.csv": "search_terms",
    "campaigndata-negative_keyword_conflicts.csv": "negative_keyword_conflicts",
    "campaigndata-ads.csv": "ads",
    "campaigndata-auction_insights.csv": "auction_insights",
}
# The pipeline's outputs (lenss_<name>.jsonl, written by pipeline/ads_pipeline.py) -> bronze.pipeline_<name>.
PIPELINE_TABLES = ["accounts", "cards", "findings", "market_support", "market_facts", "campaign_ml"]
PIPELINE_CODE = ["ads_pipeline.py", "pdf_common.py", "benchmarks.py"]
# threadpoolctl: the runtime's own copy is older than the OpenBLAS that a fresh scikit-learn/numpy brings, and
# prints harmless "Exception ignored ... get_config().split()" tracebacks from KMeans; a current one matches.
PIPELINE_DEPENDENCIES = ["pdfplumber", "reportlab", "scikit-learn", "scipy", "pandas", "numpy", "threadpoolctl>=3.5",
                         "pydantic>=2", "matplotlib", "databricks-sdk>=0.40"]


# Windows consoles often can't print characters such as ₹; replace them rather than crash the deploy.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


class DeployError(RuntimeError):
    pass


# --------------------------------------------------------------------------- CLI

class Databricks:
    def __init__(self, profile: str | None):
        exe = os.environ.get("DATABRICKS_CLI_PATH") or shutil.which("databricks")
        if not exe:
            raise DeployError(
                "Databricks CLI not found. Install it (winget install Databricks.DatabricksCLI, "
                "or brew install databricks) or set DATABRICKS_CLI_PATH."
            )
        self.exe = exe
        self.profile = profile

    def run(self, *args: str, json_body: dict | None = None, check: bool = True, output_json: bool = True):
        cmd = [self.exe, *args]
        if self.profile:
            cmd += ["--profile", self.profile]
        tmp = None
        if json_body is not None:
            tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
            json.dump(json_body, tmp)
            tmp.close()
            cmd += ["--json", f"@{tmp.name}"]
        if output_json:
            cmd += ["-o", "json"]
        try:
            # cwd=REPO_DIR: never run inside the app folder, whose AppKit-generated
            # databricks.yml would otherwise hijack the target host.
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", cwd=REPO_DIR)
        finally:
            if tmp:
                os.unlink(tmp.name)
        if proc.returncode != 0:
            if check:
                raise DeployError(f"`databricks {' '.join(args)}` failed:\n{proc.stderr.strip() or proc.stdout.strip()}")
            return None
        out = proc.stdout.strip()
        if not output_json:
            return out
        if not out:
            return {}
        try:
            return json.loads(out)
        except json.JSONDecodeError:
            return out


# --------------------------------------------------------------------------- SQL

def split_sql(text: str) -> list[str]:
    """Splits on ';' outside $$...$$ blocks and single-quoted strings; drops -- comment lines."""
    lines = [ln for ln in text.splitlines() if not ln.strip().startswith("--")]
    text = "\n".join(lines)
    out, buf, i, in_dollar, in_quote = [], [], 0, False, False
    while i < len(text):
        if not in_quote and text.startswith("$$", i):
            in_dollar = not in_dollar
            buf.append("$$")
            i += 2
            continue
        ch = text[i]
        if not in_dollar and ch == "'":
            if in_quote and text.startswith("''", i):
                buf.append("''")
                i += 2
                continue
            in_quote = not in_quote
        if ch == ";" and not in_dollar and not in_quote:
            stmt = "".join(buf).strip()
            if stmt:
                out.append(stmt)
            buf = []
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        out.append(tail)
    return out


class Sql:
    def __init__(self, db: Databricks, warehouse_id: str):
        self.db, self.warehouse_id = db, warehouse_id

    def execute(self, statement: str) -> list[list]:
        resp = self.db.run(
            "api", "post", "/api/2.0/sql/statements",
            json_body={"statement": statement, "warehouse_id": self.warehouse_id, "wait_timeout": "50s"},
        )
        while resp["status"]["state"] in ("PENDING", "RUNNING"):
            time.sleep(2)
            resp = self.db.run("api", "get", f"/api/2.0/sql/statements/{resp['statement_id']}")
        if resp["status"]["state"] != "SUCCEEDED":
            msg = resp["status"].get("error", {}).get("message", resp["status"]["state"])
            raise DeployError(f"SQL failed: {msg}\n--- statement ---\n{statement[:600]}")
        return resp.get("result", {}).get("data_array", []) or []

    def run_file(self, path: Path, cfg: dict, rules: dict | None = None) -> None:
        text = path.read_text(encoding="utf-8")
        text = text.replace("{{catalog}}", cfg["catalog"]).replace("{{prefix}}", cfg["schema_prefix"])
        # The data's as-of date (config as_of_date): one setting, every view.
        for name, value in date_tokens(cfg).items():
            text = text.replace(f"{{{{{name}}}}}", value)
        # {{live:<name>}}: the rule read live from gold.qry_rules when the view is queried, so a changed
        # value in business_rules_config moves the view's figures at once.
        text = re.sub(r"\{\{live:([a-z0-9_]+)\}\}",
                      lambda m: f"(SELECT {m.group(1)} FROM {cfg['catalog']}.{cfg['schema_prefix']}_gold.qry_rules)", text)
        # {{rule:<name>}}: a value from gold.business_rules_config, for SQL that can't read the table
        # at query time (metric views). A missing rule stops the deploy rather than guessing.
        for name in sorted(set(re.findall(r"\{\{rule:([a-z0-9_]+)\}\}", text))):
            if not rules or name not in rules:
                raise DeployError(f"{path.name} uses {{{{rule:{name}}}}} but business_rules_config has no '{name}' row")
            text = text.replace(f"{{{{rule:{name}}}}}", f"{float(rules[name]):g}")
        stmts = split_sql(text)
        for n, stmt in enumerate(stmts, 1):
            first = " ".join(stmt.split())[:90]
            log(f"  {path.name} [{n}/{len(stmts)}] {first}")
            self.execute(stmt)


# --------------------------------------------------------------------------- helpers

def date_tokens(cfg: dict) -> dict:
    """{{as_of_date}} 2026-10-03, {{as_of_label}} 3 Oct 2026."""
    as_of = date.fromisoformat(cfg["as_of_date"])
    return {"as_of_date": as_of.isoformat(), "as_of_label": f"{as_of.day} {as_of:%b %Y}"}


def ident(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_]+", name):
        raise DeployError(f"Unsafe identifier in config: {name!r}")
    return name


def load_config(path: Path) -> dict:
    cfg = json.loads(path.read_text(encoding="utf-8"))
    defaults = {
        "profile": None,
        "create_catalog": False,
        "schema_prefix": "lenss_msads",
        "warehouse_id": None,
        "warehouse_name": None,
        # Ramesh's pilot package: input/ (6 CSVs, 4 market PDFs) and misc/metadata.xlsx (data dictionary).
        "data_dir": "lenss_adseller_outreach_synthetic_data",
        # The data's as-of date (data_as_of_date in the campaign data): the app and the summary quote it.
        "as_of_date": "2026-10-03",
        # The recommendation pipeline (deploy step "pipeline"): its model serving endpoints.
        "pipeline_model": "databricks-gpt-oss-120b",
        "pipeline_fallback_model": "databricks-llama-4-maverick",
        # Campaign-level emails: "all", or a list of campaign IDs ([] = none). One email takes about a minute.
        "pipeline_campaigns": [],
        "genie_space_title": "LensS AdsOutreach Analytics",
        "genie_space_id": None,
        "lakebase_project": "lenss-collections-app",
        "lakebase_database": "chatappmsads",
        "app_name": "lenss-msads",
        "app_dir": "app",
        "app_workspace_path": None,
        "readers_group": None,
        # People who start the app before demos: CAN_MANAGE on the app (Start needs it) and read access
        # to its source folder. Give the group Workspace access only (no SQL, no admin).
        "demo_givers_group": None,
        # Optional chat model that names chat sessions, e.g. "databricks-meta-llama-3-3-70b-instruct".
        # Off by default: sessions are named from the first question.
        "title_endpoint": None,
        # Answer cache (DATABRICKS_IMPLEMENTATION_GUIDE.md, Step 8e): reuse answers to standalone
        # questions until the data or Genie changes, and pre-warm the 10 suggested questions.
        "answer_cache": True,
        "prewarm_suggestions": True,
        # The app stops itself after this many minutes without use (Databricks Apps never stop on their
        # own and bill while running). 0 = never. Someone with CAN_MANAGE on the app starts it again.
        "idle_stop_minutes": 60,
        # Hours when the idle stop is paused, so the app stays on (e.g. a demo week):
        # {"enabled": true, "from": "17:30", "to": "07:00", "tz": "Asia/Kolkata"}. The window may cross
        # midnight. "enabled": false (or no entry) = no pause. It never starts the app; a job does that.
        "idle_stop_pause": None,
        # Databricks Apps telemetry: server logs (incl. the app's [error] lines), metrics and traces
        # written to <catalog>.<schema_prefix>_telemetry.lenss_otel_*. false = off.
        "app_telemetry": True,
        # Users or groups who may start the app besides its managers (read access to its source folder).
        "app_starters": [],
        # Moving to a new catalog: the catalog the earlier deploy used. The carryover step copies its pipeline
        # outputs (emails, PDFs, results) so the pipeline and campaigns steps reuse them instead of calling the LLM.
        "copy_outputs_from_catalog": None,
    }
    for k, v in defaults.items():
        cfg.setdefault(k, v)
    for key in ("catalog", "schema_prefix"):
        ident(cfg[key])
    try:
        date.fromisoformat(cfg["as_of_date"])
    except (TypeError, ValueError):
        raise DeployError(f"as_of_date must be YYYY-MM-DD, got {cfg['as_of_date']!r}")
    # Checked up front so a bad name fails before anything is created (Lakebase and Apps reject
    # underscores and capitals in these IDs).
    for key in ("lakebase_project", "lakebase_database", "app_name"):
        if not re.fullmatch(r"[a-z]([a-z0-9-]{0,61}[a-z0-9])?", str(cfg[key])):
            raise DeployError(f"{key} must be lowercase letters, digits and hyphens, starting with a letter "
                              f"(no underscores), got {cfg[key]!r}")
    return cfg


def state_path(cfg_path: Path) -> Path:
    return DEPLOY_DIR / ".state" / f"{cfg_path.stem}.json"


def load_state(cfg_path: Path) -> dict:
    p = state_path(cfg_path)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def save_state(cfg_path: Path, state: dict) -> None:
    p = state_path(cfg_path)
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(state, indent=2), encoding="utf-8")


# --------------------------------------------------------------------------- steps

def step_preflight(db: Databricks, cfg: dict, state: dict) -> None:
    me = db.run("current-user", "me")
    state["user"] = me["userName"]
    log(f"Authenticated as {state['user']}")

    wh_id = cfg["warehouse_id"]
    if not wh_id:
        whs = db.run("warehouses", "list")
        whs = whs if isinstance(whs, list) else whs.get("warehouses", [])
        if cfg["warehouse_name"]:
            whs = [w for w in whs if w["name"] == cfg["warehouse_name"]]
        if not whs:
            raise DeployError("No matching SQL warehouse found — set warehouse_id or warehouse_name in the config.")
        wh_id = whs[0]["id"]
    state["warehouse_id"] = wh_id
    wh = db.run("warehouses", "get", wh_id)
    if wh.get("state") != "RUNNING":
        log(f"Starting warehouse {wh['name']} ({wh_id})…")
        db.run("warehouses", "start", wh_id)
    log(f"Using warehouse {wh['name']} ({wh_id})")


def step_schemas(sql: Sql, cfg: dict) -> None:
    c, p = cfg["catalog"], cfg["schema_prefix"]
    if cfg["create_catalog"]:
        sql.execute(f"CREATE CATALOG IF NOT EXISTS {c}")
    for layer in ("bronze", "silver", "gold", "context"):
        sql.execute(f"CREATE SCHEMA IF NOT EXISTS {c}.{p}_{layer}")
    sql.execute(f"CREATE VOLUME IF NOT EXISTS {c}.{p}_bronze.raw_files")
    # The pipeline's emails (PDF) and full results (JSON), read by the app.
    sql.execute(f"CREATE VOLUME IF NOT EXISTS {c}.{p}_gold.pipeline_outputs "
                f"COMMENT 'Recommendation emails (PDF) and full pipeline results (JSON), written by the pipeline job'")
    log(f"Schemas {c}.{p}_{{bronze,silver,gold,context}} and volumes raw_files, pipeline_outputs ready")


def data_dir(cfg: dict) -> Path:
    d = (REPO_DIR / cfg["data_dir"]).resolve()
    if not (d / "input").is_dir():
        raise DeployError(f"Data folder not found: {d / 'input'} (config data_dir)")
    return d


def volume_paths(cfg: dict) -> dict:
    c, p = cfg["catalog"], cfg["schema_prefix"]
    raw = f"/Volumes/{c}/{p}_bronze/raw_files"
    return {"input": f"{raw}/input", "output": f"/Volumes/{c}/{p}_gold/pipeline_outputs/latest"}


def load_csv_table(sql: Sql, path: str, table: str, expected: int | None = None, fmt: str = "csv") -> int:
    """CREATE OR REPLACE TABLE from a file in a volume (read_files), checking the row count."""
    opts = ("format => 'csv', header => true, inferSchema => true, multiLine => true, escape => '\"'"
            if fmt == "csv" else "format => 'json', inferSchema => true, multiLine => false")
    src = f"read_files('{path}', {opts})"
    cols = [r[0] for r in sql.execute(f"DESCRIBE QUERY SELECT * FROM {src}") if r[0] != "_rescued_data"]
    col_list = ", ".join(f"`{col}`" for col in cols)
    sql.execute(f"CREATE OR REPLACE TABLE {table} AS SELECT {col_list} FROM {src}")
    count = int(sql.execute(f"SELECT COUNT(*) FROM {table}")[0][0])
    if expected is not None and count != expected:
        raise DeployError(f"{table}: expected {expected} rows, loaded {count}")
    return count


def step_ingest(db: Databricks, sql: Sql, cfg: dict) -> None:
    import pandas as pd  # imported lazily so other steps don't need pandas

    c, p = cfg["catalog"], cfg["schema_prefix"]
    src = data_dir(cfg)
    vol = volume_paths(cfg)["input"]
    files = sorted((src / "input").glob("*"))
    db.run("fs", "mkdir", f"dbfs:{vol}", output_json=False)
    for f in files:
        db.run("fs", "cp", str(f), f"dbfs:{vol}/{f.name}", "--overwrite", output_json=False)
    log(f"Uploaded {len(files)} input files to {vol}")
    for name, table in CSV_FILES.items():
        rows = len(pd.read_csv(src / "input" / name))
        n = load_csv_table(sql, f"{vol}/{name}", f"{c}.{p}_bronze.{table}", rows)
        log(f"  {name} -> {p}_bronze.{table} ({n} rows)")
    # The data dictionary (metadata.xlsx), when present: one context table per sheet, for Genie and readers.
    meta = src / "misc" / "metadata.xlsx"
    if meta.exists():
        with tempfile.TemporaryDirectory() as tmp:
            for sheet, df in pd.read_excel(meta, sheet_name=None).items():
                table = "metadata_" + re.sub(r"[^a-z0-9]+", "_", sheet.lower()).strip("_")
                df = df.dropna(how="all")
                df.columns = [re.sub(r"[^A-Za-z0-9]+", "_", str(col)).strip("_") or f"col{i}" for i, col in enumerate(df.columns)]
                df = df.map(lambda x: None if pd.isna(x) else str(x))
                csv = Path(tmp) / f"{table}.csv"
                df.to_csv(csv, index=False)
                db.run("fs", "cp", str(csv), f"dbfs:{vol}/{table}.csv", "--overwrite", output_json=False)
                n = load_csv_table(sql, f"{vol}/{table}.csv", f"{c}.{p}_context.{table}")
                log(f"  metadata.xlsx [{sheet}] -> {p}_context.{table} ({n} rows)")
    else:
        log("No misc/metadata.xlsx: data dictionary tables skipped")


def step_carryover(db: Databricks, cfg: dict) -> None:
    """Copies the pipeline outputs of the catalog named in copy_outputs_from_catalog into this catalog's
    pipeline_outputs volume (once: skipped when this catalog already has outputs). The pipeline step then loads
    them as tables and the campaigns step finds every campaign email, so no model is called. Tables, views and
    the Genie space are rebuilt by the later steps from the uploaded data."""
    src = cfg.get("copy_outputs_from_catalog")
    if not src or src == cfg["catalog"]:
        log("No earlier catalog to copy from (config copy_outputs_from_catalog)")
        return
    new = volume_paths(cfg)["output"]
    if output_exists(db, cfg):
        log(f"{new} already has pipeline outputs; nothing copied")
        return
    old = f"/Volumes/{src}/{cfg['schema_prefix']}_gold/pipeline_outputs/latest"
    if not has_file(db, old, "lenss_accounts.jsonl"):
        raise DeployError(f"No pipeline outputs in {old} to copy (config copy_outputs_from_catalog)")
    with tempfile.TemporaryDirectory() as tmp:
        db.run("fs", "cp", "-r", f"dbfs:{old}", tmp, "--overwrite", output_json=False)
        found = list(Path(tmp).rglob("lenss_accounts.jsonl"))
        if not found:
            raise DeployError(f"Copying {old} found no lenss_accounts.jsonl")
        base = found[0].parent
        files = [f for f in base.rglob("*") if f.is_file()]
        db.run("fs", "mkdir", f"dbfs:{new}", output_json=False)
        for f in files:
            rel = f.relative_to(base).as_posix()
            if "/" in rel:
                db.run("fs", "mkdir", f"dbfs:{new}/{rel.rsplit('/', 1)[0]}", output_json=False)
            db.run("fs", "cp", str(f), f"dbfs:{new}/{rel}", "--overwrite", output_json=False)
    if not output_exists(db, cfg):
        raise DeployError(f"The copy to {new} did not land; check the volume permissions")
    log(f"Copied {len(files)} pipeline output files from {old} to {new} (no model calls)")


def has_file(db: Databricks, folder: str, name: str) -> bool:
    """True if the volume folder holds the file. Lists the folder, because some CLI versions can't `fs ls` a
    single file. A missing folder is False; any other error (network, auth) stops the deploy, so a failed
    check never looks like "no outputs" and starts a full, paid pipeline run."""
    try:
        listing = db.run("fs", "ls", f"dbfs:{folder}", output_json=False) or ""
    except DeployError as err:
        if re.search(r"not found|does not exist|no such file|no such directory|RESOURCE_DOES_NOT_EXIST|NOT_FOUND", str(err), re.I):
            return False
        raise
    return name in {line.strip().rstrip("/").rsplit("/", 1)[-1] for line in listing.splitlines()}


def output_exists(db: Databricks, cfg: dict) -> bool:
    return has_file(db, volume_paths(cfg)["output"], "lenss_accounts.jsonl")


def pipeline_code_dir(cfg: dict, state: dict) -> str:
    return f"/Workspace/Users/{state['user']}/{cfg['app_name']}-pipeline"


def upload_pipeline_code(db: Databricks, cfg: dict, state: dict) -> str:
    code_dir = pipeline_code_dir(cfg, state)
    db.run("workspace", "mkdirs", code_dir, output_json=False)
    for f in PIPELINE_CODE:
        db.run("workspace", "import", f"{code_dir}/{f}", "--file", str(REPO_DIR / "pipeline" / f),
               "--format", "AUTO", "--overwrite", output_json=False)
    return code_dir


def pipeline_settings(cfg: dict, state: dict) -> dict:
    """What the app needs to start a pipeline run itself (Generate / Regenerate email)."""
    paths = volume_paths(cfg)
    return {"code_dir": pipeline_code_dir(cfg, state), "input": paths["input"], "output": paths["output"],
            "model": cfg["pipeline_model"], "fallback_model": cfg["pipeline_fallback_model"] or "",
            "dependencies": PIPELINE_DEPENDENCIES, "run_name": f"{cfg['app_name']} recommendation pipeline"}


def run_pipeline_job(db: Databricks, cfg: dict, state: dict, extra: list[str], what: str) -> None:
    """Runs pipeline/ads_pipeline.py as a one-time serverless job (model serving, no keys) and waits for it."""
    paths = volume_paths(cfg)
    code_dir = upload_pipeline_code(db, cfg, state)
    for ep in (cfg["pipeline_model"], cfg["pipeline_fallback_model"]):
        if ep and db.run("serving-endpoints", "get", ep, check=False) is None:
            raise DeployError(f"Pipeline model endpoint '{ep}' not found in this workspace (config pipeline_model)")
    body = {
        "run_name": f"{cfg['app_name']} recommendation pipeline ({what})",
        "tasks": [{
            "task_key": "pipeline",
            "spark_python_task": {
                "python_file": f"{code_dir}/ads_pipeline.py",
                "parameters": ["--input-dir", paths["input"], "--output-dir", paths["output"],
                               "--model", cfg["pipeline_model"], "--fallback-model", cfg["pipeline_fallback_model"] or ""] + extra,
            },
            "environment_key": "pipeline",
            # About a minute per email: 22 campaign emails plus 3 account emails fit well inside.
            "timeout_seconds": 3 * 3600,
        }],
        "environments": [{"environment_key": "pipeline",
                          "spec": {"environment_version": "2", "dependencies": PIPELINE_DEPENDENCIES}}],
    }
    log(f"Running the recommendation pipeline as a serverless job: {what} ({cfg['pipeline_model']})...")
    sub = db.run("jobs", "submit", "--no-wait", json_body=body)
    run_id = sub["run_id"]
    state["pipeline_run_id"] = run_id
    while True:
        run = db.run("jobs", "get-run", str(run_id))
        if run["state"]["life_cycle_state"] in ("TERMINATED", "SKIPPED", "INTERNAL_ERROR"):
            break
        time.sleep(15)
    result = run["state"].get("result_state")
    if result != "SUCCESS":
        task_run = (run.get("tasks") or [{}])[0].get("run_id")
        out = db.run("jobs", "get-run-output", str(task_run), check=False) if task_run else None
        detail = (out or {}).get("error") or run["state"].get("state_message")
        raise DeployError(f"Pipeline job {run_id} ended {result}: {detail}\n  {run.get('run_page_url', '')}")
    log(f"Pipeline job {run_id} succeeded ({run.get('run_page_url', '')})")


CAMPAIGN_EMAIL_SCHEMA = ("campaign_id STRING, account_id STRING, campaign_name STRING, primary_constraint STRING, urgency DOUBLE, "
                         "revenue_opportunity DOUBLE, recommendation_count BIGINT, email_subject STRING, email_headline STRING, "
                         "email_hook STRING, email_why_now STRING, email_call_to_action STRING, pdf_file STRING, model STRING, "
                         "generated_at STRING, result_json STRING")


def load_pipeline_tables(db: Databricks, sql: Sql, cfg: dict) -> None:
    c, p = cfg["catalog"], cfg["schema_prefix"]
    out = volume_paths(cfg)["output"]
    for name in PIPELINE_TABLES:
        n = load_csv_table(sql, f"{out}/lenss_{name}.jsonl", f"{c}.{p}_bronze.pipeline_{name}", fmt="json")
        log(f"  lenss_{name}.jsonl -> {p}_bronze.pipeline_{name} ({n} rows)")
    # Campaign emails: none until the campaigns step has generated some, so the file may be missing or empty.
    table = f"{c}.{p}_bronze.pipeline_campaign_emails"
    n = 0
    try:
        n = load_csv_table(sql, f"{out}/lenss_campaign_emails.jsonl", table, fmt="json")
    except DeployError:
        sql.execute(f"CREATE OR REPLACE TABLE {table} ({CAMPAIGN_EMAIL_SCHEMA})")
    log(f"  lenss_campaign_emails.jsonl -> {p}_bronze.pipeline_campaign_emails ({n} rows)")


def configured_campaigns(sql: Sql, cfg: dict) -> list:
    """Config pipeline_campaigns: "all", or a list of campaign IDs (empty: no campaign emails)."""
    want = cfg.get("pipeline_campaigns") or []
    c, p = cfg["catalog"], cfg["schema_prefix"]
    if isinstance(want, str) and want.lower() == "all":
        return [r[0] for r in sql.execute(f"SELECT campaign_id FROM {c}.{p}_bronze.campaigns ORDER BY campaign_id")]
    if isinstance(want, str):
        want = [x.strip() for x in want.split(",") if x.strip()]
    return list(want)


def step_pipeline(db: Databricks, sql: Sql, cfg: dict, state: dict, explicit: bool) -> None:
    """The account emails: the recommendation pipeline (ML + NLP + GenAI) as a serverless job, outputs loaded
    as bronze tables. The emails are written by a model, so they change on every run: a full deploy reuses
    the last run's outputs when there are some; `--only pipeline` runs it again (campaign emails included)."""
    if explicit or not output_exists(db, cfg):
        campaigns = configured_campaigns(sql, cfg)
        run_pipeline_job(db, cfg, state, ["--campaigns", ",".join(campaigns)] if campaigns else [],
                         "3 account emails" + (f" + {len(campaigns)} campaign emails" if campaigns else ""))
    else:
        log("Reusing the last pipeline run's account emails (run `--only pipeline` to write them again)")
    load_pipeline_tables(db, sql, cfg)
    store_generated_emails(db, cfg, state)


def step_campaigns(db: Databricks, sql: Sql, cfg: dict, state: dict, explicit: bool) -> None:
    """Campaign-level emails for the campaigns in config pipeline_campaigns ("all" or a list). A full deploy
    generates only the missing ones; `--only campaigns` writes all the configured ones again. Account
    outputs are left as they are."""
    want = configured_campaigns(sql, cfg)
    if not want:
        log("No campaign emails configured (pipeline_campaigns)")
        return
    c, p = cfg["catalog"], cfg["schema_prefix"]
    try:
        have = {r[0] for r in sql.execute(f"SELECT campaign_id FROM {c}.{p}_bronze.pipeline_campaign_emails")}
    except DeployError:
        have = set()
    todo = want if explicit else [x for x in want if x not in have]
    if not todo:
        log(f"Campaign emails: all {len(want)} configured campaigns already have one (`--only campaigns` writes them again)")
        return
    run_pipeline_job(db, cfg, state, ["--skip-accounts", "--campaigns", ",".join(todo)], f"{len(todo)} campaign email(s)")
    load_pipeline_tables(db, sql, cfg)
    store_generated_emails(db, cfg, state)


def step_views(sql: Sql, cfg: dict) -> None:
    """Command Center and Explorer views (70_command_center_views.sql)."""
    sql.run_file(DEPLOY_DIR / "sql" / "70_command_center_views.sql", cfg, business_rules(sql, cfg))
    c, p = cfg["catalog"], cfg["schema_prefix"]
    (campaigns, material) = sql.execute(f"SELECT COUNT(*), SUM(material_flag) FROM {c}.{p}_gold.qry_explorer_base")[0]
    log(f"Command Center views ready: {campaigns} campaigns, {material} material to their account's missed opportunity")


def business_rules(sql: Sql, cfg: dict) -> dict:
    """gold.business_rules_config as {rule_name: value}: the one source of every threshold."""
    rows = sql.execute(f"SELECT rule_name, threshold_value FROM {cfg['catalog']}.{cfg['schema_prefix']}_gold.business_rules_config")
    return {r[0]: float(r[1]) for r in rows}


def step_transform(sql: Sql, cfg: dict) -> None:
    for name in ("30_silver.sql", "40_gold_config.sql"):
        sql.run_file(DEPLOY_DIR / "sql" / name, cfg)
    rules = business_rules(sql, cfg)
    sql.run_file(DEPLOY_DIR / "sql" / "60_certified_views.sql", cfg, rules)
    log(f"Business rules: {len(rules)} thresholds from gold.business_rules_config")
    c, p = cfg["catalog"], cfg["schema_prefix"]
    rows = sql.execute(f"SELECT account_id, campaigns, primary_constraint, ROUND(revenue_opportunity) FROM {c}.{p}_gold.qry_account_summary ORDER BY 1")
    for a, n, constraint, opp in rows:
        log(f"  {a}: {n} campaigns, {constraint}, revenue opportunity {opp}")


def money(v, symbol: str = "EUR") -> str:
    v = float(v or 0)
    sign = {"EUR": "€", "GBP": "£"}.get(symbol, symbol + " ")
    if abs(v) >= 1e6:
        return f"{sign}{v / 1e6:.2f}M"
    return f"{sign}{v / 1e3:.0f}K" if abs(v) >= 1e4 else f"{sign}{v:,.0f}"


def pct(v) -> str:
    return f"{float(v or 0):.1f}%"


def build_exec_summary(sql: Sql, gold: str) -> tuple[str, str]:
    """The Command Center's executive summary, written from the certified views.

    Deterministic on purpose: every number is read straight from gold, so the text can't drift
    from the dashboard, and it only changes when this step re-runs (after new data).
    """
    k = dict(zip(
        ["accounts", "campaigns", "period", "spend", "change", "is_pct", "lost_budget", "lost_rank", "roas",
         "opportunity", "recs", "high", "rank_acc", "budget_acc"],
        sql.execute(f"SELECT accounts, campaigns, report_period, spend_eur, spend_qoq_change_pct, impression_share_pct, "
                    f"lost_to_budget_pct, lost_to_rank_pct, roas, revenue_opportunity_eur, recommendations, "
                    f"high_priority_recommendations, rank_constrained_accounts, budget_constrained_accounts "
                    f"FROM {gold}.qry_portfolio_kpis")[0]))
    accounts = sql.execute(
        f"SELECT account_id, vertical, country, currency, revenue_opportunity, primary_constraint, impression_share_pct, "
        f"lost_to_budget_pct, lost_to_rank_pct, top_recommendation, urgency FROM {gold}.qry_account_summary "
        f"ORDER BY revenue_opportunity_eur DESC")
    (as_of,) = sql.execute(f"SELECT CAST(MAX(data_as_of_date) AS STRING) FROM {gold.replace('_gold', '_silver')}.campaigns")[0]
    parts = [
        f"In {k['period']} the {k['accounts']} pilot accounts ran {k['campaigns']} campaigns and spent {money(k['spend'])} "
        f"({float(k['change']):+.1f}% on the prior quarter) at a ROAS of {float(k['roas']):.1f}x. "
        f"They won {pct(k['is_pct'])} of the impressions they were eligible for: {pct(k['lost_rank'])} went to "
        f"competitors on ad rank and {pct(k['lost_budget'])} was cut off by budget.",
        f"Closing the gap to each vertical's benchmark impression share is worth about {money(k['opportunity'])} "
        f"of revenue this quarter. {k['rank_acc']} account(s) are held back by rank (bids and quality) and "
        f"{k['budget_acc']} by budget, so the fix differs by account.",
    ]
    for a in accounts:
        aid, vertical, country, cur, opp, constraint, is_pct, lb, lr, top, urgency = a
        reason = f"{pct(lr)} lost to rank" if constraint == "rank-constrained" else f"{pct(lb)} lost to budget" \
            if constraint == "budget-constrained" else "riding a demand surge"
        parts.append(f"{vertical} ({country}, {aid}): {money(opp, cur)} at stake, {pct(is_pct)} impression share with {reason}; "
                     f"first fix: {str(top).rstrip('.')}.")
    parts.append(f"{k['recs']} recommendations are ready to send, {k['high']} of them high priority, each email backed by "
                 f"the account's own data and matched market research.")
    return " ".join(parts), as_of


def step_summary(sql: Sql, cfg: dict) -> None:
    gold = f"{cfg['catalog']}.{cfg['schema_prefix']}_gold"
    narrative, as_of = build_exec_summary(sql, gold)
    # When the data was last loaded, shown under the summary. The app can only read gold, so it's stored here.
    silver = f"{cfg['schema_prefix']}_silver"
    rows = sql.execute(f"SELECT CAST(MAX(last_altered) AS STRING) FROM {cfg['catalog']}.information_schema.tables "
                       f"WHERE table_schema = '{silver}' AND table_name = 'campaigns'")
    refreshed = f"TIMESTAMP '{rows[0][0]}'" if rows and rows[0][0] else "CAST(NULL AS TIMESTAMP)"
    escaped = narrative.replace("\\", "\\\\").replace("'", "\\'")
    sql.execute(f"CREATE OR REPLACE TABLE {gold}.exec_summary "
                f"COMMENT 'Command Center executive summary, written by deploy.py from the certified views' AS "
                f"SELECT current_timestamp() AS generated_at, DATE '{as_of}' AS snapshot_date, '{escaped}' AS narrative, "
                f"{refreshed} AS data_refreshed_at")
    log(f"Executive summary written ({len(narrative)} characters):\n    {narrative}")


def step_genie(db: Databricks, cfg: dict, state: dict, cfg_path: Path) -> None:
    sys.path.insert(0, str(DEPLOY_DIR / "genie"))
    from space import build_serialized_space  # noqa: E402

    gold = f"{cfg['catalog']}.{cfg['schema_prefix']}_gold"
    # The instructions quote the thresholds in force, read from the rules table (not typed in).
    sql = Sql(db, state["warehouse_id"])
    serialized = json.dumps(build_serialized_space(gold, business_rules(sql, cfg)))
    title = cfg["genie_space_title"]
    space_id = state.get("genie_space_id") or cfg["genie_space_id"]

    if not space_id:
        token = None
        while True:
            args = ["genie", "list-spaces"] + (["--page-token", token] if token else [])
            page = db.run(*args)
            for s in page.get("spaces", []):
                if s.get("title") == title:
                    space_id = s["space_id"]
            token = page.get("next_page_token")
            if space_id or not token:
                break

    if space_id and db.run("genie", "get-space", space_id, check=False) is None:
        log(f"Genie space {space_id} no longer exists — creating a new one")
        space_id = None

    body = {
        "serialized_space": serialized,
        "title": title,
        "description": "Microsoft Ads seller outreach: account and campaign performance, recommendations and market evidence (LensS).",
        "warehouse_id": state["warehouse_id"],
    }
    if space_id:
        db.run("genie", "update-space", space_id, json_body=body)
        log(f"Updated Genie space {space_id}")
    else:
        created = db.run("api", "post", "/api/2.0/genie/spaces",
                         json_body={**body, "parent_path": f"/Users/{state['user']}"})
        space_id = created["space_id"]
        log(f"Created Genie space {space_id} ({created.get('title')})")
    state["genie_space_id"] = space_id
    save_state(cfg_path, state)
    # Same instructions and sources → same answers, so only a real change counts.
    genie_version = hashlib.sha256(f"{space_id}|{serialized}".encode()).hexdigest()[:12]
    bump_cache_version(db, cfg, state, cfg_path, "genie", genie_version)


def pg_connect(db: Databricks, state: dict, database: str):
    import psycopg2  # noqa: E402

    cred = db.run("postgres", "generate-database-credential", state["lakebase_endpoint"])
    return psycopg2.connect(
        host=state["lakebase_host"], port=5432, dbname=database,
        user=state["user"], password=cred["token"], sslmode="require",
    )


def bump_cache_version(db: Databricks, cfg: dict, state: dict, cfg_path: Path, name: str, version: str) -> None:
    """Record a new data or Genie version so the app's answer cache moves on.

    The app keys cached answers by these versions, so bumping one makes every
    older answer unreachable and triggers a fresh pre-warm. Kept in the state
    file too, so a first deploy (Lakebase not created yet) still gets them.
    """
    versions = state.setdefault("cache_versions", {})
    if versions.get(name) == version:
        return
    versions[name] = version
    save_state(cfg_path, state)
    if "lakebase_host" in state:
        write_cache_versions(db, cfg, state)


def write_cache_versions(db: Databricks, cfg: dict, state: dict) -> None:
    versions = state.get("cache_versions") or {}
    if not versions:
        return
    try:
        conn = pg_connect(db, state, cfg["lakebase_database"])
        conn.autocommit = True
        with conn.cursor() as cur:
            for name, version in versions.items():
                cur.execute(
                    "INSERT INTO chatapp.cache_versions (name, version, updated_at) VALUES (%s, %s, now()) "
                    "ON CONFLICT (name) DO UPDATE SET version = EXCLUDED.version, updated_at = now() "
                    "WHERE chatapp.cache_versions.version <> EXCLUDED.version",
                    (name, version))
        conn.close()
        log(f"Answer cache versions: {', '.join(f'{k}={v}' for k, v in versions.items())}")
    except Exception as e:  # the cache is an optimisation; never fail a deploy over it
        log(f"WARNING: could not update answer-cache versions ({e}); cached answers may be stale until the next deploy")


def write_eval_cases(db: Databricks, cfg: dict, state: dict) -> None:
    """Seed the evaluation suite (ground-truth, red-team and policy cases) into Lakebase.

    Upserts by (category, question), so re-running updates expectations and SQL
    without touching cases added from the app's feedback queue or switched off there.
    """
    sys.path.insert(0, str(DEPLOY_DIR / "evals"))
    from cases import eval_cases  # noqa: E402

    gold = f"{cfg['catalog']}.{cfg['schema_prefix']}_gold"
    cases = eval_cases(gold)
    try:
        conn = pg_connect(db, state, cfg["lakebase_database"])
        conn.autocommit = True
        with conn.cursor() as cur:
            for category, question, mode, expected, expected_sql, source, notes in cases:
                cur.execute(
                    "INSERT INTO chatapp.eval_cases (category, question, mode, expected, expected_sql, source, notes) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s) "
                    "ON CONFLICT (category, question) DO UPDATE SET mode = EXCLUDED.mode, expected = EXCLUDED.expected, "
                    "expected_sql = EXCLUDED.expected_sql, source = EXCLUDED.source, notes = EXCLUDED.notes",
                    (category, question, mode, expected, expected_sql, source, notes))
        conn.close()
        counts = {c: sum(1 for x in cases if x[0] == c) for c in ("accuracy", "guardrail", "policy", "routing")}
        log(f"Evaluation cases: {counts['accuracy']} accuracy, {counts['guardrail']} guardrail, {counts['policy']} policy, {counts['routing']} routing")
    except Exception as e:  # evals are optional; never fail a deploy over them
        log(f"WARNING: could not seed evaluation cases ({e})")


def store_generated_emails(db: Databricks, cfg: dict, state: dict) -> None:
    """The latest account and campaign emails the pipeline has written, kept in Lakebase (chatapp.generated_emails),
    one per target with the ones generated from the app: a stored email as new or newer is kept, an older one replaced.
    """
    if "lakebase_host" not in state:
        return
    gold = f"{cfg['catalog']}.{cfg['schema_prefix']}_gold"
    sql = Sql(db, state["warehouse_id"])
    rows = []
    for scope, q in (("account", f"SELECT account_id, account_id, model, pdf_file, result_json FROM {gold}.qry_pipeline_results"),
                     ("campaign", f"SELECT campaign_id, account_id, model, pdf_file, result_json FROM {gold}.qry_campaign_pipeline_results")):
        try:
            rows += [(scope, *r) for r in sql.execute(q)]
        except DeployError as e:
            log(f"  (no {scope} emails to store yet: {str(e).splitlines()[0][:100]})")
    try:
        conn = pg_connect(db, state, cfg["lakebase_database"])
        conn.autocommit = True
        added = 0
        with conn.cursor() as cur:
            for scope, target, account, model, pdf, result in rows:
                parsed = json.loads(result or "{}") or {}
                # NaN (a keyword with no conversions) is not valid JSON for Postgres: null.
                fin = lambda o: (o if math.isfinite(o) else None) if isinstance(o, float) else [fin(x) for x in o] if isinstance(o, list)                     else {k: fin(v) for k, v in o.items()} if isinstance(o, dict) else o  # noqa: E731
                result = json.dumps(fin(parsed))
                generated = parsed.get("generated_at")
                # Only the latest email per target is kept: skip when the stored one is as new or newer
                # (e.g. regenerated from the app), otherwise replace it.
                cur.execute("SELECT 1 FROM chatapp.generated_emails WHERE scope = %s AND target_id = %s AND status = 'done' "
                            "AND finished_at >= COALESCE(%s::timestamptz, now())", (scope, target, generated))
                if cur.fetchone():
                    continue
                cur.execute("DELETE FROM chatapp.generated_emails WHERE scope = %s AND target_id = %s AND status <> 'running'", (scope, target))
                cur.execute(
                    "INSERT INTO chatapp.generated_emails (scope, target_id, account_id, status, requested_by, requested_at, finished_at, "
                    "model, pdf_file, result_json, source) "
                    "VALUES (%s, %s, %s, 'done', 'deploy', COALESCE(%s::timestamptz, now()), COALESCE(%s::timestamptz, now()), %s, %s, %s::jsonb, 'deploy')",
                    (scope, target, account, generated, generated, model, pdf, result))
                added += 1
        conn.close()
        log(f"Generated emails stored in Lakebase: {added} new of {len(rows)} ({sum(1 for r in rows if r[0] == 'account')} account, "
            f"{sum(1 for r in rows if r[0] == 'campaign')} campaign)")
    except Exception as e:  # never fail a deploy over it
        log(f"WARNING: could not store the generated emails in Lakebase ({e})")


def step_lakebase(db: Databricks, cfg: dict, state: dict, cfg_path: Path) -> None:
    project = f"projects/{cfg['lakebase_project']}"
    proj = db.run("postgres", "get-project", project, check=False)
    if proj is None:
        log(f"Creating Lakebase project {cfg['lakebase_project']} (takes a minute)…")
        proj = db.run("postgres", "create-project", cfg["lakebase_project"])
    branch = proj["status"]["default_branch"]

    endpoints = db.run("postgres", "list-endpoints", branch)
    endpoints = endpoints if isinstance(endpoints, list) else endpoints.get("endpoints", [])
    rw = [e for e in endpoints if e["status"].get("endpoint_type") == "ENDPOINT_TYPE_READ_WRITE"]
    if not rw:
        raise DeployError(f"No read-write endpoint on {branch}")
    # The pooled "-pooler" host rejects OAuth/SASL logins; always use the direct host.
    state["lakebase_host"] = rw[0]["status"]["hosts"]["host"]
    state["lakebase_endpoint"] = rw[0]["name"]

    roles = db.run("postgres", "list-roles", branch)
    roles = roles if isinstance(roles, list) else roles.get("roles", [])
    mine = [r for r in roles if r["status"].get("postgres_role") == state["user"]]
    if not mine:
        raise DeployError(f"No Postgres role for {state['user']} on {branch} — you need CAN_MANAGE on the project.")

    dbs = db.run("postgres", "list-databases", branch)
    dbs = dbs if isinstance(dbs, list) else dbs.get("databases", [])
    if not any(d["status"].get("postgres_database") == cfg["lakebase_database"] for d in dbs):
        db.run("postgres", "create-database", branch, "--database-id", cfg["lakebase_database"],
               json_body={"spec": {"role": mine[0]["name"], "postgres_database": cfg["lakebase_database"]}})
        log(f"Created database {cfg['lakebase_database']}")

    conn = pg_connect(db, state, cfg["lakebase_database"])
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute((DEPLOY_DIR / "lakebase" / "schema.sql").read_text(encoding="utf-8"))
    conn.close()
    state["lakebase_branch"] = branch
    save_state(cfg_path, state)
    write_cache_versions(db, cfg, state)
    write_eval_cases(db, cfg, state)
    store_generated_emails(db, cfg, state)
    log(f"Lakebase ready: {state['lakebase_host']} / {cfg['lakebase_database']}")


def write_app_yaml(app_dir: Path, cfg: dict, state: dict) -> None:
    gold = f"{cfg['catalog']}.{cfg['schema_prefix']}_gold"
    (app_dir / "app.yaml").write_text(
        "# Generated by deploy/deploy.py — edit the config, not this file.\n"
        # Python (FastAPI + uvicorn) server; the platform installs requirements.txt first.
        "command: ['python', 'app.py']\n"
        "env:\n"
        "  - name: DATABRICKS_GENIE_SPACE_ID\n    valueFrom: genie-space\n"
        "  - name: DATABRICKS_WAREHOUSE_ID\n    valueFrom: sql-warehouse\n"
        f"  - name: LENSS_GOLD_SCHEMA\n    value: {gold}\n"
        # The pipeline's emails (PDF) and full results (JSON); the app has READ VOLUME on it.
        f"  - name: LENSS_OUTPUTS_PATH\n    value: {volume_paths(cfg)['output']}\n"
        # Generate / Regenerate email: the app starts the pipeline job itself (as its service principal).
        f"  - name: LENSS_PIPELINE\n    value: '{json.dumps(pipeline_settings(cfg, state), separators=(',', ':'))}'\n"
        # The data's snapshot date (config as_of_date): the Command Center, Explorer and texts quote it.
        f"  - name: LENSS_AS_OF_DATE\n    value: '{cfg['as_of_date']}'\n"
        "  # Direct endpoint host, not the '-pooler' one (it rejects OAuth logins).\n"
        f"  - name: PGHOST\n    value: {state['lakebase_host']}\n"
        f"  - name: PGDATABASE\n    value: {cfg['lakebase_database']}\n"
        "  - name: PGPORT\n    value: '5432'\n"
        "  - name: PGSSLMODE\n    value: require\n"
        f"  - name: LAKEBASE_ENDPOINT\n    value: {state['lakebase_endpoint']}\n"
        + ("  - name: LENSS_TITLE_ENDPOINT\n    valueFrom: title-model\n" if state.get("title_endpoint") else "")
        + f"  - name: LENSS_ANSWER_CACHE\n    value: '{'on' if cfg.get('answer_cache', True) else 'off'}'\n"
        + f"  - name: LENSS_PREWARM\n    value: '{'on' if cfg.get('prewarm_suggestions', True) else 'off'}'\n"
        # Idle stop (server/lib/idleStop.ts): the app's own name, and minutes without use before it stops itself.
        + f"  - name: LENSS_APP_NAME\n    value: {cfg['app_name']}\n"
        + f"  - name: LENSS_IDLE_STOP_MINUTES\n    value: '{int(cfg.get('idle_stop_minutes') or 0)}'\n"
        + f"  - name: LENSS_IDLE_STOP_PAUSE\n    value: '{idle_pause_value(cfg)}'\n"
        # Semantic cache, guardrails and judge settings (only the parts that are on).
        + (f"  - name: LENSS_AI_CONFIG\n    value: '{json.dumps(state['ai_config'], separators=(',', ':'))}'\n"
           if state.get("ai_config") else ""),
        encoding="utf-8",
    )


def grant_use_catalog(sql: Sql, catalog: str, sp: str) -> bool:
    """USE CATALOG for the app's service principal. Returns False if it's still missing.

    Granting it needs MANAGE on the catalog (or ownership), which the person
    deploying into a shared catalog often doesn't have. Many shared catalogs
    already give USE CATALOG to `account users`, which every service principal
    belongs to, so that counts too. Otherwise this warns instead of failing,
    so everything else still deploys and only this one grant is left to an admin.
    """
    try:
        sql.execute(f"GRANT USE CATALOG ON CATALOG {catalog} TO `{sp}`")
        log(f"Granted USE CATALOG on {catalog} to the app's service principal")
        return True
    except DeployError as e:
        if "PERMISSION_DENIED" not in str(e):
            raise
    try:
        grants = sql.execute(f"SHOW GRANTS ON CATALOG {catalog}")
    except DeployError:
        grants = []
    for principal, action, *_ in grants:
        if principal in ("account users", sp) and action.replace("_", " ").upper() in ("USE CATALOG", "ALL PRIVILEGES"):
            log(f"USE CATALOG on {catalog} already comes from `{principal}`; no catalog grant needed")
            return True
    log(f"WARNING: you can't grant USE CATALOG on {catalog} (it needs MANAGE on the catalog), and it isn't "
        f"granted to `account users`. Ask the catalog owner or an admin to run:\n"
        f"    GRANT USE CATALOG ON CATALOG {catalog} TO `{sp}`;\n"
        f"  It only lets the app enter the catalog; data access still comes only from your schema grants. "
        f"Until then the app loads, but its dashboard and Genie answers fail.")
    return False


def project_family(cfg: dict) -> tuple[str, str, str]:
    """The names every version of this project shares: v2, v3... are deployments of one project
    (the "-v3" / "_v3" / " v3" suffixes are only for reference), so cost is never split between them.
    Returns (app name base, Genie space title base, schema prefix base)."""
    return (re.sub(r"-v\d+$", "", cfg["app_name"]),
            re.sub(r" v\d+$", "", cfg["genie_space_title"]),
            re.sub(r"_v\d+$", "", cfg["schema_prefix"]))


def configure_telemetry(db: Databricks, cfg: dict, name: str, spec: dict) -> bool:
    """Send the app's logs, metrics and traces to Unity Catalog (Databricks Apps telemetry).

    Tables: <catalog>.<schema_prefix>_telemetry.lenss_otel_{logs,metrics,spans} (Databricks also adds
    lenss_otel_annotations). The schema is created if missing. The CLI's `apps update` doesn't know
    the telemetry field, so it is set through the REST API with the full spec (an update replaces the
    fields it is sent). Takes effect on the deployment that follows. Never fails the deploy.
    """
    if not cfg.get("app_telemetry", True):
        # Off: clear any destination set by an earlier deploy, so the switch really stops the export.
        db.run("api", "patch", f"/api/2.0/apps/{name}", json_body={**spec, "name": name, "telemetry_export_destinations": []}, check=False)
        log("App telemetry off (app_telemetry: false)")
        return False
    c, p = cfg["catalog"], cfg["schema_prefix"]
    schema = f"{p}_telemetry"
    if db.run("schemas", "get", f"{c}.{schema}", check=False) is None:
        db.run("schemas", "create", schema, c, "--comment", "LensS app telemetry (Databricks Apps OpenTelemetry logs, metrics, traces)", check=False)
    full = f"{c}.{schema}"
    body = {**spec, "name": name, "telemetry_export_destinations": [{"unity_catalog": {
        "logs_table": f"{full}.lenss_otel_logs", "metrics_table": f"{full}.lenss_otel_metrics", "traces_table": f"{full}.lenss_otel_spans"}}]}
    ok = db.run("api", "patch", f"/api/2.0/apps/{name}", json_body=body, check=False) is not None
    log(f"App telemetry → {full}.lenss_otel_* (logs, metrics, traces)" if ok else
        "WARNING: couldn't turn on app telemetry (the feature may not be available in this workspace or region); "
        "the app works without it")
    return ok


def idle_pause_value(cfg: dict) -> str:
    """The idle-stop pause window for app.yaml, e.g. "17:30-07:00 Asia/Kolkata", or "" when off."""
    p = cfg.get("idle_stop_pause") or {}
    if not p.get("enabled", True) or not p.get("from") or not p.get("to"):
        return ""
    for t in (p["from"], p["to"]):
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(t)):
            sys.exit(f"idle_stop_pause: '{t}' is not a 24-hour HH:MM time")
    return f"{p['from']}-{p['to']} {p.get('tz', 'Asia/Kolkata')}"


def check_page_scripts(app_dir: Path) -> None:
    """Stop the deploy if two page scripts declare the same top-level name.

    public/js/*.js load as classic scripts that share one global scope, so a function or const
    declared at the top of two files makes the second file fail to load (or silently replaces the
    first). That broke Observability twice: cost.js's renderCost replaced monitoring.js's, and in the
    Optus copy a duplicate dayLabel stopped Observability loading. Names inside an IIFE
    ("(() => {" ... "})();" at the start of a line) are private and not counted.
    """
    seen: dict[str, list[str]] = {}
    decl = re.compile(r"^(?:async\s+)?function\s+([A-Za-z_$][\w$]*)|^(?:const|let|var|class)\s+([A-Za-z_$][\w$]*)")
    for f in sorted((app_dir / "public" / "js").glob("*.js")):
        private = False
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.startswith("(() => {") or line.startswith("(function"):
                private = True
            elif line.startswith("})();") or line.startswith("}());"):
                private = False
            elif not private and (m := decl.match(line)):
                seen.setdefault(m.group(1) or m.group(2), []).append(f.name)
    dupes = {name: files for name, files in seen.items() if len(files) > 1}
    if dupes:
        raise DeployError("Page scripts declare the same top-level name in more than one file (the second file "
                          "would not load): " + "; ".join(f"{n} in {', '.join(fs)}" for n, fs in sorted(dupes.items()))
                          + ". Rename one, or wrap that file in (() => { ... })();")
    log("Page scripts: no top-level name declared in two files")


def grant_source_read(db: Databricks, cfg: dict, ws_path: str, sp: str) -> bool:
    """CAN_READ on the app's source folder for everyone who may start the app.

    Starting a stopped app re-runs its last deployment, which downloads the code from this folder
    (in the deployer's home directory). The deployer's own access covers that; anyone else who presses
    Start (a demo giver with CAN_MANAGE, after idle stop) failed with "Error downloading source code
    ... no files found. Please check if app Service Principal has access to the source code folder."
    Granting only the app's service principal was not enough in org, so read access goes to:
      - the app's service principal;
      - every user, group or service principal with CAN_MANAGE on the app at deploy time;
      - config `app_starters`: extra users or groups who start the app (e.g. a demo-giver group),
        so people added later only need to join that group.
    Only this folder is shared, read-only; it holds the app code and app.yaml, no secrets.
    """
    status = db.run("workspace", "get-status", ws_path, check=False) or {}
    obj = status.get("object_id")
    if not obj:
        log(f"WARNING: couldn't look up {ws_path}; others may not be able to start the app")
        return False
    acl = [{"service_principal_name": sp, "permission_level": "CAN_READ"}]
    perms = db.run("apps", "get-permissions", cfg["app_name"], check=False) or {}
    for e in perms.get("access_control_list", []):
        if not any(p.get("permission_level") == "CAN_MANAGE" and not p.get("inherited") for p in e.get("all_permissions", [])):
            continue
        for key in ("user_name", "group_name", "service_principal_name"):
            if e.get(key) and e[key] != sp and e[key] != "admins":
                acl.append({key: e[key], "permission_level": "CAN_READ"})
    for who in cfg.get("app_starters") or []:
        key = "user_name" if "@" in who else "group_name"
        acl.append({key: who, "permission_level": "CAN_READ"})
    # One principal at a time: a rejected entry (e.g. a deleted user or an unknown group) must not block
    # the rest, and its reason is shown instead of being swallowed.
    shared, failed = [], []
    for entry in acl:
        who = entry.get("user_name") or entry.get("group_name") or entry.get("service_principal_name")
        try:
            db.run("workspace", "update-permissions", "directories", str(obj), json_body={"access_control_list": [entry]})
            shared.append(who)
        except DeployError as e:
            reason = " ".join(str(e).split("failed:", 1)[-1].split())[:220]
            failed.append(who)
            log(f"WARNING: couldn't give {who} read access to the app's source folder: {reason}")
    log(f"Source folder readable by {len(shared)} of {len(acl)}: the app's service principal"
        + (f" and {len(shared) - 1} app manager(s)/starter(s)" if len(shared) > 1 else "")
        + (". Those who failed can't start the app until the folder is shared with them (Workspace → folder → Share → Can Read)."
           if failed else ", so they can start the app"))
    return not failed


def platform_cost_view(db: Databricks, sql: Sql, cfg: dict, state: dict) -> bool:
    """gold.qry_platform_cost: this project's Databricks usage at list price, for the
    Observability cost page.

    "This project" is every version of it in the workspace (project_family: v1, v2 and v3 are
    one project). Every billing row of the workspace gets a scope and the share that is this project's:
      - project (share 1): its apps' compute (APPS, by app name) and its Genie spaces (GENIE, by space ID);
      - other (share 0): other apps and Genie spaces, and other SQL warehouses;
      - shared: the SQL warehouse, Lakebase, model serving, storage and the rest, which other
        projects in the workspace may use too. Its share is worked out PER DAY: this project's
        part of that day's warehouse query time (system.query.history statements naming this
        project's schemas), the only usage signal the system tables give for shared services.
        Before the project's first day (its first app or Genie usage) the share is 0. Days after
        the last deploy use the share of the latest 7 days with queries. Query history shows each
        reader only their own queries (even through a view), so the shares are worked out here,
        as the person deploying, and written into the view. If query history can't be read,
        shared services count in full from the first day.
    Genie's free allowance (GENIE_FREE_USAGE) has no list price, so it is kept with cost 0.

    A view runs with its owner's access to the tables beneath it, so the app reads the
    system tables through this view with only its SELECT on gold: no grant on the system
    catalog (which needs a metastore admin). The view is not in the Genie space.
    """
    ws = state.get("workspace_id")
    if not ws:
        log("WARNING: workspace ID unknown (not in the app URL); skipping the cost view")
        return False
    gold = f"{cfg['catalog']}.{cfg['schema_prefix']}_gold"
    app_base, title_base, prefix = project_family(cfg)
    wh = state["warehouse_id"]
    # This project's Genie spaces: every version's, by title (deleted spaces can't be listed).
    spaces, token = {state.get("genie_space_id") or ""}, None
    while True:
        page = db.run(*(["genie", "list-spaces"] + (["--page-token", token] if token else [])), check=False) or {}
        spaces |= {s["space_id"] for s in page.get("spaces", []) if re.fullmatch(re.escape(title_base) + r"( v\d+)?", s.get("title", ""))}
        token = page.get("next_page_token")
        if not token:
            break
    space_list = ", ".join(f"'{s}'" for s in sorted(spaces) if s)
    app_match = f"(u.usage_metadata.app_name = '{app_base}' OR u.usage_metadata.app_name RLIKE '^{re.escape(app_base)}-v[0-9]+$')"
    space_in = space_list or "''"
    space_match = f"u.usage_metadata.genie.agent_id IN ({space_in})"

    def create(since: str, daily: dict, default: float) -> None:
        # One row per day with a measured share; other days after `since` use `default`.
        rows = ", ".join(f"(DATE'{d}', {s:.4f})" for d, s in sorted(daily.items()))
        shares = (f"SELECT * FROM VALUES {rows} AS t(share_date, share)" if rows
                  else "SELECT CAST(NULL AS DATE) AS share_date, CAST(NULL AS DOUBLE) AS share WHERE FALSE")
        sql.execute(f"""
            CREATE OR REPLACE VIEW {gold}.qry_platform_cost AS
            WITH priced AS (
              SELECT u.usage_date, u.billing_origin_product AS product, u.sku_name AS sku, u.usage_unit AS unit,
                     CASE WHEN u.billing_origin_product = 'APPS' THEN IF({app_match}, 'project', 'other')
                          WHEN u.billing_origin_product = 'GENIE' THEN IF({space_match}, 'project', 'other')
                          WHEN u.billing_origin_product = 'SQL' THEN IF(u.usage_metadata.warehouse_id = '{wh}', 'shared', 'other')
                          ELSE 'shared' END AS scope,
                     u.usage_quantity AS quantity,
                     u.usage_quantity * COALESCE(p.pricing.default, 0) AS cost,
                     p.currency_code, u.usage_end_time
              FROM system.billing.usage u
              LEFT JOIN system.billing.list_prices p
                ON u.sku_name = p.sku_name AND u.cloud = p.cloud AND u.usage_unit = p.usage_unit
               AND u.usage_end_time >= p.price_start_time
               AND (p.price_end_time IS NULL OR u.usage_end_time < p.price_end_time)
              WHERE u.workspace_id = '{ws}'
            ), shares AS ({shares})
            SELECT usage_date, product, sku, unit, scope,
                   CASE WHEN scope = 'project' THEN 1.0 WHEN scope = 'other' THEN 0.0
                        WHEN usage_date < DATE'{since}' THEN 0.0
                        ELSE COALESCE(MAX(shares.share), {default:.4f}) END AS project_share,
                   SUM(quantity) AS quantity, SUM(cost) AS cost,
                   MAX(currency_code) AS currency, MAX(usage_end_time) AS data_through
            FROM priced LEFT JOIN shares ON priced.usage_date = shares.share_date
            GROUP BY usage_date, product, sku, unit, scope""")

    try:
        # The project's first day: its first app or Genie usage in this workspace.
        first = sql.execute(f"""
            SELECT CAST(MIN(u.usage_date) AS STRING) FROM system.billing.usage u
            WHERE u.workspace_id = '{ws}' AND ((u.billing_origin_product = 'APPS' AND {app_match})
                                            OR (u.billing_origin_product = 'GENIE' AND {space_match}))""")
        since = (first[0][0] if first and first[0][0] else time.strftime("%Y-%m-%d"))
        try:
            rows = sql.execute(f"""
                SELECT CAST(DATE(start_time) AS STRING),
                       SUM(CASE WHEN INSTR(LOWER(statement_text), '{prefix.lower()}_') > 0 THEN total_duration_ms ELSE 0 END),
                       SUM(total_duration_ms)
                FROM system.query.history
                WHERE workspace_id = '{ws}' AND compute.warehouse_id = '{wh}' AND start_time >= DATE'{since}'
                GROUP BY 1 HAVING SUM(total_duration_ms) > 0 ORDER BY 1""")
            daily = {d: float(mine) / float(total) for d, mine, total in rows}
            # The same 7 calendar days for every project (up to the warehouse's last day with queries),
            # so on days without queries the projects' default shares still add up to at most 1.
            last = rows[-1][0] if rows else None
            recent = [r for r in rows if last and r[0] > (date.fromisoformat(last) - timedelta(days=7)).isoformat()]
            default = (sum(float(r[1]) for r in recent) / sum(float(r[2]) for r in recent)) if recent else 1.0
            how = (f"shared services split per day by warehouse query time from {since}, "
                   f"{len(daily)} days; latest 7 days {default:.0%}")
        except (DeployError, TypeError, ValueError, ZeroDivisionError) as e:
            log(f"Query history not readable ({str(e).splitlines()[0][:120] if str(e) else e!r}); shared services count in full")
            daily, default, how = {}, 1.0, f"shared services counted in full from {since}"
        create(since, daily, default)
        sql.execute(f"COMMENT ON TABLE {gold}.qry_platform_cost IS 'This project''s Databricks usage per day, service "
                    "(billing_origin_product), SKU and scope, priced at the list price in force when it was used "
                    "(system.billing.usage x system.billing.list_prices). scope: project (this app and its Genie space), "
                    "other (other apps, spaces and warehouses in the workspace), shared (warehouse, Lakebase, model serving, "
                    "storage); project_share is the part that is this project''s (for shared: its share of that day''s warehouse "
                    "query time, 0 before the project''s first day; days after the last deploy use the latest 7 days'' share). "
                    "cost x project_share = this project''s cost. List prices, before discounts; Genie''s free "
                    "allowance has cost 0. For the app''s Observability cost page; not part of the ads data model.'")
        log(f"Cost view ready: {gold}.qry_platform_cost (workspace {ws}; apps {app_base}[-vN], "
            f"{len([s for s in spaces if s])} Genie space(s); {how})")
        return True
    except DeployError as e:
        log("WARNING: couldn't create the cost view, so the Observability cost page will say it isn't available "
            f"({str(e).splitlines()[0][:160]}). It needs SELECT on system.billing.usage and list_prices "
            "for the person deploying.")
        return False


def resolve_ai_config(db: Databricks, cfg: dict) -> dict:
    """The optional AI features for the app (semantic cache, guardrails, judge).

    A section missing from the config means that feature is off. Each model is
    checked like the Genie space and Lakebase are: if its serving endpoint
    doesn't exist in this workspace (models are enabled there by hand), the
    deploy warns and carries on without it instead of failing.
    """
    seen: dict = {}

    def exists(endpoint: str) -> bool:
        if endpoint not in seen:
            seen[endpoint] = db.run("serving-endpoints", "get", endpoint, check=False) is not None
            if not seen[endpoint]:
                log(f"WARNING: serving endpoint '{endpoint}' not found in this workspace (enable it under Serving, "
                    f"then re-run --only app)")
        return seen[endpoint]

    ai: dict = {}
    sc = cfg.get("semantic_cache")
    if sc and sc.get("threshold") not in (None, "", 0, "off"):
        threshold = float(sc["threshold"])
        threshold = threshold / 100 if threshold > 1 else threshold
        if not 0.5 <= threshold <= 1:
            raise DeployError(f"semantic_cache.threshold must be between 50 and 100 (or 0.5 and 1), got {sc['threshold']}")
        model = sc.get("embedding_model") or "databricks-gte-large-en"
        if exists(model):
            ai["semantic_cache"] = {"threshold": threshold, "embedding_model": model}
            log(f"Semantic cache: on, similarity >= {threshold:.2f}, embeddings from {model}")
        else:
            log("Semantic cache: off (embedding model missing)")
    else:
        log("Semantic cache: off")

    g = cfg.get("guardrails")
    if g:
        model = g.get("model") or None
        if model and not exists(model):
            model = None
        ai["guardrails"] = {"model": model, "input": g.get("input") or {}, "output": g.get("output") or {}}
        log(f"Guardrails: on ({'pattern checks + ' + model if model else 'pattern checks only, no classifier model'})")
    else:
        log("Guardrails: off")

    j = cfg.get("faithfulness_judge")
    if j:
        model = j.get("model") or None
        if model and not exists(model):
            model = None
        ai["faithfulness_judge"] = {"model": model, "sample_percent": j.get("sample_percent", 100),
                                    "warn_below": j.get("warn_below", 70)}
        log(f"Answer-quality judge: on ({'numbers check + ' + model if model else 'numbers check only, no judge model'}), "
            f"low-confidence warning below {j.get('warn_below', 70)}%")
    else:
        log("Answer-quality judge: off")

    f = cfg.get("follow_ups")
    if f and f.get("model") and exists(f["model"]):
        ai["follow_ups"] = {"model": f["model"]}
        log(f"Suggested follow-up questions: on ({f['model']})")
    else:
        log("Suggested follow-up questions: engine's own only")

    # Auto mode: "ai" (a small model routes each question to Quick answer or Deep analysis)
    # or "rules" (a word rule, no model). With no section, the guardrail classifier's model is
    # used when there is one; set "rules" to keep model calls to a minimum.
    am = cfg.get("auto_mode") or {}
    method = str(am.get("method") or ("ai" if (ai.get("guardrails") or {}).get("model") else "rules")).lower()
    if method not in ("ai", "rules"):
        raise DeployError(f'auto_mode.method must be "ai" or "rules", got {am.get("method")!r}')
    model = am.get("model") or (ai.get("guardrails") or {}).get("model") if method == "ai" else None
    if method == "ai" and model and exists(model):
        ai["auto_mode"] = {"method": "ai", "model": model, "timeout_ms": int(am.get("timeout_ms", 6000))}
        log(f"Auto mode: AI classifier ({model}), word rule as fallback")
    else:
        ai["auto_mode"] = {"method": "rules"}
        log("Auto mode: word rule (no model)" + (" - no model available for the AI classifier" if method == "ai" else ""))

    # Platform help: questions about LensS itself (tabs, navigation, how answers are checked) are
    # answered from the platform guide. "ai": a small model answers from the guide (default, with the
    # follow-up or guardrail model); "guide": the guide's own text, no model; "off": sent to the engine.
    ph = cfg.get("platform_help") or {}
    method = "off" if ph.get("enabled") is False else str(ph.get("method") or "ai").lower()
    if method not in ("ai", "guide", "off"):
        raise DeployError(f'platform_help.method must be "ai", "guide" or "off", got {ph.get("method")!r}')
    model = (ph.get("model") or (ai.get("follow_ups") or {}).get("model") or (ai.get("guardrails") or {}).get("model")) if method == "ai" else None
    if method == "ai" and model and exists(model):
        ai["platform_help"] = {"method": "ai", "model": model}
        log(f"Platform questions: answered from the platform guide by {model}")
    elif method == "off":
        ai["platform_help"] = {"method": "off"}
        log("Platform questions: disabled (every question goes to the query engine)")
    else:
        ai["platform_help"] = {"method": "guide"}
        log("Platform questions: answered with the platform guide's text (no model)")

    # Conversation memory: follow-ups carry a summary of older turns (compacted every
    # compact_every question-and-answer pairs, by a small model or a no-model digest) plus the
    # recent turns, so "tell me more about this" is understood whichever mode or source answered.
    cm = cfg.get("conversation_memory") or {}
    if cm.get("enabled") is False:
        ai["conversation_memory"] = {"enabled": False}
        log("Conversation memory: off (only the query engine's own conversation)")
    else:
        every = int(cm.get("compact_every", 5))
        if not 2 <= every <= 20:
            raise DeployError(f"conversation_memory.compact_every must be between 2 and 20, got {every}")
        model = cm.get("model") or (ai.get("follow_ups") or {}).get("model") or (ai.get("guardrails") or {}).get("model")
        model = model if model and exists(model) else None
        # Context budgets in estimated tokens (whole question-and-answer pairs, newest first); see aiConfig.ts.
        budgets = {k: int(cm[k]) for k in ("router_tokens", "guide_tokens", "genie_tokens", "genie_latest_max_tokens", "send_all_below_tokens") if k in cm}
        ai["conversation_memory"] = {"enabled": True, "compact_every": every, **({"model": model} if model else {}), **budgets}
        log(f"Conversation memory: on, compacted every {every} questions ({model or 'no-model digest'})")

    e = cfg.get("evals")
    if e:
        ai["evals"] = {"max_accuracy_cases": int(e.get("max_accuracy_cases", 5))}
        log(f"Evaluations: on (up to {ai['evals']['max_accuracy_cases']} ground-truth questions per run)")
    else:
        log("Evaluations: off")

    # Optional USD per million tokens, per endpoint, for Monitoring's cost estimate.
    if cfg.get("pricing"):
        ai["pricing"] = cfg["pricing"]
    return ai


def ai_endpoints(ai: dict) -> list[str]:
    eps = [(ai.get("semantic_cache") or {}).get("embedding_model"),
           (ai.get("guardrails") or {}).get("model"),
           (ai.get("faithfulness_judge") or {}).get("model"),
           (ai.get("follow_ups") or {}).get("model"),
           (ai.get("auto_mode") or {}).get("model"),
           (ai.get("platform_help") or {}).get("model"),
           (ai.get("conversation_memory") or {}).get("model")]
    return sorted({e for e in eps if e})


def step_app(db: Databricks, sql: Sql, cfg: dict, state: dict, cfg_path: Path) -> None:
    name = cfg["app_name"]
    app_dir = (REPO_DIR / cfg["app_dir"]).resolve()
    check_page_scripts(app_dir)   # before anything changes in the workspace
    ws_path = cfg["app_workspace_path"] or f"/Workspace/Users/{state['user']}/apps/{name}"
    space = db.run("genie", "get-space", state["genie_space_id"])
    spec = {
        "description": "LensS AdsOutreach: seller outreach command center, explorer, assistant and observability.",
        # No on-behalf-of-user scopes: the app calls Genie and SQL as its own service
        # principal, so users need only CAN_USE on the app and are never asked to
        # authorize anything. (Empty list also clears a scope set by an older deploy.)
        "user_api_scopes": [],
        "resources": [
            {"name": "genie-space", "description": "Genie space for natural-language questions",
             "genie_space": {"name": space["title"], "space_id": state["genie_space_id"], "permission": "CAN_RUN"}},
            {"name": "sql-warehouse", "description": "Warehouse for dashboard queries",
             "sql_warehouse": {"id": state["warehouse_id"], "permission": "CAN_USE"}},
            # Lakebase database as a declared resource: Databricks creates the app's
            # Postgres login (named dbrx-apps-<sp id>) and grants CONNECT/CREATE on it.
            # Table-level grants on chatapp.* are still applied below.
            {"name": "database", "description": "Lakebase database for chat history and usage log",
             "postgres": {"branch": state["lakebase_branch"],
                          "database": f"{state['lakebase_branch']}/databases/{cfg['lakebase_database']}",
                          "permission": "CAN_CONNECT_AND_CREATE"}},
        ],
    }
    # Optional model that names chat sessions (the app falls back to the question text).
    state["title_endpoint"] = None
    if cfg["title_endpoint"]:
        if db.run("serving-endpoints", "get", cfg["title_endpoint"], check=False) is not None:
            state["title_endpoint"] = cfg["title_endpoint"]
            spec["resources"].append(
                {"name": "title-model", "description": "Chat model that names chat sessions",
                 "serving_endpoint": {"name": cfg["title_endpoint"], "permission": "CAN_QUERY"}})
        else:
            log(f"Serving endpoint {cfg['title_endpoint']} not found — sessions will be named from the question text")
    # Optional AI features: each model the app calls is bound with CAN_QUERY (no keys).
    state["ai_config"] = resolve_ai_config(db, cfg)
    # The recommendation pipeline's models, for Generate / Regenerate email (runs as the app's service principal).
    for j, endpoint in enumerate([e for e in (cfg["pipeline_model"], cfg["pipeline_fallback_model"]) if e], start=1):
        if db.run("serving-endpoints", "get", endpoint, check=False) is not None:
            spec["resources"].append({"name": f"pipeline-model-{j}", "description": "Model for the recommendation pipeline (email generation)",
                                      "serving_endpoint": {"name": endpoint, "permission": "CAN_QUERY"}})
    for i, endpoint in enumerate(ai_endpoints(state["ai_config"]), start=1):
        if endpoint == state.get("title_endpoint"):
            continue  # already bound as title-model
        spec["resources"].append(
            {"name": f"ai-model-{i}", "description": "Model for the semantic cache, guardrails, answer-quality judge or follow-up suggestions",
             "serving_endpoint": {"name": endpoint, "permission": "CAN_QUERY"}})
    # `apps update` replaces the fields it is sent, so always send the full spec.
    if db.run("apps", "get", name, check=False) is None:
        log(f"Creating app {name} (starts compute; a few minutes)…")
        # With --json the CLI takes the name inside the body, not as an argument.
        app = db.run("apps", "create", json_body={**spec, "name": name})
    else:
        app = db.run("apps", "update", name, json_body=spec)
    configure_telemetry(db, cfg, name, spec)
    sp = app["service_principal_client_id"]
    state["app_url"] = app.get("url")
    log(f"App {name}, service principal {sp}")

    # Unity Catalog: only the app's service principal reads gold (Genie runs its SQL
    # as the app too). App users get no data grants: they see data only through the app.
    c, p = cfg["catalog"], cfg["schema_prefix"]
    catalog_ok = grant_use_catalog(sql, c, sp)
    sql.execute(f"GRANT USE SCHEMA ON SCHEMA {c}.{p}_gold TO `{sp}`")
    sql.execute(f"GRANT SELECT ON SCHEMA {c}.{p}_gold TO `{sp}`")
    sql.execute(f"GRANT READ VOLUME ON VOLUME {c}.{p}_gold.pipeline_outputs TO `{sp}`")
    log("Granted USE SCHEMA / SELECT on gold and READ VOLUME on gold.pipeline_outputs to the app's service principal")
    # Generate / Regenerate email: the app's pipeline runs read the inputs and write the emails.
    sql.execute(f"GRANT WRITE VOLUME ON VOLUME {c}.{p}_gold.pipeline_outputs TO `{sp}`")
    sql.execute(f"GRANT USE SCHEMA ON SCHEMA {c}.{p}_bronze TO `{sp}`")
    sql.execute(f"GRANT READ VOLUME ON VOLUME {c}.{p}_bronze.raw_files TO `{sp}`")
    code_dir = upload_pipeline_code(db, cfg, state)
    obj = (db.run("workspace", "get-status", code_dir, check=False) or {}).get("object_id")
    ok = obj and db.run("workspace", "update-permissions", "directories", str(obj), check=False,
                        json_body={"access_control_list": [{"service_principal_name": sp, "permission_level": "CAN_READ"}]}) is not None
    log("Email generation from the app: inputs readable, outputs writable, pipeline code shared with the app's service principal"
        if ok else "WARNING: couldn't share the pipeline code folder with the app; Generate email in the app will fail")
    state["catalog_access_pending"] = not catalog_ok
    # The workspace ID is in the app's URL (https://<app>-<workspace id>.<region>.databricksapps.com).
    m = re.search(r"-(\d{10,})\.", state["app_url"] or "")
    state["workspace_id"] = m.group(1) if m else state.get("workspace_id")
    platform_cost_view(db, sql, cfg, state)

    # Lakebase: a Postgres role for the app's service principal, then table grants.
    branch = state["lakebase_branch"]
    roles = db.run("postgres", "list-roles", branch)
    roles = roles if isinstance(roles, list) else roles.get("roles", [])
    if not any(r["status"].get("postgres_role") == sp for r in roles):
        # Unique per service principal: a recreated app gets a new one, and the old
        # role (same app name) may still exist.
        role_id = re.sub(r"[^a-z0-9-]", "-", f"app-{name}-{sp[:8]}".lower())[:63].strip("-")
        db.run("postgres", "create-role", branch, "--role-id", role_id, json_body={"spec": {
            "identity_type": "SERVICE_PRINCIPAL", "postgres_role": sp, "auth_method": "LAKEBASE_OAUTH_V1"}})
    conn = pg_connect(db, state, cfg["lakebase_database"])
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute(f'GRANT USAGE ON SCHEMA chatapp TO "{sp}"')
        cur.execute(f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA chatapp TO "{sp}"')
        cur.execute(f'ALTER DEFAULT PRIVILEGES IN SCHEMA chatapp GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO "{sp}"')
    conn.close()
    log("Granted the app's Postgres role access to chatapp.*")

    # People: CAN_USE on the app is the only permission they get — no Genie space,
    # warehouse, table or Lakebase access.
    if cfg["readers_group"]:
        db.run("apps", "update-permissions", name, json_body={"access_control_list": [
            {"group_name": cfg["readers_group"], "permission_level": "CAN_USE"}]})
        log(f"Granted CAN_USE on the app (and nothing else) to {cfg['readers_group']}")
    # Demo givers: CAN_MANAGE so they can press Start (Apps has no narrower level). The source-folder
    # read they also need is given by grant_source_read, which shares with every CAN_MANAGE holder.
    if cfg.get("demo_givers_group"):
        try:
            db.run("apps", "update-permissions", name, json_body={"access_control_list": [
                {"group_name": cfg["demo_givers_group"], "permission_level": "CAN_MANAGE"}]})
            log(f"Granted CAN_MANAGE on the app to {cfg['demo_givers_group']} (they can start it)")
        except DeployError as e:
            reason = " ".join(str(e).split("failed:", 1)[-1].split())[:200]
            log(f"WARNING: couldn't give {cfg['demo_givers_group']} CAN_MANAGE on the app ({reason}). "
                "Check the group name in the config and that the group exists in this workspace.")
    # Idle stop: the app's own service principal may stop this app (and only this app).
    if cfg.get("idle_stop_minutes"):
        ok = db.run("apps", "update-permissions", name, check=False, json_body={"access_control_list": [
            {"service_principal_name": sp, "permission_level": "CAN_MANAGE"}]}) is not None
        log(f"Idle stop: the app stops itself after {cfg['idle_stop_minutes']} minutes without use"
            if ok else "WARNING: couldn't let the app stop itself (CAN_MANAGE for its service principal); idle stop won't work")
        pause = idle_pause_value(cfg)
        log(f"Idle stop paused {pause}: the app stays on in those hours" if pause else "Idle stop pause: off")

    write_app_yaml(app_dir, cfg, state)
    log(f"Syncing {app_dir.name} -> {ws_path}")
    db.run("sync", str(app_dir), ws_path, "--full",
           "--exclude", "node_modules/**", "--exclude", "dist/**", "--exclude", ".git/**",
           "--exclude", "**/__pycache__/**", "--exclude", ".venv/**", "--exclude", "tests/**", output_json=False)
    grant_source_read(db, cfg, ws_path, sp)
    # A stopped app (idle policy, workspace quota, or someone pressed Stop) rejects deploys.
    compute = (db.run("apps", "get", name).get("compute_status") or {}).get("state")
    if compute != "ACTIVE":
        log(f"App compute is {compute}; starting it (a few minutes)…")
        db.run("apps", "start", name)
    # Starting an app redeploys its previous version, and only one deployment may run at a time.
    for _ in range(120):
        app_now = db.run("apps", "get", name)
        states = {(app_now.get(k) or {}).get("status", {}).get("state") for k in ("active_deployment", "pending_deployment")}
        if "IN_PROGRESS" not in states:
            break
        if _ == 0:
            log("Waiting for the app's current deployment to finish…")
        time.sleep(10)
    log("Deploying (the platform installs requirements.txt)…")
    dep = db.run("apps", "deploy", name, "--source-code-path", ws_path)
    status = dep.get("status", {})
    if status.get("state") != "SUCCEEDED":
        raise DeployError(f"App deployment did not succeed: {status}")
    save_state(cfg_path, state)
    log(f"App live at {state['app_url']}")
    if state.get("catalog_access_pending"):
        log(f"Still needed from an admin: GRANT USE CATALOG ON CATALOG {c} TO `{sp}`; (see the warning above). "
            f"No redeploy is needed after they run it.")


def run_app_test(script: str, label: str, state: dict, db: Databricks) -> None:
    """Runs a test script against the deployed app as the smoke-test service principal, with the
    workspace host and app URL this deploy already knows (no need to look them up)."""
    if not (os.environ.get("LENSS_SMOKE_CLIENT_ID") and os.environ.get("LENSS_SMOKE_CLIENT_SECRET")):
        log(f"Skipping {label} (set LENSS_SMOKE_CLIENT_ID / LENSS_SMOKE_CLIENT_SECRET — see README)")
        return
    host = db.run("auth", "describe", check=False) or {}
    host = (host.get("details", {}) or {}).get("host") or os.environ.get("DATABRICKS_HOST")
    if not host:
        raise DeployError(f"Could not determine workspace host for the {label}; set DATABRICKS_HOST.")
    rc = subprocess.run([sys.executable, str(DEPLOY_DIR / script), "--host", host,
                         "--app-url", state["app_url"]]).returncode
    if rc != 0:
        raise DeployError(f"{label.capitalize()} failed — see output above.")


def step_smoke(cfg: dict, state: dict, db: Databricks) -> None:
    run_app_test("smoke_test.py", "smoke test", state, db)


def step_routing(cfg: dict, state: dict, db: Databricks) -> None:
    run_app_test("routing_test.py", "routing test", state, db)


# --------------------------------------------------------------------------- main

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True, help="Path to a config JSON, e.g. deploy/config/org.json")
    ap.add_argument("--only", help=f"Comma-separated steps to run: {','.join(STEPS)} "
                    f"({', '.join(sorted(ON_REQUEST))} only when named here)")
    ap.add_argument("--skip", help="Comma-separated steps to skip")
    args = ap.parse_args()

    cfg_path = Path(args.config).resolve()
    cfg = load_config(cfg_path)
    steps = args.only.split(",") if args.only else [s for s in STEPS if s not in ON_REQUEST]
    if args.skip:
        steps = [s for s in steps if s not in args.skip.split(",")]
    unknown = set(steps) - set(STEPS)
    if unknown:
        sys.exit(f"Unknown steps: {sorted(unknown)}")

    db = Databricks(cfg["profile"])
    state = load_state(cfg_path)
    started = time.time()
    run_stamp = time.strftime("%Y%m%d-%H%M%S")
    try:
        step_preflight(db, cfg, state)
        sql = Sql(db, state["warehouse_id"])
        for step in STEPS:
            if step not in steps:
                continue
            log(f"=== {step} ===")
            if step == "schemas":
                step_schemas(sql, cfg)
            elif step == "carryover":
                step_carryover(db, cfg)
            elif step == "ingest":
                step_ingest(db, sql, cfg)
            elif step == "pipeline":
                step_pipeline(db, sql, cfg, state, explicit=bool(args.only and "pipeline" in args.only.split(",")))
            elif step == "campaigns":
                step_campaigns(db, sql, cfg, state, explicit=bool(args.only and "campaigns" in args.only.split(",")))
            elif step == "transform":
                step_transform(sql, cfg)
            elif step == "views":
                step_views(sql, cfg)
            elif step == "summary":
                step_summary(sql, cfg)
            elif step == "genie":
                step_genie(db, cfg, state, cfg_path)
            elif step == "lakebase":
                step_lakebase(db, cfg, state, cfg_path)
            elif step == "app":
                for needed in ("genie_space_id", "lakebase_host"):
                    if needed not in state:
                        raise DeployError(f"'app' needs '{needed}' — run the genie and lakebase steps first.")
                step_app(db, sql, cfg, state, cfg_path)
            elif step == "smoke":
                if "app_url" not in state:
                    raise DeployError("'smoke' needs a deployed app — run the app step first.")
                step_smoke(cfg, state, db)
            elif step == "routing":
                if "app_url" not in state:
                    raise DeployError("'routing' needs a deployed app — run the app step first.")
                step_routing(cfg, state, db)
            if step in ("ingest", "pipeline", "campaigns", "transform", "views", "summary"):
                # New gold data or views → cached answers may be wrong. One stamp per run, so a full deploy bumps once.
                bump_cache_version(db, cfg, state, cfg_path, "data", run_stamp)
        save_state(cfg_path, state)
    except DeployError as e:
        log(f"FAILED: {e}")
        sys.exit(1)
    log(f"Done in {int(time.time() - started)}s. App: {state.get('app_url', '(not deployed)')}")


if __name__ == "__main__":
    main()
