"""Loans and financial liabilities: CRUD, amortisation and management rules."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from ..config import settings
from .finance_math import (
    amortization_summary,
    hash_identifier,
    loan_emi,
    mask_identifier,
    months_between,
    parse_date,
)

LOAN_LABELS = {
    "home": "Home loan",
    "personal": "Personal loan",
    "vehicle": "Vehicle loan",
    "education": "Education loan",
    "business": "Business loan",
    "other": "Other loan",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _f(value) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(str(value).replace(",", "").replace("₹", "").strip())
    except (TypeError, ValueError):
        return None


def serialize_loan(row) -> dict:
    item = dict(row)
    item.pop("loan_account_hash", None)
    return item


LOAN_FIELDS = [
    "lender", "loan_type", "loan_account_masked", "loan_account_hash", "original_amount",
    "outstanding_principal", "interest_rate", "rate_type", "start_date", "maturity_date",
    "remaining_tenure_months", "emi_amount", "emi_frequency", "prepayment_terms",
    "foreclosure_charges", "collateral",
]


def _normalise(data: dict) -> dict:
    loan_type = str(data.get("loan_type") or "").strip().lower()
    if loan_type not in LOAN_LABELS:
        raise ValueError("Unsupported loan type")
    outstanding = _f(data.get("outstanding_principal"))
    rate = _f(data.get("interest_rate"))
    if outstanding is None or outstanding < 0:
        raise ValueError("Outstanding principal is required")
    if rate is None:
        raise ValueError("Interest rate is required")
    account = data.get("loan_account")
    return {
        "lender": (data.get("lender") or "").strip() or None,
        "loan_type": loan_type,
        "loan_account_masked": mask_identifier(account) or data.get("loan_account_masked"),
        "loan_account_hash": hash_identifier(account) or data.get("loan_account_hash"),
        "original_amount": _f(data.get("original_amount")),
        "outstanding_principal": outstanding,
        "interest_rate": rate,
        "rate_type": data.get("rate_type") or "unknown",
        "start_date": data.get("start_date") or None,
        "maturity_date": data.get("maturity_date") or None,
        "remaining_tenure_months": data.get("remaining_tenure_months"),
        "emi_amount": _f(data.get("emi_amount")),
        "emi_frequency": data.get("emi_frequency") or "monthly",
        "prepayment_terms": data.get("prepayment_terms") or None,
        "foreclosure_charges": data.get("foreclosure_charges") or None,
        "collateral": data.get("collateral") or None,
    }


def save_loan(conn, user_id: str, data: dict, loan_id: str | None = None) -> tuple[dict, bool]:
    existing_row = None
    if loan_id:
        existing_row = conn.execute(
            "SELECT * FROM loans WHERE id=? AND user_id=?", (loan_id, user_id)
        ).fetchone()
        if not existing_row:
            raise ValueError("Loan not found")
        merged = dict(data)
        if not merged.get("loan_account"):
            merged["loan_account_masked"] = existing_row["loan_account_masked"]
            merged["loan_account_hash"] = existing_row["loan_account_hash"]
        normalised = _normalise(merged)
    else:
        normalised = _normalise(data)
    now = _now()
    if loan_id:
        assignments = ", ".join(f"{field}=?" for field in LOAN_FIELDS)
        conn.execute(
            f"UPDATE loans SET {assignments}, updated_at=? WHERE id=? AND user_id=?",
            (*[normalised[field] for field in LOAN_FIELDS], now, loan_id, user_id),
        )
        conn.commit()
        target, created = loan_id, False
    else:
        target = str(uuid.uuid4())
        conn.execute(
            f"""INSERT INTO loans (id,user_id,{','.join(LOAN_FIELDS)},created_at,updated_at)
                VALUES (?,?,{','.join(['?'] * len(LOAN_FIELDS))},?,?)""",
            (target, user_id, *[normalised[field] for field in LOAN_FIELDS], now, now),
        )
        conn.commit()
        created = True
    row = conn.execute("SELECT * FROM loans WHERE id=? AND user_id=?", (target, user_id)).fetchone()
    return serialize_loan(row), created


def list_loans(conn, user_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM loans WHERE user_id=? ORDER BY outstanding_principal DESC", (user_id,)
    ).fetchall()
    return [serialize_loan(row) for row in rows]


def delete_loan(conn, user_id: str, loan_id: str) -> bool:
    # Remove property links so a deleted loan never remains a dangling reference.
    conn.execute(
        "UPDATE properties SET linked_loan_id=NULL WHERE user_id=? AND linked_loan_id=?",
        (user_id, loan_id),
    )
    cursor = conn.execute("DELETE FROM loans WHERE id=? AND user_id=?", (loan_id, user_id))
    conn.commit()
    return cursor.rowcount > 0


def _months_from_emi(outstanding: float, annual_rate: float, emi: float | None) -> int | None:
    if not emi or emi <= 0:
        return None
    r = annual_rate / 100 / 12
    if r <= 0:
        return int(round(outstanding / emi))
    if emi <= outstanding * r:
        return None
    import math

    months = -math.log(1 - (outstanding * r) / emi) / math.log(1 + r)
    return max(1, int(round(months)))


def loan_analysis(loan: dict) -> dict:
    outstanding = loan.get("outstanding_principal") or 0
    rate = loan.get("interest_rate") or 0
    maturity = parse_date(loan.get("maturity_date"))
    months = loan.get("remaining_tenure_months") or months_between(date.today(), maturity)
    emi = loan.get("emi_amount") or loan_emi(outstanding, rate, months) if months else loan.get("emi_amount")
    if months is None:
        months = _months_from_emi(outstanding, rate, emi)
    amort = amortization_summary(outstanding, rate, months or 0, emi)
    return {
        **loan,
        "loan_label": LOAN_LABELS.get(loan.get("loan_type"), loan.get("loan_type")),
        "remaining_months": months,
        "remaining_years": round(months / 12, 1) if months else None,
        "emi_used": amort.get("emi") or emi,
        "total_interest_payable": amort.get("total_interest"),
        "total_payment": amort.get("total_payment"),
        "amortization": amort.get("schedule", []),
    }


def loan_summary(
    conn,
    user_id: str,
    monthly_income: float | None = None,
    total_assets: float | None = None,
    years_to_retirement: float | None = None,
) -> dict:
    analysed = [loan_analysis(loan) for loan in list_loans(conn, user_id)]
    total_outstanding = round(sum(item.get("outstanding_principal") or 0 for item in analysed), 2)
    total_emi = round(sum(item.get("emi_used") or 0 for item in analysed), 2)
    weighted_rate = (
        round(sum((item.get("outstanding_principal") or 0) * (item.get("interest_rate") or 0) for item in analysed) / total_outstanding, 2)
        if total_outstanding else None
    )
    total_interest = round(sum(item.get("total_interest_payable") or 0 for item in analysed), 2)
    annual_income = monthly_income * 12 if monthly_income else None
    debt_to_asset = round(total_outstanding / total_assets * 100, 2) if total_assets else None
    debt_to_income = round(total_outstanding / annual_income, 2) if annual_income else None
    emi_to_income = round(total_emi / monthly_income * 100, 2) if monthly_income else None

    recommendations: list[dict] = []
    by_type: dict[str, float] = {}
    for item in analysed:
        by_type[item["loan_type"]] = by_type.get(item["loan_type"], 0) + (item.get("outstanding_principal") or 0)
    personal_total = by_type.get("personal", 0)
    if personal_total > 0:
        recommendations.append({
            "priority": "High",
            "action": "Reduce personal-loan exposure",
            "reason": f"Personal loans outstanding: ₹{personal_total:,.0f}. These are typically high-cost, unsecured obligations.",
            "detail": "Avoid new consumption loans and direct surplus cash flow to the highest-rate personal loan after maintaining an emergency fund.",
            "tax_impact": "Interest on personal loans is generally not tax-deductible (verify exceptions).",
            "timeframe": "Immediate",
        })
    high_rate = [item for item in analysed if (item.get("interest_rate") or 0) >= 12]
    if high_rate:
        names = ", ".join(f"{item.get('loan_label')} @ {item['interest_rate']:.1f}%" for item in high_rate)
        recommendations.append({
            "priority": "High",
            "action": "Prioritise prepayment or refinancing of high-interest loans",
            "reason": f"Loans above 12%: {names}. A guaranteed after-tax saving equal to the loan rate usually beats a similar-risk investment.",
            "detail": "Compare prepayment/foreclosure charges and refinance offers. Keep at least 3-6 months of expenses liquid before prepaying.",
            "tax_impact": "Tax treatment of interest and prepayment charges depends on the loan type; verify.",
            "timeframe": "3 months",
        })
    low_rate = [item for item in analysed if item["loan_type"] == "home" and (item.get("interest_rate") or 0) <= 9]
    if low_rate:
        recommendations.append({
            "priority": "Medium",
            "action": "Do not rush to close low-interest home loans with retirement savings",
            "reason": "A low-rate secured home loan can be cheaper than expected long-term investment returns after considering liquidity and taxes.",
            "detail": f"Compare the loan rate with a blended expected return (equity reference {settings.equity_return_pct:.1f}%, debt {settings.debt_return_pct:.1f}%). Preserve emergency and retirement funds.",
            "tax_impact": "Home-loan interest may qualify for deductions under the applicable tax regime; verify with a tax adviser.",
            "timeframe": "6 months",
        })
    if years_to_retirement is not None:
        late = [item for item in analysed if (item.get("remaining_years") or 0) > years_to_retirement]
        if late:
            recommendations.append({
                "priority": "High",
                "action": "Accelerate loans that extend beyond retirement",
                "reason": f"{len(late)} loan(s) mature after your planned retirement age.",
                "detail": "Increase prepayment or restructure tenure so EMIs do not continue into retirement. Do not use the retirement corpus if it would leave you underfunded.",
                "tax_impact": "Verify prepayment charges and tax treatment.",
                "timeframe": "Before retirement",
            })
    if emi_to_income is not None and emi_to_income > 40:
        recommendations.append({
            "priority": "High",
            "action": "Reduce EMI commitments below 40% of monthly income",
            "reason": f"EMI-to-income is {emi_to_income:.1f}%, above the 40% guideline.",
            "detail": "Refinance to a longer tenure only if total interest remains acceptable; avoid new loans until the ratio improves.",
            "tax_impact": "Refinancing may change interest deductions; verify.",
            "timeframe": "Immediate",
        })
    if not recommendations and analysed:
        recommendations.append({
            "priority": "Low",
            "action": "Maintain regular repayment and review rates annually",
            "reason": "No high-priority loan rule was triggered.",
            "detail": "Review floating rates, refinance offers and prepayment terms once a year.",
            "tax_impact": "Verify applicable deductions.",
            "timeframe": "1 year",
        })

    return {
        "as_of": _now(),
        "loans": analysed,
        "count": len(analysed),
        "summary": {
            "total_outstanding": total_outstanding,
            "total_monthly_emi": total_emi,
            "weighted_average_rate_pct": weighted_rate,
            "total_estimated_interest": total_interest,
            "debt_to_asset_pct": debt_to_asset,
            "debt_to_income_ratio": debt_to_income,
            "emi_to_income_pct": emi_to_income,
            "by_type": by_type,
        },
        "recommendations": recommendations,
        "notes": [
            "Total interest assumes the current EMI and remaining tenure; floating-rate changes are not predicted.",
            "Reference ranges are guidelines, not regulatory limits.",
        ],
    }
