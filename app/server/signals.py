"""Conversation signals shared by the router and the guardrails (kept apart to avoid an import cycle)."""
import re

# "Not enough", "I need more detail", "go deeper": the last answer fell short.
MORE_DEPTH = re.compile(
    r"\b(not (enough|sufficient|detailed|complete)|isn'?t enough|need (more|a lot more|much more|further)|want (more|a fuller|a deeper)|"
    r"more (detail|details|info|information|depth|insight|analysis)|go (deeper|further)|dig (deeper|into)|deep(er)? (dive|analysis|research)|"
    r"in (more )?(depth|detail)|full(er)? (analysis|picture|answer|breakdown)|elaborate|too (short|brief|shallow|vague|high[- ]level)|"
    r"that'?s (it|all)\?|incomplete|superficial|explain (more|further|in detail))\b", re.I)

# "You do it", "answer it yourself": the person wanted the answer, not the steps to find it.
PUSHBACK = re.compile(
    r"\b(you do it|do it (yourself|for me)|answer (it |this |that )?(yourself|for me|directly)|(i )?(can'?t|cannot|don'?t want to) do (it|this|that)|"
    r"just (tell|show|give) me|not the steps|i asked (for|about) the (data|numbers)|show me the (data|numbers|answer)|that'?s not what i asked|"
    r"not what i (asked|wanted|meant)|wrong answer|you (didn'?t|did not) answer)\b", re.I)
