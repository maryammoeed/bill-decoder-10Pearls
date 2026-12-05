"""Exact statistics computed in code from the bill, handed to the model for Level 2.

The model is good at language and at choosing what matters; code is better at
arithmetic. Everything numeric that the recurring questions rely on (averages,
peaks, seasonal totals, payment gaps, simple estimates) is computed here.
"""
from __future__ import annotations

from typing import Any

from .normalize import month_label, shift_month


def _r(x: float | None, n: int = 2):
    if x is None:
        return None
    v = round(x, n)
    return int(v) if v == int(v) else v


def _pct(part, whole):
    if part is None or whole in (None, 0):
        return None
    return _r(100 * part / whole, 1)


def _stats(points: list[tuple[str, float]]) -> dict | None:
    if not points:
        return None
    vals = [u for _, u in points]
    hi, lo = max(vals), min(vals)
    return {
        "months_with_data": len(points),
        "months": [f"{month_label(m)}: {u}" for m, u in points],
        "total_units": _r(sum(vals)),
        "average_units": _r(sum(vals) / len(vals)),
        "highest": {"units": hi, "months": [month_label(m) for m, u in points if u == hi]},
        "lowest": {"units": lo, "months": [month_label(m) for m, u in points if u == lo]},
    }


def compute(level1: dict, extras: dict) -> dict[str, Any]:
    bm = level1.get("bill_month")
    cur_units = level1.get("units_consumed")
    history = extras.get("history") or []
    units = {h["month"]: h["units"] for h in history if h.get("units") is not None}
    in_history = bm in units if bm else False
    if bm and cur_units is not None and not in_history:
        units[bm] = cur_units
    out: dict[str, Any] = {"bill_month": month_label(bm) if bm else None,
                           "current_month_units": cur_units if cur_units is not None else units.get(bm) if bm else None,
                           "history_months_shown": [month_label(h["month"]) for h in history],
                           "history_includes_current_month": in_history}
    if not bm:
        out["note"] = "Bill month unknown, so month-based comparisons could not be computed."
        return out
    cur = out["current_month_units"]

    prev12 = [(m, units[m]) for m in (shift_month(bm, -k) for k in range(12, 0, -1)) if m in units]
    incl12 = [(m, units[m]) for m in (shift_month(bm, -k) for k in range(11, -1, -1)) if m in units]
    out["previous_12_months_excluding_current"] = _stats(prev12)
    out["last_12_months_including_current"] = _stats(incl12)

    # Same month last year
    ly = shift_month(bm, -12)
    if ly in units and cur is not None:
        out["same_month_last_year"] = {"month": month_label(ly), "units": units[ly], "current_units": cur,
                                       "difference": _r(cur - units[ly]), "percent_change": _pct(cur - units[ly], units[ly])}
    else:
        out["same_month_last_year"] = {"month": month_label(ly), "available": False}

    # Current vs average
    if prev12 and cur is not None:
        avg = sum(u for _, u in prev12) / len(prev12)
        out["current_vs_previous_12_avg"] = {"average": _r(avg), "current": cur, "difference": _r(cur - avg),
                                             "percent_difference": _pct(cur - avg, avg)}

    # Seasons: latest occurrence of each month at or before the bill month
    def latest(month_no: int):
        for k in range(0, 24):
            m = shift_month(bm, -k)
            if int(m[5:7]) == month_no and m in units:
                return m, units[m]
        return None

    summer = [p for p in (latest(6), latest(7), latest(8)) if p]
    winter = [p for p in (latest(12), latest(1), latest(2)) if p]
    season: dict[str, Any] = {
        "summer_jun_aug": [f"{month_label(m)}: {u}" for m, u in summer],
        "winter_dec_feb": [f"{month_label(m)}: {u}" for m, u in winter],
    }
    if summer and winter:
        s_tot, w_tot = sum(u for _, u in summer), sum(u for _, u in winter)
        s_avg, w_avg = s_tot / len(summer), w_tot / len(winter)
        season.update({"summer_total": _r(s_tot), "winter_total": _r(w_tot), "total_difference": _r(s_tot - w_tot),
                       "summer_monthly_avg": _r(s_avg), "winter_monthly_avg": _r(w_avg),
                       "avg_difference_per_month": _r(s_avg - w_avg),
                       "complete": len(summer) == 3 and len(winter) == 3})
    out["seasonal"] = season

    # Recent trend
    last3 = incl12[-3:] if cur is not None else prev12[-3:]
    out["last_3_months"] = {
        "months": [f"{month_label(m)}: {u}" for m, u in last3],
        "direction": _direction([u for _, u in last3]),
        "previous_3_before_current": [f"{month_label(m)}: {u}" for m, u in prev12[-3:]],
    }

    # Next month estimates
    nm = shift_month(bm, 1)
    nm_ly = shift_month(nm, -12)
    est = {"next_month": month_label(nm)}
    if nm_ly in units:
        est["same_month_last_year"] = {"month": month_label(nm_ly), "units": units[nm_ly]}
        if ly in units and units[ly]:
            # seasonal naive scaled by this year's change vs last year
            factor = (cur / units[ly]) if cur is not None else None
            if factor is not None and units[ly] > 0 and cur > 0:
                est["seasonal_scaled_by_yearly_change"] = _r(units[nm_ly] * factor, 0)
    if incl12:
        est["average_last_12_including_current"] = _r(sum(u for _, u in incl12) / len(incl12), 0)
    if len(incl12) >= 3:
        est["average_last_3"] = _r(sum(u for _, u in incl12[-3:]) / 3, 0)
    out["next_month_estimates"] = est

    # Money
    cb = level1.get("current_bill")
    money: dict[str, Any] = {"current_bill": cb}
    if cb is not None and cur:
        rate = cb / cur
        money["effective_cost_per_unit_this_bill"] = _r(rate)
        prev_m = shift_month(bm, -1)
        if prev_m in units:
            money["if_same_units_as_previous_month"] = {
                "previous_month": month_label(prev_m), "units": units[prev_m],
                "estimate_at_this_bills_cost_per_unit": _r(units[prev_m] * rate),
            }
        if incl12:
            avg_u = sum(u for _, u in incl12) / len(incl12)
            money["monthly_set_aside_estimate_from_avg_units"] = _r(avg_u * rate)
    billed = {h["month"]: h["billed_amount"] for h in history if h.get("billed_amount") is not None}
    if bm and cb is not None and bm not in billed:
        billed[bm] = cb
    window = [(m, billed[m]) for m in (shift_month(bm, -k) for k in range(11, -1, -1)) if m in billed]
    if window:
        money["billed_amounts_last_12_including_current"] = {
            "months_with_data": len(window),
            "months": [f"{month_label(m)}: {a}" for m, a in window],
            "total": _r(sum(a for _, a in window)), "monthly_average": _r(sum(a for _, a in window) / len(window)),
        }
    tt = level1.get("total_taxes")
    if tt is not None and cb:
        money["taxes_share_of_current_bill_percent"] = _pct(tt, cb)
    out["money"] = money

    # Payments
    pay_rows = [h for h in history if h.get("billed_amount") is not None or h.get("payment") is not None]
    if pay_rows:
        unpaid, partial, paid = [], [], []
        for h in pay_rows:
            b, p = h.get("billed_amount"), h.get("payment")
            label = month_label(h["month"])
            if b is not None and b <= 0:
                paid.append(f"{label}: bill {b} (credit, nothing to pay)")
            elif p in (None, 0):
                unpaid.append(f"{label}: bill {b}, payment {'blank' if p is None else 0}")
            elif b is not None and p < b - 1:
                partial.append(f"{label}: bill {b}, paid {p}")
            else:
                paid.append(f"{label}: bill {b}, paid {p}")
        out["payments"] = {"months_with_billing_or_payment_data": len(pay_rows),
                           "paid_in_full_or_more": paid, "no_payment_shown": unpaid, "paid_less_than_bill": partial,
                           "total_billed": _r(sum(h["billed_amount"] for h in pay_rows if h.get("billed_amount") is not None)),
                           "total_paid": _r(sum(h["payment"] for h in pay_rows if h.get("payment") is not None))}
    else:
        out["payments"] = {"months_with_billing_or_payment_data": 0, "note": "No payment history printed."}
    return out


def _direction(vals: list[float]) -> str:
    if len(vals) < 2:
        return "not enough data"
    if all(b > a for a, b in zip(vals, vals[1:])):
        return "rising each month"
    if all(b < a for a, b in zip(vals, vals[1:])):
        return "falling each month"
    if vals[-1] > vals[0]:
        return "up overall (not steadily)"
    if vals[-1] < vals[0]:
        return "down overall (not steadily)"
    return "flat overall"
