"""Asks the Genie space one question in Chat or Agent mode and returns the normalized answer with
its SQL, timings and Genie ids. Used for live questions, pre-warming and evaluations, so all of
them produce exactly the same answer shape.

Chat mode follows AppKit's Genie connector step for step (start or continue the conversation,
poll the message until it completes, emitting each new status, then fetch every query
attachment's result); Agent mode streams the Genie "responses" API. Both run as the app's
service principal.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any, AsyncIterator, Callable

from . import dbx
from .answers import (agent_answer, agent_evidence, agent_message_id, agent_queries, chat_answer, chat_evidence,
                      chat_queries)
from .settings import GENIE_SPACE_ID
from .trace import now_ms

GENIE_TIMEOUT_S = 120   # AppKit's default for a Chat-mode message
POLL_S = 1.0

# Genie Chat-mode statuses, as the stage names shown in Monitoring.
STAGE_NAMES = {
    "SUBMITTED": "Queued",
    "FETCHING_METADATA": "Reading table metadata",
    "FILTERING_CONTEXT": "Selecting relevant context",
    "ASKING_AI": "Writing SQL",
    "PENDING_WAREHOUSE": "Waiting for warehouse",
    "EXECUTING_QUERY": "Running SQL",
    "COMPLETED": "Finishing",
}


def _map_attachments(message: dict) -> list[dict]:
    out = []
    for att in message.get("attachments") or []:
        q = att.get("query")
        out.append({
            "attachmentId": att.get("attachment_id"),
            "query": {"title": q.get("title"), "description": q.get("description"), "query": q.get("query"),
                      "statementId": q.get("statement_id")} if q else None,
            "text": {"content": (att.get("text") or {}).get("content")} if att.get("text") else None,
            "suggestedQuestions": (att.get("suggested_questions") or {}).get("questions"),
        })
    return out


def _classify_error(message: str) -> str:
    if "RESOURCE_DOES_NOT_EXIST" in message:
        return "You don't have access to this Genie Space."
    if "failed to reach COMPLETED state" in message and "FAILED" in message:
        return "You may not have access to the data tables. Please verify your table permissions."
    return message or "Genie request failed"


async def send_message(content: str, conversation_id: str | None = None) -> AsyncIterator[dict]:
    """Chat mode, as events: message_start, status, message_result, query_result, error."""
    space = GENIE_SPACE_ID
    try:
        if not space:
            raise RuntimeError("DATABRICKS_GENIE_SPACE_ID is not configured")
        if conversation_id:
            msg = await dbx.api("POST", f"/api/2.0/genie/spaces/{space}/conversations/{conversation_id}/messages",
                                json_body={"content": content})
            conv, message_id = conversation_id, msg.get("message_id") or msg.get("id") or ""
        else:
            start = await dbx.api("POST", f"/api/2.0/genie/spaces/{space}/start-conversation", json_body={"content": content})
            conv = start.get("conversation_id") or (start.get("conversation") or {}).get("id")
            message_id = start.get("message_id") or (start.get("message") or {}).get("id") or ""
        yield {"type": "message_start", "conversationId": conv, "messageId": message_id, "spaceId": space}
        deadline = now_ms() + GENIE_TIMEOUT_S * 1000
        last_status = ""
        message: dict = {}
        while True:
            message = await dbx.api("GET", f"/api/2.0/genie/spaces/{space}/conversations/{conv}/messages/{message_id}")
            status = message.get("status") or ""
            if status and status != last_status:
                last_status = status
                yield {"type": "status", "status": status}
            if status in ("COMPLETED", "FAILED", "CANCELLED", "QUERY_RESULT_EXPIRED"):
                break
            if now_ms() > deadline:
                raise RuntimeError(f"timed out: message {message_id} failed to reach COMPLETED state after {GENIE_TIMEOUT_S}s")
            await asyncio.sleep(POLL_S)
        attachments = _map_attachments(message)
        yield {"type": "message_result", "message": {
            "messageId": message.get("message_id") or message.get("id") or message_id, "conversationId": conv,
            "spaceId": space, "status": message.get("status") or "COMPLETED", "content": message.get("content"),
            "attachments": attachments, "error": (message.get("error") or {}).get("error")}}
        for att in attachments:
            if not (att.get("query") or {}).get("statementId") or not att.get("attachmentId"):
                continue
            try:
                res = await dbx.api("GET", f"/api/2.0/genie/spaces/{space}/conversations/{conv}/messages/{message_id}"
                                           f"/attachments/{att['attachmentId']}/query-result")
                yield {"type": "query_result", "attachmentId": att["attachmentId"],
                       "statementId": att["query"]["statementId"], "data": res.get("statement_response")}
            except Exception as err:  # noqa: BLE001
                print(f"[genie] failed to fetch query result for attachment {att['attachmentId']}: {err}")
                yield {"type": "error", "error": f"Failed to fetch query result for attachment {att['attachmentId']}"}
    except Exception as err:  # noqa: BLE001
        print(f"[genie] message error (conversation {conversation_id or 'new'}): {err}")
        yield {"type": "error", "error": _classify_error(str(err))}


async def stream_agent_response(agent_id: str, content: str, conversation_id: str | None = None) -> AsyncIterator[dict]:
    """Agent mode: the Genie "responses" API, as parsed server-sent events."""
    payload: dict[str, Any] = {
        "input": [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": content}]}],
        "enable_viz": True,
    }
    if conversation_id:
        payload["conversation_id"] = conversation_id
    async for evt in dbx.stream_sse(f"/api/2.0/genie/agents/{agent_id}/responses", payload):
        yield evt


def _agent_stage_name(step: dict) -> str:
    t = step["text"][:70] + "…" if len(step["text"]) > 70 else step["text"]
    return {"reasoning": "Reasoning", "sql": f"Running SQL: {t}", "viz": f"Building chart: {t}",
            "writing": "Writing the answer"}.get(step["kind"], t or "Working")


def _agent_progress(item: dict) -> dict:
    """A short, human-readable line for each finished Agent Mode step."""
    if item.get("type") == "reasoning":
        text = " ".join((c.get("text") or "") for c in (item.get("content") or [])).strip()
        return {"kind": "reasoning", "text": text or "Thinking…"}
    if item.get("type") == "function_call":
        try:
            args = json.loads(item.get("arguments") or "{}")
        except (json.JSONDecodeError, TypeError):
            args = {}
        if item.get("name") == "execute_sql":
            return {"kind": "sql", "text": args.get("title") or "Running a query"}
        if item.get("name") == "generate_visualization":
            return {"kind": "viz", "text": args.get("title") or "Building a chart"}
        return {"kind": "tool", "text": str(item.get("name") or "Working")}
    if item.get("type") == "message":
        return {"kind": "writing", "text": "Writing the answer"}
    return {"kind": "other", "text": ""}


async def run_genie(mode: str, question: str, conversation_id: str | None = None,
                    on_progress: Callable[[dict], None] = lambda p: None) -> dict:
    """{answer, queries, evidence, conversationId, genieMessageId, timeline, success, errorMessage, latencyMs}"""
    started = now_ms()
    run: dict[str, Any] = {"answer": None, "queries": [], "evidence": [], "conversationId": conversation_id,
                           "genieMessageId": None, "timeline": [], "success": False, "errorMessage": None, "latencyMs": 0}
    lap_start = [started]

    def lap(stage: str) -> None:
        n = now_ms()
        run["timeline"].append({"stage": stage, "ms": n - lap_start[0]})
        lap_start[0] = n

    try:
        if mode == "agent":
            if not GENIE_SPACE_ID:
                raise RuntimeError("DATABRICKS_GENIE_SPACE_ID is not configured")
            async for evt in stream_agent_response(GENIE_SPACE_ID, question, run["conversationId"]):
                d = evt["data"] if isinstance(evt["data"], dict) else {}
                if evt["type"] == "response.output_item.done":
                    step = _agent_progress(d.get("item") or {})
                    on_progress(step)
                    if step["kind"] != "other":
                        lap(_agent_stage_name(step))
                elif evt["type"] == "response.completed" and d.get("response"):
                    resp = d["response"]
                    run["conversationId"] = resp.get("conversation_id") or run["conversationId"]
                    output = resp.get("output") or []
                    run["answer"] = agent_answer(output)
                    run["queries"] = agent_queries(output)
                    run["evidence"] = agent_evidence(output)
                    run["genieMessageId"] = agent_message_id(output)
                    run["success"] = bool(run["answer"]["text"])
                elif evt["type"] in ("response.failed", "error"):
                    run["errorMessage"] = json.dumps(d.get("error") or d or evt["data"])
            lap("Finishing")
        else:
            attachments: list[dict] = []
            query_results: dict[str, dict] = {}
            stage = "Sending the question"
            async for evt in send_message(question, run["conversationId"]):
                if evt["type"] == "message_start":
                    run["conversationId"] = evt["conversationId"]
                    run["genieMessageId"] = evt["messageId"]
                elif evt["type"] == "status":
                    on_progress({"kind": "status", "text": evt["status"]})
                    nxt = STAGE_NAMES.get(evt["status"], evt["status"])
                    if nxt != stage:
                        lap(stage)
                        stage = nxt
                elif evt["type"] == "message_result":
                    lap(stage)
                    stage = "Fetching result rows"
                    attachments = evt["message"].get("attachments") or []
                    run["success"] = evt["message"].get("status") != "FAILED"
                    if evt["message"].get("error"):
                        run["errorMessage"] = evt["message"]["error"]
                elif evt["type"] == "query_result":
                    query_results[evt["attachmentId"]] = evt["data"] or {}
                elif evt["type"] == "error":
                    run["errorMessage"] = evt["error"]
            lap(stage)
            run["answer"] = chat_answer(attachments, query_results)
            run["queries"] = chat_queries(attachments, query_results)
            run["evidence"] = chat_evidence(attachments, query_results)
            if not run["answer"]["text"] and not run["answer"]["charts"]:
                run["success"] = False
    except Exception as err:  # noqa: BLE001
        run["errorMessage"] = str(err)
    run["latencyMs"] = now_ms() - started
    return run
