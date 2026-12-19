from __future__ import annotations

import uuid

import pytest

from app.db import _migrate_legacy_ulips, get_db
from app.services import ulip_nav

from .conftest import register


def _user(client, name="ULIP Investor"):
    headers, user = register(client, f"ulip-{uuid.uuid4().hex[:8]}@example.com", name)
    return headers, user


def _sample_total() -> float:
    funds = [
        (30277.0149, 55.10),
        (1848.1480, 42.30),
        (3561.7448, 47.45),
        (3420.9864, 30.36),
        (2387.0075, 33.48),
        (47477.7831, 55.10),
        (4432.7846, 47.45),
    ]
    return round(sum(round(units * nav, 2) for units, nav in funds), 2)


def test_ulip_policy_fund_crud_consolidation_and_validation(client):
    headers, _ = _user(client)
    policy = client.post(
        "/api/ulip/policies",
        headers=headers,
        json={
            "provider": "ICICI Prudential Life Insurance",
            "policy_name": "ICICI Life LifeTime Pension Maxima",
            "policy_number": "POL123456789",
            "start_date": "2020-01-01",
            "maturity_date": "2035-01-01",
            "premium_amount": 60000,
            "premium_frequency": "annual",
            "total_invested_amount": 300000,
            "policy_status": "Active",
        },
    )
    assert policy.status_code == 201, policy.text
    policy_body = policy.json()["policy"]
    policy_id = policy_body["id"]
    assert policy_body["policy_number_masked"] == "XXXX6789"
    assert "policy_number_hash" not in policy_body
    assert policy_body["fund_count"] == 0

    bad_dates = client.post(
        "/api/ulip/policies",
        headers=headers,
        json={
            "provider": "ICICI Prudential Life Insurance",
            "policy_name": "Bad Dates",
            "start_date": "2030-01-01",
            "maturity_date": "2029-01-01",
        },
    )
    assert bad_dates.status_code == 400

    first_fund = client.post(
        f"/api/ulip/policies/{policy_id}/funds",
        headers=headers,
        json={
            "fund_name": "Pension Multi Cap Growth Fund",
            "fund_code": "091",
            "scheme_identifier": "ULIF 091 11/01/10 PMCapGro 105",
            "nav": 55.10,
            "nav_date": "2026-12-18",
            "units": 100,
            "investment_amount": 5000,
        },
    )
    assert first_fund.status_code == 201, first_fund.text
    assert first_fund.json()["fund"]["current_fund_value"] == 5510.0
    assert first_fund.json()["fund"]["allocation_pct"] == 100.0

    second_fund = client.post(
        f"/api/ulip/policies/{policy_id}/funds",
        headers=headers,
        json={
            "fund_name": "Pension Multi Cap Balanced Fund",
            "fund_code": "094",
            "nav": 42.30,
            "nav_date": "2026-12-18",
            "units": 50,
        },
    )
    assert second_fund.status_code == 201, second_fund.text
    second_fund_id = second_fund.json()["fund"]["id"]
    assert second_fund.json()["policy"]["total_current_value"] == 7625.0
    amounts = {
        fund["fund_code"]: fund["allocation_pct"]
        for fund in second_fund.json()["policy"]["funds"]
    }
    assert amounts["091"] == pytest.approx(72.26, abs=0.01)
    assert amounts["094"] == pytest.approx(27.74, abs=0.01)

    updated = client.put(
        f"/api/ulip/policies/{policy_id}/funds/{second_fund_id}",
        headers=headers,
        json={
            "fund_name": "Pension Multi Cap Balanced Fund",
            "fund_code": "094",
            "nav": 44.00,
            "nav_date": "2026-12-18",
            "units": 100,
            "investment_amount": 4000,
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["fund"]["current_fund_value"] == 4400.0
    assert updated.json()["policy"]["total_current_value"] == 9910.0

    negative = client.post(
        f"/api/ulip/policies/{policy_id}/funds",
        headers=headers,
        json={"fund_name": "Invalid Fund", "units": -1, "nav": -5},
    )
    assert negative.status_code == 422

    second_policy = client.post(
        "/api/ulip/policies",
        headers=headers,
        json={
            "provider": "ICICI Prudential Life Insurance",
            "policy_name": "ICICI Life LifeTime Pension Maxima",
            "policy_status": "Active",
        },
    )
    assert second_policy.status_code == 201, second_policy.text
    second_policy_id = second_policy.json()["policy"]["id"]
    growth_again = client.post(
        f"/api/ulip/policies/{second_policy_id}/funds",
        headers=headers,
        json={
            "fund_name": "Pension Multi Cap Growth Fund",
            "fund_code": "091",
            "nav": 55.10,
            "nav_date": "2026-12-18",
            "units": 100,
        },
    )
    assert growth_again.status_code == 201, growth_again.text

    summary = client.get("/api/ulip", headers=headers)
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert body["summary"]["policy_count"] == 2
    assert body["summary"]["fund_count"] == 3
    assert body["summary"]["total_current_value"] == 15420.0
    growth = next(
        item for item in body["consolidated_by_fund"] if item["fund_code"] == "091"
    )
    assert growth["policy_count"] == 2
    assert growth["total_units"] == 200
    assert growth["current_value"] == 11020.0
    assert growth["weight_pct"] == pytest.approx(71.47, abs=0.01)

    other_headers, _ = _user(client, "Other ULIP Investor")
    isolated = client.get("/api/ulip", headers=other_headers).json()
    assert isolated["summary"]["policy_count"] == 0
    assert client.delete(
        f"/api/ulip/policies/{policy_id}", headers=other_headers
    ).status_code == 404
    assert client.put(
        f"/api/ulip/policies/{policy_id}/funds/{second_fund_id}",
        headers=other_headers,
        json={"fund_name": "Hijack", "units": 1, "nav": 1},
    ).status_code == 400

    deleted_fund = client.delete(
        f"/api/ulip/policies/{policy_id}/funds/{second_fund_id}",
        headers=headers,
    )
    assert deleted_fund.status_code == 200, deleted_fund.text
    assert deleted_fund.json()["policy"]["total_current_value"] == 5510.0
    deleted_policy = client.delete(
        f"/api/ulip/policies/{policy_id}", headers=headers
    )
    assert deleted_policy.status_code == 200, deleted_policy.text
    assert deleted_policy.json()["summary"]["summary"]["policy_count"] == 1


def test_ulip_sample_data_validation_and_wealth_retirement_integration(client):
    headers, _ = _user(client, "Sample ULIP Investor")
    loaded = client.post("/api/ulip/sample-data", headers=headers)
    assert loaded.status_code == 201, loaded.text
    body = loaded.json()
    assert body["created"] is True
    summary = body["summary"]
    expected_total = _sample_total()
    assert summary["summary"]["policy_count"] == 2
    assert summary["summary"]["fund_count"] == 7
    assert summary["summary"]["provider_count"] == 1
    assert summary["summary"]["total_current_value"] == expected_total
    assert summary["summary"]["verification_required_count"] == 7
    assert len(summary["consolidated_by_fund"]) == 5
    assert all(
        policy["fund_count"] == (3 if index == 0 else 4)
        for index, policy in enumerate(summary["policies"])
    )
    growth = next(
        item for item in summary["consolidated_by_fund"] if item["fund_code"] == "091"
    )
    assert growth["policy_count"] == 2
    assert growth["total_units"] == pytest.approx(77754.798, abs=0.0001)
    assert growth["current_value"] == round(
        round(30277.0149 * 55.10, 2) + round(47477.7831 * 55.10, 2), 2
    )

    again = client.post("/api/ulip/sample-data", headers=headers)
    assert again.status_code == 201, again.text
    assert again.json()["created"] is False
    assert again.json()["summary"]["summary"]["policy_count"] == 2

    health = client.get("/api/wealth/health", headers=headers)
    assert health.status_code == 200, health.text
    health_body = health.json()
    assert health_body["net_worth"]["total_assets"] == expected_total
    assert health_body["net_worth"]["total_investments"] == expected_total
    assert health_body["asset_breakdown"]["ulips"] == expected_total
    assert health_body["ulip"]["summary"]["total_current_value"] == expected_total
    detailed = {
        row["name"]: row["value"] for row in health_body["allocation"]["detailed"]
    }
    assert detailed["ULIPs"] == expected_total

    profile = client.put(
        "/api/retirement/profile",
        headers=headers,
        json={
            "current_age": 35,
            "retirement_age": 60,
            "monthly_income": 100000,
            "monthly_expenses": 50000,
            "current_retirement_savings": 0,
            "monthly_retirement_contribution": 0,
        },
    )
    assert profile.status_code == 200, profile.text
    plan_body = profile.json()
    assert plan_body["module_inputs"]["ulip_value"] == expected_total
    assert plan_body["plan"]["inputs"]["current_retirement_savings"] == expected_total
    assert plan_body["plan"]["sources"]["ulip_current_value"] == expected_total


def test_ulip_nav_refresh_exact_match_and_unverified_fallback(client, monkeypatch):
    headers, _ = _user(client, "NAV Refresh Investor")
    policy = client.post(
        "/api/ulip/policies",
        headers=headers,
        json={
            "provider": "ICICI Prudential Life Insurance",
            "policy_name": "SIP Pension Policy",
        },
    ).json()["policy"]
    policy_id = policy["id"]
    matched = client.post(
        f"/api/ulip/policies/{policy_id}/funds",
        headers=headers,
        json={
            "fund_name": "Pension Multi Cap Growth Fund",
            "fund_code": "091",
            "scheme_identifier": "ULIF 091 11/01/10 PMCapGro 105",
            "nav": 50.00,
            "nav_date": "2026-12-17",
            "units": 100,
        },
    )
    assert matched.status_code == 201, matched.text
    matched_id = matched.json()["fund"]["id"]
    unmatched = client.post(
        f"/api/ulip/policies/{policy_id}/funds",
        headers=headers,
        json={
            "fund_name": "Unknown ULIP Fund",
            "fund_code": "999",
            "nav": 20.00,
            "nav_date": "2026-12-17",
            "units": 10,
        },
    )
    assert unmatched.status_code == 201, unmatched.text

    calls = []

    def fake_fetch(fund_code, scheme_identifier, fund_name):
        calls.append((fund_code, scheme_identifier, fund_name))
        if fund_code == "091":
            return {
                "status": "verified",
                "nav": 55.10,
                "nav_date": "2026-12-18",
                "data_source": "icici-test-feed",
                "matched_by": "exact_identifier:091",
                "verification_required": False,
                "message": "Exact NAV match applied.",
            }
        return {
            "status": "not_found",
            "nav": None,
            "nav_date": None,
            "data_source": "icici-test-feed",
            "matched_by": None,
            "verification_required": True,
            "message": "No exact fund code/SFIN match; similar mutual-fund NAV was not substituted.",
        }

    monkeypatch.setattr(ulip_nav, "fetch_latest_nav", fake_fetch)
    refresh = client.post("/api/ulip/refresh-nav", headers=headers)
    assert refresh.status_code == 200, refresh.text
    result = refresh.json()
    assert result["refreshed_count"] == 1
    assert result["failed_count"] == 1
    assert len(calls) == 2
    assert {call[0] for call in calls} == {"091", "999"}

    funds = {
        fund["id"]: fund
        for policy in result["summary"]["policies"]
        for fund in policy["funds"]
    }
    assert funds[matched_id]["nav"] == 55.10
    assert funds[matched_id]["nav_date"] == "2026-12-18"
    assert funds[matched_id]["nav_status"] == "verified"
    assert funds[matched_id]["verification_required"] is False
    assert funds[matched_id]["data_source"] == "icici-test-feed"
    unmatched_fund = next(
        fund for fund_id, fund in funds.items() if fund_id != matched_id
    )
    assert unmatched_fund["nav"] == 20.0
    assert unmatched_fund["nav_date"] == "2026-12-17"
    assert unmatched_fund["nav_status"] == "verification_required"
    assert unmatched_fund["verification_required"] is True
    assert result["summary"]["summary"]["total_current_value"] == 5510.0 + 200.0


def test_ulip_legacy_asset_migration_does_not_double_count(client):
    headers, user = _user(client, "Legacy ULIP Investor")
    legacy = client.post(
        "/api/assets",
        headers=headers,
        json={
            "asset_type": "ulip",
            "name": "Legacy ULIP",
            "institution": "ICICI Prudential Life",
            "identifier": "ULIP123456",
            "invested_amount": 150000,
            "current_value": 200000,
            "details": {
                "fund_name": "Pension Multi Cap Growth Fund",
                "fund_code": "091",
                "units": 4000,
                "nav": 50,
                "premium_amount": 30000,
                "premium_frequency": "annual",
                "commencement_date": "2020-01-01",
            },
        },
    )
    assert legacy.status_code == 201, legacy.text
    assert legacy.json()["asset"]["identifier_masked"] == "XXXX3456"
    assert client.get("/api/assets", headers=headers).json()["totals"]["ulip"] == 200000

    with get_db() as conn:
        _migrate_legacy_ulips(conn)

    migrated = client.get("/api/ulip", headers=headers).json()
    assert migrated["summary"]["policy_count"] == 1
    assert migrated["summary"]["fund_count"] == 1
    assert migrated["summary"]["total_current_value"] == 200000
    fund = migrated["policies"][0]["funds"][0]
    assert fund["units"] == 4000
    assert fund["nav"] == 50
    assert fund["data_source"] == "migrated_legacy_asset"
    assert fund["verification_required"] is False
    assets = client.get("/api/assets", headers=headers).json()
    assert assets["count"] == 0
    assert "ulip" not in assets["totals"]
    health = client.get("/api/wealth/health", headers=headers).json()
    assert health["net_worth"]["total_assets"] == 200000
    assert health["asset_breakdown"]["ulips"] == 200000
