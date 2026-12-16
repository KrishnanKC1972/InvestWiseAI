"""Deterministic financial mathematics used by the wealth-management modules.

All outputs are calculations from supplied inputs. Nothing here fetches data,
and missing inputs return ``None`` rather than an estimate.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import date, datetime
from typing import Any, Iterable


def parse_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d-%b-%Y", "%b %d, %Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def years_between(start: date | None, end: date | None) -> float | None:
    if not start or not end:
        return None
    return max(0.0, (end - start).days / 365.25)


def months_between(start: date | None, end: date | None) -> int | None:
    if not start or not end:
        return None
    return max(0, (end.year - start.year) * 12 + (end.month - start.month))


def mask_identifier(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    if not cleaned:
        return None
    if len(cleaned) <= 4:
        return "X" * len(cleaned)
    return "XXXX" + cleaned[-4:]


def hash_identifier(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip().upper()
    if not cleaned:
        return None
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()


def safe_json_load(text: str | None, default: Any = None) -> Any:
    if not text:
        return default
    try:
        return json.loads(text)
    except (TypeError, json.JSONDecodeError):
        return default


def round2(value: float | None) -> float | None:
    return round(value, 2) if value is not None and not math.isnan(value) else None


def cagr(start_value: float | None, end_value: float | None, years: float | None) -> float | None:
    if start_value in (None, 0) or end_value is None or years in (None, 0):
        return None
    if start_value <= 0 or end_value < 0 or years <= 0:
        return None
    return round(((end_value / start_value) ** (1 / years) - 1) * 100, 2)


def _xnpv(rate: float, cashflows: list[tuple[date, float]]) -> float:
    first = cashflows[0][0]
    return sum(cf / ((1 + rate) ** ((when - first).days / 365.25)) for when, cf in cashflows)


def xirr(cashflows: Iterable[tuple[date, float]]) -> float | None:
    """Annualised internal rate of return for dated cashflows (percent)."""
    flows = sorted(
        [(parse_date(when), float(amount)) for when, amount in cashflows if parse_date(when)],
        key=lambda item: item[0],
    )
    if len(flows) < 2:
        return None
    if not any(amount < 0 for _, amount in flows) or not any(amount > 0 for _, amount in flows):
        return None
    # Bisection is slower than Newton but robust for irregular cashflows.
    low, high = -0.9999, 10.0
    f_low = _xnpv(low, flows)
    f_high = _xnpv(high, flows)
    if f_low * f_high > 0:
        return None
    for _ in range(200):
        mid = (low + high) / 2
        f_mid = _xnpv(mid, flows)
        if abs(f_mid) < 1e-7:
            return round(mid * 100, 2)
        if f_low * f_mid < 0:
            high, f_high = mid, f_mid
        else:
            low, f_low = mid, f_mid
    return round(((low + high) / 2) * 100, 2)


def future_value_lumpsum(amount: float, years: float, annual_return_pct: float) -> float:
    return amount * ((1 + annual_return_pct / 100) ** years)


def future_value_sip(monthly: float, years: float, annual_return_pct: float) -> float:
    if monthly <= 0 or years <= 0:
        return 0.0
    months = int(round(years * 12))
    r = annual_return_pct / 100 / 12
    if abs(r) < 1e-9:
        return monthly * months
    return monthly * (((1 + r) ** months - 1) / r) * (1 + r)


def required_monthly_sip(target: float, years: float, annual_return_pct: float) -> float | None:
    if target <= 0:
        return 0.0
    if years <= 0:
        return None
    months = int(round(years * 12))
    r = annual_return_pct / 100 / 12
    if abs(r) < 1e-9:
        return round(target / months, 2)
    factor = (((1 + r) ** months - 1) / r) * (1 + r)
    return round(target / factor, 2) if factor else None


def pv_growing_annuity(
    first_payment: float, years: int, discount_pct: float, growth_pct: float
) -> float:
    """PV of payments at the end of each year, growing annually."""
    if first_payment <= 0 or years <= 0:
        return 0.0
    r = discount_pct / 100
    g = growth_pct / 100
    total = 0.0
    for year in range(1, years + 1):
        payment = first_payment * ((1 + g) ** (year - 1))
        total += payment / ((1 + r) ** year)
    return total


def loan_emi(principal: float, annual_rate_pct: float, months: int) -> float | None:
    if principal <= 0 or months <= 0:
        return None
    r = annual_rate_pct / 100 / 12
    if abs(r) < 1e-9:
        return round(principal / months, 2)
    factor = (1 + r) ** months
    return round(principal * r * factor / (factor - 1), 2)


def amortization_summary(
    outstanding: float, annual_rate_pct: float, months: int, emi: float | None = None
) -> dict:
    monthly_rate = annual_rate_pct / 100 / 12
    payment = emi or loan_emi(outstanding, annual_rate_pct, months)
    if not payment or outstanding <= 0 or months <= 0:
        return {
            "emi": payment, "months": months, "total_payment": None,
            "total_interest": None, "schedule": [],
        }
    schedule = []
    balance = outstanding
    total_interest = 0.0
    total_principal = 0.0
    months_paid = 0
    year_interest = 0.0
    year_principal = 0.0
    year = 1
    for month in range(1, months + 1):
        interest = balance * monthly_rate
        principal = min(balance, payment - interest)
        if principal <= 0:
            break
        balance -= principal
        months_paid += 1
        total_principal += principal
        total_interest += interest
        year_interest += interest
        year_principal += principal
        if month % 12 == 0 or month == months or balance <= 1e-6:
            schedule.append(
                {
                    "year": year,
                    "interest": round(year_interest, 2),
                    "principal": round(year_principal, 2),
                    "balance": round(max(0.0, balance), 2),
                }
            )
            year += 1
            year_interest = 0.0
            year_principal = 0.0
        if balance <= 1e-6:
            break
    return {
        "emi": round(payment, 2),
        "months": months,
        "months_paid": months_paid,
        "remaining_balance": round(max(0.0, balance), 2),
        "fully_amortized": balance <= 1e-6,
        "total_payment": round(total_interest + total_principal, 2),
        "total_interest": round(total_interest, 2),
        "schedule": schedule,
    }


def safe_percent(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator in (None, 0):
        return None
    return round(numerator / denominator * 100, 2)
