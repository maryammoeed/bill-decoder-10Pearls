"""Consistency checks on an extracted bill.

These checks never change a value (the guide says to extract amounts as
printed). They detect likely misreads, which trigger one focused re-read of
the bill by the model, and they are shown in the app so a user can see how
much to trust the numbers.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Check:
    name: str
    ok: bool
    detail: str

    def as_dict(self) -> dict:
        return {"name": self.name, "ok": self.ok, "detail": self.detail}


def _close(a: float, b: float, tol: float) -> bool:
    return abs(a - b) <= tol


def _fmt(x) -> str:
    return f"{x:,.2f}".rstrip("0").rstrip(".") if isinstance(x, (int, float)) else str(x)


def run_checks(l1: dict) -> list[Check]:
    checks: list[Check] = []

    prev, cur, units = l1.get("previous_reading"), l1.get("current_reading"), l1.get("units_consumed")
    if None not in (prev, cur, units):
        diff = cur - prev
        # A multiplying factor can scale units, so accept an exact integer multiple too.
        ok = _close(diff, units, 1.0) or (diff > 0 and units > 0 and abs(units / diff - round(units / diff)) < 0.01)
        checks.append(Check("readings", ok, f"current {_fmt(cur)} - previous {_fmt(prev)} = {_fmt(diff)}; units {_fmt(units)}"))

    charges, total_c = l1.get("charges") or [], l1.get("total_charges")
    if charges and total_c is not None:
        s = sum(c["amount"] for c in charges)
        fpa = sum(c["amount"] for c in charges if c["type"] == "fpa")
        # Summary-style bills print FPA beside the breakdown although it is already in the total.
        ok = _close(s, total_c, 2.0) or (fpa and _close(s - fpa, total_c, 2.0))
        checks.append(Check("charges_sum", bool(ok), f"sum of charge lines {_fmt(s)}; printed total {_fmt(total_c)}"))

    taxes, total_t = l1.get("taxes") or [], l1.get("total_taxes")
    if taxes and total_t is not None:
        s = sum(t["amount"] for t in taxes)
        checks.append(Check("taxes_sum", _close(s, total_t, 2.0), f"sum of tax lines {_fmt(s)}; printed total {_fmt(total_t)}"))

    cb = l1.get("current_bill")
    if None not in (total_c, total_t, cb):
        checks.append(Check("current_bill", _close(total_c + total_t, cb, 2.0),
                            f"charges {_fmt(total_c)} + taxes {_fmt(total_t)} = {_fmt(total_c + total_t)}; current bill {_fmt(cb)}"))

    within, after = l1.get("payable_within_due_date"), l1.get("payable_after_due_date")
    if cb is not None and within is not None:
        arrears = l1.get("arrears") or 0
        fpa = sum(c["amount"] for c in charges if c["type"] == "fpa")
        # LESCO/IESCO summary bills add "Total FPA" on top of the current bill.
        # Installments/adjustments can also apply, so a mismatch is a warning, not proof.
        ok = _close(cb + arrears, within, 2.0) or (fpa and _close(cb + arrears + fpa, within, 2.0))
        checks.append(Check("payable_within", bool(ok),
                            f"current bill {_fmt(cb)} + arrears {_fmt(arrears)} = {_fmt(cb + arrears)}; payable {_fmt(within)}"))
    if within is not None and after is not None:
        checks.append(Check("late_amount", after >= within, f"payable after due date {_fmt(after)} vs within {_fmt(within)}"))

    issue, due, reading = l1.get("issue_date"), l1.get("due_date"), l1.get("reading_date")
    if issue and due:
        checks.append(Check("dates_order", due >= issue, f"issue {issue}, due {due}"))
    if issue and reading:
        checks.append(Check("reading_before_issue", reading <= issue, f"reading {reading}, issue {issue}"))
    bm = l1.get("bill_month")
    if bm and issue:
        ok = issue[:7] >= bm  # bills are issued in or after the billing month
        checks.append(Check("bill_month", ok, f"bill month {bm}, issued {issue}"))

    return checks


def failed(checks: list[Check]) -> list[Check]:
    return [c for c in checks if not c.ok]
