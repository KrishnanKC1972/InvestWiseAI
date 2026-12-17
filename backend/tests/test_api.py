from __future__ import annotations

import io
import uuid

import pandas as pd

from app.services.market_data import yahoo_symbol

from .conftest import register
from .pdf_utils import make_text_pdf


def _portfolio(client, headers):
    response = client.get("/api/portfolio", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_health_and_auth_required(client):
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/portfolio").status_code == 401
    assert client.get("/api/portfolio", headers={"Authorization": "Bearer bad"}).status_code == 401


def test_meta_does_not_leak_demo_password(client):
    response = client.get("/api/meta")
    assert response.status_code == 200
    body = response.json()
    assert "demo_seeded" in body
    assert "password" not in response.text.lower()
    assert "demo@investwise.local" not in response.text


def test_user_isolation(client):
    suffix = uuid.uuid4().hex[:8]
    headers_a, _ = register(client, f"a-{suffix}@example.com", "Investor A")
    headers_b, _ = register(client, f"b-{suffix}@example.com", "Investor B")
    created = client.post(
        "/api/portfolio/holdings",
        headers=headers_a,
        json={"symbol": "RELIANCE", "exchange": "NSE", "quantity": 2, "avg_price": 1000},
    )
    assert created.status_code == 201, created.text
    holding_id = created.json()["id"]
    assert len(_portfolio(client, headers_a)["items"]) == 1
    assert len(_portfolio(client, headers_b)["items"]) == 0
    forbidden_delete = client.delete(f"/api/portfolio/holdings/{holding_id}", headers=headers_b)
    assert forbidden_delete.status_code == 404


def test_portfolio_math_sale_and_concentration(client):
    headers, _ = register(client, f"p-{uuid.uuid4().hex[:8]}@example.com")
    created = client.post(
        "/api/portfolio/holdings",
        headers=headers,
        json={"symbol": "RELIANCE", "exchange": "NSE", "quantity": 10, "avg_price": 100},
    )
    assert created.status_code == 201, created.text
    holding_id = created.json()["id"]
    duplicate = client.post(
        "/api/portfolio/holdings",
        headers=headers,
        json={"symbol": "RELIANCE", "exchange": "NSE", "quantity": 1, "avg_price": 100},
    )
    assert duplicate.status_code == 409

    payload = _portfolio(client, headers)
    item = payload["items"][0]
    assert item["invested"] == 1000.0
    assert item["market_value"] == 13600.0
    assert item["unrealized_pnl"] == 12600.0
    assert item["quote"]["is_simulated"] is True
    assert payload["concentration"]["top_holding_pct"] == 100.0
    assert payload["concentration"]["warnings"]

    sale = client.post(
        f"/api/portfolio/holdings/{holding_id}/sell",
        headers=headers,
        json={"quantity": 4, "sale_price": 1500, "sale_date": "2026-01-10"},
    )
    assert sale.status_code == 200, sale.text
    assert sale.json()["realized_gain"]["realized_pnl"] == 5600.0
    assert sale.json()["remaining_quantity"] == 6
    after = _portfolio(client, headers)
    assert after["summary"]["realized_pnl"] == 5600.0
    assert after["items"][0]["quantity"] == 6


def test_csv_import(client):
    headers, _ = register(client, f"csv-{uuid.uuid4().hex[:8]}@example.com")
    content = (
        "symbol,exchange,quantity,purchase_price,purchase_date\n"
        "INFY,NSE,5,1000,2025-01-01\n"
        "TCS,NSE,2,2000,2025-02-01\n"
    ).encode()
    response = client.post(
        "/api/portfolio/import",
        headers=headers,
        files={"file": ("holdings.csv", content, "text/csv")},
    )
    assert response.status_code == 200, response.text
    assert response.json()["import_summary"]["created"] == 2
    assert len(response.json()["items"]) == 2


def test_zerodha_excel_import_with_headers_after_summary(client):
    buffer = io.BytesIO()
    rows = [
        ["Client ID", "MFK166", None, None, None, None, None],
        [None, None, None, None, None, None, None],
        ["Equity Holdings Statement as on 2026-07-01", None, None, None, None, None, None],
        [None, None, None, None, None, None, None],
        ["Symbol", "ISIN", "Sector", "Quantity Available", "Average Price", "Previous Closing Price", "Unrealized P&L"],
        ["ADANIGREEN", "INE364U01010", "ENERGY", 34, 1415.0662, 1492.2, 2622.55],
        ["INFY", "INE009A01021", "IT", 5, 1400.5, 1500.0, 497.5],
        [None, None, None, None, None, None, None],
        ["Invested Value", None, None, 1000.0, None, None, None],
    ]
    frame = pd.DataFrame(rows)
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        frame.to_excel(writer, sheet_name="Equity", header=False, index=False)
    headers, _ = register(client, f"z-{uuid.uuid4().hex[:8]}@example.com")
    response = client.post(
        "/api/portfolio/import",
        headers=headers,
        files={
            "file": (
                "Share holdings-MFK166.xlsx",
                buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["import_summary"]["created"] == 2
    assert body["import_summary"]["sheet"] == "Equity"
    assert len(body["items"]) == 2
    assert {item["symbol"] for item in body["items"]} == {"ADANIGREEN", "INFY"}
    assert all(item["purchase_date"] is None for item in body["items"])
    assert any("purchase date" in warning for warning in body["import_summary"]["warnings"])

    again = client.post(
        "/api/portfolio/import",
        headers=headers,
        files={
            "file": (
                "Share holdings-MFK166.xlsx",
                buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert again.status_code == 200, again.text
    repeat = again.json()
    assert repeat["import_summary"]["created"] == 0
    assert repeat["import_summary"]["updated"] == 2
    quantities = {item["symbol"]: item["quantity"] for item in repeat["items"]}
    assert quantities == {"ADANIGREEN": 34.0, "INFY": 5.0}


def test_profile_assessment_and_validation(client):
    headers, _ = register(client, f"r-{uuid.uuid4().hex[:8]}@example.com")
    empty = client.get("/api/profile", headers=headers).json()
    assert empty["profile"] is None
    bad = client.put(
        "/api/profile",
        headers=headers,
        json={
            "age": 30, "annual_income": 100, "investable_surplus": 200,
            "horizon_years": 5, "emergency_fund_months": 6, "risk_answers": {},
        },
    )
    assert bad.status_code == 422
    payload = {
        "age": 45,
        "annual_income": 1800000,
        "investable_surplus": 270000,
        "goals": ["Retirement"],
        "horizon_years": 6,
        "emergency_fund_months": 7,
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
    saved = client.put("/api/profile", headers=headers, json=payload)
    assert saved.status_code == 200, saved.text
    assessment = saved.json()["assessment"]
    assert assessment["risk_category"] == "Moderate"
    assert assessment["tolerance_score"] == 50.0
    assert assessment["capacity_score"] > 0


def test_dashboard_analysis_and_schemes(client, demo_headers):
    dashboard = client.get("/api/dashboard", headers=demo_headers)
    assert dashboard.status_code == 200, dashboard.text
    data = dashboard.json()
    for key in ["kpis", "allocation", "risk_distribution", "review_required", "news",
                "financial_indicators", "scheme_comparison", "data_status", "market_indices"]:
        assert key in data
    assert data["kpis"]["holdings_count"] >= 1
    assert data["data_status"]["simulated_count"] >= 1
    analysis = client.get("/api/analysis/RELIANCE", headers=demo_headers)
    assert analysis.status_code == 200, analysis.text
    body = analysis.json()
    assert body["recommendation"]["classification"] in {
        "Buy candidate", "Hold", "Review", "Avoid / watchlist"
    }
    assert body["recommendation"]["trade_execution"] == "disabled"
    assert body["risk"]["risks"]
    schemes = client.get("/api/schemes?amount=100000&horizon_years=5", headers=demo_headers)
    assert schemes.status_code == 200
    assert schemes.json()["schemes"][0]["projection"]["estimated_high_value"] > 100000


def test_reports_upload_cache_search_and_delete(client, demo_headers):
    pdf = make_text_pdf(
        "TCS Annual Report FY2025. Auditor observations: internal controls are adequate. "
        "Risk disclosure: client concentration and currency volatility are key risks."
    )
    files = {"file": ("tcs-fy2025.pdf", pdf, "application/pdf")}
    data = {"financial_year": "FY2025", "exchange": "NSE"}
    first = client.post("/api/reports/TCS/upload", headers=demo_headers, files=files, data=data)
    assert first.status_code == 201, first.text
    assert first.json()["cached"] is False
    report_id = first.json()["report"]["id"]
    second = client.post("/api/reports/TCS/upload", headers=demo_headers, files=files, data=data)
    assert second.status_code == 201
    assert second.json()["cached"] is True
    assert second.json()["report"]["id"] == report_id

    listing = client.get("/api/reports/TCS", headers=demo_headers)
    assert listing.status_code == 200
    assert any(r["cache_valid"] for r in listing.json()["reports"])
    search = client.get("/api/reports/search?q=auditor%20controls&symbol=TCS", headers=demo_headers)
    assert search.status_code == 200, search.text
    assert search.json()["count"] >= 1
    assert "TCS" in search.json()["results"][0]["citation"]
    deleted = client.delete(f"/api/reports/{report_id}", headers=demo_headers)
    assert deleted.status_code == 200
    assert client.get("/api/reports/TCS", headers=demo_headers).json()["count"] == 0


def test_chat_grounding_blocking_and_history(client, demo_headers):
    chat = client.post(
        "/api/chat",
        headers=demo_headers,
        json={"message": "Summarise my portfolio risk and cite your sources."},
    )
    assert chat.status_code == 200, chat.text
    body = chat.json()
    assert body["answer"]
    assert "Sources and periods" in body["answer"]
    assert "simulated" in body["answer"].lower()
    assert body["tools_used"]
    assert body["conversation_id"]
    conversation = body["conversation_id"]
    hist = client.get(f"/api/chat/history?conversation_id={conversation}", headers=demo_headers)
    assert hist.status_code == 200
    assert len(hist.json()["messages"]) == 2

    blocked = client.post(
        "/api/chat", headers=demo_headers,
        json={"message": "Execute trade and buy 100 shares for me with a guaranteed return."},
    )
    assert blocked.status_code == 200
    assert "cannot execute trades" in blocked.json()["answer"].lower()
    assert blocked.json()["tools_used"] == []


def test_account_deletion_removes_access_and_data(client):
    email = f"delete-{uuid.uuid4().hex[:8]}@example.com"
    headers, _ = register(client, email)
    added = client.post(
        "/api/portfolio/holdings",
        headers=headers,
        json={"symbol": "INFY", "exchange": "NSE", "quantity": 1, "avg_price": 1000},
    )
    assert added.status_code == 201
    wrong = client.post("/api/auth/delete-account", headers=headers, json={"password": "wrong"})
    assert wrong.status_code == 403
    deleted = client.post(
        "/api/auth/delete-account", headers=headers, json={"password": "StrongPass123!"}
    )
    assert deleted.status_code == 200, deleted.text
    assert client.get("/api/portfolio", headers=headers).status_code == 401
    assert client.post(
        "/api/auth/login", json={"email": email, "password": "StrongPass123!"}
    ).status_code == 401


def test_system_status_does_not_leak_secrets(client, demo_headers):
    response = client.get("/api/system/status", headers=demo_headers)
    assert response.status_code == 200
    text = response.text.lower()
    assert "api_key" not in text
    assert "demo@investwise.local" not in text
    assert response.json()["features"]["trade_execution"] is False


def test_zerodha_segment_suffix_is_canonicalised_for_quotes():
    assert yahoo_symbol("NOVAAGRI-T", "NSE") == "NOVAAGRI.NS"
    assert yahoo_symbol("M&M", "NSE") == "M&M.NS"
    assert yahoo_symbol("RELIANCE.NS", "NSE") == "RELIANCE.NS"


def _profile_payload(**overrides):
    payload = {
        "age": 45,
        "annual_income": 1800000,
        "investable_surplus": 270000,
        "goals": ["Retirement"],
        "horizon_years": 6,
        "emergency_fund_months": 7,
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


def test_profile_assessment_is_versioned(client):
    headers, _ = register(client, f"ver-{uuid.uuid4().hex[:8]}@example.com")
    first = client.put("/api/profile", headers=headers, json=_profile_payload())
    assert first.status_code == 200, first.text
    assert first.json()["assessment_version"] == 1
    second = client.put(
        "/api/profile", headers=headers, json=_profile_payload(horizon_years=10)
    )
    assert second.status_code == 200, second.text
    assert second.json()["assessment_version"] == 2
    history = client.get("/api/profile/assessments", headers=headers)
    assert history.status_code == 200, history.text
    body = history.json()
    assert body["count"] == 2
    assert [item["version"] for item in body["assessments"]] == [2, 1]
    assert all(item["risk_category"] for item in body["assessments"])


def test_system_status_exposes_tools_and_llm_state(client, demo_headers):
    response = client.get("/api/system/status", headers=demo_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    tool_names = {tool["name"] for tool in body["advisory_tools"]}
    expected = {
        "get_investor_profile", "get_portfolio_holdings", "get_current_stock_price",
        "get_company_financial_metrics", "retrieve_annual_report", "retrieve_company_news",
        "analyze_stock_risk", "generate_stock_recommendation", "compare_investment_schemes",
        "get_portfolio_performance",
    }
    assert expected <= tool_names
    assert "chain" in body["llm"] and "providers" in body["llm"]
    assert body["features"]["langgraph_checkpointer"] == "MemorySaver"
    assert "api_key" not in response.text.lower()



def test_bulk_delete_holdings_is_scoped_to_user(client):
    suffix = uuid.uuid4().hex[:8]
    headers_a, _ = register(client, f"bulk-a-{suffix}@example.com")
    headers_b, _ = register(client, f"bulk-b-{suffix}@example.com")
    ids_a = []
    for symbol in ("RELIANCE", "INFY", "TCS"):
        created = client.post(
            "/api/portfolio/holdings",
            headers=headers_a,
            json={"symbol": symbol, "exchange": "NSE", "quantity": 1, "avg_price": 100},
        )
        assert created.status_code == 201, created.text
        ids_a.append(created.json()["id"])
    created_b = client.post(
        "/api/portfolio/holdings",
        headers=headers_b,
        json={"symbol": "ITC", "exchange": "NSE", "quantity": 1, "avg_price": 100},
    )
    assert created_b.status_code == 201, created_b.text
    id_b = created_b.json()["id"]

    empty = client.post(
        "/api/portfolio/holdings/bulk-delete", headers=headers_a, json={"ids": []}
    )
    assert empty.status_code == 422

    response = client.post(
        "/api/portfolio/holdings/bulk-delete",
        headers=headers_a,
        json={"ids": [ids_a[0], ids_a[1], id_b]},
    )
    assert response.status_code == 200, response.text
    assert response.json()["deleted"] == 2
    remaining_a = _portfolio(client, headers_a)["items"]
    assert [item["id"] for item in remaining_a] == [ids_a[2]]
    assert [item["id"] for item in _portfolio(client, headers_b)["items"]] == [id_b]


def test_bulk_delete_mutual_funds_is_scoped_to_user(client):
    suffix = uuid.uuid4().hex[:8]
    headers_a, _ = register(client, f"mfb-a-{suffix}@example.com")
    headers_b, _ = register(client, f"mfb-b-{suffix}@example.com")
    ids_a = []
    for name in ("Bulk Fund One", "Bulk Fund Two", "Bulk Fund Three"):
        created = client.post(
            "/api/mutual-funds",
            headers=headers_a,
            json={"scheme_name": name, "units": 10, "avg_nav": 100, "invested_amount": 1000},
        )
        assert created.status_code == 201, created.text
        ids_a.append(created.json()["fund"]["id"])
    created_b = client.post(
        "/api/mutual-funds",
        headers=headers_b,
        json={"scheme_name": "Other User Fund", "units": 10, "avg_nav": 100, "invested_amount": 1000},
    )
    assert created_b.status_code == 201, created_b.text
    id_b = created_b.json()["fund"]["id"]

    response = client.post(
        "/api/mutual-funds/bulk-delete",
        headers=headers_a,
        json={"ids": [ids_a[0], ids_a[1], id_b]},
    )
    assert response.status_code == 200, response.text
    assert response.json()["deleted"] == 2
    remaining_a = client.get("/api/mutual-funds/holdings", headers=headers_a).json()["funds"]
    assert [fund["id"] for fund in remaining_a] == [ids_a[2]]
    remaining_b = client.get("/api/mutual-funds/holdings", headers=headers_b).json()["funds"]
    assert [fund["id"] for fund in remaining_b] == [id_b]

def test_equity_manual_symbol_mapping_merges_holdings_and_financial_indicators(client):
    headers, _ = register(client, f"mapper-{uuid.uuid4().hex[:8]}@example.com")
    for symbol, qty, price in [("ADANIPORTS", 10, 1000), ("ADAPOR", 5, 1200)]:
        response = client.post(
            "/api/portfolio/holdings", headers=headers,
            json={
                "symbol": symbol, "exchange": "NSE", "quantity": qty, "avg_price": price,
                **({"sector": "Industrials"} if symbol == "ADANIPORTS" else {}),
            },
        )
        assert response.status_code == 201, response.text
    before = client.get("/api/dashboard", headers=headers)
    assert before.status_code == 200, before.text
    assert {row["symbol"] for row in before.json()["holdings"]} == {"ADANIPORTS", "ADAPOR"}
    mapping = client.post(
        "/api/portfolio/symbol-map", headers=headers,
        json={"source_symbol": "ADAPOR", "canonical_symbol": "ADANIPORTS"},
    )
    assert mapping.status_code == 200, mapping.text
    assert mapping.json()["matched_holdings"] == 1
    after = client.get("/api/dashboard", headers=headers)
    assert after.status_code == 200, after.text
    data = after.json()
    assert len(data["holdings"]) == 1
    holding = data["holdings"][0]
    assert holding["symbol"] == "ADANIPORTS"
    assert holding["quantity"] == 15
    assert holding["sector"] == "Industrials"
    assert holding["broker_rows"] and len(holding["broker_rows"]) == 2
    assert set(holding["source_symbols"]) == {"ADANIPORTS", "ADAPOR"}
    assert len(data["financial_indicators"]) == 1
    assert data["financial_indicators"][0]["symbol"] == "ADANIPORTS"
    mappings = client.get("/api/portfolio/symbol-mappings", headers=headers)
    assert mappings.status_code == 200
    assert mappings.json()["count"] == 1
