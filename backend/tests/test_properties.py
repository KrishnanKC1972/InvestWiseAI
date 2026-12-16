from __future__ import annotations

import io
import uuid

from openpyxl import load_workbook

from app.db import init_db

from .conftest import register


def _profile_payload():
    return {
        "age": 38,
        "annual_income": 2_400_000,
        "investable_surplus": 600_000,
        "goals": ["Retirement"],
        "horizon_years": 20,
        "emergency_fund_months": 6,
        "obligations": "moderate",
        "existing_investments": 0,
        "liabilities": 0,
        "experience": "intermediate",
        "liquidity_need": "medium",
        "risk_answers": {
            "loss_reaction": 2, "experience": 2, "return_preference": 2, "volatility_comfort": 2,
            "knowledge": 2, "decision_style": 2, "horizon_attitude": 2,
        },
    }


def _user_with_profile(client):
    headers, _ = register(client, f"prop-{uuid.uuid4().hex[:8]}@example.com")
    saved = client.put("/api/profile", headers=headers, json=_profile_payload())
    assert saved.status_code == 200, saved.text
    return headers


def _home_payload(**overrides):
    payload = {
        "name": "Home 1", "property_type": "primary_residence", "location": "Pune",
        "address": "Flat 101, Example Society", "ownership_type": "joint", "ownership_pct": 50,
        "purchase_date": "2018-06-01", "purchase_price": 6_000_000, "acquisition_costs": 400_000,
        "current_value": 10_000_000, "valuation_date": "2026-01-01", "valuation_source": "Manual estimate",
        "occupancy": "self_occupied", "annual_maintenance": 60_000, "outstanding_loan": 1_500_000,
    }
    payload.update(overrides)
    return payload


def test_property_crud_valuations_land_and_rental(client):
    headers = _user_with_profile(client)
    created = client.post("/api/properties", headers=headers, json=_home_payload())
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["created"] is True
    home = body["property"]
    home_id = home["id"]
    assert home["property_type_label"] == "Primary residence"
    assert home["ownership_type_label"] == "Joint"
    assert home["total_acquisition_cost"] == 6_400_000
    # Appreciation follows the requested formula: current value - purchase value.
    assert home["appreciation"] == 4_000_000
    assert home["appreciation_pct"] == 66.67
    assert home["attributable_value"] == 5_000_000
    assert home["attributable_purchase_value"] == 3_000_000
    assert home["attributable_cost"] == 3_200_000
    assert home["attributable_appreciation"] == 2_000_000
    assert home["attributable_outstanding_loan"] == 750_000
    assert home["manual_outstanding_loan"] == 1_500_000
    assert home["outstanding_loan"] == 1_500_000
    assert home["loan_source"] == "manual"
    assert home["linked_loan"] is None
    assert home["loan_to_value_pct"] == 15.0
    assert home["attributable_loan_to_value_pct"] == 15.0
    assert home["net_property_equity"] == 8_500_000
    assert home["attributable_net_equity"] == 4_250_000
    assert home["annual_rental_income"] == 0
    # Self-occupied homes have no rental yield even though maintenance is recorded.
    assert home["rental_yield_pct"] is None
    assert home["net_annual_rental_income"] == -60_000

    summary = body["summary"]
    assert summary["count"] == 1
    assert summary["total_properties"] == 1
    assert summary["locations"] == ["Pune"]
    assert summary["totals"]["total_purchase_value"] == 6_000_000
    assert summary["totals"]["total_acquisition_costs"] == 400_000
    assert summary["totals"]["total_purchase_cost"] == 6_400_000
    assert summary["totals"]["total_current_value"] == 10_000_000
    assert summary["totals"]["attributable_current_value"] == 5_000_000
    assert summary["totals"]["outstanding_loan_informational"] == 1_500_000
    assert summary["by_type"][0]["property_type"] == "primary_residence"
    assert summary["by_occupancy"] == {"self_occupied": 1}
    assert {item["code"] for item in summary["property_types"]} >= {
        "primary_residence", "second_home", "residential_apartment", "commercial",
        "agricultural_land", "paddy_field", "plantation", "vacant_land", "plot", "other",
    }

    valuations = client.get(f"/api/properties/{home_id}/valuations", headers=headers)
    assert valuations.status_code == 200
    initial_history = valuations.json()["valuations"]
    assert len(initial_history) == 1
    assert initial_history[0]["previous_value"] is None
    assert initial_history[0]["new_value"] == 10_000_000

    updated = client.put(
        f"/api/properties/{home_id}", headers=headers,
        json=_home_payload(
            current_value=11_000_000, valuation_date="2026-12-01",
            valuation_source="Registered valuer", valuation_notes="Registered valuation report 2026",
        ),
    )
    assert updated.status_code == 200, updated.text
    updated_body = updated.json()
    assert updated_body["property"]["id"] == home_id
    assert updated_body["property"]["current_value"] == 11_000_000
    assert updated_body["property"]["valuation_source"] == "Registered valuer"
    assert updated_body["summary"]["total_properties"] == 1  # edit does not create a duplicate
    assert updated_body["summary"]["totals"]["attributable_current_value"] == 5_500_000
    history = client.get(f"/api/properties/{home_id}/valuations", headers=headers).json()["valuations"]
    assert len(history) == 2
    assert history[0]["value"] == 11_000_000
    assert history[0]["new_value"] == 11_000_000
    assert history[0]["previous_value"] == 10_000_000
    assert history[0]["source"] == "Registered valuer"
    assert history[0]["notes"] == "Registered valuation report 2026"
    assert history[0]["valuation_date"] == "2026-12-01"
    assert history[1]["value"] == 10_000_000
    assert history[1]["previous_value"] is None

    # Current value may be derived from land area x value per unit.
    land = client.post(
        "/api/properties", headers=headers,
        json={
            "name": "Farm land", "property_type": "agricultural_land", "location": "Satara",
            "ownership_type": "family", "ownership_pct": 25, "purchase_price": 700_000,
            "land_area": 2.5, "land_unit": "acre", "land_classification": "Agricultural",
            "irrigation": "Borewell", "current_usage": "Farming", "value_per_unit": 400_000,
            "occupancy": "agriculture",
        },
    )
    assert land.status_code == 201, land.text
    land_item = land.json()["property"]
    assert land_item["current_value"] == 1_000_000
    assert land_item["attributable_value"] == 250_000
    assert land_item["appreciation"] == 300_000
    assert land_item["appreciation_pct"] == 42.86
    assert land_item["land_area"] == 2.5
    assert land_item["land_unit"] == "acre"
    assert land_item["land_classification"] == "Agricultural"
    assert land_item["irrigation"] == "Borewell"
    assert land_item["current_usage"] == "Farming"
    assert land_item["occupancy_label"] == "Agricultural use"

    shop = client.post(
        "/api/properties", headers=headers,
        json={
            "name": "Shop 12", "property_type": "commercial", "location": "Mumbai",
            "ownership_type": "self", "ownership_pct": 100, "purchase_price": 3_000_000,
            "current_value": 5_000_000, "occupancy": "rented", "monthly_rent": 25_000,
            "annual_maintenance": 20_000,
        },
    )
    assert shop.status_code == 201, shop.text
    shop_item = shop.json()["property"]
    assert shop_item["annual_rental_income"] == 300_000
    assert shop_item["net_annual_rental_income"] == 280_000
    assert shop_item["rental_yield_pct"] == 5.6

    summary = shop.json()["summary"]
    assert summary["count"] == 3
    assert summary["locations"] == ["Mumbai", "Pune", "Satara"]
    totals = summary["totals"]
    assert totals["total_purchase_value"] == 9_700_000
    assert totals["total_acquisition_costs"] == 400_000
    assert totals["total_purchase_cost"] == 10_100_000
    assert totals["attributable_purchase_value"] == 6_175_000
    assert totals["total_current_value"] == 17_000_000
    assert totals["attributable_current_value"] == 10_750_000
    assert totals["attributable_purchase_cost"] == 6_375_000
    assert totals["total_appreciation"] == 7_300_000
    assert totals["attributable_appreciation"] == 4_575_000
    assert totals["appreciation_pct"] == 75.26
    assert totals["monthly_rent"] == 25_000
    assert totals["annual_rental_income"] == 300_000
    assert totals["net_annual_rental_income"] == 220_000
    assert totals["attributable_net_annual_rental_income"] == 250_000
    assert summary["by_occupancy"] == {"self_occupied": 1, "agriculture": 1, "rented": 1}
    assert {row["property_type"] for row in summary["by_type"]} == {
        "primary_residence", "agricultural_land", "commercial",
    }

    # Validation and ownership isolation.
    bad_value = client.post(
        "/api/properties", headers=headers,
        json={"name": "No value", "property_type": "plot", "purchase_price": 100_000},
    )
    assert bad_value.status_code == 400
    bad_ownership = client.post("/api/properties", headers=headers, json=_home_payload(ownership_pct=120))
    assert bad_ownership.status_code == 422
    bad_type = client.post(
        "/api/properties", headers=headers,
        json={"name": "Bad type", "property_type": "spaceship", "current_value": 100_000},
    )
    assert bad_type.status_code == 400

    other = _user_with_profile(client)
    assert client.get("/api/properties", headers=other).json()["count"] == 0
    assert client.get(f"/api/properties/{home_id}", headers=other).status_code == 404
    assert client.put(f"/api/properties/{home_id}", headers=other, json=_home_payload()).status_code == 400
    assert client.delete(f"/api/properties/{home_id}", headers=other).status_code == 404
    assert client.get(f"/api/properties/{home_id}/valuations", headers=other).status_code == 404

    shop_id = shop_item["id"]
    deleted = client.delete(f"/api/properties/{shop_id}", headers=headers)
    assert deleted.status_code == 200
    assert deleted.json()["summary"]["count"] == 2
    assert client.delete(f"/api/properties/{shop_id}", headers=headers).status_code == 404
    assert client.get(f"/api/properties/{shop_id}/valuations", headers=headers).status_code == 404


def test_multiple_properties_edit_filters_linked_loan_and_persistence(client):
    headers = _user_with_profile(client)
    loan = client.post(
        "/api/loans", headers=headers,
        json={
            "loan_type": "home", "lender": "HDFC Bank", "original_amount": 2_500_000,
            "outstanding_principal": 2_000_000, "interest_rate": 8.5,
            "start_date": "2020-04-01", "maturity_date": "2045-04-01", "emi_amount": 20_000,
        },
    )
    assert loan.status_code == 201, loan.text
    loan_id = loan.json()["loan"]["id"]

    home1_payload = {
        "name": "Home 1", "property_type": "primary_residence", "location": "Bangalore",
        "address": "12 Example Road", "ownership_type": "joint", "ownership_pct": 50,
        "purchase_date": "2018-06-01", "purchase_price": 6_000_000, "acquisition_costs": 400_000,
        "current_value": 8_500_000, "valuation_date": "2026-01-01", "valuation_source": "Manual estimate",
        "valuation_notes": "Initial purchase valuation", "occupancy": "self_occupied",
        "outstanding_loan": 1_000_000, "linked_loan_id": loan_id, "notes": "Primary home",
    }
    home2_payload = {
        "name": "Home 2", "property_type": "second_home", "location": "Kerala",
        "ownership_type": "self", "ownership_pct": 100, "purchase_date": "2020-05-01",
        "purchase_price": 2_500_000, "acquisition_costs": 150_000, "current_value": 4_000_000,
        "valuation_date": "2026-01-01", "occupancy": "vacant",
    }
    paddy_payload = {
        "name": "Paddy field", "property_type": "paddy_field", "location": "Palakkad",
        "ownership_type": "family", "ownership_pct": 25, "purchase_price": 1_500_000,
        "current_value": 3_000_000, "occupancy": "agriculture", "land_area": 2.5, "land_unit": "acre",
        "land_classification": "Paddy field", "irrigation": "Canal", "current_usage": "Paddy",
        "value_per_unit": 1_200_000,
    }
    plot_payload = {
        "name": "Plot 1", "property_type": "plot", "location": "Kerala", "ownership_type": "self",
        "ownership_pct": 100, "purchase_price": 1_000_000, "current_value": 1_500_000,
        "occupancy": "vacant", "land_area": 5, "land_unit": "cent", "land_classification": "Residential",
        "value_per_unit": 300_000,
    }

    created = []
    for payload in (home1_payload, home2_payload, paddy_payload, plot_payload):
        response = client.post("/api/properties", headers=headers, json=payload)
        assert response.status_code == 201, response.text
        created.append(response.json()["property"])
    assert len({item["id"] for item in created}) == 4
    home1, home2, paddy, plot = created

    # Linked loan is the effective loan; the manual field is retained as a fallback.
    assert home1["linked_loan_id"] == loan_id
    assert home1["loan_source"] == "linked"
    assert home1["outstanding_loan"] == 2_000_000
    assert home1["manual_outstanding_loan"] == 1_000_000
    assert home1["linked_loan"]["id"] == loan_id
    assert home1["linked_loan"]["lender"] == "HDFC Bank"
    assert home1["linked_loan"]["outstanding_principal"] == 2_000_000
    assert home1["attributable_value"] == 4_250_000
    assert home1["attributable_outstanding_loan"] == 1_000_000
    assert home1["net_property_equity"] == 6_500_000
    assert home1["attributable_net_equity"] == 3_250_000
    assert home1["loan_to_value_pct"] == 23.53
    assert home1["attributable_loan_to_value_pct"] == 23.53

    paddy_response = client.get(f"/api/properties/{paddy['id']}", headers=headers)
    assert paddy_response.status_code == 200
    assert paddy_response.json()["property"]["property_type_label"] == "Paddy field"
    assert paddy_response.json()["property"]["appreciation"] == 1_500_000

    summary = client.get("/api/properties", headers=headers).json()
    assert summary["count"] == 4
    assert summary["total_properties"] == 4
    assert len({item["id"] for item in summary["properties"]}) == 4
    assert summary["locations"] == ["Bangalore", "Kerala", "Palakkad"]
    totals = summary["totals"]
    assert totals["total_purchase_value"] == 11_000_000
    assert totals["total_current_value"] == 17_000_000
    assert totals["attributable_current_value"] == 10_500_000
    assert totals["total_appreciation"] == 6_000_000
    assert totals["attributable_appreciation"] == 3_625_000
    assert totals["appreciation_pct"] == 54.55
    assert totals["outstanding_loan_informational"] == 2_000_000
    assert totals["attributable_outstanding_loan"] == 1_000_000
    assert totals["net_property_equity"] == 15_000_000
    assert totals["attributable_net_equity"] == 9_500_000
    assert totals["linked_loan_properties"] == 1

    # Filters by type, location and ownership (summary totals are for the filtered set).
    by_type = client.get("/api/properties?property_type=paddy_field", headers=headers).json()
    assert by_type["count"] == 1
    assert by_type["total_properties"] == 4
    assert by_type["locations"] == ["Bangalore", "Kerala", "Palakkad"]
    assert by_type["totals"]["total_current_value"] == 3_000_000
    by_location = client.get("/api/properties?location=Kerala", headers=headers).json()
    assert {item["name"] for item in by_location["properties"]} == {"Home 2", "Plot 1"}
    by_ownership = client.get("/api/properties?ownership_type=joint", headers=headers).json()
    assert [item["name"] for item in by_ownership["properties"]] == ["Home 1"]
    combined = client.get(
        "/api/properties?property_type=plot&location=Kerala&ownership_type=self", headers=headers
    ).json()
    assert [item["name"] for item in combined["properties"]] == ["Plot 1"]

    # Edit Home 1 with every field changed; same property ID, no duplicate created.
    updated_home1 = client.put(
        f"/api/properties/{home1['id']}", headers=headers,
        json={
            **home1_payload,
            "name": "Home 1 – Primary residence",
            "location": "Bangalore, Karnataka",
            "address": "12 Example Road, Bangalore",
            "ownership_type": "joint", "ownership_pct": 60,
            "purchase_price": 6_200_000, "acquisition_costs": 450_000,
            "current_value": 9_500_000, "valuation_date": "2026-12-01",
            "valuation_source": "Registered valuer", "valuation_notes": "Registered valuation report 2026",
            "occupancy": "rented", "monthly_rent": 30_000, "annual_maintenance": 60_000,
            "outstanding_loan": 900_000, "notes": "Updated remarks",
        },
    )
    assert updated_home1.status_code == 200, updated_home1.text
    home1_after = updated_home1.json()["property"]
    assert home1_after["id"] == home1["id"]
    assert home1_after["name"] == "Home 1 – Primary residence"
    assert home1_after["location"] == "Bangalore, Karnataka"
    assert home1_after["ownership_pct"] == 60
    assert home1_after["purchase_price"] == 6_200_000
    assert home1_after["current_value"] == 9_500_000
    assert home1_after["manual_outstanding_loan"] == 900_000
    assert home1_after["outstanding_loan"] == 2_000_000  # linked loan still wins
    assert home1_after["attributable_value"] == 5_700_000
    assert home1_after["attributable_outstanding_loan"] == 1_200_000
    assert home1_after["attributable_net_equity"] == 4_500_000
    assert updated_home1.json()["summary"]["count"] == 4
    home1_history = client.get(f"/api/properties/{home1['id']}/valuations", headers=headers).json()["valuations"]
    assert len(home1_history) == 2
    assert home1_history[0]["previous_value"] == 8_500_000
    assert home1_history[0]["new_value"] == 9_500_000
    assert home1_history[0]["source"] == "Registered valuer"
    assert home1_history[0]["notes"] == "Registered valuation report 2026"
    assert home1_history[1]["previous_value"] is None
    assert home1_history[1]["new_value"] == 8_500_000

    # Edit agricultural land area and valuation.
    updated_paddy = client.put(
        f"/api/properties/{paddy['id']}", headers=headers,
        json={**paddy_payload, "land_area": 3.0, "value_per_unit": 1_200_000, "current_value": None,
              "valuation_notes": "Updated land measurement"},
    )
    assert updated_paddy.status_code == 200, updated_paddy.text
    paddy_after = updated_paddy.json()["property"]
    assert paddy_after["land_area"] == 3.0
    assert paddy_after["current_value"] == 3_600_000
    assert paddy_after["land_unit"] == "acre"
    paddy_history = client.get(f"/api/properties/{paddy['id']}/valuations", headers=headers).json()["valuations"]
    assert len(paddy_history) == 2
    assert paddy_history[0]["previous_value"] == 3_000_000
    assert paddy_history[0]["new_value"] == 3_600_000

    summary = client.get("/api/properties", headers=headers).json()
    totals = summary["totals"]
    assert summary["count"] == 4
    assert totals["total_current_value"] == 18_600_000
    assert totals["total_purchase_value"] == 11_200_000
    assert totals["total_appreciation"] == 7_400_000
    assert totals["appreciation_pct"] == 66.07
    assert totals["annual_rental_income"] == 360_000
    assert totals["attributable_current_value"] == 12_100_000
    assert totals["attributable_outstanding_loan"] == 1_200_000
    assert totals["attributable_net_equity"] == 10_900_000

    # Updating the linked Loans record flows through to the property without double counting.
    loan_update = client.put(
        f"/api/loans/{loan_id}", headers=headers,
        json={
            "loan_type": "home", "lender": "HDFC Bank", "original_amount": 2_500_000,
            "outstanding_principal": 1_500_000, "interest_rate": 8.5,
            "start_date": "2020-04-01", "maturity_date": "2045-04-01", "emi_amount": 20_000,
        },
    )
    assert loan_update.status_code == 200, loan_update.text
    home1_linked = client.get(f"/api/properties/{home1['id']}", headers=headers).json()["property"]
    assert home1_linked["outstanding_loan"] == 1_500_000
    assert home1_linked["linked_loan"]["outstanding_principal"] == 1_500_000
    assert home1_linked["attributable_outstanding_loan"] == 900_000
    assert home1_linked["attributable_net_equity"] == 4_800_000
    health = client.get("/api/wealth/health", headers=headers).json()
    assert health["net_worth"]["total_liabilities"] == 1_500_000  # loan counted once
    assert health["asset_breakdown"]["properties_attributable"] == 12_100_000
    assert health["properties"]["totals"]["attributable_outstanding_loan"] == 900_000
    assert health["net_worth"]["net_worth"] == round(
        health["net_worth"]["total_assets"] - 1_500_000, 2
    )

    # Editing the manual fallback while linked does not change the effective loan.
    client.put(
        f"/api/properties/{home1['id']}", headers=headers,
        json={**home1_payload, "name": "Home 1 – Primary residence", "location": "Bangalore, Karnataka",
              "ownership_pct": 60, "purchase_price": 6_200_000, "acquisition_costs": 450_000,
              "current_value": 9_500_000, "valuation_date": "2026-12-01", "valuation_source": "Registered valuer",
              "valuation_notes": None, "outstanding_loan": 2_200_000, "notes": "Manual fallback updated"},
    )
    still_linked = client.get(f"/api/properties/{home1['id']}", headers=headers).json()["property"]
    assert still_linked["linked_loan_id"] == loan_id
    assert still_linked["manual_outstanding_loan"] == 2_200_000
    assert still_linked["outstanding_loan"] == 1_500_000

    # Deleting the loan clears the link and falls back to the manual amount; liabilities drop to zero.
    deleted_loan = client.delete(f"/api/loans/{loan_id}", headers=headers)
    assert deleted_loan.status_code == 200, deleted_loan.text
    fallback = client.get(f"/api/properties/{home1['id']}", headers=headers).json()["property"]
    assert fallback["linked_loan_id"] is None
    assert fallback["loan_source"] == "manual"
    assert fallback["linked_loan"] is None
    assert fallback["outstanding_loan"] == 2_200_000
    assert fallback["attributable_outstanding_loan"] == 1_320_000
    health = client.get("/api/wealth/health", headers=headers).json()
    assert health["net_worth"]["total_liabilities"] == 0

    # Simulate an application restart/re-initialisation: records, edits and history must remain.
    init_db()
    persisted = client.get("/api/properties", headers=headers).json()
    assert persisted["count"] == 4
    persisted_home = client.get(f"/api/properties/{home1['id']}", headers=headers).json()["property"]
    assert persisted_home["name"] == "Home 1 – Primary residence"
    assert persisted_home["current_value"] == 9_500_000
    assert persisted_home["manual_outstanding_loan"] == 2_200_000
    persisted_paddy = client.get(f"/api/properties/{paddy['id']}", headers=headers).json()["property"]
    assert persisted_paddy["land_area"] == 3.0
    assert persisted_paddy["current_value"] == 3_600_000
    persisted_history = client.get(f"/api/properties/{home1['id']}/valuations", headers=headers).json()["valuations"]
    assert persisted_history[0]["previous_value"] == 8_500_000
    assert persisted_history[0]["new_value"] == 9_500_000

    # Delete a property and its valuation history.
    deleted = client.delete(f"/api/properties/{plot['id']}", headers=headers)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["summary"]["count"] == 3
    assert client.get(f"/api/properties/{plot['id']}", headers=headers).status_code == 404
    assert client.get(f"/api/properties/{plot['id']}/valuations", headers=headers).status_code == 404
    assert client.delete(f"/api/properties/{plot['id']}", headers=headers).status_code == 404


def test_property_validation_and_cross_user_loan_link(client):
    headers = _user_with_profile(client)
    other = _user_with_profile(client)
    other_loan = client.post(
        "/api/loans", headers=other,
        json={"loan_type": "home", "lender": "Other Bank", "outstanding_principal": 500_000, "interest_rate": 8.5},
    )
    assert other_loan.status_code == 201, other_loan.text
    other_loan_id = other_loan.json()["loan"]["id"]

    invalid_cases = [
        (_home_payload(purchase_date="not-a-date"), 400),
        (_home_payload(valuation_date="not-a-date"), 400),
        (_home_payload(property_type="spaceship"), 400),
        (_home_payload(ownership_type="alien"), 400),
        (_home_payload(occupancy="abandoned"), 400),
        (_home_payload(land_area=2, land_unit="furlong"), 400),
        (_home_payload(purchase_price="not-a-number"), 422),
        (_home_payload(ownership_pct=150), 422),
        (_home_payload(current_value=-1), 422),
        (_home_payload(outstanding_loan=-1), 422),
        (_home_payload(land_area=0, land_unit="acre"), 400),
        (_home_payload(name="A"), 422),
        (_home_payload(linked_loan_id=other_loan_id), 400),
        ({"name": "No value", "property_type": "plot"}, 400),
    ]
    for payload, expected_status in invalid_cases:
        response = client.post("/api/properties", headers=headers, json=payload)
        assert response.status_code == expected_status, f"{payload} -> {response.status_code}: {response.text}"
    assert client.get("/api/properties", headers=headers).json()["count"] == 0


def test_property_is_included_in_net_worth_and_reports(client):
    headers = _user_with_profile(client)
    prop = client.post(
        "/api/properties", headers=headers,
        json={
            "name": "Joint home", "property_type": "primary_residence", "ownership_type": "joint",
            "ownership_pct": 50, "purchase_price": 8_000_000, "current_value": 10_000_000,
            "outstanding_loan": 1_500_000, "occupancy": "self_occupied", "annual_maintenance": 60_000,
        },
    )
    assert prop.status_code == 201, prop.text
    asset = client.post(
        "/api/assets", headers=headers,
        json={"asset_type": "savings", "name": "Savings account", "details": {"current_balance": 500_000}},
    )
    assert asset.status_code == 201, asset.text
    loan = client.post(
        "/api/loans", headers=headers,
        json={
            "loan_type": "home", "lender": "HDFC Bank", "outstanding_principal": 2_000_000,
            "interest_rate": 8.5, "maturity_date": "2045-01-01", "emi_amount": 20_000,
        },
    )
    assert loan.status_code == 201, loan.text

    health = client.get("/api/wealth/health", headers=headers)
    assert health.status_code == 200, health.text
    data = health.json()
    breakdown = data["asset_breakdown"]
    assert breakdown["properties_attributable"] == 5_000_000
    assert breakdown["other_real_estate_assets"] == 0
    assert breakdown["real_estate"] == 5_000_000
    assert breakdown["bank_savings"] == 500_000
    assert data["properties"]["count"] == 1
    assert data["properties"]["totals"]["attributable_current_value"] == 5_000_000
    assert data["properties"]["totals"]["total_purchase_value"] == 8_000_000
    assert data["properties"]["totals"]["total_appreciation"] == 2_000_000
    assert data["properties"]["totals"]["outstanding_loan_informational"] == 1_500_000

    # Property is counted at the user's attributable value; only the Loans module is a liability.
    nw = data["net_worth"]
    assert nw["total_assets"] == 5_500_000
    assert nw["total_liabilities"] == 2_000_000
    assert nw["net_worth"] == 3_500_000
    assert nw["non_financial_assets"] == 5_000_000
    assert nw["financial_assets"] == 500_000
    assert data["assets"]["count"] == 1
    assert data["assets"]["totals"]["total_current_value"] == 500_000

    # Retirement projections include attributable net property equity.
    retirement_profile = client.put(
        "/api/retirement/profile", headers=headers,
        json={
            "current_age": 38, "retirement_age": 60, "monthly_income": 200_000,
            "monthly_expenses": 120_000, "retirement_monthly_expenses": 90_000,
            "life_expectancy": 85, "inflation_pct": 5, "pre_retirement_return_pct": 10,
            "post_retirement_return_pct": 7,
        },
    )
    assert retirement_profile.status_code == 200, retirement_profile.text
    retirement = client.get("/api/retirement", headers=headers).json()["plan"]
    assert retirement["sources"]["real_estate_equity"] == 4_250_000
    assert retirement["inputs"]["current_retirement_savings"] == 4_250_000
    assert retirement["base_case"]["projected_corpus"] > 0

    excel = client.get("/api/wealth/report/excel", headers=headers)
    assert excel.status_code == 200, excel.text
    workbook = load_workbook(io.BytesIO(excel.content))
    assert "Properties" in workbook.sheetnames
    values = [cell for row in workbook["Properties"].iter_rows(values_only=True) for cell in row]
    assert "Joint home" in values
    pdf = client.get("/api/wealth/report/pdf", headers=headers)
    assert pdf.status_code == 200, pdf.text
    assert pdf.content[:5] == b"%PDF-"
