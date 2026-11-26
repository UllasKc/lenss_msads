"""One answer shape for both modes, so the UI renders -- and Lakebase stores -- the same thing
whether Chat or Agent mode produced it. Text may contain [[chart:<id>]] markers where Agent mode
placed a visualization inline; charts without a marker are shown after the text.

Answer: {version: 2, mode, text, charts: [ChartSpec], steps?, suggestions?, cache?, guard?, platform?, route?}
ChartSpec: {id, title, sql?, columns: [{name, type}], rows: [[str|None]], truncated?}
"""
from __future__ import annotations

import json
import re
from typing import Any

MAX_ROWS = 500          # enough rows for any sensible chart or table; keeps Lakebase rows small
EVIDENCE_ROWS = 60

_NUMERIC = re.compile(r"^(DOUBLE|FLOAT|DECIMAL|INT|INTEGER|BIGINT|LONG|SHORT|SMALLINT|TINYINT|BYTE)", re.I)


def cap_rows(rows: list) -> tuple[list, bool]:
    return (rows[:MAX_ROWS], True) if len(rows) > MAX_ROWS else (rows, False)


def _title_from_columns(columns: list[dict]) -> str:
    """"spend, revenue / campaign_type" -> "spend vs revenue by campaign type"."""
    pretty = lambda n: n.replace("_", " ")  # noqa: E731
    measures = [pretty(c["name"]) for c in columns if _NUMERIC.match(c["type"] or "") and not re.search(r"(^|_)(id|key)$", c["name"], re.I)]
    dims = [pretty(c["name"]) for c in columns if not _NUMERIC.match(c["type"] or "")]
    if not measures:
        return ", ".join(dims[:3]) or "Query result"
    m = f"{', '.join(measures[:2])} and more" if len(measures) > 2 else " vs ".join(measures)
    return f"{m} by {' and '.join(dims[:2])}" if dims else m


_CITATIONS = [
    (re.compile(r"[ \t]*\\?\[\\?\[\d+\\?\]\([^)\s]*\)\\?\]"), ""),          # [[1](url)], also with escaped brackets
    (re.compile(r"[ \t]*\\?\[\\?\[\d+\\?\]\\?\]\([^)\s]*\)"), ""),          # [[1]](url)
    (re.compile(r"[ \t]*\\?\[\\?\[\d+\\?\]\\?\]?\([^)\s]*$"), ""),          # a citation cut off by truncation
    # Agent mode's newer marker, e.g. *[unrendered:citation[01f1...]]*, sometimes several in a row
    (re.compile(r"[ \t]*[*_]?\\?\[unrendered:citation\\?\[[^\]\s]*\\?\]\\?\][*_]?"), ""),
    (re.compile(r"[ \t]*[*_]?\\?\[unrendered:citation[^\n]*$"), ""),        # cut off by truncation
    (re.compile(r"[ \t]+([.,;:])"), r"\1"),
]


def strip_citations(text: str) -> str:
    """Genie cites its queries with links into the Genie space in this workspace. App users can't
    open them and they expose the workspace address, so they are removed; the SQL behind each
    answer is shown in the app instead."""
    for rx, rep in _CITATIONS:
        text = rx.sub(rep, text)
    return text


# --- Chat mode -----------------------------------------------------------------------------------
# attachments: [{attachmentId, query: {title, description, query, statementId}, text: {content}, suggestedQuestions}]
# query_results: {attachmentId: statement_response}

def _columns(data: dict | None) -> list[dict]:
    cols = (((data or {}).get("manifest") or {}).get("schema") or {}).get("columns") or []
    return [{"name": c.get("name"), "type": c.get("type_name")} for c in cols]


def _data_array(data: dict | None) -> list:
    return ((data or {}).get("result") or {}).get("data_array") or []


def chat_answer(attachments: list[dict], query_results: dict[str, dict]) -> dict:
    text = next((a["text"]["content"] for a in attachments if isinstance((a.get("text") or {}).get("content"), str)), "")
    suggestions = [q for a in attachments for q in (a.get("suggestedQuestions") or [])]
    charts = []
    for a in attachments:
        if not a.get("query") or not a.get("attachmentId"):
            continue
        data = query_results.get(a["attachmentId"])
        columns = _columns(data)
        if not columns:
            continue
        rows, truncated = cap_rows(_data_array(data))
        charts.append({
            "id": a["attachmentId"],
            # Genie rarely sets a title; its description is a sentence ("You want to see..."), so name it from the columns.
            "title": a["query"].get("title") or _title_from_columns(columns),
            "sql": a["query"].get("query"),
            "columns": columns, "rows": rows, "truncated": truncated,
        })
    return {"version": 2, "mode": "chat", "text": strip_citations(text), "charts": charts, "suggestions": suggestions}


def chat_evidence(attachments: list[dict], query_results: dict[str, dict]) -> list[dict]:
    """Every result Genie's SQL returned for an answer (capped), for the faithfulness judge. Not stored."""
    out = []
    for a in attachments:
        if a.get("query") and a.get("attachmentId") and a["attachmentId"] in query_results:
            data = query_results[a["attachmentId"]]
            out.append({"title": a["query"].get("title") or a["query"].get("description") or "Query",
                        "columns": [c["name"] for c in _columns(data)], "rows": _data_array(data)[:EVIDENCE_ROWS]})
    return out


def chat_queries(attachments: list[dict], query_results: dict[str, dict]) -> list[dict]:
    """Every SQL statement Genie ran for an answer, for the Monitoring audit trail."""
    out = []
    for a in attachments:
        q = a.get("query") or {}
        if not q.get("query"):
            continue
        aid = a.get("attachmentId")
        da = (((query_results.get(aid) or {}).get("result") or {}).get("data_array")) if aid else None
        rows = len(da) if isinstance(da, list) else None
        out.append({"title": q.get("title") or q.get("description") or "Query", "sql": q.get("query") or "", "rows": rows})
    return out


# --- Agent mode ----------------------------------------------------------------------------------

def _args(item: dict) -> dict:
    try:
        v = json.loads(item.get("arguments") or "{}")
        return v if isinstance(v, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def parse_markdown_table(md: str) -> dict | None:
    """execute_sql returns its result as "**Title**\\n\\n| a | b |\\n| --- | --- |\\n| 1 | 2 |"."""
    lines = [ln.strip() for ln in (md or "").split("\n")]
    lines = [ln for ln in lines if ln.startswith("|")]
    if len(lines) < 2:
        return None

    # Cell values can contain escaped pipes ("a \\| b"); splitting on them dropped whole rows.
    def cells(line: str) -> list[str]:
        line = re.sub(r"^\|", "", line)
        line = re.sub(r"(?<!\\)\|$", "", line)
        return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line)]

    columns = cells(lines[0])
    rows = [r for r in (cells(ln) for ln in lines[2:]) if len(r) == len(columns)]
    return {"columns": columns, "rows": rows}


def agent_evidence(output: list[dict]) -> list[dict]:
    titles: dict[str, str] = {}
    out = []
    for item in output:
        if item.get("type") == "function_call" and item.get("name") == "execute_sql" and item.get("call_id"):
            titles[item["call_id"]] = _args(item).get("title") or "Query"
        elif item.get("type") == "function_call_output" and item.get("call_id") in titles:
            t = parse_markdown_table(item.get("output") or "")
            if t:
                out.append({"title": titles[item["call_id"]], "columns": t["columns"], "rows": t["rows"][:EVIDENCE_ROWS]})
    return out


def _infer_type(values: list) -> str:
    present = [v for v in values if v not in (None, "", "null")]
    if present and all(re.fullmatch(r"-?\d+(\.\d+)?([eE][-+]?\d+)?", str(v)) for v in present):
        return "DOUBLE"
    if present and all(re.match(r"\d{4}-\d{2}-\d{2}", str(v)) for v in present):
        return "DATE"
    return "STRING"


def agent_queries(output: list[dict]) -> list[dict]:
    """Every execute_sql step with its SQL and the number of rows it returned."""
    calls: dict[str, dict] = {}
    for item in output:
        if item.get("type") == "function_call" and item.get("name") == "execute_sql" and item.get("call_id"):
            a = _args(item)
            calls[item["call_id"]] = {"title": a.get("title") or "Query", "sql": a.get("sql") or "", "rows": None}
        elif item.get("type") == "function_call_output" and item.get("call_id") in calls:
            t = parse_markdown_table(item.get("output") or "")
            calls[item["call_id"]]["rows"] = len(t["rows"]) if t else None
    return list(calls.values())


def agent_message_id(output: list[dict]) -> str | None:
    """Genie's own id for the answer (needed for its feedback API); items carry it in metadata."""
    for item in reversed(output):
        mid = (item.get("metadata") or {}).get("message_id")
        if mid:
            return mid
    return None


def agent_answer(output: list[dict]) -> dict:
    steps: list[dict] = []
    sql_calls: dict[str, dict] = {}
    sql_results: dict[str, dict] = {}
    viz_to_query: dict[str, dict] = {}

    for item in output:
        if item.get("type") == "reasoning":
            t = " ".join((c.get("text") or "") for c in (item.get("content") or [])).strip()
            if t:
                steps.append({"kind": "reasoning", "text": t})
        elif item.get("type") == "function_call" and item.get("call_id"):
            a = _args(item)
            if item.get("name") == "execute_sql":
                sql_calls[item["call_id"]] = {"title": a.get("title") or "Query", "sql": a.get("sql") or ""}
                steps.append({"kind": "sql", "text": a.get("title") or "Running a query", "sql": a.get("sql")})
            elif item.get("name") == "generate_visualization" and a.get("query_attachment_id"):
                viz_to_query[item["call_id"]] = {"title": a.get("title") or "", "queryId": a["query_attachment_id"]}
                steps.append({"kind": "viz", "text": a.get("title") or "Building a chart"})
        elif item.get("type") == "function_call_output" and item.get("call_id") in sql_calls:
            t = parse_markdown_table(item.get("output") or "")
            if t:
                sql_results[item["call_id"]] = t

    def to_chart(cid: str, title: str, query_id: str) -> dict | None:
        res = sql_results.get(query_id)
        if not res:
            return None
        rows, truncated = cap_rows(res["rows"])
        return {"id": cid, "title": title or (sql_calls.get(query_id) or {}).get("title") or "Query result",
                "sql": (sql_calls.get(query_id) or {}).get("sql"),
                "columns": [{"name": n, "type": _infer_type([r[i] for r in rows])} for i, n in enumerate(res["columns"])],
                "rows": rows, "truncated": truncated}

    # The final assistant message interleaves text parts with empty parts whose
    # metadata.viz.attachment_id marks where a chart belongs.
    charts: list[dict] = []
    messages = [o for o in output if o.get("type") == "message" and o.get("role") == "assistant"]
    last = messages[-1] if messages else {}
    parts: list[str] = []
    for c in last.get("content") or []:
        viz_id = ((c.get("metadata") or {}).get("viz") or {}).get("attachment_id")
        if viz_id and viz_id in viz_to_query:
            v = viz_to_query[viz_id]
            chart = to_chart(viz_id, v["title"], v["queryId"])
            if chart:
                charts.append(chart)
                parts.append(f"\n\n[[chart:{viz_id}]]\n\n")
        elif c.get("type") == "output_text" and c.get("text"):
            parts.append(c["text"])
    # Visualizations the agent generated but didn't place inline.
    for viz_id, v in viz_to_query.items():
        if not any(ch["id"] == viz_id for ch in charts):
            chart = to_chart(viz_id, v["title"], v["queryId"])
            if chart:
                charts.append(chart)
    # No visualization at all: still show the data behind the answer.
    if not charts:
        for qid in [k for k, r in sql_results.items() if len(r["rows"]) > 1][-2:]:
            chart = to_chart(qid, "", qid)
            if chart:
                charts.append(chart)
    return {"version": 2, "mode": "agent", "text": strip_citations("".join(parts)).strip(), "charts": charts, "steps": steps}
