from __future__ import annotations

import uuid

from app.services import agentic_rag

from .conftest import register


def test_mcp_jsonrpc_lists_and_calls_user_scoped_tools(client):
    headers, _ = register(client, f"mcp-{uuid.uuid4().hex[:8]}@example.com")

    info = client.get("/api/mcp", headers=headers)
    assert info.status_code == 200, info.text
    info_body = info.json()
    assert info_body["name"] == "investwise-mcp"
    assert info_body["tools_count"] >= 19
    assert info_body["capabilities"]["tools"]["listChanged"] is False

    initialize = client.post(
        "/api/mcp", headers=headers,
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
    )
    assert initialize.status_code == 200, initialize.text
    init_body = initialize.json()
    assert init_body["jsonrpc"] == "2.0"
    assert init_body["id"] == 1
    assert init_body["result"]["serverInfo"]["name"] == "investwise-mcp"
    assert init_body["result"]["capabilities"]["tools"]["listChanged"] is False

    notification = client.post(
        "/api/mcp", headers=headers,
        json={"jsonrpc": "2.0", "method": "notifications/initialized"},
    )
    assert notification.status_code == 202

    listed = client.post(
        "/api/mcp", headers=headers,
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    )
    assert listed.status_code == 200, listed.text
    tools = listed.json()["result"]["tools"]
    names = {tool["name"] for tool in tools}
    assert {
        "get_investor_profile", "get_portfolio_holdings", "retrieve_annual_report",
        "get_mutual_fund_summary", "get_financial_health_summary",
        "get_retirement_projection", "get_insurance_coverage",
        "get_other_assets_summary", "get_property_summary", "get_loan_summary",
        "get_current_gold_rate", "market_indices",
    } <= names
    price_tool = next(tool for tool in tools if tool["name"] == "get_current_stock_price")
    assert price_tool["inputSchema"]["required"] == ["symbol"]

    called = client.post(
        "/api/mcp", headers=headers,
        json={
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "get_investor_profile", "arguments": {}},
        },
    )
    assert called.status_code == 200, called.text
    result = called.json()["result"]
    assert result["isError"] is False
    assert result["content"][0]["type"] == "text"
    assert result["structuredContent"]["has_profile"] is False

    invalid_args = client.post(
        "/api/mcp", headers=headers,
        json={
            "jsonrpc": "2.0", "id": 4, "method": "tools/call",
            "params": {"name": "get_current_stock_price", "arguments": {}},
        },
    )
    assert invalid_args.status_code == 200
    assert invalid_args.json()["error"]["code"] == -32602

    loans = client.post(
        "/api/mcp", headers=headers,
        json={
            "jsonrpc": "2.0", "id": 5, "method": "tools/call",
            "params": {"name": "get_loan_summary", "arguments": {}},
        },
    )
    assert loans.status_code == 200, loans.text
    assert loans.json()["result"]["structuredContent"]["count"] == 0

    unauthorized = client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert unauthorized.status_code == 401


def test_advisory_routes_specialists_and_new_domain_tools(client):
    headers, _ = register(client, f"team-{uuid.uuid4().hex[:8]}@example.com")
    response = client.post(
        "/api/chat", headers=headers,
        json={"message": "What is my retirement projection and insurance coverage?"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert "get_retirement_projection" in body["tools_used"]
    assert "get_insurance_coverage" in body["tools_used"]
    assert "RetirementPlannerAgent" in body["specialists"]
    assert "InsuranceSpecialistAgent" in body["specialists"]
    assert "Retirement snapshot" in body["answer"]
    assert "Insurance coverage snapshot" in body["answer"]


def test_hybrid_rag_fusion_reranks_vector_and_keyword_passages():
    semantic = [
        {
            "report_id": "r1", "page": 1, "chunk_index": 0,
            "text": "Auditor report discusses internal controls and audit fees.",
            "score": 0.8, "is_latest": False, "citation": "TEST FY2024 annual report, page 1",
        },
    ]
    keyword = [
        {
            "report_id": "r1", "page": 1, "chunk_index": 0,
            "text": "Auditor report discusses internal controls and audit fees.",
            "score": 5.0, "is_latest": False, "citation": "TEST FY2024 annual report, page 1",
        },
        {
            "report_id": "r1", "page": 2, "chunk_index": 1,
            "text": "Revenue from operations and profit after tax improved strongly.",
            "score": 2.0, "is_latest": True, "citation": "TEST FY2025 annual report, page 2",
        },
    ]
    fused = agentic_rag._fuse_and_rerank_passages(
        "auditor internal controls revenue profit", semantic, keyword, 2
    )
    assert len(fused) == 2
    assert fused[0]["report_id"] == "r1"
    auditor = next(item for item in fused if item["page"] == 1)
    assert set(auditor["retrieval_sources"]) == {"vector", "keyword"}
    assert auditor["vector_score"] == 1.0
    assert auditor["keyword_score"] == 1.0
    assert auditor["lexical_coverage"] == 0.6
    assert all("hybrid_score" in item and "score" in item for item in fused)
