"""Label-based regex extractor.

Two jobs: (1) a no-LLM fallback / baseline, (2) an independent "hint" signal: if the
heuristic finds a labelled candidate for a field the LLM called absent, we distrust the null.
"""
from __future__ import annotations

import re
from typing import NamedTuple


class Hint(NamedTuple):
    raw: str
    evidence: str


_END = r"(?=\s{3,}|\t|\||$)"
_START = r"(?:^[ \t]*|[ \t]{3,}|\t|\|[ \t]*)"
_ID = r"((?=[A-Za-z0-9\-/\.]*\d)[A-Za-z0-9][A-Za-z0-9\-/\.]*[A-Za-z0-9])"
_MONEY = r"(\(?\s*-?\s*[$€£]?\s*-?\s*\d[\d,]*(?:\.\d{1,2})?\s*\)?)"

_SIMPLE = {
    "project_name": rf"{_START}(?:project(?:\s+name)?|job(?:\s+name)?)\s*[:\-\u2013]\s*([^\n|]+?){_END}",
    "contract_number": rf"\bcontract\s*(?:no\.?|number|num\.?|#)\s*[:\-\u2013]?\s*{_ID}",
    "change_order_number": rf"\b(?:change\s+order|co)\s*(?:no\.?|number|num\.?|#)\s*[:\-\u2013]?\s*{_ID}",
    "date": rf"{_START}(?:date(?:\s+of\s+(?:change\s+order|issue|request))?|issued|dated)\s*[:\-\u2013]\s*([^\n|]+?){_END}",
    "requested_by": rf"(?:requested|submitted|originated|initiated)\s+by\s*[:\-\u2013]\s*([^\n|]+?){_END}",
    "approval_status": rf"{_START}(?:approval\s+)?status\s*[:\-\u2013]\s*([^\n|]+?){_END}",
}
_FLAGS = re.I | re.M

_AMOUNT_LABELED = re.compile(
    r"(?:(?:change\s+order\s+)?amount|total\s+(?:change|adjustment|cost)|net\s+change(?:\s+in\s+contract\s+(?:price|sum))?)"
    rf"\s*[:\-\u2013]?\s*{_MONEY}", _FLAGS)
_AMOUNT_VERB = re.compile(rf"\b(increased|decreased)\s+by\s+{_MONEY}", _FLAGS)
_DAYS_LABELED = re.compile(
    r"(?:(?:time|schedule|contract\s+time)\s+(?:impact|extension|change|adjustment)|extension\s+of\s+time)"
    r"[^\n\d\-(]{0,40}(\(?\s*-?\d+\s*\)?)\s*(?:calendar\s+|working\s+|business\s+)?days?", _FLAGS)
_DAYS_PLAIN = re.compile(r"(\d+)\s*(?:calendar|working|business|consecutive)\s+days?", _FLAGS)
_DAYS_ZERO = re.compile(r"\bno\s+(?:change|impact|extension|adjustment)\s+(?:in|to|of)\s+(?:the\s+)?(?:contract\s+)?(?:time|schedule|duration)", _FLAGS)
_DESC_LABEL = re.compile(
    r"^\s*(?:description(?:\s+of\s+(?:change|work))?|scope\s+of\s+(?:change|work)|reason\s+for\s+change)\s*[:\-\u2013]\s*(.*)$",
    _FLAGS)
_LABEL_LINE = re.compile(r"^\s*[A-Za-z][A-Za-z #/\.]{1,30}\s*:")


def _line_of(text: str, pos: int) -> str:
    start = text.rfind("\n", 0, pos) + 1
    end = text.find("\n", pos)
    return text[start: end if end != -1 else len(text)].strip()


def _description(text: str) -> Hint | None:
    lines = text.split("\n")
    for i, line in enumerate(lines):
        m = _DESC_LABEL.match(line)
        if not m:
            continue
        parts = [m.group(1).strip()]
        for nxt in lines[i + 1:]:
            if not nxt.strip() or _LABEL_LINE.match(nxt):
                break
            parts.append(nxt.strip())
        body = " ".join(p for p in parts if p)
        if body:
            return Hint(body, body[:200])
    return None


def heuristic_extract(text: str) -> dict[str, Hint | None]:
    out: dict[str, Hint | None] = {}
    for name, pat in _SIMPLE.items():
        m = re.search(pat, text, _FLAGS)
        out[name] = Hint(m.group(1).strip(), _line_of(text, m.start(1))) if m else None
    out["description"] = _description(text)

    amount: Hint | None = None
    m = _AMOUNT_VERB.search(text)
    if m:
        sign = "-" if m.group(1).lower() == "decreased" else ""
        amount = Hint(sign + m.group(2).strip(), _line_of(text, m.start(2)))
    m = _AMOUNT_LABELED.search(text)
    if m and (amount is None or m.start() < text.find(amount.evidence)):
        amount = Hint(m.group(1).strip(), _line_of(text, m.start(1)))
    out["amount"] = amount

    days: Hint | None = None
    for pat in (_DAYS_LABELED, _DAYS_PLAIN):
        m = pat.search(text)
        if m:
            days = Hint(m.group(1).strip(), _line_of(text, m.start(1)))
            break
    if days is None:
        m = _DAYS_ZERO.search(text)
        if m:
            days = Hint("0", _line_of(text, m.start()))
    out["schedule_impact_days"] = days
    return out
