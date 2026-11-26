"""Deployment settings, from the environment app.yaml sets (written by deploy/deploy.py)."""
from __future__ import annotations

import os
import re
from datetime import date

GOLD = os.environ.get("LENSS_GOLD_SCHEMA", "cnx_automl_dev.lenss_msads_gold")
if not re.fullmatch(r"[A-Za-z0-9_]+\.[A-Za-z0-9_]+", GOLD):
    raise RuntimeError(f'LENSS_GOLD_SCHEMA must be "<catalog>.<schema>", got: {GOLD}')

WAREHOUSE_ID = os.environ.get("DATABRICKS_WAREHOUSE_ID", "")
GENIE_SPACE_ID = os.environ.get("DATABRICKS_GENIE_SPACE_ID", "")
# The pipeline's emails (PDF) and full results (JSON), in a Unity Catalog volume.
OUTPUTS_PATH = os.environ.get("LENSS_OUTPUTS_PATH", "").rstrip("/")

# The data's as-of date (deploy config as_of_date). One setting: the Command Center, Explorer,
# account lists and the platform guide all quote it.
_raw = os.environ.get("LENSS_AS_OF_DATE", "2026-10-03")
if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", _raw):
    raise RuntimeError(f"LENSS_AS_OF_DATE must be YYYY-MM-DD, got: {_raw}")
_d = date.fromisoformat(_raw)
AS_OF = _raw                                   # 2026-10-03
AS_OF_SQL = f"DATE '{_raw}'"                   # validated above, safe to inline
AS_OF_LABEL = f"{_d.day} {_d:%B %Y}"           # 3 October 2026

APP_NAME = os.environ.get("LENSS_APP_NAME") or os.environ.get("DATABRICKS_APP_NAME", "")
