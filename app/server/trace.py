"""A request trace: every step of answering one question as a span with its start offset and
duration, so Monitoring and the "How this answer was made" panel can draw it as a waterfall
(the same shape as an OpenTelemetry trace)."""
from __future__ import annotations

import re
import time
from typing import Awaitable, Callable, TypeVar

T = TypeVar("T")


def now_ms() -> int:
    return int(time.time() * 1000)


class Trace:
    def __init__(self) -> None:
        self.t0 = now_ms()
        self.spans: list[dict] = []

    def now(self) -> int:
        return now_ms() - self.t0

    def add(self, name: str, kind: str, start: int, ms: int, detail: str | None = None, parent: str | None = None) -> None:
        span = {"name": name, "kind": kind, "start": max(0, int(start)), "ms": max(0, int(ms))}
        if detail:
            span["detail"] = detail
        if parent:
            span["parent"] = parent
        self.spans.append(span)

    async def time(self, name: str, kind: str, fn: Callable[[], Awaitable[T]], detail: str | None = None) -> T:
        """Times fn as one span; the span is recorded even if fn throws."""
        start = self.now()
        try:
            return await fn()
        finally:
            self.add(name, kind, start, self.now() - start, detail)

    def add_stages(self, parent: str, start: int, stages: list[dict]) -> None:
        """The query engine's own stages, laid end to end inside its span."""
        at = start
        for s in stages:
            if s["ms"] > 0:
                self.add(s["stage"], "engine", at, s["ms"], None, parent)
            at += s["ms"]

    def to_json(self) -> list[dict]:
        return sorted(self.spans, key=lambda s: s["start"])


_FROM = re.compile(r"\b(?:FROM|JOIN)\s+`?([\w.`]+)`?", re.I)


def sources_from_sql(sqls: list[str | None]) -> list[str]:
    """The certified views a set of SQL statements read from, by short name."""
    out: list[str] = []
    for sql in sqls:
        if not sql:
            continue
        for m in _FROM.finditer(sql):
            full = m.group(1).replace("`", "")
            name = full.split(".")[-1]
            if (re.search(r"_gold\.", full, re.I) or re.match(r"^(qry|mv)_|^business_rules_config$", name, re.I)) and name not in out:
                out.append(name)
    return out
