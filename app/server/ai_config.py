"""Optional AI features, configured per deployment in the deploy config and passed in as one JSON
env var (LENSS_AI_CONFIG) by deploy.py. deploy.py only includes a model here after checking its
serving endpoint exists, and binds it to the app with CAN_QUERY. A missing section means off."""
from __future__ import annotations

import json
import math
import os
from typing import Any

from .models import model_label

ACTIONS = ("block", "redact", "warn", "flag", "off")
DEFAULT_BUDGETS = {"router": 2000, "guide": 1000, "genie": 2500, "genieLatestMax": 4000, "sendAllBelow": 2000}


def _num(v: Any) -> float | None:
    try:
        n = float(v)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError):
        return None


def _budgets(cm: dict | None) -> dict:
    cm = cm or {}

    def n(v: Any, d: int) -> int:
        x = _num(v)
        return min(20000, round(x)) if x is not None and x >= 200 else d

    return {
        "router": n(cm.get("router_tokens"), DEFAULT_BUDGETS["router"]),
        "guide": n(cm.get("guide_tokens"), DEFAULT_BUDGETS["guide"]),
        "genie": n(cm.get("genie_tokens"), DEFAULT_BUDGETS["genie"]),
        "genieLatestMax": n(cm.get("genie_latest_max_tokens"), DEFAULT_BUDGETS["genieLatestMax"]),
        "sendAllBelow": n(cm.get("send_all_below_tokens"), DEFAULT_BUDGETS["sendAllBelow"]),
    }


def _off() -> dict:
    return {"semanticCache": None, "guardrails": None, "judge": None, "followUps": None,
            "autoMode": {"method": "rules", "model": None, "timeoutMs": 6000},
            "platformHelp": {"method": "guide", "model": None},
            "memory": {"compactEvery": 5, "model": None}, "evals": None, "pricing": {},
            "contextBudgets": _budgets(None)}


def _parse() -> dict:
    raw = os.environ.get("LENSS_AI_CONFIG")
    if not raw:
        return _off()
    try:
        c = json.loads(raw)
        sc, g, j = c.get("semantic_cache"), c.get("guardrails"), c.get("faithfulness_judge")

        def pct(v: Any, d: float) -> float:
            if v in (None, ""):
                return d
            x = float(v)
            return x / 100 if x > 1 else x

        def action(v: Any, d: str) -> str:
            return v if str(v) in ACTIONS else d

        am = c.get("auto_mode") or {}
        ph = c.get("platform_help") or {}
        cm = c.get("conversation_memory") or {}
        gi, go = (g or {}).get("input") or {}, (g or {}).get("output") or {}
        return {
            "semanticCache": {"threshold": float(sc["threshold"]) / 100 if float(sc["threshold"]) > 1 else float(sc["threshold"]),
                              "embeddingModel": str(sc["embedding_model"])}
            if sc and sc.get("embedding_model") and (_num(sc.get("threshold")) or 0) > 0 else None,
            "guardrails": {
                "model": str(g["model"]) if g.get("model") else None,
                "input": {"pii": action(gi.get("pii"), "redact"), "profanity": action(gi.get("profanity"), "block"),
                          "prompt_injection": action(gi.get("prompt_injection"), "block"),
                          "off_topic": action(gi.get("off_topic"), "warn")},
                "output": {"pii": action(go.get("pii"), "redact"), "profanity": action(go.get("profanity"), "redact"),
                           "policy_checks": action(go.get("policy_checks"), "flag")},
            } if g else None,
            "judge": {"model": str(j["model"]) if j.get("model") else None,
                      "samplePercent": max(0.0, min(100.0, float(100 if j.get("sample_percent") is None else j["sample_percent"]))),
                      "warnBelow": pct(j.get("warn_below"), 0.7)} if j else None,
            "followUps": {"model": str(c["follow_ups"]["model"])} if (c.get("follow_ups") or {}).get("model") else None,
            # deploy.py resolves the method and model (rules when no model is available).
            "autoMode": {"method": "ai", "model": str(am["model"]),
                         "timeoutMs": max(1000, min(15000, int(_num(am.get("timeout_ms")) or 6000)))}
            if am.get("method") == "ai" and am.get("model") else {"method": "rules", "model": None, "timeoutMs": 6000},
            # enabled: false (or method "off") sends every question straight to the query engine.
            "platformHelp": None if ph.get("enabled") is False or ph.get("method") == "off"
            else {"method": "ai", "model": str(ph["model"])} if ph.get("method") == "ai" and ph.get("model")
            else {"method": "guide", "model": None},
            "contextBudgets": _budgets(cm),
            "memory": None if cm.get("enabled") is False else {
                "compactEvery": max(2, min(20, int(_num(cm.get("compact_every")) or 5))),
                "model": str(cm["model"]) if cm.get("model") else None},
            "evals": {"maxAccuracyCases": max(0, min(50, int(_num((c.get("evals") or {}).get("max_accuracy_cases")) or 5)))}
            if c.get("evals") else None,
            "pricing": {m: {"input": float((p or {}).get("input") or 0), "output": float((p or {}).get("output") or 0)}
                        for m, p in (c.get("pricing") or {}).items()},
        }
    except Exception as err:  # noqa: BLE001
        print(f"LENSS_AI_CONFIG is not valid JSON; AI features are off: {err}")
        return _off()


AI = _parse()


def ai_config_summary() -> dict:
    """What Monitoring and the Responsible AI page show: on/off, thresholds, and each model by its own name."""
    c = AI
    return {
        "semanticCache": {"threshold": c["semanticCache"]["threshold"], "model": model_label(c["semanticCache"]["embeddingModel"])}
        if c["semanticCache"] else None,
        "guardrails": {"model": model_label(c["guardrails"]["model"]) or None, "input": c["guardrails"]["input"],
                       "output": c["guardrails"]["output"]} if c["guardrails"] else None,
        "judge": {"model": model_label(c["judge"]["model"]) or None, "samplePercent": c["judge"]["samplePercent"],
                  "warnBelow": c["judge"]["warnBelow"]} if c["judge"] else None,
        "followUps": {"model": model_label(c["followUps"]["model"])} if c["followUps"] else None,
        "autoMode": {"method": c["autoMode"]["method"], "model": model_label(c["autoMode"]["model"]) if c["autoMode"]["model"] else None},
        "platformHelp": {"method": c["platformHelp"]["method"],
                         "model": model_label(c["platformHelp"]["model"]) if c["platformHelp"]["model"] else None}
        if c["platformHelp"] else None,
        "memory": {"compactEvery": c["memory"]["compactEvery"], "model": model_label(c["memory"]["model"]) if c["memory"]["model"] else None}
        if c["memory"] else None,
        "evals": c["evals"],
        "titles": {"model": model_label(os.environ["LENSS_TITLE_ENDPOINT"])} if os.environ.get("LENSS_TITLE_ENDPOINT") else None,
        "priced": len(c["pricing"]) > 0,
    }
