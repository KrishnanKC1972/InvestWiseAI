"""Insurance policy records (health cover and related protection policies).

Insurance coverage is tracked for protection assessment; it is not an investable
asset and is deliberately excluded from net worth totals.
"""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timezone

from ..config import settings
from .finance_math import hash_identifier, mask_identifier, parse_date, safe_json_load, years_between

POLICY_TYPES = (
    "health", "family_floater", "critical_illness", "personal_accident",
    "term_life", "whole_life", "ulip", "endowment", "money_back", "annuity", "other",
)
HEALTH_POLICY_TYPES = {"health", "family_floater", "critical_illness", "personal_accident"}
INVESTMENT_POLICY_TYPES = {"ulip", "endowment", "money_back", "annuity", "whole_life"}
PROTECTION_POLICY_TYPES = HEALTH_POLICY_TYPES | {"term_life"}
LIFE_POLICY_TYPES = PROTECTION_POLICY_TYPES - HEALTH_POLICY_TYPES | INVESTMENT_POLICY_TYPES
POLICY_LABELS = {
    "health": "Health insurance (medical cover only)",
    "family_floater": "Family floater health cover (medical cover only)",
    "critical_illness": "Critical illness cover (protection only)",
    "personal_accident": "Personal accident cover (protection only)",
    "term_life": "Term life insurance (protection only)",
    "whole_life": "Whole life / savings life insurance",
    "ulip": "ULIP / investment-linked insurance",
    "endowment": "Endowment / savings life insurance",
    "money_back": "Money-back life policy",
    "annuity": "Annuity / pension policy",
    "other": "Other insurance policy",
}
PREMIUM_FREQUENCIES = {"monthly": 12, "quarterly": 4, "half-yearly": 2, "annual": 1}
POLICY_FIELDS = [
    "policy_type", "name", "provider", "identifier_masked", "identifier_hash",
    "insured_amount", "premium_amount", "premium_frequency", "invested_amount",
    "current_value", "maturity_value", "maturity_date", "insured_members_json",
    "start_date", "renewal_date", "notes", "details_json",
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _f(value) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(str(value).replace(",", "").replace("₹", "").strip())
    except (TypeError, ValueError):
        return None


def _date(value, label: str) -> str | None:
    if value in (None, ""):
        return None
    parsed = parse_date(value)
    if not parsed:
        raise ValueError(f"{label} must be a valid date (YYYY-MM-DD)")
    return parsed.isoformat()


def serialize_policy(row) -> dict:
    item = dict(row)
    item["insured_members"] = safe_json_load(item.pop("insured_members_json", "[]"), [])
    item["details"] = safe_json_load(item.pop("details_json", "{}"), {})
    item.pop("identifier_hash", None)
    item["policy_type_label"] = POLICY_LABELS.get(item.get("policy_type"), item.get("policy_type"))
    return item


def _normalise(data: dict) -> dict:
    policy_type = str(data.get("policy_type") or "health").strip().lower()
    if policy_type not in POLICY_TYPES:
        raise ValueError("Unsupported insurance policy type")
    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError("Policy / plan name is required")
    provider = str(data.get("provider") or "").strip() or None
    identifier = data.get("identifier")
    insured_amount = _f(data.get("insured_amount"))
    if insured_amount is None or insured_amount < 0:
        raise ValueError("Insured amount must be a non-negative number")
    premium = _f(data.get("premium_amount"))
    if premium is None:
        premium = 0.0
    if premium < 0:
        raise ValueError("Premium amount cannot be negative")
    frequency = str(data.get("premium_frequency") or "annual").strip().lower()
    if frequency not in PREMIUM_FREQUENCIES:
        raise ValueError("Unsupported premium frequency")
    invested_amount = _f(data.get("invested_amount"))
    if invested_amount is None:
        invested_amount = 0.0
    if invested_amount < 0:
        raise ValueError("Invested amount cannot be negative")
    current_value = _f(data.get("current_value"))
    if current_value is None:
        current_value = 0.0
    if current_value < 0:
        raise ValueError("Current policy value cannot be negative")
    maturity_value = _f(data.get("maturity_value"))
    if maturity_value is not None and maturity_value < 0:
        raise ValueError("Maturity value cannot be negative")
    maturity_date = _date(data.get("maturity_date"), "Maturity date")
    if policy_type in PROTECTION_POLICY_TYPES:
        # Health and term cover provide protection only; never treat them as
        # return-generating investments even if values are posted by an old client.
        invested_amount = 0.0
        current_value = 0.0
        maturity_value = None
        maturity_date = None
    members = data.get("insured_members") or []
    if isinstance(members, str):
        members = [item.strip() for item in members.split(",") if item.strip()]
    if not isinstance(members, list):
        members = []
    members = [str(item).strip() for item in members if str(item).strip()]
    details = data.get("details") or {}
    if not isinstance(details, dict):
        raise ValueError("details must be an object")
    return {
        "policy_type": policy_type,
        "name": name,
        "provider": provider,
        "identifier_masked": mask_identifier(identifier) or data.get("identifier_masked"),
        "identifier_hash": hash_identifier(identifier) or data.get("identifier_hash"),
        "insured_amount": round(insured_amount, 2),
        "premium_amount": round(premium, 2),
        "premium_frequency": frequency,
        "invested_amount": round(invested_amount, 2),
        "current_value": round(current_value, 2),
        "maturity_value": round(maturity_value, 2) if maturity_value is not None else None,
        "maturity_date": maturity_date,
        "insured_members_json": json.dumps(members),
        "start_date": _date(data.get("start_date"), "Policy start date"),
        "renewal_date": _date(data.get("renewal_date"), "Renewal date"),
        "notes": str(data.get("notes") or "").strip() or None,
        "details_json": json.dumps(details),
    }


def _analysis(policy: dict) -> dict:
    policy_type = policy.get("policy_type")
    multiplier = PREMIUM_FREQUENCIES.get(policy.get("premium_frequency") or "annual", 1)
    annual_premium = round((policy.get("premium_amount") or 0.0) * multiplier, 2)
    insured = policy.get("insured_amount") or 0.0
    is_investment = policy_type in INVESTMENT_POLICY_TYPES
    invested = (policy.get("invested_amount") or 0.0) if is_investment else 0.0
    current = (policy.get("current_value") or 0.0) if is_investment else 0.0
    gain = round(current - invested, 2) if is_investment and (current or invested) else 0.0
    return_pct = round(gain / invested * 100, 2) if invested > 0 and current else None
    renewal = parse_date(policy.get("renewal_date"))
    days_to_renewal = (renewal - date.today()).days if renewal else None
    maturity = parse_date(policy.get("maturity_date"))
    start = parse_date(policy.get("start_date"))
    term_years = years_between(start, maturity) if is_investment and maturity else None
    assumed_return = settings.life_insurance_return_pct if is_investment else None
    illustrative_value = (
        round(invested * ((1 + settings.life_insurance_return_pct / 100) ** term_years), 2)
        if is_investment and invested > 0 and term_years and term_years > 0 else None
    )
    if policy_type in HEALTH_POLICY_TYPES:
        category = "health"
    elif policy_type == "term_life":
        category = "life_protection"
    elif is_investment:
        category = "life_investment"
    else:
        category = "protection"
    return {
        **policy,
        "invested_amount": invested,
        "current_value": current,
        "maturity_value": policy.get("maturity_value") if is_investment else None,
        "annual_premium": annual_premium,
        "premium_pct_of_cover": round(annual_premium / insured * 100, 3) if insured else None,
        "policy_category": category,
        "is_investment_policy": is_investment,
        "unrealized_gain": gain,
        "return_pct": return_pct,
        "assumed_return_pct": assumed_return,
        "policy_term_years": round(term_years, 2) if term_years is not None else None,
        "illustrative_maturity_value": illustrative_value,
        "days_to_renewal": days_to_renewal,
        "renewal_due_soon": bool(days_to_renewal is not None and days_to_renewal <= 30),
        "maturity_date": policy.get("maturity_date") if is_investment else (maturity.isoformat() if policy_type == "term_life" and maturity else None),
    }


def save_policy(conn, user_id: str, data: dict, policy_id: str | None = None) -> tuple[dict, bool]:
    existing_row = None
    if policy_id:
        existing_row = conn.execute(
            "SELECT * FROM insurance_policies WHERE id=? AND user_id=?", (policy_id, user_id)
        ).fetchone()
        if not existing_row:
            raise ValueError("Insurance policy not found")
        merged = dict(data)
        if not merged.get("identifier"):
            merged["identifier_masked"] = existing_row["identifier_masked"]
            merged["identifier_hash"] = existing_row["identifier_hash"]
        normalised = _normalise(merged)
    else:
        normalised = _normalise(data)
    now = _now()
    if policy_id:
        assignments = ", ".join(f"{field}=?" for field in POLICY_FIELDS)
        conn.execute(
            f"UPDATE insurance_policies SET {assignments}, updated_at=? WHERE id=? AND user_id=?",
            (*[normalised[field] for field in POLICY_FIELDS], now, policy_id, user_id),
        )
        conn.commit()
        target, created = policy_id, False
    else:
        existing = conn.execute(
            """SELECT id FROM insurance_policies
               WHERE user_id=? AND policy_type=? AND lower(name)=lower(?)
                 AND COALESCE(identifier_hash,'')=COALESCE(?, '')""",
            (user_id, normalised["policy_type"], normalised["name"], normalised["identifier_hash"]),
        ).fetchone()
        if existing:
            assignments = ", ".join(f"{field}=?" for field in POLICY_FIELDS)
            conn.execute(
                f"UPDATE insurance_policies SET {assignments}, updated_at=? WHERE id=? AND user_id=?",
                (*[normalised[field] for field in POLICY_FIELDS], now, existing["id"], user_id),
            )
            conn.commit()
            target, created = existing["id"], False
        else:
            target = str(uuid.uuid4())
            conn.execute(
                f"""INSERT INTO insurance_policies
                    (id,user_id,{','.join(POLICY_FIELDS)},created_at,updated_at)
                    VALUES (?,?,{','.join(['?'] * len(POLICY_FIELDS))},?,?)""",
                (target, user_id, *[normalised[field] for field in POLICY_FIELDS], now, now),
            )
            conn.commit()
            created = True
    row = conn.execute(
        "SELECT * FROM insurance_policies WHERE id=? AND user_id=?", (target, user_id)
    ).fetchone()
    return serialize_policy(row), created


def list_policies(conn, user_id: str, policy_type: str | None = None) -> list[dict]:
    sql = "SELECT * FROM insurance_policies WHERE user_id=?"
    params: list = [user_id]
    if policy_type:
        sql += " AND policy_type=?"
        params.append(policy_type)
    sql += " ORDER BY policy_type, name"
    return [_analysis(serialize_policy(row)) for row in conn.execute(sql, params).fetchall()]


def delete_policy(conn, user_id: str, policy_id: str) -> bool:
    cursor = conn.execute(
        "DELETE FROM insurance_policies WHERE id=? AND user_id=?", (policy_id, user_id)
    )
    conn.commit()
    return cursor.rowcount > 0


def insurance_summary(conn, user_id: str) -> dict:
    policies = list_policies(conn, user_id)
    totals: dict[str, float] = {}
    for item in policies:
        key = item["policy_type"]
        totals[key] = round(totals.get(key, 0.0) + (item.get("insured_amount") or 0.0), 2)
    sum_insured = round(sum(item.get("insured_amount") or 0.0 for item in policies), 2)
    annual_premium = round(sum(item.get("annual_premium") or 0.0 for item in policies), 2)
    invested_total = round(sum(item.get("invested_amount") or 0.0 for item in policies), 2)
    current_total = round(sum(item.get("current_value") or 0.0 for item in policies), 2)
    health_cover = round(sum(
        item.get("insured_amount") or 0.0 for item in policies
        if item.get("policy_type") in HEALTH_POLICY_TYPES
    ), 2)
    life_cover = round(sum(
        item.get("insured_amount") or 0.0 for item in policies
        if item.get("policy_type") in LIFE_POLICY_TYPES
    ), 2)
    illustrative_total = round(sum(
        item.get("illustrative_maturity_value") or 0.0 for item in policies
    ), 2)
    return {
        "as_of": _now(),
        "policies": policies,
        "count": len(policies),
        "totals": {
            "total_sum_insured": sum_insured,
            "total_health_sum_insured": health_cover,
            "total_life_sum_insured": life_cover,
            "total_annual_premium": annual_premium,
            "total_invested_amount": invested_total,
            "total_current_value": current_total,
            "total_unrealized_gain": round(current_total - invested_total, 2) if invested_total or current_total else 0.0,
            "total_illustrative_maturity_value": illustrative_total,
            "life_insurance_assumed_return_pct": settings.life_insurance_return_pct,
            "by_type": totals,
        },
        "by_type": [
            {"policy_type": key, "label": POLICY_LABELS.get(key, key), "sum_insured": value}
            for key, value in sorted(totals.items(), key=lambda pair: pair[1], reverse=True)
        ],
        "notes": [
            "Health insurance provides medical cover only and has no investment return; its sum insured is tracked separately and never counted in net worth.",
            "Term life insurance provides life cover only with no investment return; life investment policies (ULIP, endowment, money-back, whole life, annuity) combine coverage with investment value.",
            "Insurance investment policies include their user-entered current value in net worth and total investments. An illustrative maturity value is shown using the configured assumed return of "
            f"{settings.life_insurance_return_pct:.1f}% p.a. on the invested amount; actual returns are not guaranteed.",
            "Do not also record the same ULIP/investment policy in Other Assets to avoid double counting.",
            "Provide the insurer/provider (e.g. LIC, Tata AIA, ICICI Prudential Life), sum insured, premium paid and investment values; policy numbers are stored masked and hashed.",
            "Verify waiting periods, room-rent limits, co-pay, network hospitals, surrender charges and claim conditions with the policy document.",
        ],
    }
