"""Answers questions about LensS itself (the platform, its tabs, navigation, how answers are checked)
from the platform guide; the query engine only knows the data. Whether a question comes here is the
router's decision (router.py), not this file's.

- With a model (platform_help in the deploy config): the model answers from the guide only. It can
  still reply DATA_QUESTION, and the question then goes to the query engine, unless it was a click.
- Without a model: the best-matching guide sections are the answer.
"""
from __future__ import annotations

import re
import time

from .ai_config import AI
from .memory import is_vague_follow_up
from .models import chat, for_feature
from .platform_guide import GUIDE, guide_text, relevant_sections

PROMPT = """You are the help desk of LensS Microsoft Ads, a Concentrix analytics platform for an ad seller's account team.
Answer the user's question about the platform using ONLY the guide below. Be practical: a short answer, then
bullet points or steps if useful. For "how do I" questions, give the steps from "How to do common things" in the
guide, word for word where possible. Only name tabs, buttons, menus, pickers and features that the guide names;
never add any. For "what is LensS" questions, also list the four tabs in one line each. Use markdown, no headings.
If the guide doesn't cover it, say so briefly and suggest where to look (Observability, Responsible AI). Never invent
features, figures or facts about Concentrix beyond the guide.
Reply in the language of the question.
If the question is really asking about the advertising DATA (figures, accounts, campaigns, spend, recommendations,
competitors, market trends) rather than about the platform, reply with exactly: DATA_QUESTION

GUIDE:
"""


async def answer_platform(question: str, history: list[dict] | None = None, force: bool = False, context: str = "") -> dict | None:
    """force: a clicked suggestion about the platform, answered from the guide and never handed back.
    Otherwise the guide's model may still say it is a data question (None: the engine answers it)."""
    cfg = AI["platformHelp"]
    if not cfg:
        return None
    history = history or []
    t0 = time.time()
    last = history[-1] if history else None
    follow = bool(last and last["platform"]) and is_vague_follow_up(question)
    sections = relevant_sections(question)
    if follow and last:
        more = [x for x in relevant_sections(f"{last['q']} {question}", 6) if x["id"] not in last["sections"]]
        sections = (more or [x for x in GUIDE if x["id"] not in last["sections"]])[:2]
    if cfg["method"] == "ai" and cfg["model"]:
        try:
            system = PROMPT + ("\n\n".join(f"## {x['title']}\n{x['text']}" for x in sections) if follow else guide_text())
            if follow and last:
                user = (f"The user first asked: \"{last['q'][:300]}\" and has had that answer. Now they say: \"{question[:500]}\".\n"
                        "Tell them more, using the guide above, which has information they have not seen yet. Start directly with the new information.")
            else:
                user = (f"EARLIER IN THIS CONVERSATION:\n{context}\n\n" if context else "") + f"QUESTION: {question[:1000]}"
            r = await for_feature("platform_help", lambda: chat(cfg["model"], [
                {"role": "system", "content": system}, {"role": "user", "content": user}], max_tokens=600, timeout_ms=20000))
            reply = r["text"].strip()
            if (not reply or re.match(r"^DATA_QUESTION\b", reply)) and not force:
                return None   # goes to the query engine as usual
            if reply and not re.match(r"^DATA_QUESTION\b", reply):
                return {"text": reply.replace("DATA_QUESTION", "").strip(), "sections": [s["id"] for s in sections],
                        "method": "ai", "model": cfg["model"], "ms": int((time.time() - t0) * 1000)}
        except Exception as err:  # noqa: BLE001
            print(f"[platform help] model failed, using the guide: {err}")
    text = "\n\n".join(f"### {s['title']}\n{s['text']}" for s in sections)
    return {"text": text, "sections": [s["id"] for s in sections], "method": "guide", "ms": int((time.time() - t0) * 1000)}
