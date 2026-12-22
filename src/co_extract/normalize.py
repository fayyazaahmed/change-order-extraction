"""Canonicalise raw values (from the LLM or the heuristic extractor) per field type."""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from dateutil import parser as dateparser

FIELDS = (
    "project_name",
    "contract_number",
    "change_order_number",
    "date",
    "requested_by",
    "description",
    "amount",
    "schedule_impact_days",
    "approval_status",
)

STATUS_SYNONYMS: dict[str, list[str]] = {
    # order matters: "not approved" must be tested before "approved"
    "rejected": ["rejected", "denied", "declined", "disapproved", "not approved", "void"],
    "approved": ["approved", "accepted", "executed", "authorized", "authorised", "signed off"],
    "pending": ["pending", "submitted", "under review", "in review", "awaiting", "draft",
                "proposed", "for approval", "open"],
}

NULL_TOKENS = {"", "n/a", "na", "none", "null", "nil", "-", "--", "unknown", "tbd",
               "not provided", "not stated", "not specified"}

MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sept|sep|oct|nov|dec"
DATE_CANDIDATES = [
    r"\b\d{4}[-/.]\d{1,2}[-/.]\d{1,2}\b",
    r"\b\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}\b",
    rf"\b(?:{MONTHS})[a-z]*\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}\b",
    rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{MONTHS})[a-z]*\.?,?\s+\d{{4}}\b",
]


@dataclass
class Norm:
    value: Any
    ok: bool = True            # False: model gave something we could not parse
    ambiguous: bool = False    # e.g. 03/04/2025 could be Mar 4 or Apr 3
    notes: list[str] = field(default_factory=list)


def norm_text(s: Any) -> str:
    s = unicodedata.normalize("NFKC", str(s)).lower()
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


# ---------------------------------------------------------------- dates
def parse_date(raw: str) -> tuple[date | None, bool]:
    s = raw.strip().rstrip(".,;")
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s)
    if m:
        try:
            return date(int(m[1]), int(m[2]), int(m[3])), False
        except ValueError:
            return None, False
    m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", s)
    if m:
        a, b, y = int(m[1]), int(m[2]), int(m[3])
        if y < 100:
            y += 2000 if y < 70 else 1900
        ambiguous = False
        if a > 12 and b <= 12:
            day, month = a, b
        elif b > 12 and a <= 12:
            month, day = a, b
        else:
            month, day = a, b  # assume US month-first; flag if it matters
            ambiguous = a != b and a <= 12 and b <= 12
        try:
            return date(y, month, day), ambiguous
        except ValueError:
            return None, False
    try:
        dt = dateparser.parse(s, dayfirst=False, fuzzy=False, default=datetime(1900, 1, 1))
    except (ValueError, OverflowError, TypeError):
        return None, False
    if dt.year == 1900 and "1900" not in s:
        return None, False  # no year given -> do not guess
    return dt.date(), False


def find_dates(text: str) -> set[date]:
    found: set[date] = set()
    for pat in DATE_CANDIDATES:
        for m in re.finditer(pat, text, flags=re.I):
            d, _ = parse_date(m.group(0))
            if d:
                found.add(d)
    return found


# ---------------------------------------------------------------- money
def parse_money(raw: Any) -> float | None:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return round(float(raw), 2) if math.isfinite(raw) else None
    s = str(raw).strip()
    if not s:
        return None
    low = s.lower()
    neg = bool(
        re.search(r"\(\s*[^)]*\d[^)]*\)", s)
        or re.search(r"(^|\s|\()[-\u2212\u2013]\s*[$€£]?\s*\d", s)
        or re.search(r"\d\s*-\s*$", s)
        or re.search(r"\bcr\b", low)
        or re.search(r"\b(decrease\w*|deduct\w*|credit\w*|reduc\w*)\b", low)
    )
    m = re.search(r"\d[\d,\.]*", s)
    if not m:
        return None
    num = m.group(0).rstrip(",.")
    if "," in num and "." in num:
        if num.rfind(",") > num.rfind("."):
            num = num.replace(".", "").replace(",", ".")
        else:
            num = num.replace(",", "")
    elif "," in num:
        parts = num.split(",")
        num = num.replace(",", ".") if len(parts) == 2 and len(parts[1]) in (1, 2) else num.replace(",", "")
    try:
        v = float(num)
    except ValueError:
        return None
    return round(-v if neg else v, 2)


def amounts_in_text(text: str) -> set[float]:
    out: set[float] = set()
    for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", text):
        v = parse_money(m.group(0))
        if v is not None:
            out.add(abs(v))
    return out


# ---------------------------------------------------------------- days
def parse_days(raw: Any) -> int | None:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        if isinstance(raw, float) and not raw.is_integer():
            return None
        return int(raw)
    s = str(raw).strip().lower()
    m = re.search(r"(\()?\s*([-\u2212\u2013])?\s*(\d+(?:\.\d+)?)", s)
    if not m:
        if re.search(r"\b(no|zero|none|nil)\b", s):
            return 0
        return None
    n = float(m.group(3))
    if re.search(r"\bweeks?\b", s):
        n *= 7
    if not float(n).is_integer():
        return None
    neg = bool(m.group(1) or m.group(2) or re.search(r"\b(reduc\w*|decreas\w*|deduct\w*|accelerat\w*)\b", s))
    return int(-n if neg else n)


# ---------------------------------------------------------------- status
def parse_status(raw: Any) -> str | None:
    s = norm_text(raw)
    for canonical in ("rejected", "approved", "pending"):
        for syn in STATUS_SYNONYMS[canonical]:
            if re.search(rf"\b{re.escape(syn)}\b", s):
                return canonical
    return None


# ---------------------------------------------------------------- dispatcher
def _clean_str(raw: Any) -> str | None:
    s = re.sub(r"\s+", " ", str(raw)).strip().strip(",;|")
    return None if s.lower() in NULL_TOKENS else s


def normalize_field(name: str, raw: Any) -> Norm:
    if raw is None or (isinstance(raw, str) and raw.strip().lower() in NULL_TOKENS - {"none"}):
        return Norm(None)
    if name == "date":
        d, amb = parse_date(str(raw))
        if d is None:
            return Norm(None, ok=False, notes=[f"unparseable date {raw!r}"])
        return Norm(d.isoformat(), ambiguous=amb, notes=["ambiguous_date"] if amb else [])
    if name == "amount":
        v = parse_money(raw)
        if v is None:
            return Norm(None, ok=False, notes=[f"unparseable amount {raw!r}"])
        return Norm(int(v) if float(v).is_integer() else v)
    if name == "schedule_impact_days":
        v = parse_days(raw)
        if v is None:
            return Norm(None, ok=False, notes=[f"unparseable days {raw!r}"])
        return Norm(v)
    if name == "approval_status":
        v = parse_status(raw)
        if v is None:
            return Norm(None, ok=False, notes=[f"unrecognised status {raw!r}"])
        return Norm(v)
    s = _clean_str(raw)
    if s is None:
        return Norm(None)
    if name in ("contract_number", "change_order_number"):
        s = re.sub(r"^(?:no\.?|number|#)\s*", "", s, flags=re.I).strip()
    return Norm(s or None)
