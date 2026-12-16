from __future__ import annotations

import json
import uuid

from app.services import agentic_rag, reports

from .pdf_utils import make_text_pdf


def _upload(client, headers, symbol: str, financial_year: str, text: str):
    response = client.post(
        f"/api/reports/{symbol}/upload",
        headers=headers,
        files={"file": (f"{symbol}-{financial_year}.pdf", make_text_pdf(text), "application/pdf")},
        data={"financial_year": financial_year, "exchange": "NSE"},
    )
    assert response.status_code == 201, response.text
    return response.json()["report"]


def test_fy_sort_key_orders_reporting_years():
    assert agentic_rag.fy_sort_key("FY2025") > agentic_rag.fy_sort_key("FY2024")
    assert agentic_rag.fy_sort_key("FY2024-25") == 2024
    assert agentic_rag.fy_sort_key(None) == 0


def test_manifest_parser_normalises_and_sorts(tmp_path):
    manifest = {
        "version": 1,
        "symbols": {
            "abc": {
                "company": "ABC Limited",
                "exchange": "bse",
                "reports": [
                    {"financial_year": "FY2023", "source_url": "https://example.com/ar-fy2023.pdf"},
                    {"financial_year": "FY2025", "source_url": "https://example.com/ar-fy2025.pdf"},
                    {"financial_year": "2024", "source_url": "https://example.com/bad.pdf"},
                    {"financial_year": "FY2024", "source_url": ""},
                ],
            }
        },
    }
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    parsed = reports.load_manifest(path)
    entry = parsed["symbols"]["ABC"]
    assert entry["exchange"] == "BSE"
    assert [item["financial_year"] for item in entry["reports"]] == ["FY2025", "FY2023"]


def test_manifest_and_reindex_endpoints(client, demo_headers):
    manifest = client.get("/api/reports/manifest", headers=demo_headers)
    assert manifest.status_code == 200, manifest.text
    assert "symbols" in manifest.json()

    status = client.get("/api/reports/manifest/NOSUCHSYMBOL", headers=demo_headers)
    assert status.status_code == 200, status.text
    assert status.json()["count"] == 0

    sync = client.post("/api/reports/NOSUCHSYMBOL/sync", headers=demo_headers)
    assert sync.status_code in {400, 403}, sync.text

    reindex = client.post("/api/reports/NOSUCHSYMBOL/reindex", headers=demo_headers)
    assert reindex.status_code == 200, reindex.text
    assert reindex.json()["reports"] == 0


def test_agentic_ask_is_grounded_with_latest_year_priority(client, demo_headers):
    symbol = f"AGT{uuid.uuid4().hex[:6].upper()}"
    older = _upload(
        client, demo_headers, symbol, "FY2024",
        "Risk factors increased and revenue from operations declined. Auditor noted legacy controls.",
    )
    latest = _upload(
        client, demo_headers, symbol, "FY2025",
        "Auditor report key audit matters confirm strong internal controls. "
        "Revenue from operations increased and profit after tax improved.",
    )

    response = client.get(
        f"/api/reports/ask?q=auditor%20internal%20controls%20revenue&symbol={symbol}",
        headers=demo_headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["answer"]
    assert body["citations"]
    assert body["agent"]["latest_by_symbol"][symbol] == "FY2025"
    assert body["agent"]["queries"]
    assert body["backend"] in {"chromadb", "keyword_fallback"}
    assert body["llm"]["used"] is False
    assert any(citation["financial_year"] == "FY2025" for citation in body["citations"])

    client.delete(f"/api/reports/{older['id']}", headers=demo_headers)
    client.delete(f"/api/reports/{latest['id']}", headers=demo_headers)


def test_report_metadata_has_version_and_company(client, demo_headers):
    symbol = f"META{uuid.uuid4().hex[:6].upper()}"
    report = _upload(client, demo_headers, symbol, "FY2025", "Audited financial statements and risk disclosures.")
    metadata = report["metadata"]
    assert metadata["company_name"]
    assert metadata["version"] == 1
    assert metadata["document_hash"] == metadata["sha256"]
    assert metadata["extraction_status"] == "extracted"
    assert metadata["pages"] >= 1
    client.delete(f"/api/reports/{report['id']}", headers=demo_headers)


def test_sync_reuses_cached_report_without_downloading(client, demo_headers):
    symbol = f"SYNC{uuid.uuid4().hex[:6].upper()}"
    report = _upload(client, demo_headers, symbol, "FY2025", "Annual report content for cache reuse.")
    # Automatic downloads are disabled in the test environment, so a successful
    # cached response proves the downloader was never invoked.
    response = client.post(
        f"/api/reports/{symbol}/sync",
        headers=demo_headers,
        json={
            "reports": [
                {"financial_year": "FY2025", "source_url": "https://example.com/ar-fy2025.pdf"}
            ]
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["cached"] == 1
    assert body["downloaded"] == 0
    assert body["results"][0]["status"] == "cached"
    client.delete(f"/api/reports/{report['id']}", headers=demo_headers)
