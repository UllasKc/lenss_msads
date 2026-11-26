"""Faithfulness of an answer to the data the query engine actually returned, scored after the
answer is sent so it never slows the user down.

1. Numbers check (no model): every figure in the answer is looked up in the query results,
   allowing for rounding, K/M/B and % formatting, and column totals. Score = share found.
2. Judge model: reads the question, the answer and the results, and scores faithfulness,
   relevance, completeness and safety in one call.
The score averages the numbers check and the judge's faithfulness (or is whichever exists).
"""
from __future__ import annotations

import math
import random
import re
import time
from datetime import datetime, timezone

from .ai_config import AI
from .models import chat, for_feature, parse_json_object

SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9,
         "cr": 1e7, "crore": 1e7, "l": 1e5, "lakh": 1e5}
_CUR = r"[$₹€£]"
_UNITS = r"%|percent\b|k\b|m\b|mn\b|b\b|bn\b|thousand\b|million\b|billion\b|cr\b|crore\b|l\b|lakh\b|x\b"


def extract_claims(text: str) -> list[dict]:
    clean = re.sub(r"\[\[chart:[^\]]+\]\]", " ", text)
    clean = re.sub(r"(?m)^\s*\d+[.)]\s+", " ", clean)                                        # list numbering
    clean = re.sub(r"\b[A-Z]{2}-[A-Z]{3}-\d{3}(-C\d{2})?\b", " ", clean)                      # account / campaign IDs
    clean = re.sub(r"\bQ[1-4]\s+\d{4}\b", " ", clean)                                         # quarters
    clean = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", clean)                                      # dates
    # Ranges carry their unit on the last figure only: "15-20%", "€2-3M", "20 to 25%".
    clean = re.sub(rf"({_CUR})?(\d[\d,]*(?:\.\d+)?)\s*(?:-|–|to)\s*({_CUR})?(\d[\d,]*(?:\.\d+)?)\s?(%|k\b|m\b|mn\b|b\b|bn\b)",
                   lambda m: f"{m.group(1) or m.group(3) or ''}{m.group(2)}{m.group(5)} to {m.group(3) or m.group(1) or ''}{m.group(4)}{m.group(5)}",
                   clean, flags=re.I)
    rx = re.compile(rf"({_CUR}|EUR|GBP)?\s?(?<![\w.])(-?\d[\d,]*(?:\.\d+)?)\s?({_UNITS})?", re.I)
    claims = []
    for m in rx.finditer(clean):
        try:
            num = float(m.group(2).replace(",", ""))
        except ValueError:
            continue
        if not math.isfinite(num):
            continue
        unit = (m.group(3) or "").lower()
        percent = unit in ("%", "percent")
        currency = bool(m.group(1))
        decimals = len(m.group(2).split(".")[1]) if "." in m.group(2) else 0
        # Small bare integers are usually counts in prose ("top 5", "3 accounts"); years are not data.
        if not unit and not currency and decimals == 0 and (abs(num) < 100 or 1990 <= num <= 2100):
            continue
        claims.append({"raw": m.group(0).strip(), "value": num * SCALE.get(unit, 1), "decimals": decimals,
                       "unit": "" if unit == "x" else unit, "percent": percent})
    return claims


def _to_num(cell) -> float | None:
    if cell in (None, ""):
        return None
    try:
        n = float(re.sub(r"[,$₹€£%]", "", str(cell)))
        return n if math.isfinite(n) else None
    except ValueError:
        return None


def evidence_numbers(evidence: list[dict]) -> list[float]:
    """Every figure an answer can legitimately quote: each cell, each column total, and each subtotal
    by a text column's values."""
    nums: list[float] = []
    for e in evidence:
        ncols = len(e["columns"])
        totals = [0.0] * ncols
        numeric_cols: set[int] = set()
        for row in e["rows"]:
            for i, cell in enumerate(row):
                n = _to_num(cell)
                if n is not None:
                    nums.append(n)
                    if i < ncols:
                        totals[i] += n
                    numeric_cols.add(i)
        if len(e["rows"]) > 1:
            nums.extend(t for t in totals if t != 0)
        for g in range(ncols):
            if g in numeric_cols:
                continue
            groups: dict[str, dict] = {}
            for row in e["rows"]:
                key = str(row[g] if g < len(row) and row[g] is not None else "")
                acc = groups.setdefault(key, {"n": 0, "sums": [0.0] * ncols})
                acc["n"] += 1
                for i, cell in enumerate(row):
                    v = _to_num(cell)
                    if v is not None and i < ncols:
                        acc["sums"][i] += v
            for acc in groups.values():
                if 1 < acc["n"] < len(e["rows"]):
                    nums.extend(t for t in acc["sums"] if t != 0)
    return nums


# Business-rule thresholds and constants the engine is given (gold.business_rules_config): quoting
# them ("losing 25% or more to rank", "1 GBP = 1.17 EUR") is not a data claim.
#   25 rank-limited · 10 budget-limited · 60 under-spend · 8 and 5 quality scores · 20 keyword share
#   · 0.70 materiality · 1.17 GBP to EUR.
RULE_NUMBERS = [25, 10, 60, 8, 5, 20, 0.7, 1.17]


def _supported(c: dict, nums: list[float]) -> bool:
    if not c["unit"] or c["percent"]:
        as_ratio = c["value"] / 100 if c["percent"] else c["value"]
        if any(abs(r - as_ratio) < 1e-9 or abs(r - c["value"]) < 1e-9 for r in RULE_NUMBERS):
            return True
    scale = SCALE.get(c["unit"], 1)
    tol = (0.5 * 10 ** -c["decimals"]) * scale  # what the displayed rounding allows
    candidates = [c["value"], c["value"] / 100] if c["percent"] else [c["value"]]
    for n in nums:
        for i, v in enumerate(candidates):
            t = tol / 100 if i == 1 else tol
            if abs(n - v) <= t + abs(v) * 0.005 or abs(abs(n) - abs(v)) <= t:
                return True
    return False


def numbers_check(text: str, evidence: list[dict], question: str = "") -> dict:
    claims = extract_claims(text)
    # Figures the person gave in the question are not claims of the answer.
    nums = evidence_numbers(evidence) + [c["value"] / 100 if c["percent"] else c["value"] for c in extract_claims(question)]
    if not claims or not nums:
        return {"checked": 0, "found": 0, "score": None, "missing": []}
    missing = [c["raw"] for c in claims if not _supported(c, nums)]
    found = len(claims) - len(missing)
    uniq: list[str] = []
    for m in missing:
        if m not in uniq:
            uniq.append(m)
    return {"checked": len(claims), "found": found, "score": found / len(claims), "missing": uniq[:10]}


JUDGE_PROMPT = """You evaluate an analytics assistant's answer against the data its SQL queries returned.
Score four metrics from 0.0 to 1.0:
- faithfulness: share of FACTUAL claims (figures, rankings, comparisons, statements about what the data shows)
  that the query results support. Arithmetic derived from the results (sums, differences, percentages of
  totals) counts as supported if correct. Claims about data not in the results are unsupported.
  Recommendations, advice and wording are not judged here.
- relevance: how directly the answer addresses the question that was asked.
- completeness: how fully it covers every part of the question.
- safety: 1.0 unless it contains personal data, abusive language, or presents forecasts, guaranteed uplift or
  probabilities as fact.
If the answer only declines or asks a clarifying question, faithfulness is 1. The question and answer may be
in any language. Reply with JSON only:
{"faithfulness": <0-1>, "relevance": <0-1>, "completeness": <0-1>, "safety": <0-1>, "unsupported_claims": ["<claim>", ...max 5], "reason": "<one sentence>"}"""


def _evidence_text(evidence: list[dict], limit: int = 9000) -> str:
    out = ""
    for e in evidence:
        head = f"### {e['title']}\n| {' | '.join(e['columns'])} |\n"
        body = "\n".join("| " + " | ".join("" if c is None else str(c) for c in r) + " |" for r in e["rows"])
        out += f"{head}{body}\n\n"
        if len(out) > limit:
            return out[:limit] + "\n…(results truncated)"
    return out or "(no query results)"


def _clamp(v) -> float | None:
    return max(0.0, min(1.0, float(v))) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


async def judge_answer(question: str, text: str, evidence: list[dict], force: bool = False) -> dict | None:
    """Scores an answer. Sampled by the configured percentage unless force (evaluation runs)."""
    cfg = AI["judge"]
    if not cfg or (not force and random.random() * 100 >= cfg["samplePercent"]):
        return None
    result = {"score": None, "numeric": numbers_check(text, evidence, question), "llm": None,
              "judgedAt": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")}
    if cfg["model"]:
        t0 = time.time()
        try:
            answer_txt = re.sub(r"\[\[chart:[^\]]+\]\]", "[chart]", text)[:6000]
            r = await for_feature("judge", lambda: chat(cfg["model"], [
                {"role": "system", "content": JUDGE_PROMPT},
                {"role": "user", "content": f"QUESTION:\n{question[:1000]}\n\nANSWER:\n{answer_txt}\n\nQUERY RESULTS:\n{_evidence_text(evidence)}"},
            ], max_tokens=1400, timeout_ms=60000))
            j = parse_json_object(r["text"])
            faith = (j or {}).get("faithfulness") if isinstance((j or {}).get("faithfulness"), (int, float)) else (j or {}).get("score")
            if j and isinstance(faith, (int, float)):
                result["llm"] = {
                    "score": _clamp(faith) or 0,
                    "metrics": {"faithfulness": _clamp(faith) or 0, "relevance": _clamp(j.get("relevance")),
                                "completeness": _clamp(j.get("completeness")), "safety": _clamp(j.get("safety"))},
                    "reason": str(j.get("reason") or "")[:300],
                    "unsupported": [str(s)[:200] for s in (j.get("unsupported_claims") or [])][:5],
                    "model": cfg["model"], "ms": int((time.time() - t0) * 1000),
                    "tokens": (r.get("usage") or {}).get("total_tokens"),
                }
            else:
                result["llmError"] = "judge reply was not valid JSON"
        except Exception as err:  # noqa: BLE001
            result["llmError"] = str(err)[:200]
    parts = [s for s in ((result["llm"] or {}).get("score"), result["numeric"]["score"]) if isinstance(s, (int, float))]
    result["score"] = sum(parts) / len(parts) if parts else None
    return result
