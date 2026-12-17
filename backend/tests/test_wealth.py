from __future__ import annotations

import io
import uuid
from datetime import date

from app.services.finance_math import future_value_sip, loan_emi, required_monthly_sip, xirr

from .conftest import register


def _profile_payload(**overrides):
    payload = {
        "age": 38,
        "annual_income": 2400000,
        "investable_surplus": 600000,
        "goals": ["Retirement", "Child education"],
        "horizon_years": 20,
        "emergency_fund_months": 6,
        "obligations": "moderate",
        "existing_investments": 0,
        "liabilities": 0,
        "experience": "intermediate",
        "liquidity_need": "medium",
        "risk_answers": {
            "loss_reaction": 2, "experience": 2, "return_preference": 2,
            "volatility_comfort": 2, "knowledge": 2, "decision_style": 2, "horizon_attitude": 2,
        },
    }
    payload.update(overrides)
    return payload


def _user_with_profile(client, name="Wealth Investor"):
    headers, user = register(client, f"w-{uuid.uuid4().hex[:8]}@example.com", name)
    saved = client.put("/api/profile", headers=headers, json=_profile_payload())
    assert saved.status_code == 200, saved.text
    return headers, user


def test_finance_math_xirr_emi_and_sip():
    rate = xirr([(date(2020, 1, 1), -1000), (date(2021, 1, 1), 1100)])
    assert rate is not None and 9.5 <= rate <= 10.5
    emi = loan_emi(100000, 10, 12)
    assert emi is not None and 8700 <= emi <= 8850
    future = future_value_sip(10000, 10, 10)
    required = required_monthly_sip(future, 10, 10)
    assert required is not None and 9900 <= required <= 10100


def test_mutual_fund_crud_import_dedupe_and_isolation(client):
    headers, _ = _user_with_profile(client, "MF Investor")
    manual = client.post(
        "/api/mutual-funds",
        headers=headers,
        json={
            "scheme_name": "HDFC Flexi Cap Fund - Direct Plan - Growth Option",
            "amc": "HDFC Mutual Fund", "category": "Flexi Cap", "plan_type": "Direct",
            "option_type": "Growth", "folio": "12345678", "units": 100, "avg_nav": 1000,
            "current_nav": 1200, "purchase_date": "2022-01-01", "expense_ratio": 0.75,
        },
    )
    assert manual.status_code == 201, manual.text
    assert manual.json()["fund"]["folio_masked"] == "XXXX5678"
    assert "folio_hash" not in manual.json()["fund"]

    csv_content = (
        "scheme_name,folio,units,avg_nav,current_nav,purchase_date,expense_ratio\n"
        "ICICI Prudential Bluechip Fund - Direct Plan - Growth,99887766,200,80,110,2023-01-01,0.8\n"
        "Nippon India Small Cap Fund - Regular Plan - Growth,55443322,150,100,160,2021-06-01,1.9\n"
    ).encode()
    preview = client.post(
        "/api/mutual-funds/import/preview",
        headers=headers,
        files={"file": ("mf.csv", csv_content, "text/csv")},
    )
    assert preview.status_code == 200, preview.text
    drafts = preview.json()["drafts"]
    assert len(drafts) == 2
    assert all(draft["status"] == "new" for draft in drafts)

    committed = client.post(
        "/api/mutual-funds/import/commit", headers=headers, json={"funds": drafts}
    )
    assert committed.status_code == 200, committed.text
    assert committed.json()["created"] == 2
    # Re-committing the same rows updates rather than duplicating.
    again = client.post(
        "/api/mutual-funds/import/commit", headers=headers, json={"funds": drafts}
    )
    assert again.status_code == 200, again.text
    assert again.json()["created"] == 0
    assert again.json()["updated"] == 2

    holdings = client.get("/api/mutual-funds/holdings", headers=headers).json()
    assert holdings["count"] == 3
    summary = client.get("/api/mutual-funds", headers=headers).json()
    assert summary["count"] == 3
    assert summary["summary"]["total_invested"] > 0
    assert summary["summary"]["xirr_pct"] is not None
    # Regular plan with high expense ratio is flagged.
    assert summary["summary"]["high_expense_count"] >= 1

    other_headers, _ = _user_with_profile(client, "Other MF Investor")
    other = client.get("/api/mutual-funds/holdings", headers=other_headers).json()
    assert other["count"] == 0
    # User A cannot edit User B's holding.
    fund_id = holdings["funds"][0]["id"]
    forbidden = client.delete(f"/api/mutual-funds/{fund_id}", headers=other_headers)
    assert forbidden.status_code == 404


def test_assets_crud_and_summary(client):
    headers, _ = _user_with_profile(client, "Asset Investor")
    fd = client.post(
        "/api/assets",
        headers=headers,
        json={
            "asset_type": "fd", "name": "SBI FD", "institution": "SBI", "identifier": "FD123456789",
            "details": {
                "principal": 500000, "current_value": 540000, "interest_rate": 6.8,
                "deposit_date": "2023-01-01", "maturity_date": "2028-01-01", "compounding": "quarterly",
            },
        },
    )
    assert fd.status_code == 201, fd.text
    assert fd.json()["asset"]["identifier_masked"] == "XXXX6789"
    for payload in [
        {"asset_type": "savings", "name": "Savings", "details": {"current_balance": 300000, "interest_rate": 3}},
        {"asset_type": "epf", "name": "EPF", "details": {"current_balance": 1200000, "monthly_contribution": 12000, "interest_rate": 8.25}},
        {"asset_type": "ulip", "name": "ULIP", "details": {"fund_value": 450000, "premium_amount": 60000, "sum_assured": 1200000}},
    ]:
        response = client.post("/api/assets", headers=headers, json=payload)
        assert response.status_code == 201, response.text
    rejected = client.post(
        "/api/assets", headers=headers,
        json={"asset_type": "real_estate", "name": "Home", "details": {"current_market_value": 8000000}},
    )
    assert rejected.status_code == 400
    assert "Properties" in rejected.json()["detail"]
    summary = client.get("/api/assets", headers=headers).json()
    totals = summary["totals"]
    assert totals["fd"] == 540000
    assert totals["provident_fund"] == 1200000
    assert "real_estate" not in totals
    assert totals["ulip"] == 450000
    assert totals["savings"] == 300000
    health = client.get("/api/wealth/health", headers=headers).json()
    assert health["net_worth"]["total_assets"] >= 2490000
    assert any(r["key"] == "financial_asset_ratio" for r in health["ratios"])
    del_id = fd.json()["asset"]["id"]
    deleted = client.delete(f"/api/assets/{del_id}", headers=headers)
    assert deleted.status_code == 200


def test_loans_crud_and_analysis(client):
    headers, _ = _user_with_profile(client, "Loan Investor")
    loan = client.post(
        "/api/loans",
        headers=headers,
        json={
            "loan_type": "personal", "lender": "ABC Bank", "loan_account": "PL123456789",
            "original_amount": 500000, "outstanding_principal": 400000, "interest_rate": 14.5,
            "start_date": "2024-01-01", "maturity_date": "2027-01-01", "emi_amount": 14000,
        },
    )
    assert loan.status_code == 201, loan.text
    assert loan.json()["loan"]["loan_account_masked"] == "XXXX6789"
    summary = client.get("/api/loans", headers=headers).json()
    assert summary["summary"]["total_outstanding"] == 400000
    assert summary["summary"]["total_monthly_emi"] == 14000
    assert summary["summary"]["weighted_average_rate_pct"] == 14.5
    assert summary["summary"]["emi_to_income_pct"] == 7.0
    assert any("high-interest" in rec["action"].lower() or "personal" in rec["action"].lower() for rec in summary["recommendations"])
    loan_id = loan.json()["loan"]["id"]
    updated = client.put(
        f"/api/loans/{loan_id}",
        headers=headers,
        json={
            "loan_type": "personal", "lender": "ABC Bank", "outstanding_principal": 300000,
            "interest_rate": 14.5, "emi_amount": 14000,
        },
    )
    assert updated.status_code == 200, updated.text
    deleted = client.delete(f"/api/loans/{loan_id}", headers=headers)
    assert deleted.status_code == 200


def test_retirement_profile_pension_and_plan(client):
    headers, _ = _user_with_profile(client, "Retirement Investor")
    profile = client.put(
        "/api/retirement/profile",
        headers=headers,
        json={
            "current_age": 38, "retirement_age": 60, "monthly_income": 200000,
            "income_growth_pct": 6, "monthly_expenses": 120000, "retirement_monthly_expenses": 90000,
            "current_retirement_savings": 0, "monthly_retirement_contribution": 0,
            "life_expectancy": 85, "dependants": 2, "desired_lifestyle": "Comfortable",
            "inflation_pct": 5, "pre_retirement_return_pct": 10, "post_retirement_return_pct": 7,
            "withdrawal_rate_pct": 4,
        },
    )
    assert profile.status_code == 200, profile.text
    pension = client.post(
        "/api/retirement/pensions",
        headers=headers,
        json={
            "scheme_type": "nps", "name": "NPS Tier 1", "provider": "Protean", "identifier": "NPS123456789",
            "current_balance": 800000, "monthly_contribution": 5000, "employer_contribution": 5000,
            "expected_monthly_pension": 25000, "pension_type": "variable", "inflation_adjusted": False,
        },
    )
    assert pension.status_code == 201, pension.text
    plan = client.get("/api/retirement", headers=headers).json()
    assert plan["plan"] is not None
    base = plan["plan"]["base_case"]
    for key in ["required_corpus", "projected_corpus", "corpus_gap", "monthly_investment_required", "corpus_depletion_age"]:
        assert key in base
    assert set(plan["plan"]["scenarios"]) == {"conservative", "moderate", "optimistic"}
    assert plan["plan"]["age_guidance"]["stage"]
    # What-if with a different retirement age.
    calc = client.post(
        "/api/retirement/calculate",
        headers=headers,
        json={
            "current_age": 38, "retirement_age": 58, "monthly_income": 200000,
            "monthly_expenses": 120000, "retirement_monthly_expenses": 90000,
            "life_expectancy": 85, "inflation_pct": 6, "pre_retirement_return_pct": 9,
            "post_retirement_return_pct": 6,
        },
    )
    assert calc.status_code == 200, calc.text
    assert calc.json()["plan"]["inputs"]["retirement_age"] == 58


def test_wealth_health_snapshots_reports_and_ai(client):
    headers, _ = _user_with_profile(client, "Health Investor")
    client.post(
        "/api/assets", headers=headers,
        json={"asset_type": "fd", "name": "FD", "details": {"principal": 500000, "current_value": 540000, "interest_rate": 6.8, "maturity_date": "2028-01-01"}},
    )
    client.post(
        "/api/assets", headers=headers,
        json={"asset_type": "savings", "name": "Savings", "details": {"current_balance": 300000, "interest_rate": 3}},
    )
    client.post(
        "/api/assets", headers=headers,
        json={"asset_type": "epf", "name": "EPF", "details": {"current_balance": 1200000, "monthly_contribution": 12000, "employer_contribution": 12000, "interest_rate": 8.25}},
    )
    property_response = client.post(
        "/api/properties", headers=headers,
        json={"name": "Home", "property_type": "primary_residence", "current_value": 8000000,
              "purchase_price": 5000000, "occupancy": "self_occupied", "annual_maintenance": 60000},
    )
    assert property_response.status_code == 201, property_response.text
    client.post(
        "/api/loans", headers=headers,
        json={"loan_type": "home", "lender": "SBI", "outstanding_principal": 2500000, "interest_rate": 8.5, "maturity_date": "2047-01-01", "emi_amount": 35000},
    )
    client.post(
        "/api/mutual-funds", headers=headers,
        json={"scheme_name": "HDFC Flexi Cap Fund - Direct Plan - Growth", "category": "Flexi Cap", "plan_type": "Direct", "option_type": "Growth", "units": 200, "avg_nav": 1000, "current_nav": 1250, "purchase_date": "2022-01-01", "expense_ratio": 0.75},
    )
    client.put(
        "/api/retirement/profile", headers=headers,
        json={"current_age": 38, "retirement_age": 60, "monthly_income": 200000, "monthly_expenses": 120000, "retirement_monthly_expenses": 90000, "life_expectancy": 85, "inflation_pct": 5, "pre_retirement_return_pct": 10, "post_retirement_return_pct": 7},
    )
    health = client.get("/api/wealth/health", headers=headers).json()
    nw = health["net_worth"]
    assert nw["net_worth"] == round(nw["total_assets"] - nw["total_liabilities"], 2)
    assert nw["total_liabilities"] == 2500000
    assert health["investor"]["risk_category"] == "Moderately Aggressive"
    assert len(health["ratios"]) == 10
    assert health["recommendations"]
    assert health["allocation"]["target"]["targets"]
    assert health["projections"]["five_year"] > 0
    assert health["retirement"]["base_case"] is not None

    snap = client.post("/api/wealth/snapshots", headers=headers)
    assert snap.status_code == 201, snap.text
    history = client.get("/api/wealth/snapshots", headers=headers).json()
    assert history["count"] >= 1
    assert history["snapshots"][0]["net_worth"] == nw["net_worth"]

    excel = client.get("/api/wealth/report/excel", headers=headers)
    assert excel.status_code == 200
    assert "spreadsheetml" in excel.headers["content-type"]
    assert len(excel.content) > 5000
    pdf = client.get("/api/wealth/report/pdf", headers=headers)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content[:5] == b"%PDF-"

    ai = client.post("/api/wealth/ai-plan?use_llm=false", headers=headers)
    assert ai.status_code == 200, ai.text
    assert ai.json()["used_llm"] is False
    assert "Net worth" in ai.json()["commentary"]

    other_headers, _ = _user_with_profile(client, "Other Health Investor")
    other_health = client.get("/api/wealth/health", headers=other_headers).json()
    assert other_health["net_worth"]["total_assets"] == 0
    assert other_health["assets"]["count"] == 0


def test_manual_properties_supersede_migrated_legacy_real_estate(client):
    from app.db import connect, init_db

    headers, user = _user_with_profile(client, "Double Count Investor")
    created = client.post(
        "/api/properties", headers=headers,
        json={
            "name": "Home", "property_type": "primary_residence", "current_value": 8_000_000,
            "purchase_price": 5_000_000, "occupancy": "self_occupied",
        },
    )
    assert created.status_code == 201, created.text

    legacy_id = str(uuid.uuid4())
    migrated_id = str(uuid.uuid4())
    now = "2026-01-01T00:00:00+00:00"
    conn = connect()
    try:
        conn.execute(
            """INSERT INTO other_assets
               (id,user_id,asset_type,name,invested_amount,current_value,details_json,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (legacy_id, user["id"], "real_estate", "Legacy aggregate", 5_000_000, 5_000_000, "{}", now, now),
        )
        conn.execute(
            """INSERT INTO properties
               (id,user_id,name,property_type,current_value,ownership_pct,occupancy,
                legacy_asset_id,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (migrated_id, user["id"], "Legacy aggregate", "other", 5_000_000, 100, "self_occupied", legacy_id, now, now),
        )
        conn.commit()
    finally:
        conn.close()

    # The auto-migrated legacy record must not be added on top of the maintained property.
    init_db()

    properties = client.get("/api/properties", headers=headers).json()
    assert properties["count"] == 1
    assert properties["legacy_records_ignored"] == 1
    assert properties["totals"]["attributable_current_value"] == 8_000_000
    assets = client.get("/api/assets", headers=headers).json()
    assert "real_estate" not in assets["totals"]
    health = client.get("/api/wealth/health", headers=headers).json()
    assert health["net_worth"]["non_financial_assets"] == 8_000_000
    assert health["net_worth"]["total_assets"] == 8_000_000
    assert health["asset_breakdown"]["real_estate"] == 8_000_000
    assert health["asset_breakdown"]["other_real_estate_assets"] == 0


def test_already_retired_profile_and_spouse_income(client):
    headers, _ = _user_with_profile(client, "Retired Investor")
    payload = {
        "current_age": 55, "retirement_age": 55, "monthly_income": 0,
        "income_growth_pct": 0, "monthly_expenses": 60000,
        "retirement_monthly_expenses": 60000, "current_retirement_savings": 5000000,
        "monthly_retirement_contribution": 0, "spouse_monthly_income": 100000,
        "spouse_income_growth_pct": 6, "spouse_income_in_retirement": True,
        "spouse_income_inflation_adjusted": True, "spouse_income_duration_years": 10,
        "life_expectancy": 85,
        "dependants": 0, "desired_lifestyle": "Comfortable", "inflation_pct": 5,
        "pre_retirement_return_pct": 0, "post_retirement_return_pct": 7,
        "withdrawal_rate_pct": 4,
    }
    saved = client.put("/api/retirement/profile", headers=headers, json=payload)
    assert saved.status_code == 200, saved.text
    plan = saved.json()["plan"]
    assert plan["inputs"]["years_to_retirement"] == 0
    assert plan["inputs"]["spouse_income_at_retirement_monthly"] == 100000
    assert plan["inputs"]["spouse_income_duration_years"] == 10
    assert plan["inputs"]["spouse_income_years_assumed"] == 10
    assert plan["inputs"]["monthly_retirement_income"] == 100000
    assert plan["base_case"]["spouse_income_annual"] == 1200000
    assert plan["spouse_income"]["monthly_income_at_retirement"] == 100000
    assert plan["spouse_income"]["duration_years"] == 10
    assert "10 year" in plan["spouse_income"]["duration_text"]
    assert (
        plan["spouse_income"]["required_corpus_without_spouse_income"]
        > plan["base_case"]["required_corpus"]
    )
    assert plan["spouse_income"]["corpus_gap_without_spouse_income"] > 0
    assert plan["age_guidance"]["stage"].startswith("Retired")

    full_horizon = client.post(
        "/api/retirement/calculate", headers=headers,
        json={**payload, "spouse_income_duration_years": None},
    )
    assert full_horizon.status_code == 200, full_horizon.text
    assert (
        full_horizon.json()["plan"]["base_case"]["required_corpus"]
        < plan["base_case"]["required_corpus"]
    )

    health = client.get("/api/wealth/health", headers=headers).json()
    brief = health["executive_summary"]
    assert "spouse income" in brief["overall_summary"].lower()
    assert "10 year(s)" in brief["overall_summary"]
    assert "non-guaranteed" in brief["recommendation"].lower()
    assert "10 year(s)" in brief["recommendation"]

    what_if = client.post(
        "/api/retirement/calculate", headers=headers,
        json={**payload, "spouse_income_in_retirement": False},
    )
    assert what_if.status_code == 200, what_if.text
    assert what_if.json()["plan"]["inputs"]["monthly_retirement_income"] == 0
    assert what_if.json()["plan"]["spouse_income"] is None


def test_additional_investment_asset_types(client):
    headers, _ = _user_with_profile(client, "Business Investor")
    payloads = [
        {
            "asset_type": "unlisted_shares", "name": "Unlisted Co shares", "institution": "Unlisted Co Pvt Ltd",
            "details": {
                "number_of_shares": 1000, "purchase_price_per_share": 100,
                "current_price_per_share": 250, "ownership_pct": 1.5,
                "annual_dividend": 0, "valuation_basis": "Last funding round",
            },
        },
        {
            "asset_type": "hospital_investment", "name": "City Hospital stake",
            "institution": "City Hospital LLP",
            "details": {
                "capital_invested": 2_000_000, "current_value": 2_500_000,
                "ownership_pct": 10, "annual_profit_share": 100_000,
                "valuation_basis": "Audited accounts",
            },
        },
        {
            "asset_type": "commercial_investment", "name": "Commercial venture",
            "institution": "Commercial Ventures LLP",
            "details": {
                "capital_invested": 1_000_000, "current_value": 1_200_000,
                "ownership_pct": 20, "annual_profit_share": 60_000,
            },
        },
        {
            "asset_type": "online_fd", "name": "Wint Wealth FD", "institution": "Wint Wealth",
            "details": {
                "platform_name": "Wint Wealth", "principal": 300_000, "current_value": 315_000,
                "interest_rate": 9.5, "maturity_date": "2028-06-30",
            },
        },
    ]
    created = []
    for payload in payloads:
        response = client.post("/api/assets", headers=headers, json=payload)
        assert response.status_code == 201, response.text
        created.append(response.json()["asset"])
    shares = next(item for item in created if item["asset_type"] == "unlisted_shares")
    assert shares["invested_amount"] == 100000
    assert shares["current_value"] == 250000
    # Hospital investments are merged into Commercial investments.
    hospital = next(item for item in created if item["name"] == "City Hospital stake")
    assert hospital["asset_type"] == "commercial_investment"
    online_fd = next(item for item in created if item["asset_type"] == "online_fd")
    assert online_fd["current_value"] == 315000

    summary = client.get("/api/assets", headers=headers).json()
    online_fd_summary = next(item for item in summary["assets"] if item["asset_type"] == "online_fd")
    assert online_fd_summary["analytics"]["interest_rate"] == 9.5
    shares = next(item for item in summary["assets"] if item["asset_type"] == "unlisted_shares")
    assert shares["analytics"]["unrealized_gain"] == 150000
    assert summary["totals"]["unlisted_shares"] == 250000
    assert "hospital_investment" not in summary["totals"]
    assert summary["totals"]["commercial_investment"] == 3700000
    assert summary["totals"]["online_fd"] == 315000
    assert summary["totals"]["total_current_value"] == 4265000
    labels = {row["asset_type"]: row["label"] for row in summary["by_type"]}
    assert labels["online_fd"] == "Online Platform FD"
    assert labels["commercial_investment"] == "Commercial investments"
    from app.services.assets import ASSET_LABELS
    assert ASSET_LABELS["fd"] == "Post Office FD"

    health = client.get("/api/wealth/health", headers=headers).json()
    assert health["asset_breakdown"]["fixed_deposits"] == 315000
    assert health["asset_breakdown"]["online_platform_fd"] == 315000
    assert health["asset_breakdown"]["other_assets"] == 3950000
    assert health["net_worth"]["total_investments"] == 4265000
    assert health["net_worth"]["total_assets"] == 4265000


def test_health_insurance_crud_and_wealth_summary(client):
    headers, _ = _user_with_profile(client, "Insured Investor")
    created = client.post(
        "/api/insurance", headers=headers,
        json={
            "policy_type": "family_floater", "name": "Family Health Optima",
            "provider": "Star Health", "identifier": "POL123456789",
            "insured_amount": 1_000_000, "premium_amount": 25_000,
            "premium_frequency": "annual", "insured_members": ["Self", "Spouse"],
            "start_date": "2026-01-01", "renewal_date": "2027-01-01",
            "notes": "Cashless network", "details": {
                "waiting_period": "30 days initial", "room_rent_limit": "No limit",
                "copay_pct": 0, "cashless": True,
            },
        },
    )
    assert created.status_code == 201, created.text
    policy = created.json()["policy"]
    assert policy["provider"] == "Star Health"
    assert policy["identifier_masked"] == "XXXX6789"
    assert policy["insured_amount"] == 1_000_000
    assert policy["insured_members"] == ["Self", "Spouse"]
    assert created.json()["summary"]["totals"]["total_sum_insured"] == 1_000_000
    assert created.json()["summary"]["totals"]["total_annual_premium"] == 25_000

    listed = client.get("/api/insurance", headers=headers)
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["count"] == 1
    assert body["policies"][0]["annual_premium"] == 25_000
    assert body["totals"]["total_sum_insured"] == 1_000_000

    health = client.get("/api/wealth/health", headers=headers).json()
    assert health["insurance"]["count"] == 1
    assert health["insurance"]["totals"]["total_annual_premium"] == 25_000
    # Insurance is protection cover, not an investable asset.
    assert health["net_worth"]["total_assets"] == 0
    assert health["asset_breakdown"]["other_assets"] == 0
    assert any(
        rec["existing_investment"] == "Insurance protection"
        and "sum insured" in rec["current_allocation"]
        and "policy(ies)" in rec["current_allocation"]
        for rec in health["recommendations"]
    )

    updated = client.put(
        f"/api/insurance/{policy['id']}", headers=headers,
        json={
            "policy_type": "family_floater", "name": "Family Health Optima",
            "provider": "Star Health", "insured_amount": 1_500_000,
            "premium_amount": 30_000, "premium_frequency": "annual",
            "insured_members": ["Self", "Spouse", "Children"],
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["summary"]["totals"]["total_sum_insured"] == 1_500_000
    assert updated.json()["summary"]["totals"]["total_annual_premium"] == 30_000

    deleted = client.delete(f"/api/insurance/{policy['id']}", headers=headers)
    assert deleted.status_code == 200
    assert deleted.json()["summary"]["count"] == 0


def test_insurance_investment_policy_and_provider_are_included_in_wealth(client):
    headers, _ = _user_with_profile(client, "Insurance Investor")
    created = client.post(
        "/api/insurance", headers=headers,
        json={
            "policy_type": "ulip", "name": "Tata AIA Wealth Max",
            "provider": "Tata AIA Life", "identifier": "ULIP987654321",
            "insured_amount": 5_000_000, "premium_amount": 50_000,
            "premium_frequency": "quarterly", "invested_amount": 600_000,
            "current_value": 750_000, "maturity_value": 2_000_000,
            "maturity_date": "2035-01-01", "insured_members": ["Self"],
            "details": {"fund_option": "Equity", "lock_in_years": 5},
        },
    )
    assert created.status_code == 201, created.text
    policy = created.json()["policy"]
    assert policy["provider"] == "Tata AIA Life"
    assert policy["policy_type"] == "ulip"
    assert policy["invested_amount"] == 600_000
    assert policy["current_value"] == 750_000
    assert policy["maturity_value"] == 2_000_000
    assert policy["maturity_date"] == "2035-01-01"

    summary = client.get("/api/insurance", headers=headers).json()
    assert summary["policies"][0]["annual_premium"] == 200_000
    assert summary["policies"][0]["is_investment_policy"] is True
    assert summary["policies"][0]["unrealized_gain"] == 150_000
    assert summary["totals"]["total_invested_amount"] == 600_000
    assert summary["totals"]["total_current_value"] == 750_000

    health = client.get("/api/wealth/health", headers=headers).json()
    assert health["net_worth"]["total_assets"] == 750_000
    assert health["net_worth"]["total_investments"] == 750_000
    assert health["asset_breakdown"]["insurance_investments"] == 750_000
    detail = next(
        item for item in health["allocation"]["detailed"]
        if item["name"] == "Insurance investments"
    )
    assert detail["value"] == 750_000


def test_health_insurance_is_not_an_investment_and_life_insurance_shows_assumed_return(client):
    headers, _ = _user_with_profile(client, "Insurance Split Investor")
    health_policy = client.post(
        "/api/insurance", headers=headers,
        json={
            "policy_type": "health", "name": "Family Health Cover",
            "provider": "Star Health", "insured_amount": 1_000_000,
            "premium_amount": 20_000, "premium_frequency": "annual",
            "invested_amount": 500_000, "current_value": 400_000,
            "maturity_value": 900_000, "maturity_date": "2030-01-01",
            "start_date": "2026-01-01", "insured_members": ["Self", "Spouse"],
        },
    )
    assert health_policy.status_code == 201, health_policy.text
    hp = health_policy.json()["policy"]
    # Health insurance has medical benefits only; investment values are never stored/counted.
    assert hp["invested_amount"] == 0
    assert hp["current_value"] == 0
    assert hp["maturity_value"] is None
    assert hp["maturity_date"] is None

    life_policy = client.post(
        "/api/insurance", headers=headers,
        json={
            "policy_type": "endowment", "name": "ICICI Pru Cash Advantage",
            "provider": "ICICI Prudential Life", "identifier": "LIFE123456789",
            "insured_amount": 5_000_000, "premium_amount": 100_000,
            "premium_frequency": "annual", "invested_amount": 1_000_000,
            "current_value": 1_100_000, "maturity_value": 2_000_000,
            "start_date": "2026-01-01", "maturity_date": "2036-01-01",
            "insured_members": ["Self"],
        },
    )
    assert life_policy.status_code == 201, life_policy.text

    summary = client.get("/api/insurance", headers=headers).json()
    health_row = next(item for item in summary["policies"] if item["policy_type"] == "health")
    life_row = next(item for item in summary["policies"] if item["policy_type"] == "endowment")
    assert health_row["policy_category"] == "health"
    assert health_row["is_investment_policy"] is False
    assert health_row["assumed_return_pct"] is None
    assert health_row["illustrative_maturity_value"] is None
    assert life_row["policy_category"] == "life_investment"
    assert life_row["is_investment_policy"] is True
    assert life_row["assumed_return_pct"] == 7.0
    assert 9.9 <= life_row["policy_term_years"] <= 10.1
    assert 1_900_000 <= life_row["illustrative_maturity_value"] <= 2_000_000
    assert summary["totals"]["total_health_sum_insured"] == 1_000_000
    assert summary["totals"]["total_life_sum_insured"] == 5_000_000
    assert summary["totals"]["total_current_value"] == 1_100_000
    assert summary["totals"]["life_insurance_assumed_return_pct"] == 7.0
    assert summary["totals"]["total_illustrative_maturity_value"] > 0

    health = client.get("/api/wealth/health", headers=headers).json()
    assert health["net_worth"]["total_assets"] == 1_100_000
    assert health["net_worth"]["total_investments"] == 1_100_000
    assert health["asset_breakdown"]["insurance_investments"] == 1_100_000
    rec = next(r for r in health["recommendations"] if r["existing_investment"] == "Insurance protection")
    assert "health cover" in rec["current_allocation"]
    assert "life cover" in rec["current_allocation"]


def test_executive_summary_sentence_counts_and_content(client):
    headers, _ = _user_with_profile(client, "Summary Investor")
    client.post(
        "/api/assets", headers=headers,
        json={"asset_type": "fd", "name": "FD", "details": {"principal": 500000, "current_value": 540000, "interest_rate": 6.8}},
    )
    client.post(
        "/api/insurance", headers=headers,
        json={
            "policy_type": "health", "name": "Family Health", "provider": "Star Health",
            "insured_amount": 1_000_000, "premium_amount": 20_000,
            "premium_frequency": "annual",
        },
    )
    health = client.get("/api/wealth/health", headers=headers).json()
    brief = health["executive_summary"]
    assert 4 <= brief["summary_sentences"] <= 5
    assert 2 <= brief["recommendation_sentences"] <= 3
    assert "net worth" in brief["overall_summary"].lower()
    assert "health cover" in brief["overall_summary"].lower()
    assert "priority" in brief["recommendation"].lower()


def test_spouse_income_and_rough_equity_dividend_in_monthly_income(client, monkeypatch):
    import app.services.wealth as wealth

    headers, _ = _user_with_profile(client, "Household Income Investor")
    retirement = client.put(
        "/api/retirement/profile", headers=headers,
        json={
            "current_age": 55, "retirement_age": 55, "monthly_income": 0,
            "income_growth_pct": 0, "monthly_expenses": 60000,
            "retirement_monthly_expenses": 60000, "current_retirement_savings": 5000000,
            "spouse_monthly_income": 100000, "spouse_income_growth_pct": 6,
            "spouse_income_in_retirement": True, "spouse_income_inflation_adjusted": True,
            "life_expectancy": 85, "inflation_pct": 5,
            "pre_retirement_return_pct": 0, "post_retirement_return_pct": 7,
            "withdrawal_rate_pct": 4,
        },
    )
    assert retirement.status_code == 200, retirement.text
    holding = client.post(
        "/api/portfolio/holdings", headers=headers,
        json={"symbol": "ITC", "exchange": "NSE", "quantity": 100, "avg_price": 100},
    )
    assert holding.status_code == 201, holding.text

    monkeypatch.setattr(
        wealth, "cached_dividend_yield",
        lambda symbol, exchange="NSE": {"dividend_yield_pct": 5.0} if symbol.upper() == "ITC" else {"dividend_yield_pct": None},
    )
    health = client.get("/api/wealth/health", headers=headers).json()
    nw = health["net_worth"]
    assert nw["own_monthly_income"] == 0
    assert nw["spouse_monthly_income"] == 100000
    assert nw["estimated_monthly_dividend"] > 0
    assert nw["estimated_annual_dividend"] > 0
    assert nw["estimated_dividend_yield_pct"] == 5.0
    assert nw["dividend_yield_coverage_pct"] == 100.0
    assert nw["monthly_income"] == round(
        nw["own_monthly_income"] + nw["spouse_monthly_income"] + nw["estimated_monthly_dividend"], 2
    )
    assert abs(nw["estimated_annual_dividend"] - nw["estimated_monthly_dividend"] * 12) < 0.1
    brief = health["executive_summary"]
    assert "spouse income" in brief["overall_summary"].lower()
    assert "rough equity dividends" in brief["overall_summary"].lower()

    # Uncovered holdings use the explicit fallback dividend-yield assumption.
    fallback = wealth._estimate_stock_dividend_income([
        {"symbol": "UNCOVERED", "exchange": "NSE", "market_value": 100000}
    ])
    assert fallback["estimated_annual_dividend"] == 1200.0
    assert fallback["dividend_yield_coverage_pct"] == 0.0
    assert fallback["dividend_default_yield_pct"] == 1.2


def test_gold_asset_value_from_carat_weight_and_current_market_rate(client):
    headers, _ = _user_with_profile(client, "Gold Investor")
    created = client.post(
        "/api/assets", headers=headers,
        json={
            "asset_type": "gold", "name": "Gold jewellery",
            "institution": "Family holdings", "invested_amount": 400000,
            "details": {
                "carat": "22", "weight_grams": 100,
                "market_rate_per_gram": 7000, "form": "jewellery",
                "rate_date": "2026-12-15", "hallmark": "916 hallmark",
            },
        },
    )
    assert created.status_code == 201, created.text
    asset = created.json()["asset"]
    assert asset["asset_type"] == "gold"
    assert asset["current_value"] == 700000.0

    summary = client.get("/api/assets", headers=headers).json()
    gold = next(item for item in summary["assets"] if item["asset_type"] == "gold")
    assert gold["analytics"]["carat"] == 22
    assert gold["analytics"]["purity_pct"] == 91.67
    assert gold["analytics"]["weight_grams"] == 100
    assert gold["analytics"]["effective_value_per_gram"] == 7000.0
    assert summary["totals"]["gold"] == 700000.0
    assert summary["totals"]["total_current_value"] == 700000.0

    health = client.get("/api/wealth/health", headers=headers).json()
    assert health["asset_breakdown"]["gold"] == 700000.0
    assert health["net_worth"]["total_assets"] == 700000.0
    assert health["net_worth"]["total_investments"] == 700000.0
    gold_line = next(item for item in health["allocation"]["detailed"] if item["name"] == "Gold")
    assert gold_line["value"] == 700000.0
    brief = health["executive_summary"]
    assert brief["gold"]["value"] == 700000.0
    assert brief["gold"]["weight_pct"] == 100.0
    assert "gold holdings are shown separately" in brief["overall_summary"].lower()


def test_gold_rate_endpoint_uses_purity_and_llm(client, monkeypatch):
    import types
    import app.services.gold_rate as gold_rate

    headers, _ = _user_with_profile(client, "Gold Rate Investor")
    monkeypatch.setattr(gold_rate, "_BASE_CACHE", {"timestamp": 0.0, "payload": None})
    monkeypatch.setattr(
        gold_rate, "_fetch_live_24k_rate",
        lambda: {
            "rate_24k_per_gram": 12000.0, "rate_date": "2026-12-15",
            "source": "test live quote", "note": "test", "is_fallback": False,
        },
    )
    captured = {}
    def fake_generate(system, user):
        captured["system"] = system
        captured["user"] = user
        return types.SimpleNamespace(
            text='{"rate_24k_per_gram": 12100, "rate_date": "2026-12-15", "source": "test exchange", "note": "test note"}',
            provider="test-provider", model="test-model",
        )
    monkeypatch.setattr(gold_rate, "generate", fake_generate)

    response = client.get("/api/assets/gold-rate?carat=22", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["carat"] == 22
    assert body["rate_24k_per_gram"] == 12100.0
    assert body["rate_per_gram"] == 11091.67
    assert body["purity_pct"] == 91.67
    assert body["used_llm"] is True
    assert body["llm_provider"] == "test-provider:test-model"
    assert "test live quote" in captured["user"]


def test_allocation_bullets_highlight_proportions_and_llm_path(client, monkeypatch):
    import json
    import types
    import app.services.wealth as wealth

    headers, _ = _user_with_profile(client, "Allocation Investor")
    client.post(
        "/api/assets", headers=headers,
        json={"asset_type": "fd", "name": "FD", "details": {"principal": 500000, "current_value": 540000, "interest_rate": 6.8}},
    )
    client.post(
        "/api/properties", headers=headers,
        json={"name": "Home", "property_type": "primary_residence", "current_value": 8000000,
              "purchase_price": 5000000, "occupancy": "self_occupied"},
    )
    # Deterministic fallback when no LLM is configured.
    health = client.get("/api/wealth/health", headers=headers).json()
    brief = health["executive_summary"]
    bullet_classes = [b["asset_class"] for b in brief["allocation_bullets"]]
    assert bullet_classes == [
        "Equity & mutual funds", "Debt & fixed deposits",
        "Non-movable assets (real estate)", "Liquid assets & emergency fund",
        "Retirement & pension assets", "Gold & other alternatives",
    ]
    assert all(b["status"] in {"On track", "Review", "Rebalance needed"} for b in brief["allocation_bullets"])
    real_estate_bullet = next(b for b in brief["allocation_bullets"] if "real estate" in b["asset_class"].lower())
    assert real_estate_bullet["status"] == "Rebalance needed"
    assert "reduc" in real_estate_bullet["commentary"].lower()
    assert brief["allocation_used_llm"] is False
    assert brief["allocation_provider"] == "deterministic"

    # LLM-refined path when a provider is available.
    monkeypatch.setattr(wealth, "_ALLOCATION_ANALYSIS_CACHE", {})
    monkeypatch.setattr(
        wealth, "generate",
        lambda system, prompt: types.SimpleNamespace(
            text=json.dumps({
                "opinion": "LLM common opinion on allocation proportions.",
                "bullets": [
                    {"asset_class": "ignored", "status": "Review", "commentary": f"LLM commentary {i}"}
                    for i in range(6)
                ],
            }),
            provider="test-agentic-provider", model="test-agentic-model",
        ),
    )
    llm_health = client.get("/api/wealth/health", headers=headers).json()
    llm_brief = llm_health["executive_summary"]
    assert llm_brief["allocation_used_llm"] is True
    assert llm_brief["allocation_provider"] == "test-agentic-provider:test-agentic-model"
    assert llm_brief["allocation_opinion"] == "LLM common opinion on allocation proportions."
    assert llm_brief["allocation_bullets"][0]["commentary"] == "LLM commentary 0"

def test_retirement_spouse_children_and_spouse_pension(client):
    headers, _ = _user_with_profile(client, "Family Planner")
    payload = {
        "current_age": 40, "retirement_age": 60, "monthly_income": 250000,
        "monthly_expenses": 120000, "retirement_monthly_expenses": 90000,
        "life_expectancy": 85, "dependants": 0,
        "spouse_age": 36, "spouse_retirement_age": 58,
        "spouse_monthly_income": 120000, "spouse_income_growth_pct": 6,
        "spouse_income_in_retirement": True, "spouse_income_inflation_adjusted": True,
        "spouse_income_duration_years": 20,
        "children": [
            {"name": "Aarav", "age": 10, "dependent": True,
             "education_cost": 2500000, "foreign_studies_cost": 4000000,
             "foreign_travel_cost": 500000, "marriage_cost": 2000000},
            {"name": "Diya", "age": 22, "dependent": False,
             "education_cost": 0, "foreign_studies_cost": 0,
             "foreign_travel_cost": 300000, "marriage_cost": 1500000},
        ],
        "inflation_pct": 5, "pre_retirement_return_pct": 10, "post_retirement_return_pct": 7,
    }
    saved = client.put("/api/retirement/profile", headers=headers, json=payload)
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["profile"]["spouse_age"] == 36
    assert body["profile"]["spouse_retirement_age"] == 58
    assert body["profile"]["number_of_children"] == 2
    assert body["profile"]["dependent_children"] == 1
    assert len(body["profile"]["children"]) == 2

    pension = client.post(
        "/api/retirement/pensions", headers=headers,
        json={
            "owner": "spouse", "scheme_type": "nps", "name": "Spouse NPS",
            "current_balance": 500000, "monthly_contribution": 4000,
            "expected_monthly_pension": 15000, "pension_type": "variable",
        },
    )
    assert pension.status_code == 201, pension.text
    assert pension.json()["pension"]["owner"] == "spouse"

    plan_response = client.get("/api/retirement", headers=headers)
    assert plan_response.status_code == 200, plan_response.text
    plan = plan_response.json()
    assert plan["plan"]["inputs"]["spouse_age"] == 36
    assert plan["plan"]["inputs"]["spouse_years_to_retirement"] == 22
    assert plan["plan"]["inputs"]["children_count"] == 2
    assert plan["plan"]["inputs"]["dependent_children_count"] == 1
    assert plan["module_inputs"]["spouse_pension_schemes"] == 1
    assert plan["module_inputs"]["spouse_pension_balance"] == 500000
    assert plan["module_inputs"]["spouse_pension_income"] == 15000
    children_plan = plan["plan"]["children_plan"]
    assert children_plan["count"] == 2
    assert children_plan["dependent_count"] == 1
    assert children_plan["total_goal_amount_today"] == 10800000
    assert children_plan["total_future_cost"] > children_plan["total_goal_amount_today"]
    assert children_plan["total_monthly_investment_required"] > 0
    assert children_plan["immediate_cost_due_now"] > 0
    assert len(children_plan["children"]) == 2

    invalid = client.put(
        "/api/retirement/profile", headers=headers,
        json={**payload, "spouse_age": 60, "spouse_retirement_age": 58},
    )
    assert invalid.status_code == 400
