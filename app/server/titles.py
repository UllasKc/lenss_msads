"""Chat session names: a 3-6 word title for the first question (optional model), or the question tidied."""
from __future__ import annotations

import os
import re

from .models import chat, for_feature

TITLE_ENDPOINT = os.environ.get("LENSS_TITLE_ENDPOINT", "")

# Neutral names for sessions whose first question a guardrail blocked or had personal details removed from.
GUARDED_TITLES = {"blocked": "⚠ Blocked question", "redacted": "⚠ Personal details removed"}


def is_guarded_title(t: str | None) -> bool:
    return bool(t and t.startswith("⚠"))


def fallback_title(question: str) -> str:
    """Deterministic fallback: the question itself, tidied and shortened."""
    q = re.sub(r"[?.!]+$", "", re.sub(r"\s+", " ", question).strip())
    short = re.sub(r"\s+\S*$", "", q[:48]) + "…" if len(q) > 48 else q
    return (short[:1].upper() + short[1:]) or "New conversation"


async def generate_title(question: str) -> str:
    """Never throws."""
    if not TITLE_ENDPOINT:
        return fallback_title(question)
    try:
        r = await for_feature("title", lambda: chat(TITLE_ENDPOINT, [
            {"role": "system", "content": "You name chat sessions for a paid-search advertising analytics assistant. Reply with a "
                                          "3 to 6 word title in Title Case that summarises the user's question, in the language of "
                                          "the question. No quotes, no trailing punctuation, nothing else."},
            {"role": "user", "content": question[:500]},
        ], max_tokens=20, timeout_ms=8000))
        text = re.sub(r"^[\"'*#\s]+|[\"'*.\s]+$", "", r["text"].split("\n")[0]).strip()
        return text if text and len(text) <= 60 else fallback_title(question)
    except Exception as err:  # noqa: BLE001
        print(f"Session title generation failed, using fallback: {err}")
        return fallback_title(question)
