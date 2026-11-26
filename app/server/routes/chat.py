"""Chat sessions, the send pipeline (guardrails -> router -> platform guide -> cache -> engine ->
checks), Auto routing, answer traces, feedback and the Monitoring APIs. A port of routes/chat.ts:
same routes, same request and response shapes, same Lakebase tables."""
from __future__ import annotations

import asyncio
import json
import os
import re
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from .. import dbx, lakebase
from ..ai_config import AI, ai_config_summary
from ..answer_cache import (CACHE_ENABLED, attach_judge, cache_key, current_versions, embed_questions, evict, lookup,
                            semantic_lookup, start_prewarm, store)
from ..answers import agent_answer, strip_citations
from ..empty_results import drop_empty_charts
from ..followups import suggest_follow_ups
from ..genie_run import run_genie
from ..guardrails import check_output, input_classifier, input_patterns
from ..judge import judge_answer
from ..memory import engine_context, history_window, is_vague_follow_up, load_history, maybe_compact
from ..models import model_label, with_token_ledger
from ..platform_help import answer_platform
from ..router import DEEPER_NOTE, fixed_route, remember_route, route_message, take_route
from ..settings import AS_OF, AS_OF_LABEL, GENIE_SPACE_ID
from ..suggestions import LIBRARY, MORE_SUGGESTIONS, QUICK_START, STARTERS
from ..titles import GUARDED_TITLES, generate_title, is_guarded_title
from ..trace import Trace, now_ms, sources_from_sql
from .common import current_user_email, json_body, spawn

router = APIRouter()

_BUSY = re.compile(r"RESOURCE_EXHAUSTED|rate_limit|too_many_requests|temporarily at capacity|Self-suppression|\b(429|503)\b|UNAVAILABLE|"
                   r"ECONNRESET|socket hang up", re.I)


def busy(message: str | None) -> bool:
    """The engine is at capacity or hit a transient fault: worth retrying."""
    return bool(message) and bool(_BUSY.search(str(message)))


def strongest_action(events: list[dict]) -> str | None:
    for action, label in (("block", "blocked"), ("redact", "redacted"), ("warn", "warned"), ("flag", "flagged")):
        if any(e["action"] == action for e in events):
            return label
    return None


def cost_of(ledger: dict | None) -> float | None:
    """Estimated USD for a token ledger, when prices are configured for its models."""
    total, priced = 0.0, False
    for e in (ledger or {}).values():
        p = AI["pricing"].get(e["model"])
        if not p:
            continue
        priced = True
        total += (e["input"] * p["input"] + e["output"] * p["output"]) / 1e6
    return total if priced else None


def _age_ms(ts) -> float:
    try:
        return time.time() * 1000 - datetime.fromisoformat(str(ts).replace("Z", "+00:00")).timestamp() * 1000
    except (TypeError, ValueError):
        return float("inf")


def quality_summary(row: dict) -> dict:
    """The trust summary shown under an answer: the judge's verdict (or whether it is still running),
    the data sources behind it and the guardrail checks."""
    d = row.get("details") or {}
    judge = d.get("judge")
    events = [{"stage": e["stage"], "check": e["check"], "action": e["action"]} for e in ((d.get("guardrails") or {}).get("events") or [])]
    blocked = any(e["action"] == "block" for e in events)
    status = ("off" if not AI["judge"] else "done" if judge else "n/a" if blocked or row.get("success") is False
              else "pending" if not row.get("from_cache") and _age_ms(row.get("created_at")) < 180_000 else "not_judged")
    llm = (judge or {}).get("llm") or {}
    numeric = (judge or {}).get("numeric")
    return {
        "status": status,
        "score": judge.get("score") if judge and isinstance(judge.get("score"), (int, float)) else None,
        "metrics": llm.get("metrics"), "reason": llm.get("reason"), "unsupported": llm.get("unsupported") or [],
        "missing": (numeric or {}).get("missing") or [],
        "numbers": {"checked": numeric["checked"], "found": numeric["found"]} if numeric else None,
        "judgeModel": model_label(llm.get("model") or (AI["judge"] or {}).get("model")) or None,
        "reused": bool((judge or {}).get("reused")),
        "warnBelow": (AI["judge"] or {}).get("warnBelow", 0.7),
        "sources": d.get("sources") if d.get("sources") is not None else sources_from_sql([q.get("sql") for q in d.get("queries") or []]),
        "queries": len(d.get("queries") or []),
        "guard": events, "fromCache": bool(row.get("from_cache")),
    }


async def owned_session(sid: str, email: str) -> dict | None:
    rows = (await lakebase.query(
        """SELECT session_id, title, genie_conversation_id, agent_conversation_id FROM chatapp.chat_sessions
            WHERE session_id = $1 AND user_email = $2""", [sid, email]))["rows"]
    return rows[0] if rows else None


async def cross_mode_context(session_id: str, mode: str) -> str:
    """Without conversation memory: the latest turns answered outside this mode's engine conversation."""
    rows = (await lakebase.query(
        """SELECT role, content, mode FROM chatapp.chat_messages
            WHERE session_id = $1
              AND created_at > COALESCE((SELECT MAX(created_at) FROM chatapp.chat_messages
                                          WHERE session_id = $1 AND mode = $2 AND NOT from_cache), 'epoch')
            ORDER BY created_at DESC LIMIT 4""", [session_id, mode]))["rows"]
    if not rows:
        return ""
    turns = "\n".join(f"{'Q' if r['role'] == 'user' else 'A'}: {str(r['content'] or '')[:700]}" for r in reversed(rows))
    return f"Context from earlier in this conversation:\n{turns}\n\nNew question: "


async def recent_context(session_id: str, question: str) -> str:
    """The last few turns of a session (any mode), as context for a retry in a fresh conversation."""
    rows = (await lakebase.query("SELECT role, content FROM chatapp.chat_messages WHERE session_id = $1 ORDER BY created_at DESC LIMIT 5",
                                 [session_id]))["rows"]
    rows = list(reversed(rows))
    turns = [r for i, r in enumerate(rows) if not (i == len(rows) - 1 and r["role"] == "user" and r["content"] == question)]
    if not turns:
        return ""
    lines = "\n".join(f"{'Q' if r['role'] == 'user' else 'A'}: {str(r['content'] or '')[:700]}" for r in turns[-4:])
    return f"Context from earlier in this conversation:\n{lines}\n\nNew question: "


PLATFORM_FOLLOW_UPS = [
    {"section": "command-center", "q": "What does the Command Center show?"},
    {"section": "explorer", "q": "How do I filter and drill down in the Explorer?"},
    {"section": "pipeline", "q": "How are the recommendations and emails made?"},
    {"section": "trust", "q": "How does LensS check that answers are accurate?"},
    {"section": "observability", "q": "What can I see in Observability?"},
]

# --- who is signed in -----------------------------------------------------------------------------

_names: dict[str, str] = {}


def _name_from_email(email: str) -> str:
    parts = [re.sub(r"\d+$", "", p) for p in re.split(r"[._-]+", email.split("@")[0])]
    return " ".join(p[:1].upper() + p[1:] for p in parts if p)


@router.get("/api/me")
async def me(req: Request):
    email = current_user_email(req)
    name = _names.get(email)
    if name is None and "@" in email and not email.endswith("@localhost"):
        try:
            r = await asyncio.wait_for(dbx.api("GET", "/api/2.0/preview/scim/v2/Users", params={
                "filter": f'userName eq "{email.replace(chr(34), "")}"', "attributes": "displayName,name"}), timeout=4)
            u = (r.get("Resources") or [None])[0]
            name = (u.get("displayName") or " ".join(x for x in [(u.get("name") or {}).get("givenName"), (u.get("name") or {}).get("familyName")] if x)) if u else ""
        except Exception as err:  # noqa: BLE001
            print(f"[me] user directory lookup failed: {err}")
        _names[email] = name or ""
    host = (os.environ.get("DATABRICKS_HOST") or "").rstrip("/")
    display = name if name and "@" not in name else _name_from_email(email)
    return {"email": email, "name": display, "workspaceUrl": (host if host.startswith("http") else f"https://{host}") if host else None}


@router.get("/api/chat/suggestions")
async def suggestions():
    return {"starters": STARTERS, "more": MORE_SUGGESTIONS, "quickStart": QUICK_START, "library": LIBRARY}


def start_background_jobs() -> None:
    """Pre-warmed answers are judged too, so cache hits can show their score."""
    def judged(key: str, q: str, run: dict) -> None:
        if not AI["judge"] or not (run.get("answer") or {}).get("text"):
            return

        async def go():
            try:
                verdict = await judge_answer(q, run["answer"]["text"], run["evidence"])
                if verdict:
                    await attach_judge(key, verdict)
            except Exception:  # noqa: BLE001
                pass
        spawn(go())
    start_prewarm(judged)


# --- sessions ------------------------------------------------------------------------------------

@router.get("/api/chat/sessions")
async def list_sessions(req: Request):
    email = current_user_email(req)
    rows = (await lakebase.query(
        """SELECT s.session_id, s.title, s.created_at, s.updated_at,
                  (SELECT COUNT(*)::int FROM chatapp.chat_messages m WHERE m.session_id = s.session_id AND m.role = 'user') AS questions
             FROM chatapp.chat_sessions s
            WHERE s.user_email = $1 AND EXISTS (SELECT 1 FROM chatapp.chat_messages m WHERE m.session_id = s.session_id)
            ORDER BY s.updated_at DESC LIMIT 100""", [email]))["rows"]
    return rows


@router.post("/api/chat/sessions")
async def create_session(req: Request):
    email = current_user_email(req)
    rows = (await lakebase.query(
        "INSERT INTO chatapp.chat_sessions (user_email, title) VALUES ($1, NULL) RETURNING session_id, title, created_at, updated_at",
        [email]))["rows"]
    return JSONResponse(rows[0], status_code=201)


@router.patch("/api/chat/sessions/{sid}")
async def rename_session(sid: str, req: Request):
    email = current_user_email(req)
    body = await json_body(req)
    title = re.sub(r"\s+", " ", str(body.get("title") or "")).strip()[:80]
    if not title:
        return JSONResponse({"error": "title is required"}, status_code=400)
    rows = (await lakebase.query(
        "UPDATE chatapp.chat_sessions SET title = $1 WHERE session_id = $2 AND user_email = $3 RETURNING session_id, title",
        [title, sid, email]))["rows"]
    return rows[0] if rows else JSONResponse({"error": "session not found"}, status_code=404)


@router.delete("/api/chat/sessions/{sid}")
async def delete_session(sid: str, req: Request):
    email = current_user_email(req)
    rows = (await lakebase.query("DELETE FROM chatapp.chat_sessions WHERE session_id = $1 AND user_email = $2 RETURNING session_id",
                                 [sid, email]))["rows"]
    return Response(status_code=204) if rows else JSONResponse({"error": "session not found"}, status_code=404)


@router.get("/api/chat/sessions/{sid}/messages")
async def session_messages(sid: str, req: Request):
    email = current_user_email(req)
    if not await owned_session(sid, email):
        return JSONResponse({"error": "session not found"}, status_code=404)
    rows = (await lakebase.query(
        """SELECT m.message_id, m.role, m.content, m.mode, m.attachment_json, m.feedback, m.feedback_reason, m.from_cache, m.created_at,
                  u.details AS log_details, u.faithfulness, u.success AS log_success, u.created_at AS logged_at
             FROM chatapp.chat_messages m
             LEFT JOIN chatapp.usage_log u ON u.assistant_message_id = m.message_id
            WHERE m.session_id = $1 ORDER BY m.created_at ASC""", [sid]))["rows"]
    for r in rows:
        a = r["attachment_json"]
        # Messages stored before answers were normalized hold Agent Mode's raw output array.
        if isinstance(a, list) and r["mode"] == "agent":
            r["attachment_json"] = a = agent_answer(a)
        if isinstance(a, dict) and isinstance(a.get("text"), str):
            a["text"] = strip_citations(a["text"])
        if isinstance(r["content"], str):
            r["content"] = strip_citations(r["content"])
        if r["role"] == "assistant" and r["log_details"]:
            r["quality"] = quality_summary({"details": r["log_details"], "success": r["log_success"], "created_at": r["logged_at"],
                                            "from_cache": r["from_cache"]})
        for k in ("log_details", "log_success", "logged_at", "faithfulness"):
            r.pop(k, None)
    return rows


# --- routing and sending -------------------------------------------------------------------------

_EMPTY_HISTORY = {"turns": [], "summary": None, "summarizedUpto": 0}


@router.post("/api/chat/route")
async def route(req: Request):
    body = await json_body(req)
    typed = str(body.get("question") or "").strip()[:2000]
    if not typed:
        return JSONResponse({"error": "question is required"}, status_code=400)
    ledger: dict = {}
    email = current_user_email(req)
    selected = body.get("selected") if body.get("selected") in ("chat", "agent") else "auto"
    session = None
    if isinstance(body.get("sessionId"), str):
        try:
            session = await owned_session(body["sessionId"], email)
        except Exception:  # noqa: BLE001
            session = None
    history = _EMPTY_HISTORY
    if session:
        try:
            history = await load_history(session["session_id"])
        except Exception:  # noqa: BLE001
            history = _EMPTY_HISTORY
    # Personal details are masked before the router's model sees the question, as before the engine.
    rt = await with_token_ledger(ledger, lambda: route_message(input_patterns(typed)["text"], selected, history))
    remember_route(email, typed, rt, ledger)
    return {"destination": rt["destination"], "mode": rt["mode"], "intent": rt["intent"], "escalated": rt["escalated"],
            "reason": rt["reason"], "confirm": rt.get("confirm", False), "repeatOf": rt.get("repeatOf"),
            "suggestDeep": rt.get("suggestDeep", False), "method": rt["method"],
            "model": model_label(rt["model"]) if rt.get("model") else None, "ms": rt.get("ms"), "fallback": rt.get("fallback")}


@router.post("/api/chat/sessions/{sid}/messages")
async def send_message(sid: str, req: Request):
    # Every model call made for this question lands in its token ledger (Monitoring's cost view).
    tokens: dict = {}
    body = await json_body(req)
    email = current_user_email(req)
    try:
        return await with_token_ledger(tokens, lambda: _handle_send(sid, body, email, tokens))
    except Exception as err:  # noqa: BLE001
        print(f"[chat] send failed: {err}")
        return JSONResponse({"error": "Could not answer that question"}, status_code=500)


async def _handle_send(sid: str, body: dict, email: str, tokens: dict):
    content = str(body.get("content") or "").strip()
    mode = "agent" if body.get("mode") == "agent" else "chat"
    remembered = take_route(email, content)
    if remembered:
        tokens.update(remembered["tokens"])
    session = await owned_session(sid, email)
    if not session:
        return JSONResponse({"error": "session not found"}, status_code=404)
    if not content:
        return JSONResponse({"error": "content is required"}, status_code=400)
    trace = Trace()
    started_at = trace.t0
    # Input guardrails: the pattern checks decide the text at once (PII masked); the classifier
    # model runs while the session and cache are looked up.
    patterns = input_patterns(content)
    trace.add("Input checks: personal data, profanity, injection", "guardrail", 0, trace.now())
    classifier_start = trace.now()

    async def classify():
        r = await input_classifier({**patterns, "events": list(patterns["events"])})
        if r["modelMs"]:
            trace.add(f"Input classifier ({model_label((AI['guardrails'] or {}).get('model'))})", "model", classifier_start, r["modelMs"])
        return r
    guard_in_task = asyncio.get_running_loop().create_task(classify())

    # Refresh: the user asked for a live answer in place of a cached one.
    refresh_of = body.get("refreshOf") if isinstance(body.get("refreshOf"), str) else None
    if refresh_of:
        removed = (await lakebase.query(
            """DELETE FROM chatapp.chat_messages WHERE message_id = $1 AND session_id = $2 AND role = 'assistant' AND from_cache
               RETURNING cache_key""", [refresh_of, session["session_id"]]))["rows"]
        if not removed:
            guard_in_task.cancel()
            return JSONResponse({"error": "cached answer not found"}, status_code=404)

    # Only standalone questions use the cache: the first question of a chat, a suggested question, or a refresh.
    earlier = (await lakebase.query("SELECT COUNT(*)::int AS n FROM chatapp.chat_messages WHERE session_id = $1",
                                    [session["session_id"]]))["rows"]
    standalone = CACHE_ENABLED and (earlier[0]["n"] == 0 or body.get("standalone") is True or bool(refresh_of))
    versions = None
    if standalone:
        try:
            versions = await current_versions()
        except Exception:  # noqa: BLE001
            versions = None

    # What's stored and sent on is the guarded question: PII never reaches the engine, the cache or the logs.
    question = patterns["text"]
    try:
        history = await load_history(session["session_id"])
    except Exception:  # noqa: BLE001
        history = _EMPTY_HISTORY
    force = body.get("force") if body.get("force") in ("deeper", "data", "guide") else None
    selected = body.get("selected") if body.get("selected") in ("chat", "agent", "auto") else mode
    if refresh_of:
        rt = None
    elif body.get("preset") is True:
        rt = fixed_route(question, "preset", mode, history["turns"])
    elif force:
        rt = fixed_route(question, force, mode, history["turns"])
    elif remembered:
        rt = remembered["route"]
    else:
        label = f"Question router ({model_label(AI['autoMode']['model'])})" if AI["autoMode"]["model"] else "Question router"
        rt = await trace.time(label, "model", lambda: with_token_ledger(tokens, lambda: route_message(question, selected, history)))
    if rt and remembered and rt["method"] == "ai" and rt.get("ms"):
        trace.add(f"Question router ({model_label(rt.get('model'))})", "model", 0, rt["ms"])
    if rt:
        mode = rt["mode"]

    # Questions about LensS itself are answered from the platform guide (the engine only knows the data).
    platform = None
    if rt and rt["destination"] == "platform" and not patterns["blocked"]:
        forced = rt["method"] in ("preset", "button")
        try:
            platform = await trace.time("Platform guide", "model" if (AI["platformHelp"] or {}).get("model") else "cache",
                                        lambda: answer_platform(question, history["turns"], forced,
                                                                history_window(history, AI["contextBudgets"]["guide"])))
        except Exception:  # noqa: BLE001
            platform = None
        if not platform:
            rt = {**rt, "destination": "data", "rules": rt["rules"] + ["the guide said it was a data question"]}
    # More depth or a repeat gets a fresh deep analysis: never the cached answer it is replacing.
    key = cache_key(question, mode, versions) if versions and not patterns["blocked"] and not platform and not (rt and rt["escalated"]) else None
    hit = None
    if key and not refresh_of:
        async def exact():
            try:
                return await lookup(key)
            except Exception:  # noqa: BLE001
                return None
        hit = await trace.time("Answer cache: exact match", "cache", exact)

    question_vector = None
    semantic = None
    if key and versions and not hit and AI["semanticCache"]:
        vecs = await trace.time(f"Question embedding ({model_label(AI['semanticCache']['embeddingModel'])})", "model",
                                lambda: embed_questions([question]))
        question_vector = vecs[0]
        if question_vector and not refresh_of:
            async def similar():
                try:
                    return await semantic_lookup(question, mode, versions, question_vector)
                except Exception:  # noqa: BLE001
                    return None
            semantic = await trace.time("Answer cache: similar questions", "cache", similar)
            hit = (semantic or {}).get("hit")
    exact_hit = bool(hit) and not semantic
    if exact_hit:
        guard_in_task.cancel()
        guard_in = {**patterns, "events": list(patterns["events"])}
    else:
        guard_in = await guard_in_task
    # An off-topic block can't apply to a question about the platform itself (other blocks still do).
    if platform and guard_in["blocked"] and all(e["check"] == "off_topic" for e in guard_in["events"] if e["action"] == "block"):
        guard_in = {**guard_in, "blocked": False, "message": None}
    guard_events = list(guard_in["events"])
    if guard_in["blocked"]:
        hit = None
    pii_removed = any(e["stage"] == "input" and e["check"] == "pii" and e["action"] == "redact" for e in guard_events)

    own_conversation = session["agent_conversation_id" if mode == "agent" else "genie_conversation_id"]
    gap = None if standalone or not AI["memory"] else engine_context(history["turns"], own_conversation)
    mode_word = "deep analysis" if mode == "agent" else "quick answer"
    if standalone or not history["turns"]:
        context_why = "a standalone question"
    elif gap:
        context_why = ((f"no {mode_word} conversation yet in this chat" if not own_conversation
                        else f"data turns answered outside this {mode_word} conversation")
                       + f": {gap['full']} sent in full, {gap['summarised']} summarised"
                       + (f", {gap['leftOut']} left out" if gap["leftOut"] else "") + f" (about {gap['tokens']} tokens)")
    elif own_conversation:
        context_why = "the engine already has every data turn in this chat"
    else:
        context_why = "no earlier data turns in this chat (only questions about the app)"
    if hit or guard_in["blocked"] or platform or standalone:
        preamble = ""
    elif gap:
        preamble = gap["text"]
    elif not AI["memory"]:
        preamble = await cross_mode_context(session["session_id"], mode)
    else:
        preamble = ""
    if not refresh_of:
        await lakebase.query("INSERT INTO chatapp.chat_messages (session_id, user_email, role, content, mode, from_cache) "
                             "VALUES ($1, $2, 'user', $3, $4, $5)", [session["session_id"], email, question, mode, bool(hit)])

    # From here the answer streams: server-sent events through a queue, so work after the stream ends
    # (memory compaction, the judge) carries on in the background.
    queue: asyncio.Queue = asyncio.Queue()

    def send(event: str, data) -> None:
        queue.put_nowait(f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n")

    state = {"mode": mode, "route": rt, "hit": hit, "platform": platform, "guard_in": guard_in, "guard_events": guard_events,
             "pii_removed": pii_removed, "key": key, "versions": versions, "question_vector": question_vector, "semantic": semantic,
             "standalone": standalone, "refresh_of": refresh_of, "history": history, "preamble": preamble, "gap": gap,
             "context_why": context_why, "started_at": started_at}

    async def produce():
        try:
            await _answer(session, email, question, state, trace, tokens, send)
        except Exception as err:  # noqa: BLE001
            print(f"[chat] send failed: {err}")
            send("error", {"error": "Could not answer that question", "busy": busy(str(err))})
        finally:
            queue.put_nowait(None)

    spawn(produce())

    async def stream():
        while True:
            try:
                item = await asyncio.wait_for(queue.get(), timeout=15)
            except asyncio.TimeoutError:
                # A deep analysis can be silent for minutes; proxies may close a silent connection.
                yield ": keep-alive\n\n"
                continue
            if item is None:
                return
            yield item

    return StreamingResponse(stream(), media_type="text/event-stream; charset=utf-8",
                             headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"})


async def _answer(session: dict, email: str, question: str, st: dict, trace: Trace, tokens: dict, send) -> None:
    mode, rt, hit, platform, guard_in = st["mode"], st["route"], st["hit"], st["platform"], st["guard_in"]
    guard_events, key, versions = st["guard_events"], st["key"], st["versions"]
    history, preamble, gap, standalone, refresh_of = st["history"], st["preamble"], st["gap"], st["standalone"], st["refresh_of"]

    # Name the session from its first question while the engine works. A blocked question, or one personal
    # details were removed from, gets a neutral warning title, which the next clean question replaces.
    current_title = session["title"]
    guarded_title = GUARDED_TITLES["blocked"] if guard_in["blocked"] else GUARDED_TITLES["redacted"] if st["pii_removed"] else None
    needs_title = not current_title or (is_guarded_title(current_title) and not guarded_title)

    async def name_session():
        if not needs_title:
            return None
        title = guarded_title or await generate_title(question)
        rows = (await lakebase.query("UPDATE chatapp.chat_sessions SET title = $1 WHERE session_id = $2 AND (title IS NULL OR title = $3) "
                                     "RETURNING title", [title, session["session_id"], current_title]))["rows"]
        return title if rows else None
    title_task = asyncio.get_running_loop().create_task(name_session())

    conv_column = "agent_conversation_id" if mode == "agent" else "genie_conversation_id"
    prior_conversation = session[conv_column]
    answer = None
    success = False
    error_message = None
    genie_conversation_id = genie_message_id = None
    details: dict = {}
    cache_info = None
    live_run = None
    rewritten_used = False
    stored_key = None
    off_topic_only = bool(guard_events) and all(e["check"] == "off_topic" for e in guard_events)
    notices = [guard_in["message"]] if guard_in["message"] and not guard_in["blocked"] and not (platform and off_topic_only) else []

    if guard_in["blocked"]:
        answer = {"version": 2, "mode": mode, "text": guard_in["message"] or "This question was blocked.", "charts": [], "guard": {"blocked": True}}
        error_message = "Blocked by guardrail: " + ", ".join(e["check"] for e in guard_events if e["action"] == "block")
        details = {"queries": []}
    elif platform:
        g = check_output(platform["text"])
        guard_events.extend(g["events"])
        answer = {"version": 2, "mode": mode, "text": g["text"], "charts": [],
                  "platform": {"method": platform["method"], "sections": platform["sections"]},
                  "suggestions": [f["q"] for f in PLATFORM_FOLLOW_UPS if f["section"] not in platform["sections"]][:3]}
        success = True
        details = {"queries": [], "platformHelp": {"method": platform["method"], "sections": platform["sections"],
                                                   "model": platform.get("model"), "ms": platform["ms"]}}
    elif hit:
        answer = {**hit["answer"], "text": strip_citations(hit["answer"]["text"]),
                  "cache": {"generatedAt": hit["createdAt"], "source": hit["source"], **({"similarTo": hit["similarTo"]} if hit.get("similarTo") else {})}}
        success = True
        genie_conversation_id = hit["details"].get("genieConversationId")
        genie_message_id = hit["details"].get("genieMessageId")
        cache_info = {"hit": True, "key": hit["key"], "source": hit["source"], "generatedAt": hit["createdAt"],
                      "match": "semantic" if hit.get("similarTo") else "exact", "similarTo": hit.get("similarTo"),
                      "originalLatencyMs": hit["details"].get("latencyMs"), "originalTimeline": hit["details"].get("timeline") or []}
        details = {"queries": hit["details"].get("queries") or []}
        if hit["details"].get("judge"):
            details["judge"] = {**hit["details"]["judge"], "reused": True}
    else:
        def progress(p):
            send("progress", p)

        async def attempt(m: str, text: str, conv):
            name = "LensS query engine (Agent)" if m == "agent" else "LensS query engine"
            start = trace.now()
            r = await run_genie(m, text, conv, progress)
            trace.add(name if r["success"] else f"{name}: {'busy' if busy(r['errorMessage']) else 'failed'}", "engine", start, r["latencyMs"])
            if r["success"]:
                trace.add_stages(name, start, r["timeline"])
            return r

        used_mode = mode

        async def retry_context() -> str:
            if standalone:
                return ""
            if AI["memory"]:
                return (engine_context(history["turns"], None) or {}).get("text", "")
            return preamble or await recent_context(session["session_id"], question)

        note = DEEPER_NOTE if rt and rt["escalated"] else ""
        refers_to_guide = bool(history["turns"] and history["turns"][-1]["platform"]) and bool(rt) and rt["intent"] != "new_question"
        use_rewrite = refers_to_guide and bool(rt.get("standalone")) and rt.get("standalone") != question
        rewritten = note + (rt["standalone"] if use_rewrite else question)
        rewritten_used = use_rewrite
        run = await attempt(mode, preamble + rewritten, prior_conversation)
        retries: list[str] = []
        for wait in (3, 8):
            if run["success"] or not busy(run["errorMessage"]):
                break
            retries.append(str(run["errorMessage"])[:160])
            progress({"kind": "notice", "text": "The analysis service is busy, retrying…"})
            await asyncio.sleep(wait)
            run = await attempt(mode, (await retry_context()) + rewritten, None)
        if not run["success"] and mode == "agent" and busy(run["errorMessage"]):
            retries.append(str(run["errorMessage"])[:160])
            progress({"kind": "notice", "text": "Deep analysis is busy, getting you a quick answer instead…"})
            used_mode = "chat"
            run = await attempt("chat", (await retry_context()) + rewritten, None)
            if run["success"] and run["answer"]:
                run["answer"]["mode"] = "chat"
                notices.append("Deep analysis was busy, so this is a quick answer. Ask again in a minute for the full step-by-step analysis.")
        live_run = run
        answer = run["answer"]
        success = run["success"]
        error_message = run["errorMessage"]
        genie_conversation_id = run["conversationId"]
        genie_message_id = run["genieMessageId"]
        details = {"timeline": run["timeline"], "queries": run["queries"]}
        if retries:
            details["retries"] = retries
            if used_mode != mode:
                details["fallbackFrom"] = mode
        # Only a conversation that produced an answer is kept for follow-ups; a failed one would poison them.
        if run["success"]:
            col = "agent_conversation_id" if used_mode == "agent" else "genie_conversation_id"
            await lakebase.query(f"UPDATE chatapp.chat_sessions SET {col} = $1, updated_at = now() WHERE session_id = $2",
                                 [genie_conversation_id, session["session_id"]])
        # Empty tables aren't shown; where nothing else explains them, a one-line reason takes their place.
        if answer and run["success"]:
            empty_start = trace.now()
            try:
                dropped = await drop_empty_charts(question, answer)
            except Exception:  # noqa: BLE001
                dropped = None
            if dropped:
                details["emptyResults"] = dropped
                if dropped["explained"]:
                    trace.add("Empty results explained", "model", empty_start, trace.now() - empty_start)
        # A follow-up the engine answers from its own memory runs no query, so it comes back without charts:
        # then the chat's most recent charts are shown again, labelled as such.
        if answer and run["success"] and not answer["charts"] and history["turns"]:
            asks_for_charts = bool(re.search(r"\b(charts?|graphs?|visuali[sz]\w*|plots?|diagrams?|again)\b", question, re.I))
            norm = lambda t: re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", t.lower())).strip()  # noqa: E731
            repeated = any(norm(t["q"]) == norm(question) for t in history["turns"])
            if asks_for_charts or repeated or is_vague_follow_up(question):
                try:
                    rows = (await lakebase.query(
                        """SELECT attachment_json->'charts' AS charts FROM chatapp.chat_messages
                            WHERE session_id = $1 AND role = 'assistant' AND jsonb_array_length(COALESCE(attachment_json->'charts', '[]'::jsonb)) > 0
                            ORDER BY created_at DESC LIMIT 1""", [session["session_id"]]))["rows"]
                except Exception:  # noqa: BLE001
                    rows = []
                prev = (rows[0]["charts"] if rows else None) or []
                if prev:
                    answer["charts"] = prev
                    answer["text"] = re.sub(r"\[\[chart:[^\]]+\]\]", "", answer["text"])
                    notices.append("The charts below are from the earlier answer in this chat.")
                    details["reusedCharts"] = len(prev)
        # Output guardrails before the answer is sent or cached.
        if answer and answer.get("text"):
            out_start = trace.now()
            g = check_output(answer["text"])
            answer["text"] = g["text"]
            guard_events.extend(g["events"])
            if g["notice"]:
                notices.append(g["notice"])
            trace.add("Output checks: personal data, profanity, policy wording", "guardrail", out_start, trace.now() - out_start)
        # Cache it only if the engine saw the question on its own (no earlier turns).
        stored = False
        if key and versions and not prior_conversation and not preamble and run["success"] and used_mode == mode:
            try:
                await store(key, question, mode, versions, run, "live", st["question_vector"])
                stored = True
                stored_key = key
            except Exception:  # noqa: BLE001
                stored = False
        if standalone:
            cache_info = {"hit": False, "refreshed": bool(refresh_of), "stored": stored, "closest": (st["semantic"] or {}).get("best")}
    if answer and notices:
        answer["guard"] = {**(answer.get("guard") or {}), "notices": notices}
    if answer and rt:
        answer["route"] = {"destination": "platform" if platform else "data", "intent": rt["intent"], "reason": rt["reason"],
                           "escalated": rt["escalated"], "method": rt["method"], "asked": rt["standalone"],
                           **({"suggestDeep": True} if rt.get("suggestDeep") else {})}
    latency_ms = now_ms() - st["started_at"]
    if hit:
        details["timeline"] = [{"stage": "Answered from cache", "ms": latency_ms}]
    sources = sources_from_sql([q.get("sql") for q in details.get("queries") or []])

    # Suggested next questions: the engine's own, topped up to three by a small model.
    follow_start = trace.now()
    engine_suggestions = (answer or {}).get("suggestions") or []
    follow_task = None
    if answer and not guard_in["blocked"] and not platform and answer.get("text") and len(engine_suggestions) < 3:
        async def follow():
            q = await suggest_follow_ups(question, answer["text"])
            if AI["followUps"]:
                trace.add(f"Follow-up suggestions ({model_label(AI['followUps']['model'])})", "model", follow_start, trace.now() - follow_start)
            return q
        follow_task = asyncio.get_running_loop().create_task(follow())

    assistant_message_id = None
    if answer and (answer.get("text") or answer.get("charts")):
        send("answer", answer)
        saved = (await lakebase.query(
            """INSERT INTO chatapp.chat_messages
                 (session_id, user_email, role, content, mode, attachment_json, genie_conversation_id, genie_message_id, from_cache, cache_key)
               VALUES ($1, $2, 'assistant', $3, $4, $5, $6, $7, $8, $9) RETURNING message_id""",
            [session["session_id"], email, answer["text"], mode, json.dumps(answer, default=str), genie_conversation_id, genie_message_id,
             bool(hit), (hit or {}).get("key") or key]))["rows"]
        assistant_message_id = saved[0]["message_id"]
        send("saved", {"messageId": assistant_message_id, "feedbackEnabled": bool(genie_conversation_id and genie_message_id)})
        if hit or guard_in["blocked"] or platform:
            await lakebase.query("UPDATE chatapp.chat_sessions SET updated_at = now() WHERE session_id = $1", [session["session_id"]])
        extra: list[str] = []
        if follow_task:
            try:
                extra = await follow_task
            except Exception:  # noqa: BLE001
                extra = []
        seen = {q.lower() for q in engine_suggestions}
        follow_ups = (engine_suggestions + [q for q in extra if q.lower() not in seen])[:3]
        if extra and follow_ups:
            answer["suggestions"] = follow_ups
            send("followups", {"messageId": assistant_message_id, "questions": follow_ups})
            await lakebase.query("UPDATE chatapp.chat_messages SET attachment_json = jsonb_set(attachment_json, '{suggestions}', $2::jsonb) "
                                 "WHERE message_id = $1", [assistant_message_id, json.dumps(follow_ups)])
    else:
        send("error", {"error": error_message or "No answer was returned", "busy": busy(error_message)})

    reused_judge = details.get("judge")

    def log_details() -> dict:
        d = {**details, "charts": len((answer or {}).get("charts") or []), "agentSteps": len(answer["steps"]) if answer and answer.get("steps") is not None else None,
             "answerPreview": ((answer or {}).get("text") or "")[:1500], "contextCarriedOver": bool(preamble),
             "genieConversationId": genie_conversation_id, "genieMessageId": genie_message_id, "cache": cache_info,
             "trace": trace.to_json(), "tokens": tokens, "sources": sources, "followUps": len((answer or {}).get("suggestions") or [])}
        if live_run:
            d["context"] = {"sent": bool(preamble), "rewritten": rewritten_used, "why": st["context_why"],
                            **({"full": gap["full"], "summarised": gap["summarised"], "leftOut": gap["leftOut"], "tokens": gap["tokens"]} if gap else {})}
        if preamble and AI["memory"]:
            d["memory"] = {"turns": len(history["turns"]), "summarized": history["summarizedUpto"] if history["summary"] else 0, "chars": len(preamble)}
        if rt:
            d["router"] = {"destination": "platform" if platform else rt["destination"], "mode": rt["mode"], "intent": rt["intent"],
                           "escalated": rt["escalated"], "method": rt["method"], "selected": rt["selected"], "model": rt.get("model"),
                           "ms": rt.get("ms"), "confidence": rt["confidence"], "suggestDeep": rt.get("suggestDeep", False),
                           "reason": rt["reason"], "rules": rt["rules"], "fallback": rt.get("fallback"),
                           **({"standalone": rt["standalone"]} if rt["standalone"] != question else {})}
        if guard_events:
            d["guardrails"] = {"events": guard_events, "classifierMs": guard_in["modelMs"]}
        return d

    logged = (await lakebase.query(
        """INSERT INTO chatapp.usage_log
             (session_id, user_email, mode, question, success, latency_ms, error_message, assistant_message_id, details,
              from_cache, guard_action, faithfulness)
           VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12) RETURNING event_id""",
        [session["session_id"], email, mode, question, success, latency_ms, error_message, assistant_message_id,
         json.dumps(log_details(), default=str), bool(hit), strongest_action(guard_events),
         (reused_judge or {}).get("score") if isinstance((reused_judge or {}).get("score"), (int, float)) else None]))["rows"]
    event_id = logged[0]["event_id"] if logged else None

    try:
        title = await title_task
    except Exception:  # noqa: BLE001
        title = None
    if title:
        send("session_title", {"sessionId": session["session_id"], "title": title})
    send("done", {"success": success, "latencyMs": latency_ms, "fromCache": bool(hit), "blocked": guard_in["blocked"],
                  "judging": bool(live_run and live_run["success"] and (answer or {}).get("text") and AI["judge"])})

    # Conversation memory: every N question-and-answer pairs, older turns fold into the session summary.
    if assistant_message_id:
        async def compact():
            try:
                await maybe_compact(session["session_id"])
                if tokens.get("memory") and event_id:
                    await lakebase.query("UPDATE chatapp.usage_log SET details = jsonb_set(details, '{tokens}', $2::jsonb) WHERE event_id = $1",
                                         [event_id, json.dumps(tokens)])
            except Exception as err:  # noqa: BLE001
                print(f"[memory] compaction failed: {err}")
        spawn(compact())

    # Answer-quality judge: after the user has the answer, so it never adds to their wait.
    if live_run and live_run["success"] and (answer or {}).get("text"):
        judge_start = trace.now()

        async def judge():
            try:
                verdict = await judge_answer(question, answer["text"], live_run["evidence"])
                if not verdict:
                    return
                trace.add(f"Answer quality judge ({model_label((AI['judge'] or {}).get('model')) or 'numbers check'})", "model",
                          judge_start, trace.now() - judge_start)
                if event_id:
                    await lakebase.query("UPDATE chatapp.usage_log SET faithfulness = $2, details = $3::jsonb WHERE event_id = $1",
                                         [event_id, verdict["score"], json.dumps({**log_details(), "judge": verdict}, default=str)])
                if stored_key:
                    await attach_judge(stored_key, verdict)
            except Exception as err:  # noqa: BLE001
                print(f"[judge] failed: {err}")
        spawn(judge())


# --- how an answer was made -------------------------------------------------------------------------

@router.get("/api/chat/messages/{mid}/trace")
async def message_trace(mid: str, req: Request):
    email = current_user_email(req)
    rows = (await lakebase.query(
        """SELECT u.details, u.faithfulness, u.success, u.created_at, u.from_cache, u.latency_ms, u.mode, u.question
             FROM chatapp.chat_messages m JOIN chatapp.usage_log u ON u.assistant_message_id = m.message_id
            WHERE m.message_id = $1 AND m.user_email = $2""", [mid, email]))["rows"]
    if not rows:
        own = (await lakebase.query("SELECT 1 FROM chatapp.chat_messages WHERE message_id = $1 AND user_email = $2", [mid, email]))["rows"]
        if own:
            return {"pending": True, "quality": {"status": "pending", "guard": [], "sources": [], "warnBelow": (AI["judge"] or {}).get("warnBelow", 0.7)}}
        return JSONResponse({"error": "answer not found"}, status_code=404)
    r = rows[0]
    d = r["details"] or {}
    ledger = d.get("tokens") or {}
    return {
        "question": r["question"], "mode": r["mode"], "latencyMs": r["latency_ms"], "quality": quality_summary(r),
        "trace": d.get("trace"), "timeline": d.get("timeline") or [],
        "queries": [{"title": q.get("title"), "sql": q.get("sql"), "rows": q.get("rows")} for q in d.get("queries") or []],
        "cache": d.get("cache"), "guard": (d.get("guardrails") or {}).get("events") or [],
        "tokens": [{"feature": f, "model": model_label(e.get("model")), "calls": e.get("calls"), "input": e.get("input"), "output": e.get("output")}
                   for f, e in ledger.items()],
        "cost": cost_of(ledger),
    }


FEEDBACK_REASONS = ["wrong_numbers", "wrong_data", "not_answered", "unclear", "other"]


@router.post("/api/chat/messages/{mid}/feedback")
async def feedback(mid: str, req: Request):
    email = current_user_email(req)
    body = await json_body(req)
    raw = body.get("rating")
    value = 1 if raw == "up" else -1 if raw == "down" else None
    reason = str(body.get("reason")) if value == -1 and str(body.get("reason")) in FEEDBACK_REASONS else None
    comment = (str(body.get("comment") or "").strip()[:500] or None) if value == -1 else None
    rows = (await lakebase.query(
        """UPDATE chatapp.chat_messages SET feedback = $1, feedback_at = now(), feedback_reason = $4, feedback_comment = $5
            WHERE message_id = $2 AND user_email = $3 AND role = 'assistant'
            RETURNING genie_conversation_id, genie_message_id, cache_key""", [value, mid, email, reason, comment]))["rows"]
    if not rows:
        return JSONResponse({"error": "answer not found"}, status_code=404)
    # A thumbs-down removes the answer from the cache, so the next person gets a fresh one.
    if value == -1 and rows[0]["cache_key"]:
        try:
            await evict(rows[0]["cache_key"])
        except Exception:  # noqa: BLE001
            pass
    await lakebase.query(
        """UPDATE chatapp.usage_log
              SET feedback = $1, feedback_reason = $3, feedback_comment = $4,
                  review_status = CASE WHEN $1::smallint = -1 THEN COALESCE(NULLIF(review_status, 'dismissed'), 'open')
                                       WHEN review_status = 'open' THEN NULL ELSE review_status END
            WHERE assistant_message_id = $2""", [value, mid, reason, comment])
    conv, msg = rows[0]["genie_conversation_id"], rows[0]["genie_message_id"]
    if GENIE_SPACE_ID and conv and msg:
        # Forwarded to the query engine's feedback API in the background, so the user never waits on it.
        async def forward():
            try:
                await dbx.api("POST", f"/api/2.0/genie/spaces/{GENIE_SPACE_ID}/conversations/{conv}/messages/{msg}/feedback",
                              json_body={"rating": "POSITIVE" if value == 1 else "NEGATIVE" if value == -1 else "NONE"})
            except Exception as err:  # noqa: BLE001
                print(f"Engine feedback not delivered: {err}")
        spawn(forward())
    return {"rating": raw}


# --- monitoring / observability ------------------------------------------------------------------------

async def _safe(sql: str, values=None) -> list[dict]:
    try:
        return (await lakebase.query(sql, values))["rows"]
    except Exception as err:  # noqa: BLE001
        print(f"[insights] {err}")
        return []


@router.get("/api/admin/usage")
async def admin_usage():
    warn = (AI["judge"] or {}).get("warnBelow", 0.7)
    totals, by_user, by_mode, recent = await asyncio.gather(
        lakebase.query(
            """SELECT COUNT(*)::int AS total_questions,
                      COUNT(*) FILTER (WHERE success)::int AS successful,
                      COUNT(*) FILTER (WHERE guard_action = 'blocked')::int AS blocked,
                      COUNT(*) FILTER (WHERE faithfulness IS NOT NULL)::int AS judged,
                      ROUND(AVG(faithfulness)::numeric, 3) AS avg_faithfulness,
                      COUNT(*) FILTER (WHERE faithfulness < $1)::int AS low_faithfulness,
                      ROUND(AVG((details->'judge'->'llm'->'metrics'->>'relevance')::numeric), 3) AS avg_relevance,
                      ROUND(AVG((details->'judge'->'llm'->'metrics'->>'completeness')::numeric), 3) AS avg_completeness,
                      ROUND(AVG((details->'judge'->'llm'->'metrics'->>'safety')::numeric), 3) AS avg_safety,
                      COALESCE(SUM((details->'cache'->>'originalLatencyMs')::numeric) FILTER (WHERE from_cache), 0)::bigint AS engine_ms_saved,
                      COUNT(*) FILTER (WHERE details->'cache'->>'match' = 'semantic')::int AS semantic_hits,
                      ROUND(AVG(latency_ms)) AS avg_latency_ms,
                      COUNT(*) FILTER (WHERE feedback = 1)::int AS helpful,
                      COUNT(*) FILTER (WHERE feedback = -1)::int AS not_helpful,
                      COUNT(*) FILTER (WHERE from_cache)::int AS cache_hits,
                      ROUND(AVG(latency_ms) FILTER (WHERE from_cache)) AS avg_cache_latency_ms,
                      ROUND(AVG(latency_ms) FILTER (WHERE NOT from_cache)) AS avg_live_latency_ms
                 FROM chatapp.usage_log""", [warn]),
        lakebase.query(
            """SELECT u.user_email, COUNT(*)::int AS questions, COUNT(*) FILTER (WHERE u.success)::int AS successful,
                      ROUND(AVG(u.latency_ms)) AS avg_latency_ms, COUNT(DISTINCT u.session_id)::int AS sessions, MAX(u.created_at) AS last_active
                 FROM chatapp.usage_log u GROUP BY u.user_email ORDER BY questions DESC LIMIT 50"""),
        lakebase.query(
            """SELECT mode, COUNT(*)::int AS questions, COUNT(*) FILTER (WHERE success)::int AS successful,
                      COUNT(*) FILTER (WHERE from_cache)::int AS cache_hits, ROUND(AVG(latency_ms) FILTER (WHERE NOT from_cache)) AS avg_latency_ms
                 FROM chatapp.usage_log GROUP BY mode"""),
        lakebase.query(
            """SELECT u.event_id, u.assistant_message_id, u.session_id, s.title AS session_title, u.user_email, u.mode, u.question, u.success,
                      u.latency_ms, u.error_message, u.feedback, u.feedback_reason, u.feedback_comment, u.details, u.from_cache, u.guard_action,
                      u.faithfulness, u.created_at
                 FROM chatapp.usage_log u LEFT JOIN chatapp.chat_sessions s ON s.session_id = u.session_id
                ORDER BY u.created_at DESC LIMIT 100"""),
    )
    try:
        entries, versions, prewarm = await asyncio.gather(
            lakebase.query(
                """SELECT question, mode, source, hits, created_at, expires_at, last_hit_at FROM chatapp.answer_cache c
                    WHERE (c.data_version, c.genie_version) = ((SELECT version FROM chatapp.cache_versions WHERE name = 'data'),
                                                               (SELECT version FROM chatapp.cache_versions WHERE name = 'genie'))
                      AND (expires_at IS NULL OR expires_at > now())
                    ORDER BY hits DESC, created_at DESC LIMIT 50"""),
            lakebase.query("SELECT name, version, updated_at FROM chatapp.cache_versions ORDER BY name"),
            lakebase.query("SELECT versions_key, status, answered, started_at, finished_at FROM chatapp.prewarm_runs ORDER BY started_at DESC LIMIT 1"))
        cache = {"enabled": CACHE_ENABLED, "entries": entries["rows"], "versions": versions["rows"],
                 "lastPrewarm": prewarm["rows"][0] if prewarm["rows"] else None}
    except Exception:  # noqa: BLE001
        cache = None
    try:
        counts, events = await asyncio.gather(
            lakebase.query("""SELECT e->>'stage' AS stage, e->>'check' AS check_name, e->>'action' AS action, COUNT(*)::int AS n
                                FROM chatapp.usage_log, jsonb_array_elements(details->'guardrails'->'events') e
                               GROUP BY 1, 2, 3 ORDER BY n DESC"""),
            lakebase.query("""SELECT u.created_at, u.user_email, u.mode, u.question, u.guard_action, details->'guardrails'->'events' AS events
                                FROM chatapp.usage_log u WHERE u.guard_action IS NOT NULL ORDER BY u.created_at DESC LIMIT 50"""))
        ai = {"config": ai_config_summary(), "guardCounts": counts["rows"], "guardEvents": events["rows"]}
    except Exception:  # noqa: BLE001
        ai = {"config": ai_config_summary(), "guardCounts": [], "guardEvents": []}
    recent_rows = recent["rows"]
    for r in recent_rows:
        d = r.get("details")
        if isinstance(d, dict) and isinstance(d.get("answerPreview"), str):
            d["answerPreview"] = strip_citations(d["answerPreview"])
    return {"totals": totals["rows"][0], "byUser": by_user["rows"], "byMode": by_mode["rows"], "recent": recent_rows,
            "cache": cache, "ai": ai, "asOf": AS_OF, "asOfLabel": AS_OF_LABEL, "cost": await _cost_view(), "feedbackQueue": await _feedback_queue()}


@router.get("/api/admin/insights")
async def admin_insights(days: str = "30"):
    try:
        d = int(float(days))
    except ValueError:
        d = 0
    d = max(0, min(365, d))
    since = f"created_at >= now() - interval '{d} days'" if d else "TRUE"
    warn = (AI["judge"] or {}).get("warnBelow", 0.7)
    daily, latency, top_questions, reasons, people, summary, hourly = await asyncio.gather(
        _safe(f"""SELECT to_char(date_trunc('day', created_at), 'YYYY-MM-DD') AS day,
                        COUNT(*) FILTER (WHERE mode = 'chat')::int AS quick, COUNT(*) FILTER (WHERE mode = 'agent')::int AS deep,
                        COUNT(*) FILTER (WHERE NOT success AND guard_action IS DISTINCT FROM 'blocked')::int AS failed,
                        COUNT(*) FILTER (WHERE guard_action = 'blocked')::int AS blocked,
                        ROUND(AVG(latency_ms) FILTER (WHERE NOT from_cache AND mode = 'chat')) AS quick_ms,
                        ROUND(AVG(latency_ms) FILTER (WHERE NOT from_cache AND mode = 'agent')) AS deep_ms,
                        ROUND(AVG(faithfulness)::numeric, 3) AS faithfulness,
                        ROUND(AVG(CASE WHEN from_cache THEN 1.0 ELSE 0 END), 3) AS cache_rate
                   FROM chatapp.usage_log WHERE {since} GROUP BY 1 ORDER BY 1"""),
        _safe(f"""SELECT mode, COUNT(*)::int AS n, percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS p50,
                        percentile_cont(0.9) WITHIN GROUP (ORDER BY latency_ms) AS p90, percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95
                   FROM chatapp.usage_log WHERE {since} AND success AND NOT from_cache GROUP BY mode"""),
        _safe(f"""SELECT MIN(question) AS question, COUNT(*)::int AS times, COUNT(DISTINCT user_email)::int AS people,
                        ROUND(AVG(faithfulness)::numeric, 3) AS faithfulness, COUNT(*) FILTER (WHERE from_cache)::int AS from_cache
                   FROM chatapp.usage_log WHERE {since} AND COALESCE(guard_action, '') <> 'blocked'
                  GROUP BY lower(regexp_replace(trim(question), '[[:punct:][:space:]]+', ' ', 'g'))
                  ORDER BY times DESC, MAX(created_at) DESC LIMIT 8"""),
        _safe(f"""SELECT COALESCE(feedback_reason, 'none') AS reason, COUNT(*)::int AS n
                   FROM chatapp.usage_log WHERE {since} AND feedback = -1 GROUP BY 1 ORDER BY n DESC"""),
        _safe(f"""SELECT COUNT(DISTINCT user_email)::int AS users, COUNT(DISTINCT session_id)::int AS sessions,
                        COUNT(DISTINCT user_email) FILTER (WHERE created_at >= now() - interval '1 day')::int AS active_today
                   FROM chatapp.usage_log WHERE {since}"""),
        _safe(f"""SELECT COUNT(*)::int AS questions,
                        ROUND(AVG(CASE WHEN success OR guard_action = 'blocked' THEN 1.0 ELSE 0 END), 3) AS success_rate,
                        ROUND(AVG(faithfulness)::numeric, 3) AS faithfulness,
                        ROUND(AVG(CASE WHEN from_cache THEN 1.0 ELSE 0 END), 3) AS cache_rate,
                        COUNT(*) FILTER (WHERE feedback = 1)::int AS up, COUNT(*) FILTER (WHERE feedback = -1)::int AS down,
                        COUNT(*) FILTER (WHERE guard_action IS NOT NULL)::int AS guarded
                   FROM chatapp.usage_log WHERE {since}"""),
        _safe(f"SELECT EXTRACT(HOUR FROM created_at)::int AS hour, COUNT(*)::int AS n FROM chatapp.usage_log WHERE {since} GROUP BY 1 ORDER BY 1"),
    )
    recon, pii, stages, low_conf, traces = await asyncio.gather(
        _safe(f"""SELECT COALESCE(SUM((details->'judge'->'numeric'->>'checked')::int), 0)::int AS checked,
                        COALESCE(SUM((details->'judge'->'numeric'->>'found')::int), 0)::int AS found,
                        COUNT(*) FILTER (WHERE details->'judge'->'llm' IS NOT NULL)::int AS llm_judged,
                        COALESCE(SUM(jsonb_array_length(COALESCE(details->'judge'->'llm'->'unsupported', '[]'::jsonb))), 0)::int AS unsupported
                   FROM chatapp.usage_log WHERE {since} AND details ? 'judge'"""),
        _safe(f"""SELECT e->>'stage' AS stage, e->>'action' AS action, COUNT(*)::int AS n
                   FROM chatapp.usage_log, jsonb_array_elements(details->'guardrails'->'events') e
                  WHERE {since} AND e->>'check' = 'pii' GROUP BY 1, 2"""),
        _safe(f"""SELECT st->>'stage' AS stage, mode, ROUND(AVG((st->>'ms')::numeric)) AS avg_ms, COUNT(*)::int AS n
                   FROM chatapp.usage_log, jsonb_array_elements(details->'timeline') st
                  WHERE {since} AND NOT from_cache AND success GROUP BY 1, 2 HAVING COUNT(*) >= 2 ORDER BY avg_ms DESC LIMIT 16"""),
        _safe(f"""SELECT event_id, created_at, user_email, mode, question, faithfulness,
                        details->'judge'->'llm'->'unsupported' AS unsupported, details->'judge'->'numeric'->'missing' AS missing
                   FROM chatapp.usage_log WHERE {since} AND faithfulness < {float(warn)} ORDER BY created_at DESC LIMIT 10"""),
        _safe("SELECT COUNT(*)::int AS total, MAX(created_at) AS latest FROM chatapp.usage_log"),
    )
    routing, routing_rules = await asyncio.gather(
        _safe(f"""SELECT details->'router'->>'destination' AS destination, details->'router'->>'mode' AS mode,
                        details->'router'->>'method' AS method, COALESCE((details->'router'->>'escalated')::boolean, false) AS escalated,
                        COUNT(*)::int AS n
                   FROM chatapp.usage_log WHERE {since} AND details ? 'router' GROUP BY 1, 2, 3, 4"""),
        _safe(f"""SELECT r AS rule, COUNT(*)::int AS n
                   FROM chatapp.usage_log, jsonb_array_elements_text(COALESCE(details->'router'->'rules', '[]'::jsonb)) r
                  WHERE {since} GROUP BY 1 ORDER BY n DESC LIMIT 8"""),
    )
    s = summary[0] if summary else {}
    issues = []
    if s.get("questions") and float(s.get("success_rate") or 0) < 0.9:
        issues.append(f"only {round(float(s['success_rate']) * 100)}% of questions answered")
    if s.get("faithfulness") is not None and float(s["faithfulness"]) < warn + 0.1:
        issues.append(f"answer quality {round(float(s['faithfulness']) * 100)}%")
    if float(s.get("down") or 0) > float(s.get("up") or 0) and float(s.get("down") or 0) >= 3:
        issues.append("more 👎 than 👍")
    return {"days": d, "daily": daily, "latency": latency, "topQuestions": top_questions, "reasons": reasons,
            "people": people[0] if people else {}, "summary": s, "hourly": hourly,
            "reconciliation": recon[0] if recon else {}, "pii": pii, "stages": stages,
            "lowConfidence": [{**r, "question": str(r.get("question") or "")[:300]} for r in low_conf],
            "traces": traces[0] if traces else {}, "routing": routing, "routingRules": routing_rules,
            "health": {"status": "idle" if not s.get("questions") else "attention" if issues else "healthy", "issues": issues}}


async def _cost_view() -> dict:
    """Tokens by feature and model (questions and eval runs), with an estimated cost when prices are set."""
    by_feature = await _safe(
        """SELECT f.key AS feature, f.value->>'model' AS model, SUM((f.value->>'calls')::int)::int AS calls,
                  SUM((f.value->>'input')::bigint)::bigint AS input, SUM((f.value->>'output')::bigint)::bigint AS output,
                  COUNT(DISTINCT u.event_id)::int AS questions
             FROM chatapp.usage_log u, jsonb_each(u.details->'tokens') f GROUP BY 1, 2 ORDER BY input DESC""")
    evals = await _safe(
        """SELECT f.key AS feature, f.value->>'model' AS model, SUM((f.value->>'calls')::int)::int AS calls,
                  SUM((f.value->>'input')::bigint)::bigint AS input, SUM((f.value->>'output')::bigint)::bigint AS output
             FROM chatapp.eval_runs r, jsonb_each(r.summary->'tokens') f GROUP BY 1, 2""")

    def shape(r: dict, source: str) -> dict:
        entry = {"model": str(r["model"]), "calls": int(r["calls"] or 0), "input": int(r["input"] or 0), "output": int(r["output"] or 0)}
        return {"source": source, "feature": r["feature"], "modelLabel": model_label(entry["model"]), **entry,
                "questions": r.get("questions"), "cost": cost_of({"x": entry})}
    return {"priced": len(AI["pricing"]) > 0, "rows": [shape(r, "questions") for r in by_feature] + [shape(r, "evals") for r in evals]}


async def _feedback_queue() -> list[dict]:
    rows = await _safe(
        """SELECT event_id, created_at, user_email, mode, question, feedback_reason, feedback_comment,
                  COALESCE(review_status, 'open') AS review_status, reviewed_by, reviewed_at, faithfulness,
                  details->>'answerPreview' AS answer_preview
             FROM chatapp.usage_log WHERE feedback = -1
            ORDER BY (COALESCE(review_status, 'open') = 'open') DESC, created_at DESC LIMIT 100""")
    return [{**r, "answer_preview": strip_citations(str(r.get("answer_preview") or ""))[:600]} for r in rows]


@router.patch("/api/admin/feedback/{event_id}")
async def review_feedback(event_id: str, req: Request):
    email = current_user_email(req)
    body = await json_body(req)
    status = str(body.get("status") or "")
    if status not in ("open", "fixed", "dismissed", "added_to_evals"):
        return JSONResponse({"error": "status must be open, fixed, dismissed or added_to_evals"}, status_code=400)
    rows = (await lakebase.query(
        """UPDATE chatapp.usage_log SET review_status = $2, reviewed_by = $3, reviewed_at = now()
            WHERE event_id = $1 AND feedback = -1 RETURNING question, mode, feedback_reason, feedback_comment""",
        [event_id, status, email]))["rows"]
    if not rows:
        return JSONResponse({"error": "feedback not found"}, status_code=404)
    if status == "added_to_evals":
        r = rows[0]
        note = ": ".join(x for x in [r["feedback_reason"], r["feedback_comment"]] if x)
        await lakebase.query(
            """INSERT INTO chatapp.eval_cases (category, question, mode, source, notes) VALUES ('accuracy', $1, $2, 'feedback', $3)
               ON CONFLICT (category, question) DO UPDATE SET enabled = true, notes = EXCLUDED.notes""",
            [r["question"], r["mode"], f"From a thumbs-down ({note})" if note else "From a thumbs-down"])
    return {"status": status}
