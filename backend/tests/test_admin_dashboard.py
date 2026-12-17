from __future__ import annotations

import uuid

from .conftest import register


def test_admin_dashboard_returns_evaluation_and_observability_metrics(client):
    headers, _ = register(client, f"admin-view-{uuid.uuid4().hex[:8]}@example.com")
    assert client.get("/api/admin/dashboard").status_code == 401
    response = client.get("/api/admin/dashboard", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["observability"]["provider"] == "LangSmith"
    assert body["observability"]["trace_spans"]
    assert body["evaluation"]["framework"]
    assert body["golden_dataset"]["total_cases_with_hallucination_checks"] == 31
    assert body["golden_dataset"]["total_assertions"] == 62
    metrics = body["metrics"]
    assert metrics["golden_cases"] == 31
    assert metrics["golden_assertions"] == 62
    assert metrics["passed_assertions"] == 62
    assert metrics["failed_assertions"] == 0
    assert metrics["accuracy_pct"] == 100.0
    assert metrics["success_rate_pct"] == 100.0
    assert metrics["avg_latency_ms"] is not None
    assert len(body["golden_dataset"]["categories"]) >= 10
