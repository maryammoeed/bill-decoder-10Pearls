"""Deterministic clean-up of the model's raw reading into the Level 1 schema.

The model is asked to copy values *as printed* (strings like "Rs. 19,964" or
"38209CR"). Everything rule-based — number parsing, credit signs, date
formats, type enums, skipping zero lines, PII exclusion — happens here in
plain Python, so the rules in the participant guide are applied the same way
on every bill.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

PROVIDERS = {"KE", "LESCO", "IESCO"}
CHARGE_TYPES = {
    "energy", "fixed", "fpa", "quarterly_adjustment", "surcharge",
    "meter_rent", "subsidy", "other",
}
TAX_TYPES = {"gst", "electricity_duty", "income_tax", "municipal_tax", "other_tax"}

# Exact key order of the Level 1 JSON in the participant guide (section 5.1).
LEVEL1_KEYS = [
    "provider", "tariff", "sanctioned_load_kw", "bill_month", "reading_date",
    "issue_date", "due_date", "previous_reading", "current_reading",
    "units_consumed", "charges", "total_charges", "taxes", "total_taxes",
    "current_bill", "arrears", "payable_within_due_date", "payable_after_due_date",
]

_NULL_TOKENS = {
    "", "-", "--", "—", "n/a", "na", "nil", "null", "none", "blank",
    "redacted", "unreadable", "not printed", "not to be paid",
}

_MONTHS = {
    m: i for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"],
        start=1,
    )
}


# --------------------------------------------------------------------------- numbers
def parse_amount(raw: Any) -> float | int | None:
    """Turn a printed amount into a number.

    'Rs. 19,964' -> 19964, '38209CR' -> -38209, '(1,442.74)' -> -1442.74,
    '-0.53' -> -0.53, '' / '-' / None -> None. Values are never rounded beyond
    removing a meaningless '.0'.
    """
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return _tidy(float(raw))
    s = str(raw).strip()
    if s.lower() in _NULL_TOKENS:
        return None
    # "39411 / 2": LESCO/IESCO print "ARREAR / AGE" (amount / months outstanding); keep the amount.
    m = re.fullmatch(r"(.*\d.*?)\s*/\s*\d{1,3}", s)
    if m:
        s = m.group(1).strip()
    negative = False
    # Credit markers: trailing/leading CR or Cr, parentheses, leading minus.
    if re.search(r"\bcr\.?\s*$", s, re.I) or re.search(r"\d\s*cr\.?$", s, re.I):
        negative = True
        s = re.sub(r"cr\.?\s*$", "", s, flags=re.I)
    if re.match(r"^\s*cr\b", s, re.I):
        negative = True
        s = re.sub(r"^\s*cr\.?", "", s, flags=re.I)
    if s.startswith("(") and s.endswith(")"):
        negative = True
        s = s[1:-1]
    s = re.sub(r"(?i)rs\.?|pkr|kwh|kw|units?|/-", "", s)
    s = s.replace(",", "").replace(" ", "").replace("−", "-")
    if s.startswith("-"):
        negative = True
        s = s[1:]
    s = s.lstrip("+")
    m = re.fullmatch(r"\d+(\.\d+)?|\.\d+", s)
    if not m:
        # Last resort: a single clean number embedded in the text, e.g. "3 KW".
        nums = re.findall(r"\d+(?:\.\d+)?", s)
        if len(nums) != 1:
            return None
        s = nums[0]
    value = float(s)
    return _tidy(-value if negative else value)


def _tidy(value: float) -> float | int:
    if value == int(value) and abs(value) < 1e15:
        return int(value)
    return round(value, 6)


# --------------------------------------------------------------------------- dates
def _year(y: str) -> int:
    n = int(y)
    return 2000 + n if n < 100 else n


def parse_date(raw: Any) -> str | None:
    """Return YYYY-MM-DD for the date formats printed on PK electricity bills."""
    if raw is None:
        return None
    s = str(raw).strip()
    if s.lower() in _NULL_TOKENS:
        return None
    s = re.sub(r"(?i)(\d)(st|nd|rd|th)\b", r"\1", s)
    s = re.sub(r"(?i)^(till|upto|up to|after|due)\s+", "", s).strip()
    # ISO already
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        return _safe_date(int(m[1]), int(m[2]), int(m[3]))
    # 22 Sep 2026 / 22-Sep-26 / 22 SEP 26
    m = re.fullmatch(r"(\d{1,2})[\s\-/.]*([A-Za-z]{3,9})[\s\-/.,]*(\d{2,4})", s)
    if m and m[2][:3].lower() in _MONTHS:
        return _safe_date(_year(m[3]), _MONTHS[m[2][:3].lower()], int(m[1]))
    # Sep 22, 2026
    m = re.fullmatch(r"([A-Za-z]{3,9})[\s\-/.]*(\d{1,2}),?[\s\-/.]*(\d{2,4})", s)
    if m and m[1][:3].lower() in _MONTHS:
        return _safe_date(_year(m[3]), _MONTHS[m[1][:3].lower()], int(m[2]))
    # 22/09/2026 or 22-09-26 (Pakistani bills are day-first)
    m = re.fullmatch(r"(\d{1,2})[\-/.](\d{1,2})[\-/.](\d{2,4})", s)
    if m:
        return _safe_date(_year(m[3]), int(m[2]), int(m[1]))
    return None


def _safe_date(y: int, mo: int, d: int) -> str | None:
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


def parse_month(raw: Any) -> str | None:
    """Return YYYY-MM for 'MAR 2026', 'Apr-26', 'Sep25', '03/26', '2026-03'."""
    if raw is None:
        return None
    s = str(raw).strip()
    if s.lower() in _NULL_TOKENS:
        return None
    m = re.fullmatch(r"(\d{4})-(\d{1,2})(?:-\d{1,2})?", s)
    if m and 1 <= int(m[2]) <= 12:
        return f"{int(m[1]):04d}-{int(m[2]):02d}"
    m = re.fullmatch(r"([A-Za-z]{3,9})[\s\-/.,']*(\d{2,4})", s)
    if m and m[1][:3].lower() in _MONTHS:
        return f"{_year(m[2]):04d}-{_MONTHS[m[1][:3].lower()]:02d}"
    m = re.fullmatch(r"(\d{1,2})[\-/.](\d{2,4})", s)
    if m and 1 <= int(m[1]) <= 12:
        return f"{_year(m[2]):04d}-{int(m[1]):02d}"
    return None


def shift_month(ym: str, delta: int) -> str:
    y, m = int(ym[:4]), int(ym[5:7])
    idx = y * 12 + (m - 1) + delta
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def month_label(ym: str | None) -> str:
    if not ym:
        return "unknown month"
    return datetime.strptime(ym + "-01", "%Y-%m-%d").strftime("%B %Y")


# --------------------------------------------------------------------------- provider
def provider_from_bill_id(bill_id: str | None) -> str | None:
    if not bill_id:
        return None
    prefix = bill_id.split("_")[0].upper()
    return {"KESC": "KE", "KE": "KE", "LESCO": "LESCO", "IESCO": "IESCO"}.get(prefix)


def normalize_provider(raw: Any, bill_id: str | None = None) -> str | None:
    from_id = provider_from_bill_id(bill_id)
    if from_id:
        return from_id  # file naming is authoritative per the guide
    if raw is None:
        return None
    s = str(raw).upper()
    if "LESCO" in s or "LAHORE" in s:
        return "LESCO"
    if "IESCO" in s or "ISLAMABAD" in s:
        return "IESCO"
    if s in {"KE", "KESC"} or "K-ELECTRIC" in s or "K ELECTRIC" in s or "KARACHI" in s:
        return "KE"
    return None


# --------------------------------------------------------------------------- lines
def _norm_type(raw: Any, allowed: set[str], fallback: str) -> str:
    t = str(raw or "").strip().lower().replace(" ", "_").replace("-", "_")
    aliases = {
        "fca": "fpa", "fuel_adjustment": "fpa", "fuel_price_adjustment": "fpa",
        "qta": "quarterly_adjustment", "uqa": "quarterly_adjustment",
        "sales_tax": "gst", "ed": "electricity_duty", "tv_fee": "other_tax",
        "ptv_fee": "other_tax", "further_tax": "other_tax", "extra_tax": "other_tax",
        "muct": "municipal_tax", "rent": "meter_rent",
    }
    t = aliases.get(t, t)
    return t if t in allowed else fallback


def normalize_lines(lines: Any, allowed: set[str], fallback: str) -> list[dict]:
    out: list[dict] = []
    for line in lines or []:
        if not isinstance(line, dict):
            continue
        amount = parse_amount(line.get("amount"))
        if amount is None or amount == 0:
            continue  # guide: skip blank lines and lines printed as 0
        ltype = _norm_type(line.get("type"), allowed, fallback)
        if ltype == "subsidy" and amount > 0:
            amount = -amount  # guide: subsidies are recorded as negative
        out.append({"type": ltype, "amount": amount})
    return out


# --------------------------------------------------------------------------- main entry
def to_level1(reading: dict, bill_id: str | None = None) -> dict:
    """Map the model's raw reading to the exact Level 1 JSON object."""
    late_amounts = [parse_amount(x) for x in _as_list(reading.get("payable_after_due_date_values"))]
    late_amounts = [x for x in late_amounts if x is not None]
    single_after = parse_amount(reading.get("payable_after_due_date"))
    if single_after is not None:
        late_amounts.append(single_after)
    # Guide: "If several late amounts are shown, use the highest".
    payable_after = max(late_amounts) if late_amounts else None

    taxes = normalize_lines(reading.get("taxes"), TAX_TYPES, "other_tax")
    level1 = {
        "provider": normalize_provider(reading.get("provider"), bill_id),
        "tariff": _clean_str(reading.get("tariff")),
        "sanctioned_load_kw": parse_amount(reading.get("sanctioned_load_kw")),
        "bill_month": parse_month(reading.get("bill_month")),
        "reading_date": parse_date(reading.get("reading_date")),
        "issue_date": parse_date(reading.get("issue_date")),
        "due_date": parse_date(reading.get("due_date")),
        "previous_reading": parse_amount(reading.get("previous_reading")),
        "current_reading": parse_amount(reading.get("current_reading")),
        "units_consumed": parse_amount(reading.get("units_consumed")),
        "charges": normalize_lines(reading.get("charges"), CHARGE_TYPES, "other"),
        "total_charges": parse_amount(reading.get("total_charges")),
        "taxes": taxes,
        "total_taxes": parse_amount(reading.get("total_taxes")),
        "current_bill": parse_amount(reading.get("current_bill")),
        "arrears": parse_amount(reading.get("arrears")),
        "payable_within_due_date": parse_amount(reading.get("payable_within_due_date")),
        "payable_after_due_date": payable_after,
    }
    return {k: level1[k] for k in LEVEL1_KEYS}


def _as_list(v: Any) -> list:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _clean_str(v: Any) -> str | None:
    if v is None:
        return None
    s = re.sub(r"\s+", " ", str(v)).strip()
    return None if s.lower() in _NULL_TOKENS else s


def normalize_history(rows: Any) -> list[dict]:
    """Clean the usage/payment history table; one row per month, newest last."""
    by_month: dict[str, dict] = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        ym = parse_month(row.get("month"))
        if not ym:
            continue
        clean = {
            "month": ym,
            "units": parse_amount(row.get("units")),
            "billed_amount": parse_amount(row.get("billed_amount")),
            "payment": parse_amount(row.get("payment")),
            "pay_date": parse_date(row.get("pay_date")),
            "status": _clean_str(row.get("status")),
        }
        prev = by_month.get(ym, {})
        # Merge (KE prints units and payments in two separate tables).
        by_month[ym] = {k: (clean[k] if clean[k] is not None else prev.get(k)) for k in clean}
    return [by_month[k] for k in sorted(by_month)]
