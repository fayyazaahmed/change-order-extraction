"""Confidence = evidence-based score, not the model's say-so.

For a non-null value:
    conf = 0.40*grounding + 0.35*agreement + 0.15*self_reported + 0.10*format
  grounding  : is the value (and the quote the model gave) actually present in the source text?
  agreement  : fraction of independent LLM samples that produced the same normalised value
               (fixed 0.7 when only one sample exists: we do not know)
  self       : the model's own 0-1 estimate (lowest weight; models are over-confident)
  format     : parsed cleanly
  caps       : grounding < 0.5 -> conf <= 0.5 ; unparseable -> conf <= 0.3
For a null value (field absent):
    conf = 0.25 + 0.7*agreement, and <= 0.35 if the independent regex extractor found a
    labelled candidate (the model may have missed a field that is there).
"""
from __future__ import annotations

import re
from datetime import date

from .normalize import (STATUS_SYNONYMS, amounts_in_text, find_dates, norm_text)

W_GROUND, W_AGREE, W_SELF, W_FORMAT = 0.40, 0.35, 0.15, 0.10
SINGLE_RUN_AGREEMENT = 0.7


def evidence_score(evidence: str | None, text_norm: str) -> float:
    if not evidence or not str(evidence).strip():
        return 0.0
    ev = norm_text(evidence)
    if not ev:
        return 0.0
    if ev in text_norm:
        return 1.0
    et, tt = set(ev.split()), set(text_norm.split())
    frac = len(et & tt) / len(et)
    return 0.5 * frac if frac >= 0.8 else 0.0


def _token_overlap(value_norm: str, text_norm: str) -> float:
    vt, tt = set(value_norm.split()), set(text_norm.split())
    return len(vt & tt) / len(vt) if vt else 0.0


def value_score(field: str, value, text: str, text_norm: str) -> float:
    if value is None:
        return 0.0
    if field in ("project_name", "contract_number", "change_order_number", "requested_by", "description"):
        nv = norm_text(value)
        if not nv:
            return 0.0
        if nv in text_norm:
            return 1.0
        frac = _token_overlap(nv, text_norm)
        return frac * 0.7 if frac >= 0.85 else 0.0
    if field == "amount":
        return 1.0 if abs(float(value)) in amounts_in_text(text) else 0.0
    if field == "date":
        return 1.0 if date.fromisoformat(value) in find_dates(text) else 0.0
    if field == "schedule_impact_days":
        v = abs(int(value))
        days = {int(m.group(1)) for m in re.finditer(
            r"(\d+)[^\w\n]{0,6}(?:calendar|working|business|consecutive)?\s*days?\b", text, re.I)}
        days |= {int(m.group(1)) * 7 for m in re.finditer(r"(\d+)\s*weeks?\b", text, re.I)}
        if v in days:
            return 1.0
        if v == 0 and re.search(r"\b(no|zero|none)\b[^\n]{0,40}\b(change|impact|extension|time|days?)\b", text, re.I):
            return 1.0
        if v == 0 and re.search(r"\b(?:will be|is|are|remains?)\s+(?:\w+\s+){0,2}unchanged\b", text, re.I):
            return 1.0
        # ticked form box, as rendered by ingest: "Contract time is: [[/Yes]] Unchanged"
        if v == 0 and re.search(r"\btime\b[^\n]{0,20}\[\[/(?:yes|on)\]\]\s*unchanged\b", text, re.I):
            return 1.0
        if re.search(rf"(?<![\d.,$]){v}(?![\d,]|\.\d)", text):
            return 0.5  # the number occurs, but not visibly attached to "days"
        return 0.0
    if field == "approval_status":
        return 1.0 if any(re.search(rf"\b{re.escape(s)}\b", text_norm) for s in STATUS_SYNONYMS[value]) else 0.0
    return 0.0


def grounding(field: str, value, evidence: str | None, text: str) -> float:
    text_norm = norm_text(text)
    return round(0.6 * value_score(field, value, text, text_norm)
                 + 0.4 * evidence_score(evidence, text_norm), 4)


def score_non_null(g: float, agreement: float, self_conf: float, fmt: float, parse_ok: bool) -> float:
    c = W_GROUND * g + W_AGREE * agreement + W_SELF * self_conf + W_FORMAT * fmt
    if g < 0.5:
        c = min(c, 0.5)
    if not parse_ok:
        c = min(c, 0.3)
    return round(max(0.0, min(0.99, c)), 2)  # never claim certainty


def score_null(agreement: float, hint_present: bool, parse_ok: bool = True) -> float:
    c = 0.25 + 0.7 * agreement
    if hint_present:
        c = min(c, 0.35)
    if not parse_ok:
        c = min(c, 0.3)
    return round(max(0.0, min(1.0, c)), 2)
