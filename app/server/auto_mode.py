"""The word rule for Quick answer vs Deep analysis: the router's fallback (router.py) when its model
is off, slow or unreadable, so a question is never held up."""
from __future__ import annotations

import re

_DEEP = re.compile(r"\b(why|how (can|could|should|do|would) we|what should|recommend|strateg(y|ies)|improve|root cause|driving|"
                   r"compare|comparison|analy[sz]e|analysis|investigat|prioriti[sz]e|plan|explain|aggressive|impact|trade-?off|"
                   r"what (is|are) (causing|behind))\b")
# "Which / what / show / list / how many ..." questions that only look something up.
_LOOKUP_START = re.compile(r"^\s*(which|what (is|are|was|were)|show|list|give me|how (many|much)|top \d+|count)\b")


def rules_mode(question: str) -> dict:
    """Reasoning words or long multi-part questions go deep; plain lookups stay quick."""
    t = str(question).lower()
    if len(t.split()) > 22:
        return {"mode": "agent", "method": "rules", "reason": "long, multi-part question"}
    m = _DEEP.search(t)
    if m:
        return {"mode": "agent", "method": "rules", "reason": f'asks for reasoning ("{m.group(0)}")'}
    # "opportunity" / "driver(s)" only mean analysis when the question isn't a plain lookup.
    if not _LOOKUP_START.search(t) and re.search(r"\b(opportunit|drivers?\b)", t):
        return {"mode": "agent", "method": "rules", "reason": "asks about opportunities or drivers"}
    return {"mode": "chat", "method": "rules", "reason": "a direct lookup"}
