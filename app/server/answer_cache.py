"""Exact-match and semantic answer cache in Lakebase (chatapp.answer_cache).

Only standalone questions are cached: the first question of a chat, or a suggested question.
Follow-ups depend on the conversation, so they always go to the query engine. The key is the
normalized question + mode + the data and Genie versions that deploy.py bumps, so new data or a
changed Genie space makes every older answer unreachable at once. The app calls Genie as its
service principal, so every user would get the same answer and one shared cache is safe.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import time
from datetime import datetime

from . import lakebase
from .ai_config import AI
from .empty_results import drop_empty_charts
from .genie_run import run_genie
from .models import cosine, embed, for_feature
from .suggestions import ALL_SUGGESTIONS

LIVE_TTL_HOURS = 24            # how long an answer to a live (non-suggested) question is reused
SETTLE_S = 120                 # versions unchanged this long before pre-warming
PREWARM_EVERY_S = 600
PREWARM_STALE_MINUTES = 10     # a running pre-warm with no heartbeat this long belonged to a stopped instance
PREWARM_RETRY_MINUTES = 60

CACHE_ENABLED = os.environ.get("LENSS_ANSWER_CACHE", "on") != "off"
PREWARM_ENABLED = CACHE_ENABLED and os.environ.get("LENSS_PREWARM", "on") != "off"


def normalize_question(q: str) -> str:
    q = q.lower().replace("‘", "'").replace("’", "'")
    q = re.sub(r'[“”"]', "", q)
    q = re.sub(r"\s+", " ", q).strip()
    return re.sub(r"[\s?.!]+$", "", q)


def cache_key(question: str, mode: str, v: dict) -> str:
    return hashlib.sha256("|".join([normalize_question(question), mode, v["data"], v["genie"]]).encode()).hexdigest()


_versions_memo: tuple[float, dict] | None = None


async def current_versions() -> dict:
    """Current data/Genie versions (re-read at most every 30 s)."""
    global _versions_memo
    if _versions_memo and time.time() - _versions_memo[0] < 30:
        return _versions_memo[1]
    rows = (await lakebase.query("SELECT name, version, updated_at FROM chatapp.cache_versions"))["rows"]
    by_name = {r["name"]: r["version"] for r in rows}
    newest = max([0.0] + [datetime.fromisoformat(r["updated_at"].replace("Z", "+00:00")).timestamp() for r in rows if r["updated_at"]])
    value = {"data": by_name.get("data", "initial"), "genie": by_name.get("genie", "initial"), "settled": time.time() - newest > SETTLE_S}
    _versions_memo = (time.time(), value)
    return value


def reset_versions_memo() -> None:
    global _versions_memo
    _versions_memo = None


async def lookup(key: str) -> dict | None:
    rows = (await lakebase.query(
        """UPDATE chatapp.answer_cache SET hits = hits + 1, last_hit_at = now()
            WHERE cache_key = $1 AND (expires_at IS NULL OR expires_at > now())
            RETURNING answer_json, details, source, created_at""", [key]))["rows"]
    if not rows:
        return None
    r = rows[0]
    return {"key": key, "answer": r["answer_json"], "details": r["details"] or {}, "source": r["source"], "createdAt": r["created_at"]}


def _run_details(run: dict) -> dict:
    """Details worth keeping with a cached answer, so a cache hit can still show Monitoring the SQL and steps."""
    return {"timeline": run["timeline"], "queries": run["queries"], "latencyMs": run["latencyMs"],
            "genieConversationId": run["conversationId"], "genieMessageId": run["genieMessageId"]}


async def store(key: str, question: str, mode: str, v: dict, run: dict, source: str, embedding: list[float] | None = None) -> None:
    a = run.get("answer")
    if not run["success"] or not a or not (a["text"] or a["charts"]):
        return
    await lakebase.query(
        """INSERT INTO chatapp.answer_cache
             (cache_key, question, normalized, mode, data_version, genie_version, answer_json, details, source, expires_at, embedding)
           VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9,
                   CASE WHEN $9 = 'live' THEN now() + make_interval(hours => $10) END, $11::real[])
           ON CONFLICT (cache_key) DO UPDATE SET
             question = EXCLUDED.question, answer_json = EXCLUDED.answer_json, details = EXCLUDED.details,
             source = EXCLUDED.source, created_at = now(), expires_at = EXCLUDED.expires_at, hits = 0, last_hit_at = NULL,
             embedding = COALESCE(EXCLUDED.embedding, chatapp.answer_cache.embedding)""",
        [key, question, normalize_question(question), mode, v["data"], v["genie"], json.dumps(a), json.dumps(_run_details(run)),
         source, LIVE_TTL_HOURS, embedding])


async def attach_judge(key: str, judge: dict) -> None:
    """Stores the judge's verdict with a cached answer, so cache hits can show it without judging again."""
    await lakebase.query(
        "UPDATE chatapp.answer_cache SET details = jsonb_set(COALESCE(details, '{}'::jsonb), '{judge}', $2::jsonb) WHERE cache_key = $1",
        [key, json.dumps(judge)])


# --- semantic matching ---------------------------------------------------------------------------

async def embed_questions(questions: list[str]) -> list[list[float] | None]:
    """Embeddings for the semantic cache (one call for many questions); None when it's off or the call fails."""
    sc = AI["semanticCache"]
    if not sc or not questions:
        return [None for _ in questions]
    try:
        vecs = await for_feature("embeddings", lambda: embed(sc["embeddingModel"], [normalize_question(q) for q in questions]))
        return [vecs[i] if i < len(vecs) and vecs[i] else None for i in range(len(questions))]
    except Exception as err:  # noqa: BLE001
        print(f"[cache] embedding failed; semantic matching skipped: {err}")
        return [None for _ in questions]


ACCOUNTS = ["de-ins-001", "gr-ret-001", "uk-trv-001"]
VERTICALS = ["insurance", "retail", "travel"]
COUNTRIES = ["germany", "greece", "uk", "united kingdom", "german", "greek", "british"]
CAMPAIGN_TYPES = ["search", "shopping", "performance max", "pmax", "audience", "dynamic search", "dsa", "brand", "non-brand", "retargeting"]
DIMENSIONS = {
    "account": re.compile(r"\baccounts?\b"), "campaign": re.compile(r"\bcampaigns?\b"), "keyword": re.compile(r"\bkeywords?\b"),
    "search_term": re.compile(r"\bsearch terms?\b|\bqueries\b"), "competitor": re.compile(r"\bcompetitors?\b|\bauction\b"),
    "negative": re.compile(r"\bnegatives?\b"), "budget": re.compile(r"\bbudgets?\b"), "rank": re.compile(r"\brank\b"),
    "market": re.compile(r"\bmarket\b|\bbenchmarks?\b"), "recommendation": re.compile(r"\brecommendations?\b"),
    "month": re.compile(r"\bmonths?\b|\bmonthly\b|\btrend\b"), "device": re.compile(r"\bdevices?\b|\bmobile\b|\bdesktop\b"),
}
HIGH = re.compile(r"\b(best|highest|top|most|strongest|leading|largest|biggest|maximum)\b")
LOW = re.compile(r"\b(worst|lowest|bottom|least|weakest|smallest|minimum|underperform\w*|lagging|behind)\b")


def key_details(question: str) -> str:
    """The details two questions must share for one answer to serve both: numbers, named accounts,
    verticals, countries and campaign types, the dimensions asked about, and the direction."""
    q = normalize_question(question)
    found = lambda items: [x for x in items if re.search(r"\b" + re.escape(x) + r"\b", q)]  # noqa: E731
    parts = ([f"n:{n}" for n in re.findall(r"\d+(?:\.\d+)?\+?", q)] + [f"a:{x}" for x in found(ACCOUNTS)]
             + [f"v:{x}" for x in found(VERTICALS)] + [f"c:{x}" for x in found(COUNTRIES)] + [f"t:{x}" for x in found(CAMPAIGN_TYPES)]
             + [f"d:{k}" for k, rx in DIMENSIONS.items() if rx.search(q)]
             + (["dir:high"] if HIGH.search(q) else []) + (["dir:low"] if LOW.search(q) else []))
    return "|".join(sorted(set(parts)))


async def semantic_lookup(question: str, mode: str, v: dict, vec: list[float]) -> dict:
    """Nearest cached question with the same mode and versions; a hit only above the threshold and with the same key details."""
    sc = AI["semanticCache"]
    if not sc:
        return {"hit": None, "best": None}
    missing = (await lakebase.query(
        """SELECT cache_key, question FROM chatapp.answer_cache
            WHERE mode = $1 AND data_version = $2 AND genie_version = $3 AND embedding IS NULL
              AND (expires_at IS NULL OR expires_at > now()) LIMIT 25""", [mode, v["data"], v["genie"]]))["rows"]
    if missing:
        vecs = await embed_questions([r["question"] for r in missing])
        for r, e in zip(missing, vecs):
            if e:
                await lakebase.query("UPDATE chatapp.answer_cache SET embedding = $2::real[] WHERE cache_key = $1", [r["cache_key"], e])
    rows = (await lakebase.query(
        """SELECT cache_key, question, embedding FROM chatapp.answer_cache
            WHERE mode = $1 AND data_version = $2 AND genie_version = $3 AND embedding IS NOT NULL
              AND (expires_at IS NULL OR expires_at > now())""", [mode, v["data"], v["genie"]]))["rows"]
    best = None
    for r in rows:
        s = cosine(vec, [float(x) for x in r["embedding"]])
        if not best or s > best["similarity"]:
            best = {"key": r["cache_key"], "question": r["question"], "similarity": s}
    if not best:
        return {"hit": None, "best": None}
    same = key_details(question) == key_details(best["question"])
    summary = {"question": best["question"], "similarity": round(best["similarity"], 4), "sameDetails": same}
    if best["similarity"] < sc["threshold"] or not same:
        return {"hit": None, "best": summary}
    hit = await lookup(best["key"])
    if hit:
        hit["similarTo"] = {"question": best["question"], "similarity": summary["similarity"]}
    return {"hit": hit, "best": summary}


async def evict(key: str) -> None:
    await lakebase.query("DELETE FROM chatapp.answer_cache WHERE cache_key = $1", [key])


# --- pre-warm ---------------------------------------------------------------------------------------

def start_prewarm(on_prewarmed=None) -> None:
    """Keeps the suggested questions answered for the current versions: 30 s after start, then every
    10 minutes, doing work only when the versions changed. A prewarm_runs row claims the work."""
    if not PREWARM_ENABLED:
        print("[cache] pre-warm is off (LENSS_PREWARM=off or LENSS_ANSWER_CACHE=off)")
        return

    async def loop() -> None:
        await asyncio.sleep(30)
        while True:
            try:
                await prewarm_once(on_prewarmed)
            except Exception as err:  # noqa: BLE001
                print(f"[cache] pre-warm failed: {err}")
            await asyncio.sleep(PREWARM_EVERY_S)

    asyncio.get_running_loop().create_task(loop())


async def prewarm_once(on_prewarmed=None) -> dict | None:
    reset_versions_memo()
    v = await current_versions()
    if not v["settled"]:
        return None
    versions_key = f"{v['data']}|{v['genie']}"
    # Housekeeping: answers for older versions can never be hit again.
    await lakebase.query("DELETE FROM chatapp.answer_cache WHERE data_version <> $1 OR genie_version <> $2 OR expires_at < now()",
                         [v["data"], v["genie"]])
    claimed = (await lakebase.query(
        """INSERT INTO chatapp.prewarm_runs (versions_key, status, heartbeat_at) VALUES ($1, 'running', now())
           ON CONFLICT (versions_key) DO UPDATE
             SET status = 'running', started_at = now(), heartbeat_at = now(), finished_at = NULL, answered = 0
             WHERE (chatapp.prewarm_runs.status = 'running'
                    AND COALESCE(chatapp.prewarm_runs.heartbeat_at, chatapp.prewarm_runs.started_at) < now() - make_interval(mins => $2))
                OR (chatapp.prewarm_runs.status = 'failed'
                    AND chatapp.prewarm_runs.finished_at < now() - make_interval(mins => $3))
           RETURNING versions_key""", [versions_key, PREWARM_STALE_MINUTES, PREWARM_RETRY_MINUTES]))["rows"]
    if not claimed:
        return None
    print(f"[cache] pre-warming {len(ALL_SUGGESTIONS)} suggested questions for versions {versions_key}")
    answered = 0
    vectors = await embed_questions([s["q"] for s in ALL_SUGGESTIONS])
    for i, s in enumerate(ALL_SUGGESTIONS):
        await lakebase.query("UPDATE chatapp.prewarm_runs SET heartbeat_at = now(), answered = $2 WHERE versions_key = $1",
                             [versions_key, answered])
        key = cache_key(s["q"], s["mode"], v)
        existing = (await lakebase.query(
            """UPDATE chatapp.answer_cache SET source = 'prewarm', expires_at = NULL, embedding = COALESCE(embedding, $2::real[])
                WHERE cache_key = $1 AND (expires_at IS NULL OR expires_at > now()) RETURNING 1""", [key, vectors[i]]))["rows"]
        if existing:
            answered += 1
            continue
        run = await run_genie(s["mode"], s["q"])
        if run["success"] and run["answer"]:
            try:
                await drop_empty_charts(s["q"], run["answer"])
            except Exception:  # noqa: BLE001
                pass
        if run["success"]:
            await store(key, s["q"], s["mode"], v, run, "prewarm", vectors[i])
            if on_prewarmed:
                on_prewarmed(key, s["q"], run)
            answered += 1
        else:
            print(f"[cache] pre-warm: no answer for \"{s['q'][:60]}\": {run['errorMessage'] or 'empty answer'}")
    await lakebase.query("UPDATE chatapp.prewarm_runs SET status = $2, answered = $3, finished_at = now() WHERE versions_key = $1",
                         [versions_key, "done" if answered == len(ALL_SUGGESTIONS) else "failed", answered])
    print(f"[cache] pre-warm finished: {answered}/{len(ALL_SUGGESTIONS)} answered")
    return {"answered": answered}
