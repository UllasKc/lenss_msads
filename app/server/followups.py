"""Three suggested next questions after an answer, from a small model, used when the query engine
didn't suggest any itself (Agent mode never does). Each suggestion goes through the same input
pattern checks as a typed question, so nothing that would be blocked is ever offered."""
from __future__ import annotations

import re

from .ai_config import AI
from .guardrails import input_patterns
from .models import chat, for_feature, parse_json_object

_CHART = re.compile(r"\[\[chart:[^\]]+\]\]")

PROMPT = """You suggest follow-up questions for a paid-search advertising analytics assistant used by an ad seller's
account team. The data covers three pilot advertiser accounts (Insurance in Germany, Retail in Greece, Travel in the UK)
and their campaigns for Q3 2026: spend, budget, impressions, impression share and what is lost to budget or ad rank,
clicks, CTR, CPC, conversions, revenue, ROAS, quality scores, keywords, search terms, negative-keyword conflicts, ad
strength, auction insights against competitors, the recommendations drafted for each account, and market research facts
(vertical benchmarks, search demand, competitor spend, media mix). Suggest 3 short follow-up questions (under 90
characters each) that dig deeper into the answer below and that this data can answer. Never suggest forecasts,
probabilities, or anything about individual people. Write them in the same language as the user's question.
Reply with JSON only: {"questions": ["...", "...", "..."]}"""


async def suggest_follow_ups(question: str, answer_text: str) -> list[str]:
    cfg = AI["followUps"]
    if not cfg or not answer_text:
        return []
    try:
        r = await for_feature("follow_ups", lambda: chat(cfg["model"], [
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": f"QUESTION:\n{question[:600]}\n\nANSWER:\n{_CHART.sub('', answer_text)[:2500]}"},
        ], max_tokens=200, timeout_ms=8000))
        j = parse_json_object(r["text"]) or {}
        out = []
        for q in j.get("questions") or []:
            q = re.sub(r"\s+", " ", str(q)).strip()
            if 8 < len(q) <= 140:
                g = input_patterns(q)
                if not g["blocked"] and not g["events"]:
                    out.append(q)
        return out[:3]
    except Exception as err:  # noqa: BLE001
        print(f"[follow-ups] failed: {err}")
        return []
