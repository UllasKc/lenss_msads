"""Conversation memory: what each reader gets of the chat so far, so "tell me more about this" or
"and for the Greece account?" are understood. Always whole question-and-answer pairs, newest first,
within a budget of estimated tokens (contextBudgets in ai_config).
  - The query engine keeps its own conversation per mode. It is sent only the data turns that
    conversation missed (other mode, cache, before a retry), never guide turns: engine_context().
  - The router and the platform guide's model have no memory of their own: they get the whole chat
    when it is small, else the summary plus the newest pairs: history_window().
  - Older turns: a running summary, compacted every N pairs after the answer is sent.

Turn: {q, a, platform, sections, mode, conv, blocked, cached, table, weak}
SessionHistory: {turns, summary, summarizedUpto}
"""
from __future__ import annotations

import math
import re

from . import lakebase
from .ai_config import AI
from .models import chat, for_feature

KEEP_VERBATIM = 2   # pairs always kept word for word after a compaction
_CHART = re.compile(r"\[\[chart:[^\]]+\]\]")


def _table_of(c) -> dict | None:
    """The first chart of an answer as a table: title, column names, rows and its query."""
    if not isinstance(c, dict) or not isinstance(c.get("rows"), list) or not isinstance(c.get("columns"), list):
        return None
    return {"title": str(c.get("title") or ""), "columns": [str(k.get("name")) for k in c["columns"]], "rows": c["rows"], "sql": c.get("sql")}


def weak_answer(text: str, charts: int, completeness: float | None, thumbs_down: bool) -> bool:
    """An answer that fell short: a line or two, a question back, little text with no chart, completeness
    scored below the warning level, or a thumbs-down."""
    t = _CHART.sub("", text).strip()
    thin = len(t) < 140 or (not charts and len(t) < 320) or (bool(re.search(r"\?\s*$", t)) and len(t) < 400)
    warn = (AI["judge"] or {}).get("warnBelow", 0.7)
    return thin or thumbs_down or (completeness is not None and completeness < warn)


async def load_history(session_id: str) -> dict:
    rows = (await lakebase.query(
        """SELECT m.role, m.content, m.mode, (m.attachment_json ? 'platform') AS platform, m.attachment_json->'platform'->'sections' AS sections,
                  m.genie_conversation_id, m.from_cache, COALESCE((m.attachment_json->'guard'->>'blocked')::boolean, false) AS blocked,
                  m.attachment_json->'charts'->0 AS chart, COALESCE(jsonb_array_length(m.attachment_json->'charts'), 0) AS n_charts, m.feedback,
                  (SELECT (u.details->'judge'->'llm'->'metrics'->>'completeness')::numeric FROM chatapp.usage_log u
                    WHERE u.assistant_message_id = m.message_id LIMIT 1) AS completeness
             FROM chatapp.chat_messages m WHERE m.session_id = $1 ORDER BY m.created_at""", [session_id]))["rows"]
    turns: list[dict] = []
    pending = None
    for r in rows:
        if r["role"] == "user":
            pending = {"q": str(r["content"] or ""), "mode": str(r["mode"])}
        elif pending:
            turns.append({
                "q": pending["q"], "a": str(r["content"] or ""), "platform": bool(r["platform"]),
                "sections": [str(s) for s in r["sections"]] if isinstance(r["sections"], list) else [],
                "mode": pending["mode"], "conv": r["genie_conversation_id"],
                "blocked": bool(r["blocked"]), "cached": bool(r["from_cache"]), "table": _table_of(r["chart"]),
                "weak": weak_answer(str(r["content"] or ""), int(r["n_charts"] or 0),
                                    None if r["completeness"] is None else float(r["completeness"]), r["feedback"] == -1),
            })
            pending = None
    summary, upto = None, 0
    try:
        s = (await lakebase.query("SELECT context_summary, context_summary_upto FROM chatapp.chat_sessions WHERE session_id = $1",
                                  [session_id]))["rows"]
        if s:
            summary = s[0]["context_summary"]
            upto = int(s[0]["context_summary_upto"] or 0)
    except Exception:  # noqa: BLE001 -- memory columns not created yet: recent turns only
        pass
    return {"turns": turns, "summary": summary, "summarizedUpto": min(upto, len(turns))}


def _trim(s: str, n: int) -> str:
    t = re.sub(r"\s+", " ", _CHART.sub("", s)).strip()
    return t[:n] + "…" if len(t) > n else t


SUMMARY_PROMPT = """Write the memory of this analytics conversation in at most 80 words, as short factual notes.
Include only what is actually there: the topics asked about, key figures with their units, the accounts,
campaigns, verticals or filters named, and conclusions. Never write that something was "not specified"
or "not mentioned"; just leave it out. No preamble, no headings."""


async def maybe_compact(session_id: str) -> None:
    """Every compact_every pairs, older turns are folded into the session's summary (after the answer is sent)."""
    c = AI["memory"]
    if not c:
        return
    h = await load_history(session_id)
    since_last = len(h["turns"]) - (h["summarizedUpto"] + KEEP_VERBATIM if h["summarizedUpto"] > 0 else 0)
    if since_last < c["compactEvery"]:
        return
    upto = len(h["turns"]) - KEEP_VERBATIM
    fold = h["turns"][h["summarizedUpto"]:upto]
    transcript = (f"Earlier summary: {h['summary']}\n" if h["summary"] else "") + \
        "\n".join(f"Q: {_trim(t['q'], 300)}\nA: {_trim(t['a'], 900)}" for t in fold)
    if c["model"]:
        try:
            r = await for_feature("memory", lambda: chat(c["model"], [
                {"role": "system", "content": SUMMARY_PROMPT}, {"role": "user", "content": transcript[:8000]},
            ], max_tokens=220, timeout_ms=20000))
            summary = r["text"].strip() or _digest(h["summary"], fold)
        except Exception:  # noqa: BLE001
            summary = _digest(h["summary"], fold)
    else:
        summary = _digest(h["summary"], fold)
    try:
        await lakebase.query("UPDATE chatapp.chat_sessions SET context_summary = $2, context_summary_upto = $3 WHERE session_id = $1",
                             [session_id, summary[:1500], upto])
    except Exception as err:  # noqa: BLE001
        print(f"[memory] could not save the summary: {err}")


def _digest(prev: str | None, turns: list[dict]) -> str:
    """No-model summary: each folded question with the first sentence of its answer."""
    first = lambda a: (re.split(r"(?<=[.!?])\s", a) or [""])[0]  # noqa: E731
    parts = [f"{_trim(t['q'], 120)} → {_trim(first(t['a']), 160)}" for t in turns]
    return _trim(f"{prev + ' | ' if prev else ''}{' | '.join(parts)}", 1500)


_VAGUE = re.compile(r"^(tell me more|more|explain|elaborate|go on|continue|what about|and\b|why\b|how so|details?|example|can you|"
                    r"could you|i am asking|i'm asking|what do you mean|meaning)|\b(this|that|it|these|those|previous|above|"
                    r"last (one|answer|question)|you said)\b")


def is_vague_follow_up(question: str) -> bool:
    """A short reference back to the previous answer ("tell me more", "explain that", "what about it?")."""
    t = question.strip().lower()
    return len(t.split()) <= 12 and bool(_VAGUE.search(t))


def estimate_tokens(s: str) -> int:
    """Tokens, estimated (no tokenizer for these models in the app): about 4 characters each."""
    return math.ceil(len(s) / 4)


def _clean(s: str) -> str:
    return re.sub(r"\n{3,}", "\n\n", _CHART.sub("", s)).strip()


def _cut_at_boundary(s: str, max_tokens: int) -> str:
    """Cuts a long text to at most max_tokens at a paragraph (or else sentence) boundary, and says so."""
    if estimate_tokens(s) <= max_tokens:
        return s
    part = s[:max_tokens * 4]
    para = part.rfind("\n\n")
    sentence = max(part.rfind(". "), part.rfind(".\n"))
    at = para if para > len(part) * 0.5 else sentence + 1 if sentence > len(part) * 0.3 else len(part)
    return f"{part[:at].strip()}\n[…the rest of this answer is left out]"


def brief_of(answer: str) -> str:
    """A short summary of an answer: its opening sentence, which states the headline result."""
    t = re.sub(r"\s+", " ", re.sub(r"[#*_>`|]", "", _clean(answer))).strip()
    m = re.match(r"^(.{20,240}?[.!?])(\s|$)", t)
    return m.group(1) if m else (t[:200] + "…" if len(t) > 200 else t)


def _answered_by(t: dict) -> str:
    return "the LensS guide" if t["platform"] else "a deep analysis" if t["mode"] == "agent" else \
        "a saved quick answer" if t.get("cached") else "a quick answer"


def _table_text(t: dict) -> str:
    """The answer's first table as compact text, with the query behind it."""
    tb = t.get("table")
    if not tb or not tb["rows"]:
        return ""
    rows = "\n".join(" | ".join("" if v is None else str(v) for v in r) for r in tb["rows"][:10])
    more = f"\n({len(tb['rows']) - 10} more rows)" if len(tb["rows"]) > 10 else ""
    sql = ("\nQuery behind it: " + re.sub(r"\s+", " ", tb["sql"])[:800]) if tb.get("sql") else ""
    return f"\nTable \"{tb['title']}\" ({' | '.join(tb['columns'])}):\n{rows}{more}{sql}"


def engine_context(turns: list[dict], conv: str | None) -> dict | None:
    """For the query engine: only the data turns its conversation has not seen. None when nothing was missed."""
    b = AI["contextBudgets"]
    missed = [t for t in turns if not t["platform"] and not t.get("blocked") and not (conv and t.get("conv") == conv)]
    if not missed:
        return None

    def pair(t: dict, with_table: bool) -> str:
        return f"Q: {t['q']}\nA ({_answered_by(t)}): {_clean(t['a'])}{_table_text(t) if with_table else ''}"

    full: list[str] = []
    i = len(missed) - 1
    latest = _cut_at_boundary(pair(missed[i], True), b["genieLatestMax"])
    full.insert(0, latest)
    used = estimate_tokens(latest)
    i -= 1
    while i >= 0:
        p = pair(missed[i], False)
        if used + estimate_tokens(p) > b["genie"]:
            break
        full.insert(0, p)
        used += estimate_tokens(p)
        i -= 1
    limit = max(b["genie"], used + 300)
    brief: list[str] = []
    left_out = 0
    while i >= 0:
        q1 = re.sub(r"\s+", " ", missed[i]["q"])
        line = f"- Q: {q1} → A ({_answered_by(missed[i])}, summarised): {brief_of(missed[i]['a'])}"
        if used + estimate_tokens(line) > limit:
            left_out = i + 1
            break
        brief.insert(0, line)
        used += estimate_tokens(line)
        i -= 1
    text = ("Earlier turns of this chat that this conversation has not seen, in order (questions about the LensS app are left out). "
            "Use them only to understand what the new question refers to, and work out every figure from the data.\n"
            + (f"({left_out} older question{'' if left_out == 1 else 's'} left out)\n" if left_out else "")
            + ("Older, with the answers summarised:\n" + "\n".join(brief) + "\n\n" if brief else "")
            + "Most recent, in full:\n" + "\n\n".join(full) + "\n\nNew question: ")
    return {"text": text, "full": len(full), "summarised": len(brief), "leftOut": left_out, "tokens": estimate_tokens(text)}


def history_window(h: dict, budget: int) -> str:
    """For the router and the guide's model: the whole chat when small, else the newest whole pairs within
    budget, the stored summary, and one line each for older turns it doesn't cover."""
    if not h["turns"]:
        return ""
    b = AI["contextBudgets"]
    pair = lambda t: f"User: {t['q']}\nAnswered by: {_answered_by(t)}\nAnswer: {_clean(t['a'])}"  # noqa: E731
    all_pairs = [pair(t) for t in h["turns"]]
    if estimate_tokens("\n\n".join(all_pairs)) <= min(budget, b["sendAllBelow"]):
        return "\n\n".join(all_pairs)
    full: list[str] = []
    i = len(h["turns"]) - 1
    latest = _cut_at_boundary(all_pairs[i], budget)
    full.insert(0, latest)
    used = estimate_tokens(latest)
    i -= 1
    while i >= 0:
        if used + estimate_tokens(all_pairs[i]) > budget:
            break
        full.insert(0, all_pairs[i])
        used += estimate_tokens(all_pairs[i])
        i -= 1
    summary = f"Summary of the earlier conversation: {h['summary']}" if h["summary"] and h["summarizedUpto"] > 0 else ""
    used += estimate_tokens(summary)
    brief: list[str] = []
    stop = h["summarizedUpto"] if summary else 0
    while i >= stop:
        t = h["turns"][i]
        q1 = re.sub(r"\s+", " ", t["q"])
        line = f"- User: {q1} → {_answered_by(t)} (summarised): {brief_of(t['a'])}"
        if used + estimate_tokens(line) > budget + 300:
            break
        brief.insert(0, line)
        used += estimate_tokens(line)
        i -= 1
    return "\n\n".join(x for x in [summary, ("Older turns, answers summarised:\n" + "\n".join(brief)) if brief else "",
                                   "Most recent, in full:\n" + "\n\n".join(full)] if x)
