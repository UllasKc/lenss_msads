"""A chart or table whose query returned no rows is never shown (it renders as column headers over
nothing). In its place the answer gets one line saying what found nothing, written by a small
model from the query (or a plain sentence without one).

- An empty table with the same title as one that has data is just dropped.
- Quick answers describe their single query in the text already, so an empty table there is
  dropped without a note, unless the answer has no text at all.
"""
from __future__ import annotations

import asyncio
import re

from .ai_config import AI
from .models import chat, for_feature

PROMPT = """A database query run to answer a business user's question returned no rows.
In one short sentence for that user, say what found nothing, based on the query's filters
(for example: "No Shopping campaigns in the Greece account lost impression share to rank.").
Plain business words: no SQL, no table or column names, no figures that aren't in the query.
Reply with the sentence only."""


def _fallback(c: dict) -> str:
    return f'No data matched for "{c["title"]}", so that table isn\'t shown.'


async def _reason(question: str, c: dict) -> str:
    model = (AI["followUps"] or {}).get("model") or (AI["guardrails"] or {}).get("model")
    if not model or not c.get("sql"):
        return _fallback(c)
    try:
        r = await for_feature("empty_results", lambda: chat(model, [
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": f"QUESTION: {question[:500]}\nQUERY TITLE: {c['title']}\nQUERY:\n{(c.get('sql') or '')[:2500]}"},
        ], max_tokens=70, timeout_ms=8000))
        line = re.sub(r"\s+", " ", r["text"]).strip()
        line = re.sub(r'^["\'“]|["\'”]$', "", line)
        return line if 10 <= len(line) <= 240 else _fallback(c)
    except Exception:  # noqa: BLE001
        return _fallback(c)


async def drop_empty_charts(question: str, answer: dict) -> dict | None:
    """Removes the answer's empty charts in place; returns how many were removed and explained."""
    empty = [c for c in answer["charts"] if not c["rows"]]
    if not empty:
        return None
    kept = [c for c in answer["charts"] if c["rows"]]
    shown = {c["title"].lower() for c in kept}
    explain: list[dict] = []
    if not (answer["mode"] == "chat" and answer["text"].strip()):
        seen: set[str] = set()
        for c in empty:
            t = c["title"].lower()
            if t in shown or t in seen:
                continue
            seen.add(t)
            explain.append(c)
        explain = explain[:3]
    notes: dict[str, str] = {}
    reasons = await asyncio.gather(*(_reason(question, c) for c in explain))
    for c, note in zip(explain, reasons):
        notes[c["id"]] = note

    text = answer["text"]
    for c in empty:
        note = notes.get(c["id"])
        marker = f"[[chart:{c['id']}]]"
        if marker in text:
            text = text.replace(marker, f"_{note}_" if note else "", 1)
        elif note:
            text = f"{text.rstrip()}\n\n_{note}_"
    answer["text"] = re.sub(r"\n{3,}", "\n\n", text).strip()
    answer["charts"] = kept
    return {"removed": len(empty), "explained": len(notes)}
