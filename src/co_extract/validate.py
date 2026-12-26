"""Rule checks beyond types: ranges and cross-field consistency.

Every returned string is "<code>: <message>" and forces needs_review.
"""
from __future__ import annotations

import math
import re
from datetime import date, timedelta
from typing import Any

KEY_FIELDS = ("change_order_number", "amount")  # many real change orders have no contract number
MIN_DATE = date(1990, 1, 1)
MAX_ABS_AMOUNT = 1e9
DAYS_RANGE = (-365, 1095)

_DEC = re.compile(r"\b(deductive|deduct(?:ion|ed)?|(?<!or )credit(?:ed)?|decrease[sd]?|reduction|reduced?)\b|\bsavings\b", re.I)
_INC = re.compile(r"\b(additive|increase[sd]?|add(?:ed|itional)?\s+(?:cost|charge|compensation))\b", re.I)
_MONEY_LINE = re.compile(r"(amount|price|sum|cost|total|\$|€|£)", re.I)
_NO_COST = re.compile(r"\b(no\s+(?:additional\s+)?(?:cost|charge)|time[- ]only|time extension only|at no cost)\b", re.I)
_NO_TIME = re.compile(r"\bno\s+(?:change|impact|extension|adjustment)\s+(?:in|to|of)\s+(?:the\s+)?(?:contract\s+)?(?:time|schedule|duration)", re.I)


_TOTAL = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d{2}")
_PRIOR_SUM = re.compile(r"prior to this change|current contract (?:amount|sum|price)", re.I)
_NEW_SUM = re.compile(r"new \(?contract|revised contract (?:amount|sum|price)|total after change", re.I)


def _stated_total(text: str, label: re.Pattern) -> float | None:
    """Last money-looking number on the first line carrying the label."""
    for line in text.split("\n"):
        if label.search(line):
            found = _TOTAL.findall(line)
            if found:
                return float(found[-1].replace(",", ""))
    return None


def sign_cue(text: str) -> str | None:
    """'increase' / 'decrease' if the money-related lines point one way, else None."""
    lines = " ".join(l for l in text.split("\n") if _MONEY_LINE.search(l))
    dec, inc = bool(_DEC.search(lines)), bool(_INC.search(lines))
    if dec and not inc:
        return "decrease"
    if inc and not dec:
        return "increase"
    return None


def validate(v: dict[str, Any], text: str, today: date | None = None) -> list[str]:
    today = today or date.today()
    out: list[str] = []

    d = v.get("date")
    if d is not None:
        dt = date.fromisoformat(d)
        if dt < MIN_DATE or dt > today + timedelta(days=30):
            out.append(f"date_out_of_range: {d} outside {MIN_DATE}..{today + timedelta(days=30)}")

    amt = v.get("amount")
    if amt is not None:
        if not math.isfinite(amt) or abs(amt) >= MAX_ABS_AMOUNT:
            out.append(f"amount_out_of_range: {amt}")
        cue = sign_cue(text)
        if amt > 0 and cue == "decrease":
            out.append("amount_sign_mismatch: amount is positive but the text reads like a deduction/credit")
        if amt < 0 and cue == "increase":
            out.append("amount_sign_mismatch: amount is negative but the text reads like an addition")

    prior, new = _stated_total(text, _PRIOR_SUM), _stated_total(text, _NEW_SUM)
    if amt is not None and prior is not None and new is not None and abs(prior + amt - new) > 0.01:
        out.append(f"arithmetic_mismatch: prior sum {prior:,.2f} + change {amt:,.2f} = {prior + amt:,.2f}, "
                   f"but the document states a new sum of {new:,.2f}")

    days = v.get("schedule_impact_days")
    if days is not None and not (DAYS_RANGE[0] <= days <= DAYS_RANGE[1]):
        out.append(f"days_out_of_range: {days} not in {DAYS_RANGE}")

    if amt == 0 and days == 0:
        out.append("no_op_change_order: amount and schedule impact are both 0")
    if amt not in (None, 0) and _NO_COST.search(text):
        out.append("amount_conflicts_with_text: text says no-cost / time-only but amount is non-zero")
    if days not in (None, 0) and _NO_TIME.search(text):
        out.append("days_conflict_with_text: text says no change in contract time but days is non-zero")

    if v.get("approval_status") == "approved" and d is None:
        out.append("approved_without_date: status is approved but no date found")
    co, ct = v.get("change_order_number"), v.get("contract_number")
    if co and ct and co == ct:
        out.append("co_number_equals_contract_number: likely a mix-up")
    desc = v.get("description")
    if desc is not None and len(desc) < 10:
        out.append("description_too_short")

    for k in KEY_FIELDS:
        if v.get(k) is None:
            out.append(f"missing_key_field: {k} not found")
    return out
