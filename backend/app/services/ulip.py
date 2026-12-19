"""Unit-linked insurance policy and underlying fund tracking.

Policies are stored separately from their underlying funds so a single policy can
hold several funds with different NAVs, unit balances and allocation weights.
Every current value is recalculated as ``units x latest NAV``; unverified or
missing NAVs are explicitly flagged rather than estimated. Legacy flat ULIP rows
from Other Assets are migrated once into one policy and one fund at startup.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from . import ulip_nav
from .finance_math import hash_identifier, mask_identifier, parse_date

POLICY_STATUSES = ("Active", "Matured", "Surrendered")
PREMIUM_FREQUENCIES = ("monthly", "quarterly", "half-yearly", "annual", "single")
SAMPLE_PROVIDER = "ICICI Prudential Life Insurance"
SAMPLE_POLICY_NAME = "ICICI Life LifeTime Pension Maxima"
SAMPLE_FUNDS = (
    {
        "fund_name": "Pension Multi Cap Growth Fund",
        "fund_code": "091",
        "scheme_identifier": "ULIF 091 11/01/10 PMCapGro 105",
        "nav": 55.10,
        "units": 30277.0149,
    },
    {
        "fund_name": "Pension Multi Cap Balanced Fund",
        "fund_code": "094",
        "scheme_identifier": "ULIF 094 11/01/10 PMCapBal 105",
        "nav": 42.30,
        "units": 1848.1480,
    },
    {
        "fund_name": "Pension Bluechip Fund",
        "fund_code": "093",
        "scheme_identifier": "ULIF 093 11/01/10 PBluChip 105",
        "nav": 47.45,
        "units": 3561.7448,
    },
    {
        "fund_name": "Pension Money Market Fund",
        "fund_code": "096",
        "scheme_identifier": "ULIF 096 11/01/10 PMoneyMkt 105",
        "nav": 30.36,
        "units": 3420.9864,
    },
    {
        "fund_name": "Pension Income Fund",
        "fund_code": "095",
        "scheme_identifier": "ULIF 095 11/01/10 PIncome 105",
        "nav": 33.48,
        "units": 2387.0075,
    },
    {
        "fund_name": "Pension Multi Cap Growth Fund",
        "fund_code": "091",
        "scheme_identifier": "ULIF 091 11/01/10 PMCapGro 105",
        "nav": 55.10,
        "units": 47477.7831,
    },
    {
        "fund_name": "Pension Bluechip Fund",
        "fund_code": "093",
        "scheme_identifier": "ULIF 093 11/01/10 PBluChip 105",
        "nav": 47.45,
        "units": 4432.7846,
    },
)
DISCLAIMER = (
    "ULIP values are educational tracking based on units and NAVs you or a configured feed supply. "
    "NAV data may be delayed; verify every NAV, unit balance and policy charge with the insurer's "
    "statement before acting. ULIPs combine insurance and market-linked investments, are subject to "
    "lock-in and charges, and are not guaranteed. They are shown separately from direct equity and "
    "mutual funds."
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _date_text(value, label: str) -> str | None:
    if value in (None, ""):
        return None
    parsed = parse_date(value)
    if not parsed:
        raise ValueError(f"{label} must be a valid date")
    return parsed.isoformat()


def _number(value) -> float | None:
    if value in (None, ""):
        return None
    try:
        parsed = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return parsed


def _text(value, max_length: int | None = None) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    if not cleaned:
        return None
    return cleaned[:max_length] if max_length else cleaned


def _calculate_fund_value(units: float | None, nav: float | None) -> float | None:
    if units is None or nav is None:
        return None
    return round(float(units) * float(nav), 2)


def _recalc_policy(conn, policy_id: str) -> None:
    rows = conn.execute(
        "SELECT id, units, nav FROM ulip_funds WHERE policy_id=?", (policy_id,)
    ).fetchall()
    computed = [
        (row["id"], _calculate_fund_value(row["units"], row["nav"])) for row in rows
    ]
    total = round(sum(value for _, value in computed if value is not None), 2)
    for fund_id, value in computed:
        allocation = round(value / total * 100, 2) if value is not None and total > 0 else 0.0
        conn.execute(
            "UPDATE ulip_funds SET current_fund_value=?, allocation_pct=? WHERE id=?",
            (value, allocation, fund_id),
        )


def _serialize_fund(row) -> dict:
    item = dict(row)
    item["units"] = float(item.get("units") or 0.0)
    item["verification_required"] = bool(item.get("verification_required"))
    item["current_fund_value"] = (
        round(float(item["current_fund_value"]), 2)
        if item.get("current_fund_value") is not None else None
    )
    item["allocation_pct"] = (
        round(float(item["allocation_pct"]), 2)
        if item.get("allocation_pct") is not None else 0.0
    )
    for key in ("legacy_asset_id", "user_id"):
        item.pop(key, None)
    return item


def _serialize_policy(row, funds: list[dict]) -> dict:
    item = dict(row)
    for key in ("policy_number_hash", "legacy_asset_id", "user_id"):
        item.pop(key, None)
    total_current = round(sum(f.get("current_fund_value") or 0.0 for f in funds), 2)
    total_invested_funds = round(sum(f.get("investment_amount") or 0.0 for f in funds), 2)
    fund_invested_supplied = any(f.get("investment_amount") is not None for f in funds)
    total_invested = (
        round(float(item["total_invested_amount"]), 2)
        if item.get("total_invested_amount") is not None else
        (total_invested_funds if fund_invested_supplied else None)
    )
    total_units = round(sum(f.get("units") or 0.0 for f in funds), 4)
    nav_dates = [f.get("nav_date") for f in funds if f.get("nav_date")]
    updated_times = [f.get("nav_last_updated_at") for f in funds if f.get("nav_last_updated_at")]
    allocation = [
        {
            "fund_id": f["id"],
            "fund_name": f["fund_name"],
            "value": f.get("current_fund_value") or 0.0,
            "weight_pct": f.get("allocation_pct") or 0.0,
        }
        for f in funds if (f.get("current_fund_value") or 0.0) > 0
    ]
    return {
        **item,
        "fund_count": len(funds),
        "total_units": total_units,
        "total_current_value": total_current,
        "total_invested_amount": total_invested,
        "fund_invested_amount": total_invested_funds,
        "unrealized_gain": (
            round(total_current - total_invested, 2)
            if total_invested is not None and (item.get("total_invested_amount") is not None or fund_invested_supplied)
            else None
        ),
        "unrealized_gain_pct": (
            round((total_current / total_invested - 1) * 100, 2)
            if total_invested not in (None, 0) else None
        ),
        "last_nav_date": max(nav_dates) if nav_dates else None,
        "last_nav_updated_at": max(updated_times) if updated_times else None,
        "verification_required_count": sum(
            1 for f in funds if f.get("verification_required")
        ),
        "allocation_by_fund": allocation,
        "funds": funds,
    }


def _serialize_policies(conn, rows) -> list[dict]:
    policies: list[dict] = []
    for row in rows:
        funds = [
            _serialize_fund(fund_row)
            for fund_row in conn.execute(
                """SELECT * FROM ulip_funds WHERE policy_id=? AND user_id=?
                   ORDER BY fund_name, created_at, id""",
                (row["id"], row["user_id"]),
            ).fetchall()
        ]
        policies.append(_serialize_policy(row, funds))
    return policies


def list_policies(conn, user_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM ulip_policies WHERE user_id=? ORDER BY created_at, policy_name",
        (user_id,),
    ).fetchall()
    return _serialize_policies(conn, rows)


def get_policy(conn, user_id: str, policy_id: str) -> dict | None:
    row = conn.execute(
        "SELECT * FROM ulip_policies WHERE id=? AND user_id=?", (policy_id, user_id)
    ).fetchone()
    if not row:
        return None
    return _serialize_policies(conn, [row])[0]


def _consolidated_funds(policies: list[dict]) -> list[dict]:
    grouped: dict[str, dict] = {}
    for policy in policies:
        for fund in policy.get("funds") or []:
            code_key = str(fund.get("fund_code") or "").strip().upper()
            scheme_key = str(fund.get("scheme_identifier") or "").strip().upper()
            name_key = str(fund.get("fund_name") or "").strip().lower()
            key = (
                f"code:{code_key}" if code_key
                else f"scheme:{scheme_key}" if scheme_key
                else f"name:{name_key}"
            )
            entry = grouped.setdefault(key, {
                "fund_name": fund["fund_name"],
                "fund_code": fund.get("fund_code"),
                "scheme_identifier": fund.get("scheme_identifier"),
                "total_units": 0.0,
                "investment_amount": 0.0,
                "investment_supplied": False,
                "current_value": 0.0,
                "nav": fund.get("nav"),
                "nav_date": fund.get("nav_date"),
                "data_source": fund.get("data_source"),
                "nav_status": fund.get("nav_status"),
                "verification_required": False,
                "policy_ids": set(),
                "fund_count": 0,
            })
            entry["total_units"] += fund.get("units") or 0.0
            entry["current_value"] += fund.get("current_fund_value") or 0.0
            if fund.get("investment_amount") is not None:
                entry["investment_amount"] += float(fund["investment_amount"])
                entry["investment_supplied"] = True
            entry["policy_ids"].add(policy["id"])
            entry["fund_count"] += 1
            entry["verification_required"] = bool(
                entry["verification_required"] or fund.get("verification_required")
            )
            # Keep the latest NAV metadata when the same fund appears in policies.
            if fund.get("nav_date") and (
                not entry.get("nav_date") or str(fund["nav_date"]) >= str(entry["nav_date"])
            ):
                entry["nav"] = fund.get("nav")
                entry["nav_date"] = fund.get("nav_date")
                entry["data_source"] = fund.get("data_source")
                entry["nav_status"] = fund.get("nav_status")
            if fund.get("last_nav_updated_at") and not entry.get("last_nav_updated_at"):
                entry["last_nav_updated_at"] = fund.get("last_nav_updated_at")
    total_value = sum(
        (entry["current_value"] for entry in grouped.values() if entry["current_value"] > 0),
        0.0,
    )
    result = []
    for entry in grouped.values():
        result.append({
            "fund_name": entry["fund_name"],
            "fund_code": entry["fund_code"],
            "scheme_identifier": entry["scheme_identifier"],
            "total_units": round(entry["total_units"], 4),
            "investment_amount": (
                round(entry["investment_amount"], 2)
                if entry["investment_supplied"] else None
            ),
            "current_value": round(entry["current_value"], 2),
            "weight_pct": round(entry["current_value"] / total_value * 100, 2)
            if total_value > 0 else 0.0,
            "nav": entry["nav"],
            "nav_date": entry["nav_date"],
            "data_source": entry["data_source"],
            "nav_status": entry["nav_status"],
            "verification_required": entry["verification_required"],
            "policy_count": len(entry["policy_ids"]),
            "fund_count": entry["fund_count"],
            "last_nav_updated_at": entry.get("last_nav_updated_at"),
        })
    result.sort(key=lambda item: item["current_value"], reverse=True)
    return result


def ulip_summary(conn, user_id: str) -> dict:
    policies = list_policies(conn, user_id)
    consolidated = _consolidated_funds(policies)
    total_current = round(sum(p.get("total_current_value") or 0.0 for p in policies), 2)
    invested_values = [
        p["total_invested_amount"] for p in policies if p.get("total_invested_amount") is not None
    ]
    total_invested = round(sum(invested_values), 2) if invested_values else None
    total_units = round(sum(p.get("total_units") or 0.0 for p in policies), 4)
    nav_dates = [p["last_nav_date"] for p in policies if p.get("last_nav_date")]
    updated_times = [
        p["last_nav_updated_at"] for p in policies if p.get("last_nav_updated_at")
    ]
    verification_count = sum(
        p.get("verification_required_count") or 0 for p in policies
    )
    fund_count = sum(p.get("fund_count") or 0 for p in policies)
    return {
        "as_of": _now(),
        "summary": {
            "policy_count": len(policies),
            "provider_count": len({str(p.get("provider") or "").strip().lower() for p in policies if p.get("provider")}),
            "fund_count": fund_count,
            "active_policy_count": sum(1 for p in policies if p.get("policy_status") == "Active"),
            "total_current_value": total_current,
            "total_invested_amount": total_invested,
            "total_unrealized_gain": (
                round(total_current - total_invested, 2)
                if total_invested is not None else None
            ),
            "total_units": total_units,
            "last_nav_date": max(nav_dates) if nav_dates else None,
            "last_nav_updated_at": max(updated_times) if updated_times else None,
            "verification_required_count": verification_count,
            "sample_policy_count": sum(
                1 for p in policies if p.get("data_source") == "sample_provided"
            ),
        },
        "nav_provider": ulip_nav.provider_info(),
        "policies": policies,
        "consolidated_by_fund": consolidated,
        "notes": [
            "Current value for each fund is units x latest NAV; policy value is the sum of its funds.",
            "Automatic NAV updates require an exact fund code or SFIN match. Similarly named mutual-fund NAVs are never substituted.",
            "Unverified or unavailable NAVs stay flagged; update them manually after checking the insurer statement.",
            "ULIP values are included once in total assets and the retirement-planning asset base, separate from direct equity and mutual funds.",
            DISCLAIMER,
        ],
    }


def _normalise_policy(data: dict, existing=None) -> dict:
    provider = _text(data.get("provider"), 200)
    policy_name = _text(data.get("policy_name"), 200)
    if not provider:
        raise ValueError("Insurance company / provider is required")
    if not policy_name:
        raise ValueError("Policy name is required")
    frequency = str(data.get("premium_frequency") or "annual").strip().lower()
    if frequency not in PREMIUM_FREQUENCIES:
        raise ValueError("Unsupported premium frequency")
    status = str(data.get("policy_status") or "Active").strip().title()
    if status not in POLICY_STATUSES:
        raise ValueError("Policy status must be Active, Matured or Surrendered")
    start_date = _date_text(data.get("start_date"), "Policy start date")
    maturity_date = _date_text(data.get("maturity_date"), "Policy maturity date")
    if start_date and maturity_date and maturity_date < start_date:
        raise ValueError("Maturity date cannot be before the policy start date")
    premium = _number(data.get("premium_amount"))
    total_invested = _number(data.get("total_invested_amount"))
    if premium is not None and premium < 0:
        raise ValueError("Premium amount cannot be negative")
    if total_invested is not None and total_invested < 0:
        raise ValueError("Total invested amount cannot be negative")
    raw_identifier = data.get("policy_number")
    if raw_identifier is not None and str(raw_identifier).strip():
        masked = mask_identifier(str(raw_identifier).strip())
        hashed = hash_identifier(str(raw_identifier).strip())
    elif existing is not None:
        masked = existing["policy_number_masked"]
        hashed = existing["policy_number_hash"]
    else:
        masked = None
        hashed = None
    return {
        "provider": provider,
        "policy_name": policy_name,
        "policy_number_masked": masked,
        "policy_number_hash": hashed,
        "start_date": start_date,
        "maturity_date": maturity_date,
        "premium_amount": premium,
        "premium_frequency": frequency,
        "total_invested_amount": total_invested,
        "policy_status": status,
        "data_source": (
            data.get("data_source") if data.get("data_source") is not None
            else (existing["data_source"] if existing is not None else "manual")
        ),
        "notes": _text(data.get("notes"), 1000),
    }


POLICY_FIELDS = [
    "provider", "policy_name", "policy_number_masked", "policy_number_hash",
    "start_date", "maturity_date", "premium_amount", "premium_frequency",
    "total_invested_amount", "policy_status", "data_source", "notes",
]


def save_policy(conn, user_id: str, data: dict, policy_id: str | None = None) -> tuple[dict, bool]:
    existing = None
    if policy_id:
        existing = conn.execute(
            "SELECT * FROM ulip_policies WHERE id=? AND user_id=?", (policy_id, user_id)
        ).fetchone()
        if not existing:
            raise ValueError("ULIP policy not found")
    normalised = _normalise_policy(data, existing)
    if normalised["policy_number_hash"]:
        duplicate = conn.execute(
            """SELECT id FROM ulip_policies
               WHERE user_id=? AND lower(provider)=lower(?) AND policy_number_hash=?
                 AND id<>?""",
            (
                user_id, normalised["provider"], normalised["policy_number_hash"],
                policy_id or "",
            ),
        ).fetchone()
        if duplicate:
            raise ValueError(
                "A policy with this number already exists for this insurance company"
            )
    now = _now()
    if policy_id:
        assignments = ", ".join(f"{field}=?" for field in POLICY_FIELDS)
        conn.execute(
            f"UPDATE ulip_policies SET {assignments}, updated_at=? WHERE id=? AND user_id=?",
            (*[normalised[field] for field in POLICY_FIELDS], now, policy_id, user_id),
        )
        conn.commit()
        target, created = policy_id, False
    else:
        target = str(uuid.uuid4())
        conn.execute(
            f"""INSERT INTO ulip_policies
                (id,user_id,{','.join(POLICY_FIELDS)},created_at,updated_at)
                VALUES (?,?,{','.join(['?'] * len(POLICY_FIELDS))},?,?)""",
            (target, user_id, *[normalised[field] for field in POLICY_FIELDS], now, now),
        )
        conn.commit()
        created = True
    return get_policy(conn, user_id, target), created


def delete_policy(conn, user_id: str, policy_id: str) -> bool:
    cursor = conn.execute(
        "DELETE FROM ulip_policies WHERE id=? AND user_id=?", (policy_id, user_id)
    )
    conn.commit()
    return cursor.rowcount > 0


def _normalise_fund(data: dict, existing=None, now: str | None = None) -> dict:
    fund_name = _text(data.get("fund_name"), 200)
    if not fund_name:
        raise ValueError("Fund name is required")
    units = _number(data.get("units"))
    if units is None:
        raise ValueError("Units are required")
    if units < 0:
        raise ValueError("Units cannot be negative")
    raw_nav = data.get("nav")
    nav = _number(raw_nav) if raw_nav not in (None, "") else None
    if raw_nav not in (None, "") and nav is None:
        raise ValueError("NAV must be a valid non-negative number")
    if nav is not None and nav < 0:
        raise ValueError("NAV cannot be negative")
    nav_date = _date_text(data.get("nav_date"), "NAV date")
    if nav is not None and nav_date is None:
        nav_date = (
            existing["nav_date"] if existing is not None and existing["nav_date"]
            else date.today().isoformat()
        )
    if nav is None:
        nav_date = nav_date if nav_date else None
    investment = _number(data.get("investment_amount"))
    if investment is not None and investment < 0:
        raise ValueError("Investment amount cannot be negative")
    now = now or _now()
    if nav is None:
        data_source = "manual"
        nav_status = "verification_required"
        verification_required = 1
        nav_last_updated_at = existing["nav_last_updated_at"] if existing is not None else None
    elif (
        existing is not None
        and existing["nav"] is not None
        and abs(float(existing["nav"]) - nav) < 1e-9
        and existing["nav_date"] == nav_date
        and existing["data_source"] not in (None, "", "manual")
    ):
        # Editing descriptive fields without changing a verified/sample NAV keeps
        # its provenance and verification state.
        data_source = existing["data_source"]
        nav_status = existing["nav_status"]
        verification_required = existing["verification_required"]
        nav_last_updated_at = existing["nav_last_updated_at"]
    else:
        data_source = "manual"
        nav_status = "manual"
        verification_required = 0
        nav_last_updated_at = now
    return {
        "fund_name": fund_name,
        "fund_code": _text(data.get("fund_code"), 80),
        "scheme_identifier": _text(data.get("scheme_identifier"), 200),
        "nav": round(nav, 6) if nav is not None else None,
        "nav_date": nav_date,
        "units": round(units, 4),
        "investment_amount": round(investment, 2) if investment is not None else None,
        "current_fund_value": _calculate_fund_value(units, nav),
        "data_source": data_source,
        "nav_status": nav_status,
        "nav_last_updated_at": nav_last_updated_at,
        "verification_required": int(verification_required),
    }


FUND_FIELDS = [
    "fund_name", "fund_code", "scheme_identifier", "nav", "nav_date", "units",
    "investment_amount", "current_fund_value", "data_source", "nav_status",
    "nav_last_updated_at", "verification_required",
]


def save_fund(
    conn,
    user_id: str,
    policy_id: str,
    data: dict,
    fund_id: str | None = None,
) -> tuple[dict, dict, bool]:
    policy_row = conn.execute(
        "SELECT * FROM ulip_policies WHERE id=? AND user_id=?", (policy_id, user_id)
    ).fetchone()
    if not policy_row:
        raise ValueError("ULIP policy not found")
    existing = None
    if fund_id:
        existing = conn.execute(
            "SELECT * FROM ulip_funds WHERE id=? AND policy_id=? AND user_id=?",
            (fund_id, policy_id, user_id),
        ).fetchone()
        if not existing:
            raise ValueError("ULIP fund not found")
    now = _now()
    normalised = _normalise_fund(data, existing, now)
    if fund_id:
        assignments = ", ".join(f"{field}=?" for field in FUND_FIELDS)
        conn.execute(
            f"""UPDATE ulip_funds SET {assignments}, updated_at=?
                WHERE id=? AND policy_id=? AND user_id=?""",
            (
                *[normalised[field] for field in FUND_FIELDS], now,
                fund_id, policy_id, user_id,
            ),
        )
        target, created = fund_id, False
    else:
        target = str(uuid.uuid4())
        conn.execute(
            f"""INSERT INTO ulip_funds
                (id,policy_id,user_id,{','.join(FUND_FIELDS)},created_at,updated_at)
                VALUES (?,?,?,{','.join(['?'] * len(FUND_FIELDS))},?,?)""",
            (
                target, policy_id, user_id,
                *[normalised[field] for field in FUND_FIELDS], now, now,
            ),
        )
        created = True
    _recalc_policy(conn, policy_id)
    conn.commit()
    fund_row = conn.execute(
        "SELECT * FROM ulip_funds WHERE id=? AND policy_id=? AND user_id=?",
        (target, policy_id, user_id),
    ).fetchone()
    return _serialize_fund(fund_row), get_policy(conn, user_id, policy_id), created


def delete_fund(conn, user_id: str, policy_id: str, fund_id: str) -> dict | None:
    existing = conn.execute(
        "SELECT * FROM ulip_funds WHERE id=? AND policy_id=? AND user_id=?",
        (fund_id, policy_id, user_id),
    ).fetchone()
    if not existing:
        return None
    conn.execute(
        "DELETE FROM ulip_funds WHERE id=? AND policy_id=? AND user_id=?",
        (fund_id, policy_id, user_id),
    )
    _recalc_policy(conn, policy_id)
    conn.commit()
    return get_policy(conn, user_id, policy_id)


def refresh_nav(
    conn,
    user_id: str,
    policy_id: str | None = None,
) -> dict:
    params: list = [user_id]
    policy_sql = "SELECT * FROM ulip_policies WHERE user_id=?"
    if policy_id:
        policy_sql += " AND id=?"
        params.append(policy_id)
    policy_rows = conn.execute(policy_sql, params).fetchall()
    if policy_id and not policy_rows:
        raise ValueError("ULIP policy not found")
    policy_ids = {row["id"] for row in policy_rows}
    if not policy_ids:
        return {
            "results": [],
            "refreshed_count": 0,
            "failed_count": 0,
            "message": "No ULIP funds available to refresh.",
            "summary": ulip_summary(conn, user_id),
        }
    placeholders = ",".join("?" for _ in policy_ids)
    fund_rows = conn.execute(
        f"""SELECT * FROM ulip_funds
            WHERE user_id=? AND policy_id IN ({placeholders})
            ORDER BY policy_id, fund_name, id""",
        [user_id, *sorted(policy_ids)],
    ).fetchall()
    now = _now()
    results: list[dict] = []
    refreshed = 0
    failed = 0
    touched_policies: set[str] = set()
    for fund in fund_rows:
        try:
            outcome = ulip_nav.fetch_latest_nav(
                fund["fund_code"], fund["scheme_identifier"], fund["fund_name"]
            )
        except Exception as exc:  # defensive: keep stored NAV intact
            outcome = {
                "status": "provider_unavailable",
                "nav": None,
                "nav_date": None,
                "data_source": fund["data_source"],
                "matched_by": None,
                "verification_required": True,
                "message": f"NAV refresh failed ({type(exc).__name__}); stored NAV preserved.",
            }
        if outcome.get("nav") is not None and not outcome.get("verification_required"):
            new_nav = round(float(outcome["nav"]), 6)
            new_nav_date = outcome.get("nav_date") or date.today().isoformat()
            source = outcome.get("data_source") or "configured_feed"
            conn.execute(
                """UPDATE ulip_funds
                   SET nav=?, nav_date=?, data_source=?, nav_status='verified',
                       nav_last_updated_at=?, verification_required=0, updated_at=?
                   WHERE id=? AND user_id=?""",
                (new_nav, new_nav_date, source, now, now, fund["id"], user_id),
            )
            refreshed += 1
            results.append({
                "fund_id": fund["id"],
                "policy_id": fund["policy_id"],
                "fund_name": fund["fund_name"],
                "fund_code": fund["fund_code"],
                "status": "verified",
                "matched_by": outcome.get("matched_by"),
                "nav_applied": new_nav,
                "nav_date": new_nav_date,
                "nav_preserved": fund["nav"],
                "message": outcome.get("message") or "NAV updated from exact match.",
            })
        else:
            conn.execute(
                """UPDATE ulip_funds
                   SET nav_status='verification_required', verification_required=1,
                       updated_at=?
                   WHERE id=? AND user_id=?""",
                (now, fund["id"], user_id),
            )
            failed += 1
            results.append({
                "fund_id": fund["id"],
                "policy_id": fund["policy_id"],
                "fund_name": fund["fund_name"],
                "fund_code": fund["fund_code"],
                "status": outcome.get("status") or "verification_required",
                "matched_by": outcome.get("matched_by"),
                "nav_applied": None,
                "nav_date": fund["nav_date"],
                "nav_preserved": fund["nav"],
                "message": outcome.get("message") or "NAV left unchanged; verify manually.",
            })
        touched_policies.add(fund["policy_id"])
    for touched in touched_policies:
        _recalc_policy(conn, touched)
        conn.execute("UPDATE ulip_policies SET updated_at=? WHERE id=?", (now, touched))
    conn.commit()
    return {
        "results": results,
        "refreshed_count": refreshed,
        "failed_count": failed,
        "message": (
            f"Verified and updated {refreshed} fund NAV(s)."
            if refreshed and not failed else
            f"{refreshed} fund NAV(s) updated; {failed} left unchanged and flagged for manual verification."
            if refreshed else
            "No NAVs were updated. All funds were left unchanged and flagged for manual verification."
        ),
        "summary": ulip_summary(conn, user_id),
    }


def _insert_sample_policy(
    conn,
    user_id: str,
    fund_specs: list[dict],
    now: str,
) -> str:
    policy_id = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO ulip_policies
           (id,user_id,provider,policy_name,policy_number_masked,policy_number_hash,
            start_date,maturity_date,premium_amount,premium_frequency,total_invested_amount,
            policy_status,data_source,notes,legacy_asset_id,created_at,updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            policy_id, user_id, SAMPLE_PROVIDER, SAMPLE_POLICY_NAME,
            None, None, None, None, None, "annual", None,
            "Active", "sample_provided",
            "Sample data provided for validation: two ICICI Life LifeTime Pension Maxima policies "
            "with fund units and sample NAVs. Verify NAVs with the insurer before relying on values.",
            None, now, now,
        ),
    )
    for spec in fund_specs:
        fund_id = str(uuid.uuid4())
        nav = float(spec["nav"])
        units = float(spec["units"])
        conn.execute(
            """INSERT INTO ulip_funds
               (id,policy_id,user_id,fund_name,fund_code,scheme_identifier,nav,nav_date,units,
                investment_amount,current_fund_value,allocation_pct,data_source,nav_status,
                nav_last_updated_at,verification_required,legacy_asset_id,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                fund_id, policy_id, user_id, spec["fund_name"], spec["fund_code"],
                spec["scheme_identifier"], round(nav, 6), date.today().isoformat(),
                round(units, 4), None, _calculate_fund_value(units, nav), 0.0,
                "sample_provided", "sample_provided", now, 1, None, now, now,
            ),
        )
    _recalc_policy(conn, policy_id)
    return policy_id


def create_sample_data(conn, user_id: str) -> tuple[dict, bool]:
    existing = conn.execute(
        """SELECT id FROM ulip_policies
           WHERE user_id=? AND data_source='sample_provided' LIMIT 1""",
        (user_id,),
    ).fetchone()
    if existing:
        return ulip_summary(conn, user_id), False
    now = _now()
    _insert_sample_policy(conn, user_id, list(SAMPLE_FUNDS[:3]), now)
    _insert_sample_policy(conn, user_id, list(SAMPLE_FUNDS[3:]), now)
    conn.commit()
    return ulip_summary(conn, user_id), True
