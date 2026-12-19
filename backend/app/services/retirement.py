"""Retirement planning and pension schemes.

Projections are deterministic and assumption-driven. Guaranteed pension income is
kept separate from estimated investment returns, and every scenario states its
assumptions. The module does not promise returns or a guaranteed corpus.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from ..config import settings
from .finance_math import (
    hash_identifier,
    mask_identifier,
    required_monthly_sip,
    round2,
)

PENSION_TYPES = ("eps", "nps", "government", "employer", "annuity", "apy", "other")
PENSION_OWNERS = ("self", "spouse", "child", "family", "other")
PENSION_OWNER_LABELS = {
    "self": "Self",
    "spouse": "Spouse / partner",
    "child": "Child",
    "family": "Family",
    "other": "Other",
}
CHILD_GOALS = (
    ("education", "Education", 18, "education_cost"),
    ("foreign_studies", "Foreign studies", 21, "foreign_studies_cost"),
    ("foreign_travel", "Foreign travel", 21, "foreign_travel_cost"),
    ("marriage", "Marriage", 27, "marriage_cost"),
)
PENSION_LABELS = {
    "eps": "EPF pension (EPS)",
    "nps": "National Pension System (NPS)",
    "government": "Government pension",
    "employer": "Employer-sponsored pension",
    "annuity": "Annuity / private pension",
    "apy": "Atal Pension Yojana (APY)",
    "other": "Other pension scheme",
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


# --- Retirement profile -----------------------------------------------------

PROFILE_FIELDS = [
    "current_age", "retirement_age", "monthly_income", "income_growth_pct",
    "monthly_expenses", "retirement_monthly_expenses", "current_retirement_savings",
    "monthly_retirement_contribution", "spouse_age", "spouse_retirement_age",
    "spouse_monthly_income", "spouse_income_growth_pct", "spouse_income_in_retirement",
    "spouse_income_inflation_adjusted", "spouse_income_duration_years",
    "children_json", "life_expectancy", "dependants", "desired_lifestyle",
    "inflation_pct", "pre_retirement_return_pct", "post_retirement_return_pct",
    "withdrawal_rate_pct",
]


def normalise_children(raw) -> list[dict]:
    children: list[dict] = []
    if not isinstance(raw, list):
        return children
    for index, item in enumerate(raw[:20]):
        if not isinstance(item, dict):
            continue
        age_raw = item.get("age")
        try:
            age = max(0, min(50, int(float(age_raw if age_raw not in (None, "") else 0))))
        except (TypeError, ValueError):
            age = 0
        children.append({
            "name": (str(item.get("name")).strip()[:100] if item.get("name") else f"Child {index + 1}"),
            "age": age,
            "dependent": bool(item.get("dependent", True)),
            "education_cost": round(_f(item.get("education_cost")) or 0.0, 2),
            "foreign_studies_cost": round(_f(item.get("foreign_studies_cost")) or 0.0, 2),
            "foreign_travel_cost": round(_f(item.get("foreign_travel_cost")) or 0.0, 2),
            "marriage_cost": round(_f(item.get("marriage_cost")) or 0.0, 2),
            "notes": (str(item.get("notes")).strip()[:500] if item.get("notes") else None),
        })
    return children


def get_retirement_profile(conn, user_id: str) -> dict | None:
    row = conn.execute(
        "SELECT * FROM retirement_profile WHERE user_id=?", (user_id,)
    ).fetchone()
    if not row:
        return None
    item = dict(row)
    try:
        children = json.loads(item.pop("children_json", None) or "[]")
    except (TypeError, ValueError):
        children = []
    item["children"] = normalise_children(children)
    item["number_of_children"] = len(item["children"])
    item["dependent_children"] = sum(1 for child in item["children"] if child.get("dependent"))
    return item


def save_retirement_profile(conn, user_id: str, data: dict) -> dict:
    now = _now()
    current = get_retirement_profile(conn, user_id) or {}
    input_fields = [field for field in PROFILE_FIELDS if field != "children_json"]
    merged = {**current, **{key: data.get(key) for key in input_fields if key in data}}
    if "children" in data:
        children = normalise_children(data.get("children"))
    else:
        children = normalise_children(current.get("children") or [])
    merged["children_json"] = json.dumps(children, ensure_ascii=False)
    required = ["current_age", "retirement_age", "monthly_income", "monthly_expenses"]
    for field in required:
        if merged.get(field) is None:
            raise ValueError(f"{field} is required")
    merged.setdefault("income_growth_pct", 6)
    merged.setdefault("life_expectancy", max(int(merged["retirement_age"]) + 15, 80))
    merged.setdefault("dependants", 0)
    merged.setdefault("desired_lifestyle", "Comfortable")
    merged.setdefault("inflation_pct", settings.inflation_pct)
    merged.setdefault("pre_retirement_return_pct", 10.0)
    merged.setdefault("post_retirement_return_pct", 7.0)
    merged.setdefault("withdrawal_rate_pct", 4.0)
    merged.setdefault("current_retirement_savings", 0.0)
    merged.setdefault("monthly_retirement_contribution", 0.0)
    merged.setdefault("spouse_age", None)
    merged.setdefault("spouse_retirement_age", None)
    merged.setdefault("spouse_monthly_income", 0.0)
    merged.setdefault("spouse_income_growth_pct", merged.get("income_growth_pct") or 6)
    merged.setdefault("spouse_income_in_retirement", 0)
    merged.setdefault("spouse_income_inflation_adjusted", 1)
    merged.setdefault("spouse_income_duration_years", None)
    # Already-retired investors can set retirement age equal to (or earlier than)
    # their current age; the projection then runs with zero accumulation years.
    if merged["life_expectancy"] <= merged["retirement_age"]:
        raise ValueError("Life expectancy must be greater than retirement age")
    if (
        merged.get("spouse_age") is not None
        and merged.get("spouse_retirement_age") is not None
        and int(merged["spouse_retirement_age"]) <= int(merged["spouse_age"])
    ):
        raise ValueError("Spouse retirement age must be greater than spouse age")
    values = [merged.get(field) for field in PROFILE_FIELDS]
    conn.execute(
        f"""INSERT INTO retirement_profile (user_id,{','.join(PROFILE_FIELDS)},
             updated_at) VALUES (?,{','.join(['?'] * len(PROFILE_FIELDS))},?)
             ON CONFLICT(user_id) DO UPDATE SET
             {','.join(f'{field}=excluded.{field}' for field in PROFILE_FIELDS)},
             updated_at=excluded.updated_at""",
        (user_id, *values, now),
    )
    conn.commit()
    return get_retirement_profile(conn, user_id)


# --- Pension schemes --------------------------------------------------------

PENSION_FIELDS = [
    "owner", "scheme_type", "name", "provider", "identifier_masked", "identifier_hash",
    "current_balance", "monthly_contribution", "employer_contribution",
    "commencement_date", "expected_monthly_pension", "pension_type",
    "inflation_adjusted", "annuity_options", "expected_lumpsum", "notes",
]


def serialize_pension(row) -> dict:
    item = dict(row)
    item.pop("identifier_hash", None)
    item["inflation_adjusted"] = bool(item.get("inflation_adjusted"))
    item["owner"] = item.get("owner") or "self"
    item["owner_label"] = PENSION_OWNER_LABELS.get(item["owner"], item["owner"])
    item["scheme_label"] = PENSION_LABELS.get(item.get("scheme_type"), item.get("scheme_type"))
    return item


def save_pension(conn, user_id: str, data: dict, pension_id: str | None = None) -> tuple[dict, bool]:
    if pension_id:
        existing_row = conn.execute(
            "SELECT * FROM pension_schemes WHERE id=? AND user_id=?", (pension_id, user_id)
        ).fetchone()
        if not existing_row:
            raise ValueError("Pension scheme not found")
        data = dict(data)
        if not data.get("identifier"):
            data["identifier_masked"] = existing_row["identifier_masked"]
            data["identifier_hash"] = existing_row["identifier_hash"]
    scheme_type = str(data.get("scheme_type") or "").strip().lower()
    if scheme_type not in PENSION_TYPES:
        raise ValueError("Unsupported pension scheme type")
    owner = str(data.get("owner") or "self").strip().lower()
    if owner not in PENSION_OWNERS:
        raise ValueError("Unsupported pension scheme owner")
    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError("Pension scheme name is required")
    identifier = data.get("identifier")
    normalised = {
        "owner": owner,
        "scheme_type": scheme_type,
        "name": name,
        "provider": (data.get("provider") or "").strip() or None,
        "identifier_masked": mask_identifier(identifier) or data.get("identifier_masked"),
        "identifier_hash": hash_identifier(identifier) or data.get("identifier_hash"),
        "current_balance": _f(data.get("current_balance")),
        "monthly_contribution": _f(data.get("monthly_contribution")),
        "employer_contribution": _f(data.get("employer_contribution")),
        "commencement_date": data.get("commencement_date") or None,
        "expected_monthly_pension": _f(data.get("expected_monthly_pension")),
        "pension_type": data.get("pension_type") or "unknown",
        "inflation_adjusted": 1 if data.get("inflation_adjusted") else 0,
        "annuity_options": data.get("annuity_options") or None,
        "expected_lumpsum": _f(data.get("expected_lumpsum")),
        "notes": data.get("notes") or None,
    }
    now = _now()
    if pension_id:
        assignments = ", ".join(f"{field}=?" for field in PENSION_FIELDS)
        conn.execute(
            f"UPDATE pension_schemes SET {assignments}, updated_at=? WHERE id=? AND user_id=?",
            (*[normalised[field] for field in PENSION_FIELDS], now, pension_id, user_id),
        )
        conn.commit()
        target, created = pension_id, False
    else:
        target = str(uuid.uuid4())
        conn.execute(
            f"""INSERT INTO pension_schemes (id,user_id,{','.join(PENSION_FIELDS)},created_at,updated_at)
                VALUES (?,?,{','.join(['?'] * len(PENSION_FIELDS))},?,?)""",
            (target, user_id, *[normalised[field] for field in PENSION_FIELDS], now, now),
        )
        conn.commit()
        created = True
    row = conn.execute(
        "SELECT * FROM pension_schemes WHERE id=? AND user_id=?", (target, user_id)
    ).fetchone()
    return serialize_pension(row), created


def list_pensions(conn, user_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM pension_schemes WHERE user_id=? ORDER BY name", (user_id,)
    ).fetchall()
    return [serialize_pension(row) for row in rows]


def delete_pension(conn, user_id: str, pension_id: str) -> bool:
    cursor = conn.execute(
        "DELETE FROM pension_schemes WHERE id=? AND user_id=?", (pension_id, user_id)
    )
    conn.commit()
    return cursor.rowcount > 0


# --- Plan calculation -------------------------------------------------------

def _module_retirement_inputs(conn, user_id: str) -> dict:
    pf_balance = 0.0
    pf_monthly = 0.0
    for row in conn.execute(
        "SELECT details_json FROM other_assets WHERE user_id=? AND asset_type IN ('epf','ppf','vpf')",
        (user_id,),
    ).fetchall():
        import json

        try:
            details = json.loads(row["details_json"] or "{}")
        except Exception:
            details = {}
        pf_balance += _f(details.get("current_balance")) or 0
        pf_monthly += (_f(details.get("monthly_contribution")) or 0) + (_f(details.get("employer_contribution")) or 0)
    pension_balance = 0.0
    pension_monthly = 0.0
    pension_income_guaranteed = 0.0
    pension_income_variable = 0.0
    spouse_pension_balance = 0.0
    spouse_pension_monthly = 0.0
    spouse_pension_income = 0.0
    spouse_schemes = 0
    income_schemes = 0
    adjusted_income_schemes = 0
    for row in conn.execute("SELECT * FROM pension_schemes WHERE user_id=?", (user_id,)).fetchall():
        row_keys = row.keys() if hasattr(row, "keys") else []
        owner = row["owner"] if "owner" in row_keys and row["owner"] else "self"
        balance = row["current_balance"] or 0
        monthly = (row["monthly_contribution"] or 0) + (row["employer_contribution"] or 0)
        income = row["expected_monthly_pension"] or 0
        pension_balance += balance
        pension_monthly += monthly
        if income > 0:
            income_schemes += 1
            if row["inflation_adjusted"]:
                adjusted_income_schemes += 1
        if row["pension_type"] == "guaranteed":
            pension_income_guaranteed += income
        else:
            pension_income_variable += income
        if owner == "spouse":
            spouse_schemes += 1
            spouse_pension_balance += balance
            spouse_pension_monthly += monthly
            spouse_pension_income += income
    real_estate_equity = 0.0
    try:
        from .properties import property_summary

        property_data = property_summary(conn, user_id)
        real_estate_equity = round(
            property_data.get("totals", {}).get("attributable_net_equity", 0.0) or 0.0, 2
        )
    except Exception:
        real_estate_equity = 0.0
    ulip_value = 0.0
    try:
        from .ulip import ulip_summary

        ulip_data = ulip_summary(conn, user_id)
        ulip_value = round(
            ulip_data.get("summary", {}).get("total_current_value", 0.0) or 0.0, 2
        )
    except Exception:
        ulip_value = 0.0
    return {
        "pf_balance": round(pf_balance, 2),
        "pf_monthly": round(pf_monthly, 2),
        "pension_balance": round(pension_balance, 2),
        "pension_monthly": round(pension_monthly, 2),
        "pension_income_guaranteed": round(pension_income_guaranteed, 2),
        "pension_income_variable": round(pension_income_variable, 2),
        "pension_inflation_adjusted": bool(income_schemes and adjusted_income_schemes == income_schemes),
        "spouse_pension_schemes": spouse_schemes,
        "spouse_pension_balance": round(spouse_pension_balance, 2),
        "spouse_pension_monthly": round(spouse_pension_monthly, 2),
        "spouse_pension_income": round(spouse_pension_income, 2),
        "real_estate_equity": real_estate_equity,
        "ulip_value": ulip_value,
    }


def _age_guidance(age: int, retirement_age: int) -> dict:
    if retirement_age <= age:
        return {
            "stage": "Retired / retirement income management, liquidity and capital preservation",
            "actions": [
                "Keep 24-36 months of essential expenses in liquid assets and review the withdrawal plan annually.",
                "Match guaranteed pension income against essential expenses before relying on variable income.",
                "Treat a working spouse's income as non-guaranteed and test the plan without it as a safety check.",
                "Protect the corpus and health cover; avoid concentrated equity, property and high-risk products.",
            ],
        }
    if age < 35:
        stage = "Wealth accumulation and long-term growth"
        actions = [
            "Build a 6-month emergency fund and adequate health/life cover first.",
            "Invest a high equity share through diversified index/flexi-cap funds and direct equity.",
            "Automate SIPs; avoid high-cost loans and leverage.",
        ]
    elif age <= 45:
        stage = "Wealth accumulation, family protection and goal-based investing"
        actions = [
            "Map each goal (education, home, retirement) to a separate portfolio and horizon.",
            "Review insurance cover and increase it with income and dependants.",
            "Start reducing single-stock and sector concentration.",
        ]
    elif age <= 55:
        stage = "Wealth consolidation, debt reduction and retirement preparation"
        actions = [
            "Increase debt and retirement allocations; avoid new high-risk bets.",
            "Prepay loans that would continue after retirement.",
            "Build a retirement expense budget and test corpus adequacy every year.",
        ]
    elif age <= 60:
        stage = "Capital preservation, retirement corpus planning and income generation"
        actions = [
            "Shift fresh contributions toward debt, arbitrage and large-cap funds.",
            "Keep 2-3 years of retirement expenses in liquid assets.",
            "Plan pension commencement, annuity options and healthcare reserves.",
        ]
    else:
        stage = "Retirement income management, liquidity and capital preservation"
        actions = [
            "Match withdrawals to a sustainable rate; keep 24-36 months of expenses liquid.",
            "Protect the corpus from concentrated equity, real estate and high-risk products.",
            "Review pension income, healthcare cover and inflation protection annually.",
        ]
    if retirement_age - age <= 5:
        actions.append("You are within five years of retirement: prioritise capital preservation and liquidity.")
    return {"stage": stage, "actions": actions}


def _simulate_accumulation(
    current_savings: float,
    monthly_contribution: float,
    years: float,
    pre_return_pct: float,
    income_growth_pct: float,
) -> float:
    months = max(0, int(round(years * 12)))
    if months == 0:
        return current_savings
    monthly_rate = (1 + pre_return_pct / 100) ** (1 / 12) - 1
    annual_contribution = monthly_contribution * 12
    corpus = current_savings
    for month in range(months):
        corpus *= 1 + monthly_rate
        corpus += annual_contribution / 12
        if (month + 1) % 12 == 0:
            annual_contribution *= 1 + income_growth_pct / 100
    return corpus


def _income_for_year(
    income_streams: list[tuple[float, bool, int | None]], year: int, inflation_pct: float
) -> float:
    factor = (1 + inflation_pct / 100) ** year
    total = 0.0
    for annual_amount, inflation_adjusted, duration_years in income_streams:
        if duration_years is not None and year >= duration_years:
            continue
        total += annual_amount * factor if inflation_adjusted else annual_amount
    return total


def _required_corpus(
    first_year_expense: float,
    income_streams: list[tuple[float, bool, int | None]],
    retirement_years: int,
    post_return_pct: float,
    inflation_pct: float,
) -> float:
    total = 0.0
    r = post_return_pct / 100
    for year in range(retirement_years):
        expense = first_year_expense * ((1 + inflation_pct / 100) ** year)
        income = _income_for_year(income_streams, year, inflation_pct)
        gap = max(0.0, expense - income)
        total += gap / ((1 + r) ** (year + 1))
    return total


def _depletion_age(
    corpus: float,
    first_year_expense: float,
    income_streams: list[tuple[float, bool, int | None]],
    retirement_age: int,
    retirement_years: int,
    post_return_pct: float,
    inflation_pct: float,
) -> int | None:
    balance = corpus
    for year in range(retirement_years):
        expense = first_year_expense * ((1 + inflation_pct / 100) ** year)
        income = _income_for_year(income_streams, year, inflation_pct)
        balance = balance * (1 + post_return_pct / 100) - max(0.0, expense - income)
        if balance < 0:
            return retirement_age + year
    return None


def calculate_children_plan(
    children: list[dict],
    inflation_pct: float,
    pre_retirement_return_pct: float,
) -> dict:
    details: list[dict] = []
    total_today = 0.0
    total_future = 0.0
    total_monthly = 0.0
    due_now = 0.0
    for index, child in enumerate(normalise_children(children)):
        age = int(child.get("age") or 0)
        goals = []
        child_today = 0.0
        child_future = 0.0
        child_monthly = 0.0
        for goal_key, label, target_age, field in CHILD_GOALS:
            amount = float(child.get(field) or 0.0)
            years = max(0, target_age - age)
            future_cost = round(amount * ((1 + inflation_pct / 100) ** years), 2)
            monthly = required_monthly_sip(future_cost, years, pre_retirement_return_pct) if years > 0 else None
            if years <= 0 and future_cost > 0:
                due_now += future_cost
            if monthly:
                child_monthly += monthly
            child_today += amount
            child_future += future_cost
            goals.append({
                "goal": goal_key,
                "label": label,
                "target_age": target_age,
                "years_to_goal": years,
                "amount_today": round(amount, 2),
                "future_cost": future_cost,
                "monthly_investment_required": monthly,
            })
        total_today += child_today
        total_future += child_future
        total_monthly += child_monthly
        details.append({
            "index": index + 1,
            "name": child.get("name") or f"Child {index + 1}",
            "age": age,
            "dependent": bool(child.get("dependent")),
            "goals": goals,
            "total_amount_today": round(child_today, 2),
            "total_future_cost": round(child_future, 2),
            "monthly_investment_required": round(child_monthly, 2),
            "notes": child.get("notes"),
        })
    return {
        "count": len(details),
        "dependent_count": sum(1 for child in details if child["dependent"]),
        "independent_count": sum(1 for child in details if not child["dependent"]),
        "total_goal_amount_today": round(total_today, 2),
        "total_future_cost": round(total_future, 2),
        "total_monthly_investment_required": round(total_monthly, 2),
        "immediate_cost_due_now": round(due_now, 2),
        "assumptions": {
            "inflation_pct": inflation_pct,
            "pre_retirement_return_pct": pre_retirement_return_pct,
            "goal_target_ages": {key: target_age for key, _, target_age, _ in CHILD_GOALS},
        },
        "children": details,
    }


def calculate_plan(profile: dict, module_inputs: dict, overrides: dict | None = None) -> dict:
    overrides = overrides or {}
    current_age = int(overrides.get("current_age", profile.get("current_age") or 30))
    retirement_age = int(overrides.get("retirement_age", profile.get("retirement_age") or 60))
    life_expectancy = int(overrides.get("life_expectancy", profile.get("life_expectancy") or 85))
    monthly_income = float(overrides.get("monthly_income", profile.get("monthly_income") or 0))
    monthly_expenses = float(overrides.get("monthly_expenses", profile.get("monthly_expenses") or 0))
    retirement_expenses = float(
        overrides.get(
            "retirement_monthly_expenses",
            profile.get("retirement_monthly_expenses") or monthly_expenses,
        ) or 0
    )
    income_growth = float(overrides.get("income_growth_pct", profile.get("income_growth_pct") or 6))
    base_inflation = float(overrides.get("inflation_pct", profile.get("inflation_pct") or settings.inflation_pct))
    base_pre = float(overrides.get("pre_retirement_return_pct", profile.get("pre_retirement_return_pct") or 10))
    base_post = float(overrides.get("post_retirement_return_pct", profile.get("post_retirement_return_pct") or 7))
    withdrawal_rate = float(overrides.get("withdrawal_rate_pct", profile.get("withdrawal_rate_pct") or 4))
    spouse_monthly_income = float(
        overrides.get("spouse_monthly_income", profile.get("spouse_monthly_income") or 0) or 0
    )
    spouse_income_growth = float(
        overrides.get(
            "spouse_income_growth_pct",
            profile.get("spouse_income_growth_pct") or income_growth,
        ) or 0
    )
    spouse_income_continues = bool(
        overrides.get(
            "spouse_income_in_retirement",
            profile.get("spouse_income_in_retirement") or False,
        )
    )
    spouse_income_adjusted = bool(
        overrides.get(
            "spouse_income_inflation_adjusted",
            profile.get("spouse_income_inflation_adjusted", True),
        )
    )
    raw_spouse_duration = overrides.get(
        "spouse_income_duration_years",
        profile.get("spouse_income_duration_years"),
    )
    spouse_duration_years: int | None = None
    if raw_spouse_duration not in (None, ""):
        try:
            parsed_duration = int(float(raw_spouse_duration))
            if parsed_duration > 0:
                spouse_duration_years = parsed_duration
        except (TypeError, ValueError):
            spouse_duration_years = None

    spouse_age_raw = overrides.get("spouse_age", profile.get("spouse_age"))
    spouse_retirement_age_raw = overrides.get("spouse_retirement_age", profile.get("spouse_retirement_age"))
    spouse_age = int(spouse_age_raw) if spouse_age_raw not in (None, "") else None
    spouse_retirement_age = int(spouse_retirement_age_raw) if spouse_retirement_age_raw not in (None, "") else None
    spouse_years_to_retirement = (
        max(0, spouse_retirement_age - spouse_age)
        if spouse_age is not None and spouse_retirement_age is not None
        else None
    )
    raw_children = overrides.get("children") if overrides.get("children") else profile.get("children")
    children = normalise_children(raw_children or [])
    children_plan = calculate_children_plan(children, base_inflation, base_pre)
    children_count = len(children)
    dependent_children = sum(1 for child in children if child.get("dependent"))

    additional_savings = float(profile.get("current_retirement_savings") or 0)
    additional_monthly = float(profile.get("monthly_retirement_contribution") or 0)
    real_estate_equity = float(module_inputs.get("real_estate_equity") or 0.0)
    ulip_value = float(module_inputs.get("ulip_value") or 0.0)
    current_savings = round(
        module_inputs["pf_balance"] + module_inputs["pension_balance"]
        + ulip_value + additional_savings + real_estate_equity, 2
    )
    monthly_contribution = round(module_inputs["pf_monthly"] + module_inputs["pension_monthly"] + additional_monthly, 2)
    monthly_pension = round(
        module_inputs["pension_income_guaranteed"] + module_inputs["pension_income_variable"], 2
    )
    years_to_retirement = max(0.0, retirement_age - current_age)
    retirement_years = max(0, life_expectancy - retirement_age)
    pension_adjusted = bool(module_inputs.get("pension_inflation_adjusted", profile.get("pension_inflation_adjusted", False)))
    spouse_monthly_at_retirement = (
        round(
            spouse_monthly_income * ((1 + spouse_income_growth / 100) ** years_to_retirement),
            2,
        )
        if spouse_income_continues and spouse_monthly_income > 0
        else 0.0
    )
    spouse_annual_income = round(spouse_monthly_at_retirement * 12, 2)
    retirement_income_monthly = round(monthly_pension + spouse_monthly_at_retirement, 2)
    spouse_income_years_assumed = (
        min(spouse_duration_years, retirement_years)
        if spouse_duration_years is not None and spouse_annual_income > 0
        else (retirement_years if spouse_annual_income > 0 else 0)
    )

    scenario_specs = {
        "conservative": {
            "label": "Conservative",
            "inflation_pct": round(base_inflation + 1.0, 2),
            "pre_retirement_return_pct": round(max(1.0, base_pre - 2.0), 2),
            "post_retirement_return_pct": round(max(1.0, base_post - 1.5), 2),
        },
        "moderate": {
            "label": "Moderate",
            "inflation_pct": round(base_inflation, 2),
            "pre_retirement_return_pct": round(base_pre, 2),
            "post_retirement_return_pct": round(base_post, 2),
        },
        "optimistic": {
            "label": "Optimistic",
            "inflation_pct": round(max(0.0, base_inflation - 1.0), 2),
            "pre_retirement_return_pct": round(base_pre + 2.0, 2),
            "post_retirement_return_pct": round(base_post + 1.5, 2),
        },
    }

    scenarios = {}
    for key, spec in scenario_specs.items():
        inflation = spec["inflation_pct"]
        pre = spec["pre_retirement_return_pct"]
        post = spec["post_retirement_return_pct"]
        future_monthly_expense = retirement_expenses * ((1 + inflation / 100) ** years_to_retirement)
        first_year_expense = future_monthly_expense * 12
        annual_pension = monthly_pension * 12
        income_streams: list[tuple[float, bool, int | None]] = [
            (annual_pension, pension_adjusted, None)
        ]
        if spouse_annual_income > 0:
            income_streams.append(
                (spouse_annual_income, spouse_income_adjusted, spouse_duration_years)
            )
        required = _required_corpus(
            first_year_expense, income_streams, retirement_years, post, inflation
        )
        projected = _simulate_accumulation(
            current_savings, monthly_contribution, years_to_retirement, pre, income_growth
        )
        gap_corpus = max(0.0, required - projected)
        monthly_required = required_monthly_sip(gap_corpus, years_to_retirement, pre) if gap_corpus > 0 and years_to_retirement > 0 else 0.0
        depletion = _depletion_age(
            projected, first_year_expense, income_streams, retirement_age, retirement_years,
            post, inflation,
        )
        income_gap_monthly = max(0.0, future_monthly_expense - retirement_income_monthly)
        scenarios[key] = {
            "label": spec["label"],
            "assumptions": {
                "inflation_pct": inflation,
                "pre_retirement_return_pct": pre,
                "post_retirement_return_pct": post,
                "withdrawal_rate_pct": withdrawal_rate,
                "income_growth_pct": income_growth,
                "pension_inflation_adjusted": pension_adjusted,
                "spouse_income_continues": spouse_income_continues,
                "spouse_income_inflation_adjusted": spouse_income_adjusted,
                "spouse_income_duration_years": spouse_duration_years,
            },
            "future_monthly_expenses": round(future_monthly_expense, 2),
            "first_year_annual_expense": round(first_year_expense, 2),
            "required_corpus": round(required, 2),
            "projected_corpus": round(projected, 2),
            "corpus_gap": round(gap_corpus, 2),
            "monthly_investment_required": round(monthly_required or 0, 2),
            "income_gap_monthly": round(income_gap_monthly, 2),
            "corpus_depletion_age": depletion,
            "corpus_lasts_to_life_expectancy": depletion is None,
            "pension_annual": round(annual_pension, 2),
            "spouse_income_annual": round(spouse_annual_income, 2),
            "spouse_income_duration_years": spouse_duration_years,
            "spouse_income_years_assumed": spouse_income_years_assumed,
            "retirement_income_monthly": round(retirement_income_monthly, 2),
        }

    # Additional five and ten-year corpus markers (moderate assumption).
    mod = scenario_specs["moderate"]
    markers = {}
    for years in (5, 10):
        markers[f"{years}y"] = round(
            _simulate_accumulation(current_savings, monthly_contribution, float(years), mod["pre_retirement_return_pct"], income_growth),
            2,
        )

    moderate = scenarios["moderate"]
    guaranteed = module_inputs["pension_income_guaranteed"]
    variable = module_inputs["pension_income_variable"]
    spouse_sensitivity = None
    if spouse_annual_income > 0:
        moderate_inflation = mod["inflation_pct"]
        moderate_post = mod["post_retirement_return_pct"]
        future_expense_without = retirement_expenses * ((1 + moderate_inflation / 100) ** years_to_retirement)
        first_year_expense_without = future_expense_without * 12
        pension_only_streams: list[tuple[float, bool, int | None]] = [
            (monthly_pension * 12, pension_adjusted, None)
        ]
        required_without = _required_corpus(
            first_year_expense_without, pension_only_streams, retirement_years,
            moderate_post, moderate_inflation,
        )
        projected_without = moderate["projected_corpus"]
        gap_without = max(0.0, required_without - projected_without)
        monthly_without = (
            required_monthly_sip(gap_without, years_to_retirement, mod["pre_retirement_return_pct"])
            if gap_without > 0 and years_to_retirement > 0 else 0.0
        )
        duration_text = (
            f"for {spouse_duration_years} year(s) after retirement"
            if spouse_duration_years is not None else
            "through the entire plan horizon"
        )
        spouse_sensitivity = {
            "monthly_income_at_retirement": round(spouse_monthly_at_retirement, 2),
            "annual_income_at_retirement": round(spouse_annual_income, 2),
            "duration_years": spouse_duration_years,
            "duration_text": duration_text,
            "inflation_adjusted": spouse_income_adjusted,
            "required_corpus_without_spouse_income": round(required_without, 2),
            "corpus_gap_without_spouse_income": round(gap_without, 2),
            "monthly_investment_required_without_spouse_income": round(monthly_without or 0, 2),
            "depletion_age_without_spouse_income": _depletion_age(
                projected_without, first_year_expense_without, pension_only_streams,
                retirement_age, retirement_years, moderate_post, moderate_inflation,
            ),
            "note": (
                f"Spouse/partner income is assumed {duration_text} and treated as non-guaranteed. "
                "This sensitivity removes it from the moderate scenario so the plan can be tested if that income stops."
            ),
        }
    return {
        "inputs": {
            "current_age": current_age,
            "retirement_age": retirement_age,
            "life_expectancy": life_expectancy,
            "monthly_income": monthly_income,
            "monthly_expenses": monthly_expenses,
            "retirement_monthly_expenses": retirement_expenses,
            "income_growth_pct": income_growth,
            "inflation_pct": base_inflation,
            "pre_retirement_return_pct": base_pre,
            "post_retirement_return_pct": base_post,
            "withdrawal_rate_pct": withdrawal_rate,
            "current_retirement_savings": current_savings,
            "ulip_current_value": round(ulip_value, 2),
            "monthly_retirement_contribution": monthly_contribution,
            "monthly_pension_income": monthly_pension,
            "spouse_age": spouse_age,
            "spouse_retirement_age": spouse_retirement_age,
            "spouse_years_to_retirement": spouse_years_to_retirement,
            "spouse_monthly_income": spouse_monthly_income,
            "spouse_income_growth_pct": spouse_income_growth,
            "spouse_income_in_retirement": spouse_income_continues,
            "spouse_income_inflation_adjusted": spouse_income_adjusted,
            "spouse_income_duration_years": spouse_duration_years,
            "spouse_income_years_assumed": spouse_income_years_assumed,
            "spouse_income_at_retirement_monthly": spouse_monthly_at_retirement,
            "monthly_retirement_income": retirement_income_monthly,
            "children_count": children_count,
            "dependent_children_count": dependent_children,
            "years_to_retirement": round(years_to_retirement, 2),
            "retirement_years": retirement_years,
        },
        "sources": {
            "provident_fund_balance": module_inputs["pf_balance"],
            "pension_balance": module_inputs["pension_balance"],
            "ulip_current_value": round(ulip_value, 2),
            "additional_retirement_savings": additional_savings,
            "real_estate_equity": round(real_estate_equity, 2),
            "provident_fund_monthly": module_inputs["pf_monthly"],
            "pension_monthly": module_inputs["pension_monthly"],
            "additional_monthly_contribution": additional_monthly,
            "pension_income_guaranteed_monthly": guaranteed,
            "pension_income_variable_monthly": variable,
            "spouse_income_at_retirement_monthly": spouse_monthly_at_retirement,
            "spouse_income_annual": spouse_annual_income,
            "spouse_income_duration_years": spouse_duration_years,
            "spouse_income_years_assumed": spouse_income_years_assumed,
            "spouse_pension_schemes": module_inputs.get("spouse_pension_schemes", 0),
            "spouse_pension_balance": module_inputs.get("spouse_pension_balance", 0.0),
            "spouse_pension_monthly": module_inputs.get("spouse_pension_monthly", 0.0),
            "spouse_pension_income": module_inputs.get("spouse_pension_income", 0.0),
            "children_total_goal_today": children_plan["total_goal_amount_today"],
            "children_total_future_cost": children_plan["total_future_cost"],
            "children_total_monthly_investment": children_plan["total_monthly_investment_required"],
        },
        "spouse_income": spouse_sensitivity,
        "children_plan": children_plan,
        "scenarios": scenarios,
        "base_case": moderate,
        "five_year_corpus": markers["5y"],
        "ten_year_corpus": markers["10y"],
        "age_guidance": _age_guidance(current_age, retirement_age),
        "notes": [
            "Guaranteed pension income is shown separately from variable/estimated pension income.",
            "Projected corpus uses estimated investment returns; it is not guaranteed.",
            "EPF/PPF/VPF and pension balances recorded in the modules are included automatically; avoid re-entering them in additional savings.",
            "Attributable net property equity from the Properties module is included in current retirement savings (current value x ownership % minus your share of linked/manual property loans).",
            "ULIPs, equity and mutual funds are not counted here unless entered as additional retirement savings.",
            "Real estate is illiquid and its value is an estimate; linked property loans are counted once through the Loans module in net worth.",
            "Spouse/partner income is included only if 'continues in retirement' is selected. Its duration after retirement is user-supplied (or the full plan horizon when left blank), treated as non-guaranteed, and shown with a no-spouse-income sensitivity.",
            "Spouse income does not automatically add to savings; record the amount actually set aside as an additional monthly retirement investment.",
            "Pension schemes marked as owned by the spouse are included in household pension income and balances; the spouse income sensitivity still tests the plan without the working spouse's income.",
            "Children's education, foreign studies, foreign travel and marriage goals are shown separately from the retirement corpus so they can be funded with separate goal-based investments; future costs use inflation and monthly investment amounts use the pre-retirement return assumption.",
            "Review the spouse age, spouse retirement age, dependent children count and child goal amounts whenever family details change.",
            "Reference assumptions must be reviewed against current inflation, tax and rate conditions.",
        ],
        "disclaimer": (
            "Retirement projections are educational estimates with stated assumptions, not a guarantee. "
            "Consult a SEBI-registered investment adviser and a tax professional before acting."
        ),
    }


def build_retirement_plan(conn, user_id: str, overrides: dict | None = None) -> dict:
    profile = get_retirement_profile(conn, user_id)
    module_inputs = _module_retirement_inputs(conn, user_id)
    pensions = list_pensions(conn, user_id)
    if not profile:
        return {
            "profile": None,
            "pensions": pensions,
            "module_inputs": module_inputs,
            "plan": None,
            "message": "Complete the retirement profile to generate projections.",
        }
    if overrides:
        merged = {**profile, **overrides}
        plan = calculate_plan(merged, module_inputs, overrides)
    else:
        plan = calculate_plan(profile, module_inputs)
    return {
        "profile": profile,
        "pensions": pensions,
        "module_inputs": module_inputs,
        "plan": plan,
    }
