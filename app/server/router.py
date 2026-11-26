"""The router: for each typed question, where it goes (the query engine or the platform guide), how
deep (Quick answer or Deep analysis), and the question to send, read in the light of the conversation.

1. Signals, no model: a repeat of an earlier question, a request for more depth, pushback, or
   platform wording.
2. One model call (auto_mode in the deploy config) reads the recent turns and returns destination,
   depth, intent, a standalone rewrite of the question and its confidence.
3. Safety rules over the model's decision, so the conversation can't get stuck. Without the model
   (off, slow or unreadable) the same rules run on the signals alone.

RouteDecision: {destination, mode, intent, standalone, escalated, confirm?, repeatOf?, suggestDeep?,
                confidence, reason, rules, method, selected, model?, ms?, fallback?}
"""
from __future__ import annotations

import re
import time

from .ai_config import AI
from .auto_mode import rules_mode
from .memory import history_window, is_vague_follow_up
from .models import chat, for_feature, parse_json_object
from .platform_guide import DATA_WORDS, platform_candidate
from .signals import MORE_DEPTH, PUSHBACK

# Starts like a new question ("why is...", "which..."), not a request for more of the same.
_ASKS_NEW = re.compile(r"^\s*(why|what|which|how|where|when|who|whose|is|are|was|were|does|do|did|show|list|compare|rank|give me the)\b", re.I)
_STOP = set("a an the of in on for to and or is are was were be what which who how why when where do does did can could should would "
            "will we our my me i you your it this that these those with by from at as about please tell show give list".split())
_UI = re.compile(r"\b(tabs?|pages?|buttons?|filters?|pickers?|drop-?downs?|menus?|click|screen|export|download|explorer|assistant|"
                 r"observability|dashboard|settings)\b", re.I)


def _words(t: str) -> list[str]:
    return [w for w in re.sub(r"[^\w ]+", " ", t.lower()).replace("_", " ").split() if w and w not in _STOP]


def repeat_of(question: str, turns: list[dict]) -> dict | None:
    """An earlier question in this chat that this one repeats (same content words, near enough)."""
    q = set(_words(question))
    if len(q) < 3:
        return None
    for t in list(reversed(turns))[:8]:
        p = set(_words(t["q"]))
        if not p:
            continue
        # Each side has a word the other lacks (a different account or campaign): another question, not a repeat.
        if (q - p) and (p - q):
            continue
        if len(q & p) / len(q | p) >= 0.75:
            return t
    return None


def signals_of(question: str, turns: list[dict]) -> dict:
    return {"repeat": repeat_of(question, turns), "moreDepth": bool(MORE_DEPTH.search(question)),
            "pushback": bool(PUSHBACK.search(question)), "platformWording": platform_candidate(question, True),
            "dataWords": bool(DATA_WORDS.search(question)), "vague": len(turns) > 0 and is_vague_follow_up(question)}


PROMPT = """You are the router of LensS Microsoft Ads, an analytics assistant over paid-search advertising data for three pilot
advertiser accounts and their campaigns (budgets, spend, impressions, impression share lost to budget or rank, clicks,
conversions, revenue, ROAS, keywords, search terms, competitors), the recommendations drafted for each account, and market research.
For the user's latest message, decide:

destination:
- "data": anything answered from the advertising data: figures, accounts, campaigns, comparisons, trends, causes,
  recommendations, competitors, market evidence, "where are we losing". This is the default.
- "platform": ONLY questions about using the LensS app itself: its tabs, buttons, pickers, filters, menus, exports,
  personas, features, how answers are checked, what it can do. "Which campaign loses most to rank?" is data; "Where is
  the campaign picker?" is platform.

depth:
- "quick": one query answers it: a lookup, list, ranking, filter or a few figures.
- "deep": several queries and reasoning: why something happened, root causes, what to do, recommendations,
  strategy, prioritising, trade-offs, or several parts.
For a follow-up, judge what the new message itself needs; the depth of the previous answer is only a hint.

intent:
- "new_question": a fresh question.
- "follow_up": continues the conversation ("and for the Greece account?", "tell me more").
- "more_depth": ONLY when the user says the previous answer was not enough, too short or missing detail, or asks
  for more detail or to go deeper on the same thing. A new question about something in the answer is "follow_up".
- "repeat": asks again, in the same or other words, something already asked in this conversation.
- "pushback": rejects the previous answer ("you do it", "that's not what I asked", "answer it yourself").
- "platform_help": a question about the app itself.

standalone: the user's request rewritten as one self-contained question that makes sense without the
conversation, in the user's language, at most 40 words. Resolve "this", "that", "it", "you do it", "more" from the
conversation. For "more_depth", "repeat" or "pushback", it is the earlier request the user still wants answered,
asking for the fuller answer. For a "new_question", repeat the question as it is.

Rules: if the previous answer was "Answered by: the LensS guide" and the user pushes back, repeats or asks for
more, the destination is "data". When unsure between data and platform, choose "data".
confidence: 0 to 1, how sure you are of the destination.
Reply with JSON only:
{"destination":"data"|"platform","depth":"quick"|"deep","intent":"...","standalone":"...","confidence":0.0,"reason":"<under 15 words>"}"""

INTENTS = ["new_question", "follow_up", "more_depth", "repeat", "pushback", "platform_help"]


async def _read_with_model(question: str, history: dict) -> tuple[dict | None, int, str | None]:
    cfg = AI["autoMode"]
    t0 = time.time()
    if cfg["method"] != "ai" or not cfg["model"]:
        return None, 0, None
    recent = history_window(history, AI["contextBudgets"]["router"])
    try:
        r = await for_feature("router", lambda: chat(cfg["model"], [
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": (f"CONVERSATION SO FAR:\n{recent}\n\n" if recent else "This is the first message of the conversation.\n\n")
                                        + f"LATEST MESSAGE: {question[:1000]}"},
        ], max_tokens=220, timeout_ms=cfg["timeoutMs"]))
        ms = int((time.time() - t0) * 1000)
        j = parse_json_object(r["text"])
        dest = {"platform": "platform", "data": "data"}.get((j or {}).get("destination"))
        depth = {"deep": "agent", "quick": "chat"}.get((j or {}).get("depth"))
        if not j or not dest or not depth:
            return None, ms, "the model reply could not be read"
        try:
            conf = float(j.get("confidence"))
            conf = max(0.0, min(1.0, conf))
        except (TypeError, ValueError):
            conf = 0.5
        return {"destination": dest, "depth": depth, "intent": j.get("intent") if j.get("intent") in INTENTS else "new_question",
                "standalone": re.sub(r"\s+", " ", str(j.get("standalone") or "")).strip()[:600],
                "confidence": conf, "reason": str(j.get("reason") or "")[:140]}, ms, None
    except Exception as err:  # noqa: BLE001
        return None, int((time.time() - t0) * 1000), str(err)[:120] or "model call failed"


def _last_data_question(turns: list[dict]) -> str | None:
    for t in reversed(turns):
        if not t["platform"] and not PUSHBACK.search(t["q"]) and not MORE_DEPTH.search(t["q"]):
            return t["q"]
    for t in reversed(turns):
        if not PUSHBACK.search(t["q"]) and not MORE_DEPTH.search(t["q"]):
            return t["q"]
    return None


def decide(question: str, selected: str, turns: list[dict], s: dict, m: dict | None) -> dict:
    """The safety rules over the model's reading (pure: unit-testable without a model)."""
    rules: list[str] = []
    last = turns[-1] if turns else None
    after_guide = bool(last and last["platform"])

    intent = m["intent"] if m else ("platform_help" if s["platformWording"] else "follow_up" if s["vague"] else "new_question")
    if intent == "more_depth" and not s["moreDepth"] and (_ASKS_NEW.search(question) or s["vague"]):
        intent = "follow_up"
    if s["moreDepth"]:
        intent = "more_depth"
    elif s["pushback"]:
        intent = "pushback"
    elif s["repeat"] and intent != "more_depth":
        intent = "repeat"

    if m:
        destination = m["destination"]
        if destination == "platform" and m["confidence"] < 0.7:
            destination = "data"
            rules.append("unsure whether it was about the app, so the data")
        if destination == "platform" and s["dataWords"] and not s["platformWording"] and not _UI.search(question):
            destination = "data"
            rules.append("names advertising data and nothing on screen, so the data")
    else:
        destination = "platform" if s["platformWording"] or (after_guide and s["vague"] and not s["dataWords"]) else "data"
    guide_question = after_guide and (platform_candidate(last["q"], False) or not DATA_WORDS.search(last["q"]))
    continues_guide = guide_question and (s["vague"] or intent in ("more_depth", "follow_up")) and not s["dataWords"] \
        and not s["pushback"] and not s["repeat"]
    if destination == "data" and continues_guide:
        destination = "platform"
        rules.append("continues the answer about the app")
    pushback_on_guide = guide_question and intent == "pushback" and not s["dataWords"]
    if pushback_on_guide and destination == "data":
        destination = "platform"
        rules.append("pushback on an answer about the app stays with the guide")
    if destination == "platform" and intent in ("pushback", "more_depth", "repeat") and not continues_guide \
            and not pushback_on_guide and (after_guide or not s["platformWording"]):
        destination = "data"
        rules.append("never the guide twice when the person pushes back" if after_guide else "pushback goes to the data")

    repeated = (s["repeat"] or last) if intent == "repeat" else None
    confirm = destination == "data" and intent == "repeat" and bool(repeated) and not repeated.get("weak")
    if confirm:
        rules.append("asked again after a good answer, so the person chooses")
    escalated = destination == "data" and not confirm and (intent in ("more_depth", "repeat") or (intent == "pushback" and not after_guide))
    if destination == "platform":
        mode = "chat"
    elif escalated:
        mode = "agent"
        rules.append("asked again after a weak answer, so a deep analysis with a fresh answer" if intent == "repeat"
                     else "the answer was rejected, so a deep analysis" if intent == "pushback" else "asked for more, so a deep analysis")
        if selected == "chat":
            rules.append("the latest message outranks the Quick answer setting")
    elif selected != "auto":
        mode = selected
    else:
        mode = m["depth"] if m else rules_mode(question)["mode"]
        if not m and mode == "chat" and last and not last["platform"] and last["mode"] == "agent" and (intent == "follow_up" or s["vague"]):
            mode = "agent"
            rules.append("a follow-up to a deep analysis stays deep (word rules)")

    suggest_deep = destination == "data" and not escalated and not confirm and selected == "chat" and mode == "chat" \
        and bool(m) and m["depth"] == "agent"
    if suggest_deep:
        rules.append("Quick kept as chosen; a deep analysis is offered for this multi-step question")

    standalone = question
    if destination == "data" and intent != "new_question":
        same = lambda a, b: " ".join(_words(a)) == " ".join(_words(b))  # noqa: E731
        rewrite = m["standalone"] if m and m["standalone"] and len(m["standalone"]) >= 8 and not same(m["standalone"], question) else None
        earlier = ((s["repeat"] or {}).get("q") or _last_data_question(turns)) if intent in ("more_depth", "repeat", "pushback") else None
        standalone = rewrite or (earlier if earlier and earlier != question else question)
        if standalone != question:
            rules.append("sent as a standalone question")

    reason = rules[0] if rules else ((m or {}).get("reason") or ("a question about the LensS app" if destination == "platform"
                                                                 else "needs analysis" if mode == "agent" else "a direct lookup"))
    out = {"destination": destination, "mode": mode, "intent": intent, "standalone": standalone, "escalated": escalated,
           "confidence": m["confidence"] if m else None, "reason": reason, "rules": rules, "selected": selected}
    if confirm:
        out.update({"confirm": True, "repeatOf": repeated["q"]})
    if suggest_deep:
        out["suggestDeep"] = True
    return out


async def route_message(question: str, selected: str, history: dict) -> dict:
    """Routes a typed question. Never throws: without a usable model the rules decide on the signals alone."""
    s = signals_of(question, history["turns"])
    reading, ms, fallback = await _read_with_model(question, history)
    d = decide(question, selected, history["turns"], s, reading)
    d.update({"method": "ai" if reading else "rules", "model": AI["autoMode"]["model"] if reading else None,
              "ms": ms or None, "fallback": fallback})
    return d


def fixed_route(question: str, how: str, mode: str, turns: list[dict]) -> dict:
    """Clicked questions and buttons skip the model: the click says where they go."""
    if how == "guide":
        return {"destination": "platform", "mode": "chat", "intent": "platform_help", "standalone": question, "escalated": False,
                "confidence": None, "reason": "Regenerate on a guide answer", "rules": [], "method": "button", "selected": mode}
    if how == "preset":
        platform = platform_candidate(question, True)
        return {"destination": "platform" if platform else "data", "mode": "chat" if platform else mode,
                "intent": "platform_help" if platform else "new_question", "standalone": question, "escalated": False,
                "confidence": None, "reason": "a suggested question about the app" if platform else "a suggested question",
                "rules": [], "method": "preset", "selected": mode}
    if how == "deeper":
        return {"destination": "data", "mode": "agent", "intent": "more_depth", "standalone": question, "escalated": True,
                "confidence": None, "reason": "Go deeper was pressed", "rules": ["a deep analysis with a fresh answer"],
                "method": "button", "selected": "agent"}
    return {"destination": "data", "mode": mode, "intent": "pushback" if turns else "new_question", "standalone": question,
            "escalated": False, "confidence": None, "reason": "Ask the data was pressed",
            "rules": ["answered from the data, not the guide"], "method": "button", "selected": mode}


# The browser asks for the route first (so it can show the right progress), then sends the question.
# The decision and its tokens are kept briefly so the question's log records them.
_remembered: dict[str, dict] = {}


def _memo_key(email: str, q: str) -> str:
    return f"{email}\n{q.strip()}"


def remember_route(email: str, question: str, route: dict, tokens: dict) -> None:
    now = time.time()
    for k in [k for k, v in _remembered.items() if now - v["at"] > 600]:
        del _remembered[k]
    _remembered[_memo_key(email, question)] = {"at": now, "route": route, "tokens": tokens}


def take_route(email: str, question: str) -> dict | None:
    return _remembered.pop(_memo_key(email, question), None)


# What the engine is told when the person asked for more: the fuller answer, not the same one again.
DEEPER_NOTE = ("The person found the earlier answer to this not detailed enough. Give a fuller, multi-step analysis with the key "
               "figures, what is driving them, and what to do. Question: ")
