"""Other investments and assets: fixed deposits, provident funds, ULIPs,
real estate and miscellaneous assets.

All analytics are deterministic calculations from user-supplied values. The
asset module stores only a masked identifier and a hash of the account/policy
number; full identifiers are never persisted.
"""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timezone

from ..config import settings
from .finance_math import (
    hash_identifier,
    mask_identifier,
    parse_date,
    safe_json_load,
    years_between,
)

ASSET_TYPES = (
    "fd", "online_fd", "savings", "epf", "ppf", "vpf", "ulip", "gold", "unlisted_shares",
    "hospital_investment", "commercial_investment", "real_estate", "other",
)
FD_TYPES = ("fd", "online_fd")
PROVIDENT_TYPES = ("epf", "ppf", "vpf")
INVESTMENT_TYPES = ("unlisted_shares", "commercial_investment")
LEGACY_ASSET_TYPE_ALIASES = {"hospital_investment": "commercial_investment"}
ASSET_LABELS = {
    "fd": "Post Office FD",
    "online_fd": "Online Platform FD",
    "savings": "FD & Other Bank Savings",
    "epf": "Employee Provident Fund",
    "ppf": "Public Provident Fund",
    "vpf": "Voluntary Provident Fund",
    "ulip": "ULIP",
    "gold": "Gold",
    "unlisted_shares": "Unlisted shares",
    "hospital_investment": "Commercial investments",
    "commercial_investment": "Commercial investments",
    "real_estate": "Real estate",
    "other": "Other asset",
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


def _detail_float(details: dict, *keys: str) -> float | None:
    for key in keys:
        value = _f(details.get(key))
        if value is not None:
            return value
    return None


def _gold_purity_factor(carat: float | None) -> float:
    if carat is None or carat <= 0:
        return 1.0
    return min(float(carat), 24.0) / 24.0


def _derive_current_value(asset_type: str, details: dict, current_value: float | None) -> float | None:
    if asset_type == "gold":
        weight = _detail_float(details, "weight_grams")
        rate = _detail_float(details, "market_rate_per_gram")
        if weight is not None and rate is not None:
            return round(weight * rate, 2)
        return current_value
    if current_value is not None:
        return current_value
    mapping = {
        "fd": ("current_value", "current_accumulated_value", "maturity_value", "principal"),
        "online_fd": ("current_value", "current_accumulated_value", "maturity_value", "principal"),
        "savings": ("current_balance", "balance", "current_value"),
        "epf": ("current_balance", "balance"),
        "ppf": ("current_balance", "balance"),
        "vpf": ("current_balance", "balance"),
        "ulip": ("fund_value", "current_fund_value", "surrender_value"),
        "unlisted_shares": ("current_value", "fair_value", "estimated_value"),
        "commercial_investment": ("current_value", "fair_value", "estimated_value"),
        "real_estate": ("current_market_value", "current_value", "estimated_value"),
        "other": ("current_value", "value"),
    }
    if asset_type == "unlisted_shares":
        shares = _detail_float(details, "number_of_shares")
        price = _detail_float(details, "current_price_per_share")
        if shares is not None and price is not None:
            return round(shares * price, 2)
    return _detail_float(details, *mapping.get(asset_type, ("current_value",)))


def _derive_invested(asset_type: str, details: dict, invested: float | None) -> float | None:
    if invested is not None:
        return invested
    if asset_type in FD_TYPES:
        return _detail_float(details, "principal", "invested_amount")
    if asset_type == "savings":
        return _detail_float(details, "principal", "invested_amount", "current_balance", "current_value")
    if asset_type in PROVIDENT_TYPES:
        return _detail_float(details, "employee_contribution_total", "invested_amount", "current_balance")
    if asset_type == "ulip":
        return _detail_float(details, "premiums_paid", "invested_amount")
    if asset_type == "unlisted_shares":
        shares = _detail_float(details, "number_of_shares")
        price = _detail_float(details, "purchase_price_per_share")
        if shares is not None and price is not None:
            return round(shares * price, 2)
    if asset_type in INVESTMENT_TYPES:
        return _detail_float(details, "invested_amount", "capital_invested", "purchase_value")
    if asset_type == "gold":
        return _detail_float(details, "invested_amount", "purchase_value", "purchase_cost")
    if asset_type == "real_estate":
        return _detail_float(details, "purchase_value", "purchase_price")
    return _detail_float(details, "invested_amount")


def serialize_asset(row) -> dict:
    item = dict(row)
    item["details"] = safe_json_load(item.pop("details_json", "{}"), {})
    item.pop("identifier_hash", None)
    return item


def _normalise(data: dict) -> dict:
    asset_type = str(data.get("asset_type") or "").strip().lower()
    asset_type = LEGACY_ASSET_TYPE_ALIASES.get(asset_type, asset_type)
    if asset_type not in ASSET_TYPES:
        raise ValueError("Unsupported asset type")
    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError("Asset name is required")
    details = data.get("details") or {}
    if not isinstance(details, dict):
        raise ValueError("details must be an object")
    identifier = data.get("identifier")
    current_value = _derive_current_value(asset_type, details, _f(data.get("current_value")))
    invested = _derive_invested(asset_type, details, _f(data.get("invested_amount")))
    if current_value is None:
        raise ValueError("Current value (or the type-specific value field) is required")
    return {
        "asset_type": asset_type,
        "name": name,
        "institution": (data.get("institution") or "").strip() or None,
        "identifier_masked": mask_identifier(identifier) or data.get("identifier_masked"),
        "identifier_hash": hash_identifier(identifier) or data.get("identifier_hash"),
        "invested_amount": invested,
        "current_value": current_value,
        "details_json": json.dumps(details),
    }


ASSET_FIELDS = [
    "asset_type", "name", "institution", "identifier_masked", "identifier_hash",
    "invested_amount", "current_value", "details_json",
]


def save_asset(conn, user_id: str, data: dict, asset_id: str | None = None) -> tuple[dict, bool]:
    if str(data.get("asset_type") or "").strip().lower() == "real_estate":
        raise ValueError("Real estate is managed in the Properties module. Add or edit the property there instead.")
    existing_row = None
    if asset_id:
        existing_row = conn.execute(
            "SELECT * FROM other_assets WHERE id=? AND user_id=?", (asset_id, user_id)
        ).fetchone()
        if not existing_row:
            raise ValueError("Asset not found")
        merged = dict(data)
        if not merged.get("identifier"):
            merged["identifier_masked"] = existing_row["identifier_masked"]
            merged["identifier_hash"] = existing_row["identifier_hash"]
        normalised = _normalise(merged)
    else:
        normalised = _normalise(data)
    now = _now()
    if asset_id:
        assignments = ", ".join(f"{field}=?" for field in ASSET_FIELDS)
        conn.execute(
            f"UPDATE other_assets SET {assignments}, updated_at=? WHERE id=? AND user_id=?",
            (*[normalised[field] for field in ASSET_FIELDS], now, asset_id, user_id),
        )
        conn.commit()
        target, created = asset_id, False
    else:
        existing = conn.execute(
            """SELECT id FROM other_assets
               WHERE user_id=? AND asset_type=? AND lower(name)=lower(?)
                 AND COALESCE(identifier_hash,'')=COALESCE(?, '')""",
            (user_id, normalised["asset_type"], normalised["name"], normalised["identifier_hash"]),
        ).fetchone()
        if existing:
            assignments = ", ".join(f"{field}=?" for field in ASSET_FIELDS)
            conn.execute(
                f"UPDATE other_assets SET {assignments}, updated_at=? WHERE id=? AND user_id=?",
                (*[normalised[field] for field in ASSET_FIELDS], now, existing["id"], user_id),
            )
            conn.commit()
            target, created = existing["id"], False
        else:
            target = str(uuid.uuid4())
            conn.execute(
                f"""INSERT INTO other_assets (id,user_id,{','.join(ASSET_FIELDS)},created_at,updated_at)
                    VALUES (?,?,{','.join(['?'] * len(ASSET_FIELDS))},?,?)""",
                (target, user_id, *[normalised[field] for field in ASSET_FIELDS], now, now),
            )
            conn.commit()
            created = True
    row = conn.execute(
        "SELECT * FROM other_assets WHERE id=? AND user_id=?", (target, user_id)
    ).fetchone()
    return serialize_asset(row), created


def list_assets(conn, user_id: str, asset_type: str | None = None) -> list[dict]:
    sql = "SELECT * FROM other_assets WHERE user_id=?"
    params: list = [user_id]
    if asset_type:
        sql += " AND asset_type=?"
        params.append(asset_type)
    sql += " ORDER BY asset_type, name"
    return [serialize_asset(row) for row in conn.execute(sql, params).fetchall()]


def delete_asset(conn, user_id: str, asset_id: str) -> bool:
    cursor = conn.execute(
        "DELETE FROM other_assets WHERE id=? AND user_id=?", (asset_id, user_id)
    )
    conn.commit()
    return cursor.rowcount > 0


def _fd_calc(asset: dict, details: dict) -> dict:
    asset_type = asset["asset_type"]
    principal = _detail_float(details, "principal", "invested_amount") or asset.get("invested_amount")
    rate = _detail_float(details, "interest_rate", "rate_pct")
    current = asset.get("current_value")
    maturity = parse_date(details.get("maturity_date"))
    deposit = parse_date(details.get("deposit_date"))
    compounding = str(details.get("compounding") or "quarterly").lower()
    cumulative = details.get("cumulative", True)
    periods = {"monthly": 12, "quarterly": 4, "half-yearly": 2, "half yearly": 2, "annual": 1, "yearly": 1}.get(compounding, 4)
    projected_maturity = None
    if principal is not None and rate is not None and maturity:
        years = years_between(deposit or date.today(), maturity) or 0
        projected_maturity = round(principal * ((1 + rate / 100 / periods) ** (periods * years)), 2)
    real_return = round(rate - settings.inflation_pct, 2) if rate is not None else None
    notes = [
        "FD rates are user-entered; compare with the current card rate and applicable deposit-insurance limits.",
        "Real return is the stated rate minus the configured inflation assumption.",
    ]
    if asset_type == "online_fd":
        notes.insert(0, "Online platform FDs (e.g., Wint Wealth, Grip, Jiraaf) may be issued by NBFCs/co-operatives and are not always covered by bank DICGC insurance; verify issuer credit risk, platform terms, lock-in and taxation.")
    return {
        "principal": principal,
        "current_value": current,
        "interest_rate": rate,
        "real_return_vs_inflation_pct": real_return,
        "rate_vs_reference_pct": round(rate - settings.fd_reference_rate_pct, 2) if rate is not None else None,
        "compounding": compounding,
        "cumulative": bool(cumulative),
        "projected_maturity_value": projected_maturity,
        "premature_withdrawal": details.get("premature_withdrawal"),
        "tax_treatment": details.get("tax_treatment") or "Interest is generally taxable at slab rates; verify current rules.",
        "notes": notes,
    }


def _pf_calc(asset: dict, details: dict) -> dict:
    asset_type = asset["asset_type"]
    balance = _detail_float(details, "current_balance", "balance") or asset.get("current_value") or 0
    monthly = _detail_float(details, "monthly_contribution", "employee_contribution") or 0
    employer = _detail_float(details, "employer_contribution") or 0
    rate = _detail_float(details, "interest_rate")
    if rate is None:
        rate = settings.ppf_rate_pct if asset_type == "ppf" else settings.epf_rate_pct
    maturity = parse_date(details.get("maturity_date"))
    years = years_between(date.today(), maturity) if maturity else None
    contribution = monthly + employer
    projected = None
    if years is not None and years > 0:
        projected = round(
            balance * ((1 + rate / 100) ** years)
            + (contribution * 12) * (((1 + rate / 100) ** years - 1) / (rate / 100)) if rate > 0 else balance + contribution * 12 * years,
            2,
        )
    return {
        "current_balance": balance,
        "monthly_contribution": monthly,
        "employer_contribution": employer,
        "total_monthly_contribution": contribution,
        "interest_rate": rate,
        "years_to_maturity": round(years, 2) if years is not None else None,
        "projected_maturity_value": projected,
        "withdrawal_eligibility": details.get("withdrawal_eligibility") or (
            "PPF: partial withdrawal after 7 years; full maturity after 15 years (extendable)."
            if asset_type == "ppf"
            else "EPF/VPF: retirement/eligible advances under EPFO rules; verify current rules."
        ),
        "notes": [
            "Interest rates are reference assumptions; verify the current EPFO/PPF notification.",
            "Projection assumes contributions and the interest rate remain constant.",
        ],
    }


def _ulip_calc(asset: dict, details: dict) -> dict:
    fund_value = _detail_float(details, "fund_value", "current_fund_value") or asset.get("current_value")
    premium = _detail_float(details, "premium_amount")
    frequency = str(details.get("premium_frequency") or "annual").lower()
    per_year = {"monthly": 12, "quarterly": 4, "half-yearly": 2, "half yearly": 2, "annual": 1, "yearly": 1}.get(frequency, 1)
    start = parse_date(details.get("commencement_date"))
    maturity = parse_date(details.get("maturity_date"))
    years_paid = years_between(start, date.today()) if start else None
    premiums_paid = _detail_float(details, "premiums_paid") or asset.get("invested_amount")
    if premiums_paid is None and premium is not None and years_paid is not None:
        premiums_paid = round(premium * per_year * min(years_paid, 40), 2)
    return_pct = (
        round((fund_value / premiums_paid - 1) * 100, 2)
        if fund_value is not None and premiums_paid not in (None, 0) else None
    )
    lock_in_years = _detail_float(details, "lock_in_years") or 5
    lock_in_active = bool(start and years_paid is not None and years_paid < lock_in_years)
    annual_premium = premium * per_year if premium is not None else None
    coverage_multiple = (
        round(_detail_float(details, "sum_assured") / annual_premium, 1)
        if annual_premium and _detail_float(details, "sum_assured") else None
    )
    return {
        "fund_value": fund_value,
        "premium_amount": premium,
        "premium_frequency": frequency,
        "annual_premium": annual_premium,
        "premiums_paid_estimate": premiums_paid,
        "return_pct": return_pct,
        "sum_assured": _detail_float(details, "sum_assured"),
        "coverage_multiple": coverage_multiple,
        "equity_allocation_pct": _detail_float(details, "equity_allocation_pct"),
        "debt_allocation_pct": _detail_float(details, "debt_allocation_pct"),
        "surrender_value": _detail_float(details, "surrender_value"),
        "lock_in_active": lock_in_active,
        "lock_in_years": lock_in_years,
        "charges_pct": _detail_float(details, "charges_pct"),
        "years_to_maturity": round(years_between(date.today(), maturity), 2) if maturity else None,
        "surrender_note": (
            "Do not surrender a ULIP without evaluating surrender penalties, tax, remaining premiums, "
            "insurance coverage and alternative protection options. Insurance protection and investment "
            "value are separate components."
        ),
    }


def _gold_calc(asset: dict, details: dict) -> dict:
    weight = _detail_float(details, "weight_grams")
    carat = _detail_float(details, "carat") or 24.0
    rate = _detail_float(details, "market_rate_per_gram")
    purity = _gold_purity_factor(carat)
    current_value = asset.get("current_value")
    invested = asset.get("invested_amount")
    gain = (
        round(current_value - invested, 2)
        if current_value is not None and invested is not None else None
    )
    return_pct = (
        round((current_value / invested - 1) * 100, 2)
        if current_value is not None and invested not in (None, 0) else None
    )
    return {
        "carat": carat,
        "purity_pct": round(purity * 100, 2),
        "weight_grams": weight,
        "market_rate_per_gram": rate,
        "rate_24k_equivalent": (
            round(rate / purity, 2) if rate is not None and purity > 0 else None
        ),
        "current_value": current_value,
        "unrealized_gain": gain,
        "return_pct": return_pct,
        "effective_value_per_gram": (
            round(current_value / weight, 2) if current_value is not None and weight else None
        ),
        "form": details.get("form") or "other",
        "rate_date": details.get("rate_date"),
        "hallmark": details.get("hallmark"),
        "note": (
            "Gold value is calculated as weight in grams x current market rate per gram for the "
            "selected carat purity. Verify purity with a hallmark and use your local bullion rate."
        ),
    }


def _investment_calc(asset: dict, details: dict) -> dict:
    current_value = asset.get("current_value")
    invested = asset.get("invested_amount")
    gain = (
        round(current_value - invested, 2)
        if current_value is not None and invested is not None else None
    )
    return_pct = (
        round((current_value / invested - 1) * 100, 2)
        if current_value is not None and invested not in (None, 0) else None
    )
    annual_income = _detail_float(details, "annual_dividend", "annual_profit_share", "annual_income")
    return {
        "current_value": current_value,
        "capital_invested": invested,
        "unrealized_gain": gain,
        "return_pct": return_pct,
        "ownership_pct": _detail_float(details, "ownership_pct"),
        "annual_income": annual_income,
        "valuation_date": details.get("valuation_date"),
        "valuation_basis": details.get("valuation_basis"),
        "note": (
            "Unlisted/business investments are illiquid and the value is user-supplied; "
            "verify with the latest shareholding or valuation document."
        ),
    }


def _real_estate_calc(asset: dict, details: dict) -> dict:
    value = _detail_float(details, "current_market_value") or asset.get("current_value") or 0
    purchase = _detail_float(details, "purchase_value", "purchase_price")
    loan = _detail_float(details, "outstanding_loan") or 0
    rent = _detail_float(details, "monthly_rent") or 0
    maintenance = _detail_float(details, "annual_maintenance") or 0
    ownership = _detail_float(details, "ownership_pct") or 100
    net_equity = value - loan
    net_rental = rent * 12 - maintenance
    return {
        "current_market_value": value,
        "purchase_value": purchase,
        "outstanding_loan_informational": loan,
        "net_property_equity": round(net_equity, 2),
        "monthly_rent": rent,
        "annual_maintenance": maintenance,
        "net_annual_rental_income": round(net_rental, 2),
        "rental_yield_pct": round(net_rental / value * 100, 2) if value else None,
        "ownership_pct": ownership,
        "owner_value": round(value * ownership / 100, 2),
        "occupancy": details.get("occupancy") or "self_occupied",
        "expected_appreciation_pct": _detail_float(details, "expected_appreciation_pct"),
        "notes": [
            "Property appreciation is not guaranteed; the expected appreciation input is an assumption only.",
            "The outstanding property loan here is informational. Record the loan in Loans if it is a liability; "
            "net worth uses the Loans module to avoid double counting.",
        ],
    }


def asset_analysis(asset: dict) -> dict:
    details = asset.get("details") or {}
    asset_type = asset["asset_type"]
    if asset_type in FD_TYPES:
        analytics = _fd_calc(asset, details)
    elif asset_type in PROVIDENT_TYPES:
        analytics = _pf_calc(asset, details)
    elif asset_type == "ulip":
        analytics = _ulip_calc(asset, details)
    elif asset_type == "gold":
        analytics = _gold_calc(asset, details)
    elif asset_type in INVESTMENT_TYPES:
        analytics = _investment_calc(asset, details)
    elif asset_type == "real_estate":
        analytics = _real_estate_calc(asset, details)
    elif asset_type == "savings":
        rate = _detail_float(details, "interest_rate")
        analytics = {
            "current_balance": asset.get("current_value"),
            "interest_rate": rate,
            "real_return_vs_inflation_pct": round(rate - settings.inflation_pct, 2) if rate is not None else None,
            "note": "Bank savings are treated as liquid assets for emergency-fund coverage.",
        }
    else:
        analytics = {"current_value": asset.get("current_value"), "note": "No type-specific analytics."}
    return {**asset, "analytics": analytics}


def asset_summary(conn, user_id: str) -> dict:
    migrated = {
        row["legacy_asset_id"]
        for row in conn.execute(
            "SELECT legacy_asset_id FROM properties WHERE user_id=? AND legacy_asset_id IS NOT NULL",
            (user_id,),
        ).fetchall()
    }
    has_properties = conn.execute(
        "SELECT 1 FROM properties WHERE user_id=? LIMIT 1", (user_id,)
    ).fetchone() is not None
    assets = [
        asset_analysis(item)
        for item in list_assets(conn, user_id)
        if not (
            item["asset_type"] == "real_estate"
            and (item["id"] in migrated or has_properties)
        )
    ]
    totals: dict[str, float] = {}
    for item in assets:
        bucket = "provident_fund" if item["asset_type"] in PROVIDENT_TYPES else item["asset_type"]
        if bucket == "hospital_investment":
            bucket = "commercial_investment"
        totals[bucket] = round(totals.get(bucket, 0) + (item.get("current_value") or 0), 2)
    total = round(sum(item.get("current_value") or 0 for item in assets), 2)
    invested = round(sum(item.get("invested_amount") or 0 for item in assets), 2)
    return {
        "assets": assets,
        "count": len(assets),
        "totals": {
            "total_current_value": total,
            "total_invested": invested,
            **totals,
        },
        "by_type": [
            {"asset_type": key, "label": ASSET_LABELS.get(key, key), "current_value": value}
            for key, value in sorted(totals.items(), key=lambda pair: pair[1], reverse=True)
        ],
        "notes": [
            "Only masked account/policy identifiers are stored; full identifiers are not persisted.",
            "Real estate is managed in the Properties module. When property records exist, legacy real-estate assets here are excluded to avoid double counting.",
            "Real-estate outstanding loans are informational; record loans in the Loans module to include them as liabilities.",
        ],
        "as_of": _now(),
    }
