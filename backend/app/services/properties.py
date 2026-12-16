"""Property and real-estate asset management (multiple properties, valuations,
ownership shares, linked loans and agricultural land details)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from .finance_math import parse_date
from .loans import LOAN_LABELS

PROPERTY_TYPES = [
    ("primary_residence", "Primary residence"),
    ("second_home", "Second residential property"),
    ("residential_apartment", "Apartment / Flat"),
    ("commercial", "Commercial property"),
    ("agricultural_land", "Agricultural land"),
    ("paddy_field", "Paddy field"),
    ("plantation", "Coconut / Mango plantation"),
    ("vacant_land", "Vacant land"),
    ("plot", "Plot"),
    ("other", "Other property"),
]
PROPERTY_TYPE_ALIASES = {
    "home": "primary_residence",
    "residential": "primary_residence",
    "residential_home": "primary_residence",
    "house": "primary_residence",
    "second_house": "second_home",
    "apartment": "residential_apartment",
    "flat": "residential_apartment",
    "agriculture": "agricultural_land",
    "agricultural": "agricultural_land",
    "farm_land": "agricultural_land",
    "paddy": "paddy_field",
    "paddy_land": "paddy_field",
    "coconut_plantation": "plantation",
    "mango_plantation": "plantation",
    "coconut_or_mango_plantation": "plantation",
    "vacant": "vacant_land",
    "land": "vacant_land",
    "other_real_estate": "other",
}
OWNERSHIP_TYPES = [
    ("self", "Self"), ("spouse", "Spouse"), ("joint", "Joint"), ("family", "Family"), ("other", "Other"),
]
OWNERSHIP_ALIASES = {"own": "self", "self_owned": "self", "husband": "spouse", "wife": "spouse"}
OCCUPANCY_TYPES = [
    ("self_occupied", "Self-occupied"),
    ("rented", "Rented"),
    ("vacant", "Vacant"),
    ("agriculture", "Agricultural use"),
]
OCCUPANCY_ALIASES = {
    "self": "self_occupied",
    "owned": "self_occupied",
    "agricultural": "agriculture",
    "agricultural_use": "agriculture",
    "farming": "agriculture",
}
LAND_UNITS = ["acre", "cent", "hectare", "sq_ft", "sq_m", "guntha", "other"]
LAND_UNIT_ALIASES = {
    "acres": "acre",
    "cents": "cent",
    "hectares": "hectare",
    "square_feet": "sq_ft",
    "square_feet_sq_ft": "sq_ft",
    "sqft": "sq_ft",
    "square_meter": "sq_m",
    "square_meters": "sq_m",
    "square_metre": "sq_m",
    "sqm": "sq_m",
}

PROPERTY_FIELDS = [
    "name", "property_type", "location", "address", "ownership_type", "ownership_pct",
    "purchase_date", "purchase_price", "acquisition_costs", "current_value",
    "valuation_date", "valuation_source", "occupancy", "monthly_rent",
    "annual_maintenance", "outstanding_loan", "notes", "land_area", "land_unit",
    "land_classification", "irrigation", "current_usage", "value_per_unit", "linked_loan_id",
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


def _label(options: list[tuple[str, str]], value: str) -> str:
    return dict(options).get(value, value)


def _text(value) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _number(
    data: dict,
    key: str,
    label: str,
    *,
    required: bool = False,
    allow_zero: bool = True,
    digits: int = 2,
) -> float | None:
    raw = data.get(key)
    if raw in (None, ""):
        if required:
            raise ValueError(f"{label} is required")
        return None
    value = _f(raw)
    if value is None:
        raise ValueError(f"{label} must be a valid number")
    if value < 0:
        raise ValueError(f"{label} cannot be negative")
    if not allow_zero and value == 0:
        raise ValueError(f"{label} must be greater than zero")
    return round(value, digits)


def _date_value(value, label: str, default: str | None = None) -> str | None:
    if value in (None, ""):
        return default
    parsed = parse_date(value)
    if not parsed:
        raise ValueError(f"{label} must be a valid date (YYYY-MM-DD)")
    return parsed.isoformat()


def serialize_property(row) -> dict:
    return dict(row)


def _normalise(data: dict, conn=None, user_id: str | None = None) -> dict:
    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError("Property name is required")
    if len(name) < 2:
        raise ValueError("Property name must be at least 2 characters")

    ptype = str(data.get("property_type") or "other").strip().lower()
    ptype = PROPERTY_TYPE_ALIASES.get(ptype, ptype)
    if ptype not in {code for code, _ in PROPERTY_TYPES}:
        raise ValueError(f"Unsupported property type '{ptype}'")

    ownership_type = str(data.get("ownership_type") or "self").strip().lower()
    ownership_type = OWNERSHIP_ALIASES.get(ownership_type, ownership_type)
    if ownership_type not in {code for code, _ in OWNERSHIP_TYPES}:
        raise ValueError(f"Unsupported ownership type '{ownership_type}'")

    occupancy = str(data.get("occupancy") or "self_occupied").strip().lower()
    occupancy = OCCUPANCY_ALIASES.get(occupancy, occupancy)
    if occupancy not in {code for code, _ in OCCUPANCY_TYPES}:
        raise ValueError(f"Unsupported property status/occupancy '{occupancy}'")

    ownership_pct = _number(data, "ownership_pct", "Ownership percentage", digits=4)
    if ownership_pct is None:
        ownership_pct = 100.0
    if ownership_pct < 0 or ownership_pct > 100:
        raise ValueError("Ownership percentage must be between 0 and 100")

    purchase_date = _date_value(data.get("purchase_date"), "Purchase date")
    valuation_date = _date_value(data.get("valuation_date"), "Valuation date", date.today().isoformat())

    purchase_price = _number(data, "purchase_price", "Purchase value")
    acquisition_costs = _number(data, "acquisition_costs", "Registration / other costs") or 0.0
    monthly_rent = _number(data, "monthly_rent", "Monthly rental income") or 0.0
    annual_maintenance = _number(data, "annual_maintenance", "Annual maintenance cost") or 0.0
    outstanding_loan = _number(data, "outstanding_loan", "Outstanding loan") or 0.0
    land_area = _number(data, "land_area", "Land area", allow_zero=False, digits=4)
    value_per_unit = _number(data, "value_per_unit", "Value per land unit", allow_zero=False, digits=2)

    current_value = _number(data, "current_value", "Current market value")
    if current_value is None and land_area is not None and value_per_unit is not None:
        current_value = round(land_area * value_per_unit, 2)
    if current_value is None:
        raise ValueError("Current estimated market value is required (or land area x value per unit)")

    land_unit = _text(data.get("land_unit"))
    if land_unit:
        land_unit = land_unit.lower().replace(" ", "_")
        land_unit = LAND_UNIT_ALIASES.get(land_unit, land_unit)
        if land_unit not in LAND_UNITS:
            raise ValueError(f"Unsupported land unit '{land_unit}'")

    linked_loan_id = _text(data.get("linked_loan_id"))
    if linked_loan_id and conn is not None and user_id:
        found = conn.execute(
            "SELECT id FROM loans WHERE id=? AND user_id=?", (linked_loan_id, user_id)
        ).fetchone()
        if not found:
            raise ValueError("Linked loan was not found for this user")

    return {
        "name": name,
        "property_type": ptype,
        "location": _text(data.get("location")),
        "address": _text(data.get("address")),
        "ownership_type": ownership_type,
        "ownership_pct": ownership_pct,
        "purchase_date": purchase_date,
        "purchase_price": purchase_price,
        "acquisition_costs": acquisition_costs,
        "current_value": current_value,
        "valuation_date": valuation_date,
        "valuation_source": _text(data.get("valuation_source")) or "Manual estimate",
        "occupancy": occupancy,
        "monthly_rent": monthly_rent,
        "annual_maintenance": annual_maintenance,
        "outstanding_loan": outstanding_loan,
        "notes": _text(data.get("notes")),
        "land_area": land_area,
        "land_unit": land_unit,
        "land_classification": _text(data.get("land_classification")),
        "irrigation": _text(data.get("irrigation")),
        "current_usage": _text(data.get("current_usage")),
        "value_per_unit": value_per_unit,
        "linked_loan_id": linked_loan_id,
    }


def _loan_map(conn, user_id: str) -> dict[str, dict]:
    rows = conn.execute(
        """SELECT id, lender, loan_type, outstanding_principal, interest_rate, emi_amount,
                  loan_account_masked
           FROM loans WHERE user_id=?""",
        (user_id,),
    ).fetchall()
    return {row["id"]: dict(row) for row in rows}


def _record_valuation(
    conn,
    user_id: str,
    property_id: str,
    value: float,
    valuation_date: str,
    source: str,
    notes: str | None = None,
    previous_value: float | None = None,
) -> None:
    conn.execute(
        """INSERT INTO property_valuations
           (id,property_id,user_id,valuation_date,value,previous_value,source,notes,created_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (
            str(uuid.uuid4()), property_id, user_id, valuation_date, value,
            previous_value, source, notes, _now(),
        ),
    )


def save_property(conn, user_id: str, data: dict, property_id: str | None = None) -> tuple[dict, bool]:
    normalised = _normalise(data, conn, user_id)
    valuation_notes = _text(data.get("valuation_notes"))
    now = _now()
    if property_id:
        existing = conn.execute(
            "SELECT * FROM properties WHERE id=? AND user_id=?", (property_id, user_id)
        ).fetchone()
        if not existing:
            raise ValueError("Property not found")
        assignments = ", ".join(f"{field}=?" for field in PROPERTY_FIELDS)
        conn.execute(
            f"UPDATE properties SET {assignments}, updated_at=? WHERE id=? AND user_id=?",
            (*[normalised[field] for field in PROPERTY_FIELDS], now, property_id, user_id),
        )
        target, created = property_id, False
        changed = (
            existing["current_value"] != normalised["current_value"]
            or existing["valuation_date"] != normalised["valuation_date"]
            or existing["valuation_source"] != normalised["valuation_source"]
        )
        if changed:
            _record_valuation(
                conn, user_id, property_id, normalised["current_value"],
                normalised["valuation_date"], normalised["valuation_source"],
                valuation_notes or "Valuation updated through the property form.",
                previous_value=existing["current_value"],
            )
        elif valuation_notes:
            latest = conn.execute(
                """SELECT id FROM property_valuations
                   WHERE property_id=? AND user_id=?
                   ORDER BY valuation_date DESC, created_at DESC, id DESC LIMIT 1""",
                (property_id, user_id),
            ).fetchone()
            if latest:
                conn.execute(
                    "UPDATE property_valuations SET notes=? WHERE id=?", (valuation_notes, latest["id"])
                )
    else:
        target = str(uuid.uuid4())
        conn.execute(
            f"""INSERT INTO properties (id,user_id,{','.join(PROPERTY_FIELDS)},created_at,updated_at)
                VALUES (?,?,{','.join(['?'] * len(PROPERTY_FIELDS))},?,?)""",
            (target, user_id, *[normalised[field] for field in PROPERTY_FIELDS], now, now),
        )
        created = True
        _record_valuation(
            conn, user_id, target, normalised["current_value"],
            normalised["valuation_date"], normalised["valuation_source"],
            valuation_notes or "Initial valuation recorded on property creation.",
            previous_value=None,
        )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM properties WHERE id=? AND user_id=?", (target, user_id)
    ).fetchone()
    return _property_analytics(serialize_property(row), _loan_map(conn, user_id)), created


def delete_property(conn, user_id: str, property_id: str) -> bool:
    conn.execute(
        "DELETE FROM property_valuations WHERE property_id=? AND user_id=?", (property_id, user_id)
    )
    cursor = conn.execute(
        "DELETE FROM properties WHERE id=? AND user_id=?", (property_id, user_id)
    )
    conn.commit()
    return cursor.rowcount > 0


def list_properties(conn, user_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM properties WHERE user_id=? ORDER BY current_value DESC, name", (user_id,)
    ).fetchall()
    return [serialize_property(row) for row in rows]


def get_property(conn, user_id: str, property_id: str) -> dict | None:
    row = conn.execute(
        "SELECT * FROM properties WHERE id=? AND user_id=?", (property_id, user_id)
    ).fetchone()
    if not row:
        return None
    return _property_analytics(serialize_property(row), _loan_map(conn, user_id))


def list_valuations(conn, user_id: str, property_id: str) -> list[dict]:
    rows = conn.execute(
        """SELECT * FROM property_valuations
           WHERE user_id=? AND property_id=?
           ORDER BY valuation_date DESC, created_at DESC, id DESC""",
        (user_id, property_id),
    ).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item["new_value"] = item.get("value")
        item.setdefault("previous_value", None)
        items.append(item)
    return items


def _property_analytics(property: dict, loan_map: dict[str, dict] | None = None) -> dict:
    loan_map = loan_map or {}
    purchase = _f(property.get("purchase_price")) or 0.0
    acquisition = _f(property.get("acquisition_costs")) or 0.0
    total_cost = purchase + acquisition
    value = _f(property.get("current_value")) or 0.0
    ownership_raw = _f(property.get("ownership_pct"))
    ownership = (100.0 if ownership_raw is None else ownership_raw) / 100
    appreciation = round(value - purchase, 2) if purchase > 0 else None
    appreciation_pct = round(appreciation / purchase * 100, 2) if appreciation is not None and purchase > 0 else None
    rent = _f(property.get("monthly_rent")) or 0.0
    maintenance = _f(property.get("annual_maintenance")) or 0.0
    manual_loan = _f(property.get("outstanding_loan")) or 0.0

    linked_loan_id = property.get("linked_loan_id")
    linked = loan_map.get(linked_loan_id) if linked_loan_id else None
    linked_outstanding = _f(linked.get("outstanding_principal")) if linked else None
    effective_loan = linked_outstanding if linked else manual_loan
    if effective_loan is None:
        effective_loan = manual_loan

    net_annual_rent = round(rent * 12 - maintenance, 2)
    annual_rent = round(rent * 12, 2)
    rental_yield = round(net_annual_rent / value * 100, 2) if value and rent > 0 else None
    attributable_value = round(value * ownership, 2)
    attributable_cost = round(total_cost * ownership, 2)
    attributable_purchase = round(purchase * ownership, 2)
    attributable_loan = round(effective_loan * ownership, 2)
    linked_loan = None
    if linked:
        linked_loan = {
            "id": linked.get("id"),
            "lender": linked.get("lender"),
            "loan_type": linked.get("loan_type"),
            "loan_label": LOAN_LABELS.get(linked.get("loan_type") or "", linked.get("loan_type")),
            "outstanding_principal": round(linked_outstanding or 0.0, 2),
            "interest_rate": linked.get("interest_rate"),
            "emi_amount": linked.get("emi_amount"),
            "loan_account_masked": linked.get("loan_account_masked"),
        }
    return {
        **property,
        "property_type_label": _label(PROPERTY_TYPES, property.get("property_type")),
        "ownership_type_label": _label(OWNERSHIP_TYPES, property.get("ownership_type")),
        "occupancy_label": _label(OCCUPANCY_TYPES, property.get("occupancy")),
        "total_acquisition_cost": round(total_cost, 2),
        "appreciation": appreciation,
        "appreciation_pct": appreciation_pct,
        "attributable_value": attributable_value,
        "attributable_cost": attributable_cost,
        "attributable_purchase_value": attributable_purchase,
        "attributable_appreciation": round(appreciation * ownership, 2) if appreciation is not None else None,
        "monthly_rent": round(rent, 2),
        "attributable_monthly_rent": round(rent * ownership, 2),
        "annual_rental_income": annual_rent,
        "attributable_annual_rental_income": round(annual_rent * ownership, 2),
        "annual_maintenance": round(maintenance, 2),
        "net_annual_rental_income": net_annual_rent,
        "attributable_net_annual_rental_income": round((rent * 12 - maintenance) * ownership, 2),
        "rental_yield_pct": rental_yield,
        "outstanding_loan": round(effective_loan, 2),
        "manual_outstanding_loan": round(manual_loan, 2),
        "loan_source": "linked" if linked else "manual",
        "linked_loan": linked_loan,
        "attributable_outstanding_loan": attributable_loan,
        "loan_to_value_pct": round(effective_loan / value * 100, 2) if value else None,
        "attributable_loan_to_value_pct": round(attributable_loan / attributable_value * 100, 2) if attributable_value else None,
        "net_property_equity": round(value - effective_loan, 2),
        "attributable_net_equity": round(attributable_value - attributable_loan, 2),
        "ownership_pct": round(ownership * 100, 2),
    }


def property_summary(
    conn,
    user_id: str,
    *,
    property_type: str | None = None,
    location: str | None = None,
    ownership_type: str | None = None,
) -> dict:
    all_rows = list_properties(conn, user_id)
    # Properties entered/maintained in this module take precedence over records
    # auto-migrated from the old Other Assets real-estate head. Otherwise a
    # migrated aggregate property can sit alongside the detailed properties and
    # double-count net worth. The auto-migrated rows are retained in the database
    # as a fallback when no maintained property exists.
    maintained_rows = [row for row in all_rows if not row.get("legacy_asset_id")]
    base_rows = maintained_rows or all_rows
    locations = sorted({row["location"] for row in base_rows if row.get("location")})
    rows = base_rows
    if property_type:
        wanted = property_type.strip().lower()
        wanted = PROPERTY_TYPE_ALIASES.get(wanted, wanted)
        rows = [row for row in rows if row.get("property_type") == wanted]
    if location:
        wanted_location = location.strip().lower()
        rows = [row for row in rows if (row.get("location") or "").strip().lower() == wanted_location]
    if ownership_type:
        wanted_ownership = ownership_type.strip().lower()
        wanted_ownership = OWNERSHIP_ALIASES.get(wanted_ownership, wanted_ownership)
        rows = [row for row in rows if row.get("ownership_type") == wanted_ownership]

    loan_map = _loan_map(conn, user_id)
    properties = [_property_analytics(item, loan_map) for item in rows]

    total_current = round(sum(p["current_value"] or 0 for p in properties), 2)
    attributable_current = round(sum(p["attributable_value"] for p in properties), 2)
    total_purchase_value = round(sum(_f(p.get("purchase_price")) or 0 for p in properties), 2)
    total_acquisition_costs = round(sum(_f(p.get("acquisition_costs")) or 0 for p in properties), 2)
    attributable_purchase_value = round(sum(p["attributable_purchase_value"] for p in properties), 2)
    total_cost = round(total_purchase_value + total_acquisition_costs, 2)
    attributable_cost = round(sum(p["attributable_cost"] for p in properties), 2)

    appreciation_rows = [p["appreciation"] for p in properties if p["appreciation"] is not None]
    attributable_appreciation_rows = [
        p["attributable_appreciation"] for p in properties if p["attributable_appreciation"] is not None
    ]
    total_appreciation = round(sum(appreciation_rows), 2) if appreciation_rows else None
    attributable_appreciation = round(sum(attributable_appreciation_rows), 2) if attributable_appreciation_rows else None
    appreciation_pct = (
        round(total_appreciation / total_purchase_value * 100, 2)
        if total_appreciation is not None and total_purchase_value else None
    )

    total_loan = round(sum(p["outstanding_loan"] for p in properties), 2)
    attributable_loan = round(sum(p["attributable_outstanding_loan"] for p in properties), 2)
    monthly_rent = round(sum(p["monthly_rent"] for p in properties), 2)
    attributable_monthly_rent = round(sum(p["attributable_monthly_rent"] for p in properties), 2)
    annual_rental_income = round(sum(p["annual_rental_income"] for p in properties), 2)
    attributable_annual_rental_income = round(sum(p["attributable_annual_rental_income"] for p in properties), 2)
    annual_maintenance = round(sum(p["annual_maintenance"] for p in properties), 2)
    net_annual_rent = round(sum(p["net_annual_rental_income"] for p in properties), 2)
    attributable_net_annual_rent = round(
        sum(p["attributable_net_annual_rental_income"] for p in properties), 2
    )

    by_type: dict[str, dict] = {}
    for p in properties:
        key = p["property_type"]
        entry = by_type.setdefault(
            key,
            {
                "property_type": key, "label": p["property_type_label"], "count": 0,
                "purchase_value": 0.0, "current_value": 0.0, "attributable_value": 0.0,
            },
        )
        entry["count"] += 1
        entry["purchase_value"] = round(entry["purchase_value"] + (_f(p.get("purchase_price")) or 0), 2)
        entry["current_value"] = round(entry["current_value"] + (p["current_value"] or 0), 2)
        entry["attributable_value"] = round(entry["attributable_value"] + p["attributable_value"], 2)

    by_occupancy: dict[str, int] = {}
    for p in properties:
        key = p["occupancy"]
        by_occupancy[key] = by_occupancy.get(key, 0) + 1

    return {
        "as_of": _now(),
        "properties": properties,
        "count": len(properties),
        "total_properties": len(base_rows),
        "legacy_records_ignored": len(all_rows) - len(base_rows),
        "locations": locations,
        "filters": {
            "property_type": property_type or None,
            "location": location or None,
            "ownership_type": ownership_type or None,
        },
        "totals": {
            "total_purchase_value": total_purchase_value,
            "total_acquisition_costs": total_acquisition_costs,
            "attributable_purchase_value": attributable_purchase_value,
            "total_purchase_cost": total_cost,
            "attributable_purchase_cost": attributable_cost,
            "total_current_value": total_current,
            "attributable_current_value": attributable_current,
            "total_appreciation": total_appreciation,
            "attributable_appreciation": attributable_appreciation,
            "appreciation_pct": appreciation_pct,
            "monthly_rent": monthly_rent,
            "attributable_monthly_rent": attributable_monthly_rent,
            "annual_rental_income": annual_rental_income,
            "attributable_annual_rental_income": attributable_annual_rental_income,
            "annual_maintenance": annual_maintenance,
            "net_annual_rental_income": net_annual_rent,
            "attributable_net_annual_rental_income": attributable_net_annual_rent,
            "outstanding_loan_informational": total_loan,
            "attributable_outstanding_loan": attributable_loan,
            "loan_to_value_pct": round(total_loan / total_current * 100, 2) if total_current else None,
            "attributable_loan_to_value_pct": (
                round(attributable_loan / attributable_current * 100, 2) if attributable_current else None
            ),
            "net_property_equity": round(total_current - total_loan, 2),
            "attributable_net_equity": round(attributable_current - attributable_loan, 2),
            "linked_loan_properties": sum(1 for p in properties if p["loan_source"] == "linked"),
        },
        "by_type": sorted(by_type.values(), key=lambda item: item["current_value"], reverse=True),
        "by_occupancy": by_occupancy,
        "property_types": [{"code": code, "label": label} for code, label in PROPERTY_TYPES],
        "ownership_types": [{"code": code, "label": label} for code, label in OWNERSHIP_TYPES],
        "occupancy_types": [{"code": code, "label": label} for code, label in OCCUPANCY_TYPES],
        "land_units": LAND_UNITS,
        "notes": [
            "Properties added in this module take precedence over auto-migrated legacy real-estate records; legacy duplicates are ignored until no maintained property remains.",
            "Total property market value is the full value of all recorded properties; your attributable ownership value is current value x ownership percentage.",
            "Net worth uses only your attributable ownership value, so a jointly owned property is not counted in full.",
            "Linked property loans use the outstanding principal from the Loans module and are not double-counted in net worth; manual outstanding loans are a fallback when no loan is linked.",
            "Appreciation is current market value minus purchase value (registration/acquisition costs are shown separately and are not part of the appreciation formula).",
            "Valuation history retains the previous and new market values whenever the value, date, source or valuation remarks are updated.",
            "Property values, rental yields and appreciation are estimates based on your last valuation; they are not guaranteed.",
        ],
    }
