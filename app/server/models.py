"""Calls to Databricks model serving endpoints (Foundation Model APIs), as the app's service
principal. deploy.py grants it CAN_QUERY on each configured endpoint, so no keys are involved.

Token accounting: every model call made while handling one question (or one eval run) adds its
token counts to that request's ledger, by feature, for Monitoring's cost view. The ledger travels
in a context variable, the Python counterpart of Node's AsyncLocalStorage: tasks started inside
with_token_ledger() see the same ledger.
"""
from __future__ import annotations

import asyncio
import contextvars
import json
import math
import re
from typing import Any, Awaitable, Callable, TypeVar

from . import dbx

T = TypeVar("T")

_ledger_var: contextvars.ContextVar[dict | None] = contextvars.ContextVar("lenss_ledger", default=None)


async def with_token_ledger(ledger: dict, fn: Callable[[], Awaitable[T]]) -> T:
    """Runs fn with a ledger collecting the token usage of every model call inside it."""
    token = _ledger_var.set({"ledger": ledger, "feature": "other"})
    try:
        return await fn()
    finally:
        _ledger_var.reset(token)


async def for_feature(feature: str, fn: Callable[[], Awaitable[T]]) -> T:
    """Labels the model calls made inside fn (e.g. 'judge'); they still land in the surrounding ledger."""
    cur = _ledger_var.get()
    if not cur:
        return await fn()
    token = _ledger_var.set({"ledger": cur["ledger"], "feature": feature})
    try:
        return await fn()
    finally:
        _ledger_var.reset(token)


def _record(model: str, usage: dict | None) -> None:
    cur = _ledger_var.get()
    if not cur or not usage:
        return
    e = cur["ledger"].setdefault(cur["feature"], {"model": model, "calls": 0, "input": 0, "output": 0})
    e["model"] = model
    e["calls"] += 1
    e["input"] += int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
    e["output"] += int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)


_KNOWN = {
    "databricks-gte-large-en": "GTE Large (English)",
    "databricks-gpt-oss-20b": "GPT-OSS 20B",
    "databricks-gpt-oss-120b": "GPT-OSS 120B",
    "databricks-meta-llama-3-1-8b-instruct": "Llama 3.1 8B Instruct",
    "databricks-meta-llama-3-3-70b-instruct": "Llama 3.3 70B Instruct",
    "databricks-llama-4-maverick": "Llama 4 Maverick",
    "databricks-bge-large-en": "BGE Large (English)",
}


def model_label(endpoint: str | None) -> str:
    """"databricks-gpt-oss-20b" -> "GPT-OSS 20B": the model's own name, as shown in the app."""
    if not endpoint:
        return ""
    if endpoint in _KNOWN:
        return _KNOWN[endpoint]
    words = re.sub(r"^databricks-", "", endpoint).split("-")
    return " ".join(w.upper() if w[:1].isdigit() else w[:1].upper() + w[1:] for w in words if w)


async def _invoke(endpoint: str, payload: dict, timeout_ms: int) -> dict:
    try:
        return await asyncio.wait_for(
            dbx.api("POST", f"/serving-endpoints/{endpoint}/invocations", json_body=payload, timeout=timeout_ms / 1000 + 5),
            timeout=timeout_ms / 1000)
    except asyncio.TimeoutError:
        raise RuntimeError(f"{endpoint} timed out after {timeout_ms} ms") from None


async def embed(endpoint: str, texts: list[str], timeout_ms: int = 8000) -> list[list[float]]:
    """One embedding vector per input text."""
    res = await _invoke(endpoint, {"input": texts}, timeout_ms)
    _record(endpoint, res.get("usage"))
    data = sorted(res.get("data") or [], key=lambda d: d.get("index") or 0)
    return [d.get("embedding") or [] for d in data]


async def chat(endpoint: str, messages: list[dict], max_tokens: int = 400, timeout_ms: int = 20000) -> dict:
    """{"text", "usage"} of a chat completion. Reasoning models may return content as parts; only text parts are kept."""
    res = await _invoke(endpoint, {"messages": messages, "max_tokens": max_tokens, "temperature": 0}, timeout_ms)
    _record(endpoint, res.get("usage"))
    msg = ((res.get("choices") or [{}])[0] or {}).get("message") or {}
    content = msg.get("content")
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        text = "".join((p.get("text") or "") if isinstance(p, dict) and p.get("type") == "text" else "" for p in content)
    else:
        text = ""
    return {"text": text, "usage": res.get("usage")}


def parse_json_object(text: str) -> Any:
    """The first JSON object in a model reply (models sometimes wrap it in prose or ```json fences)."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(text[start:end + 1])
    except (json.JSONDecodeError, ValueError):
        return None


def cosine(a: list[float], b: list[float]) -> float:
    dot = na = nb = 0.0
    for x, y in zip(a, b):
        dot += x * y
        na += x * x
        nb += y * y
    return dot / math.sqrt(na * nb) if na and nb else 0.0
