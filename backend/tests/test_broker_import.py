from __future__ import annotations

import io
import re
import uuid
from pathlib import Path

import pandas as pd
import pytest

from app.services import broker_portfolio
from app.services.broker_parsers import ICICIDirectParser, ZerodhaParser

from .conftest import register

PROJECT_ROOT = Path(__file__).resolve().parents[2]

ICICI_STOCK_HEADER = (
    "Stock Symbol\tCompany Name\tISIN Code\tQty\tAverage Cost Price\tCurrent Market Price\t"
    "% Change over prev close\tValue At Cost\tValue At Market Price\tRealized Profit / Loss\t"
    "Unrealized Profit/Loss\tUnrealized Profit/Loss %\n"
)


def _icici_stock(rows: list[list]) -> bytes:
    return (ICICI_STOCK_HEADER + "\n".join("\t".join(str(cell) for cell in row) for row in rows) + "\n").encode()


FIRST_STATEMENT_ROWS = [
    ["HDFBAN", "HDFC BANK LIMITED", "INE040A01034", 20, 737.04, 878.8, 0.43, 14740.8, 17576, 0, 2835.2, 19.23],
    ["INFY", "INFOSYS LIMITED", "INE009A01021", 10, 1400, 1600, 0, 14000, 16000, 0, 2000, 14.28],
    ["MANDEV", "WARDWIZARD INNOVATION AND MOBI", "INE945P01024", 100, 40, 2.5, 0, 4000, 250, 0, -3750, -93.75],
]


def _icici_mf_xlsx() -> bytes:
    frame = pd.DataFrame(
        [
            ["HDFC ASSET MANAGEMENT COMPANY LIMITED", "HDFC Flexicap Fund - Growth Option", "Equity", "Flexi Cap", 5,
             100, 100, 10000, "14-Dec-2026", 110, 11000, 0, 1000, 10.0, 12.5, "Gold"],
            ["SubTotal", None, None, None, None, None, None, 10000, None, None, 11000, None, 1000, None, None, None],
            ["Quant Money Managers Ltd", "Quant Multi Asset Allocation Fund Regular Plan - Growth", "Hybrid",
             "Multi Asset Allocation Fund", 4, 50, 200, 10000, "14-Dec-2026", 220, 11000, 0, 1000, 10.0, 8.0, None],
            ["Grand Total", None, None, None, None, None, None, 20000, None, None, 22000, None, 2000, None, None, None],
        ],
        columns=[
            "Fund", "Scheme", "Category", "Sub Category", "Rating", "Units Held", "Average Cost Price",
            "Value At Cost", "Last Recorded NAV On", "Last Recorded NAV", "Value at NAV",
            "Realized Profit/Loss", "Profit/ Loss", "Profit/ Loss %", "XIRR %", "Research Recommends",
        ],
    )
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        frame.to_excel(writer, sheet_name="excelTable", index=False)
    return buffer.getvalue()


def _zerodha_csv(rows: list[list]) -> bytes:
    header = "Symbol,ISIN,Sector,Quantity Available,Average Price,Previous Closing Price,Unrealized P&L,Unrealized P&L Pct.\n"
    return (header + "\n".join(",".join(str(cell) for cell in row) for row in rows) + "\n").encode()


def _zerodha_mf_csv(rows: list[list]) -> bytes:
    header = "Symbol,ISIN,Instrument Type,Quantity Available,Average Price,Previous Closing Price\n"
    return (header + "\n".join(",".join(str(cell) for cell in row) for row in rows) + "\n").encode()


def _preview(client, headers, content, filename, broker, investment_type, account, statement_date="2026-12-15"):
    return client.post(
        "/api/broker-imports/preview",
        headers=headers,
        data={
            "broker": broker, "investment_type": investment_type, "statement_date": statement_date,
            "broker_account_label": account,
        },
        files={"file": (filename, content, "application/octet-stream")},
    )


def _commit(client, headers, preview_body, *, account, statement_date="2026-12-15", close_missing=False, allow_duplicate=False):
    return client.post(
        "/api/broker-imports/commit",
        headers=headers,
        json={
            "broker": preview_body["broker"]["code"],
            "investment_type": preview_body["investment_type"],
            "broker_account_label": account,
            "statement_date": statement_date,
            "file_hash": preview_body["file_hash"],
            "filename": preview_body["filename"] if "filename" in preview_body else "statement",
            "detected_format": preview_body.get("detected_format"),
            "stock_drafts": preview_body.get("stock_drafts", []),
            "mf_drafts": preview_body.get("mf_drafts", []),
            "transaction_drafts": preview_body.get("transaction_drafts", []),
            "warnings": preview_body.get("warnings", []),
            "close_missing": close_missing,
            "allow_duplicate": allow_duplicate,
        },
    )


def test_icici_stock_format_and_validation():
    parser = ICICIDirectParser()
    result = parser.parse("ICICI Stock data.txt", _icici_stock(FIRST_STATEMENT_ROWS), "equity", "2026-12-15")
    assert result.errors == []
    assert len(result.stock_drafts) == 3
    assert all(draft["valid"] for draft in result.stock_drafts)
    hdfc = result.stock_drafts[0]
    assert hdfc["symbol"] == "HDFBAN"
    assert hdfc["company_name"] == "HDFC BANK LIMITED"
    assert hdfc["isin"] == "INE040A01034"
    assert hdfc["quantity"] == 20
    assert hdfc["avg_price"] == 737.04
    assert hdfc["statement_price"] == 878.8
    assert hdfc["statement_value"] == 17576
    assert hdfc["use_statement_valuation"] is True
    assert "HDFBAN" in hdfc["source_row_json"]

    # Selecting mutual funds for an equity file gives a meaningful warning, not silent import.
    wrong = parser.parse("ICICI Stock data.txt", _icici_stock(FIRST_STATEMENT_ROWS), "mutual_funds", "2026-12-15")
    assert wrong.stock_drafts == [] and wrong.mf_drafts == []
    assert any("equity holdings" in warning.lower() for warning in wrong.warnings)


def test_icici_mutual_fund_format_skips_totals():
    parser = ICICIDirectParser()
    result = parser.parse("ICICI Mutual Fund statement.xlsx", _icici_mf_xlsx(), "mutual_funds", "2026-12-15")
    assert result.errors == []
    assert len(result.mf_drafts) == 2
    hdfc = result.mf_drafts[0]
    assert hdfc["scheme_name"] == "HDFC Flexicap Fund - Growth Option"
    assert hdfc["amc"] == "HDFC ASSET MANAGEMENT COMPANY LIMITED"
    assert hdfc["category"] == "Flexi Cap"
    assert hdfc["units"] == 100
    assert hdfc["avg_nav"] == 100
    assert hdfc["current_nav"] == 110
    assert hdfc["invested_amount"] == 10000
    assert hdfc["current_value"] == 11000
    assert hdfc["reported_xirr"] == 12.5
    assert hdfc["statement_date"] == "2026-12-14"
    quant = result.mf_drafts[1]
    assert quant["category"] == "Hybrid"


def test_zerodha_equity_and_mutual_fund_sheets():
    buffer = io.BytesIO()
    equity = pd.DataFrame([["HDFCBANK", "INE040A01034", "Financial Services", 50, 1520, 1700, 9000, 11.84],
                           ["INFY", "INE009A01021", "Information Technology", 25, 1420, 1600, 4500, 12.68]],
                          columns=["Symbol", "ISIN", "Sector", "Quantity Available", "Average Price", "Previous Closing Price", "Unrealized P&L", "Unrealized P&L Pct."])
    funds = pd.DataFrame([["HDFC FLEXI CAP FUND - DIRECT PLAN", "INF179K01UT0", "Equity - Flexi Cap", 100, 2200, 2500]],
                         columns=["Symbol", "ISIN", "Instrument Type", "Quantity Available", "Average Price", "Previous Closing Price"])
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        equity.to_excel(writer, sheet_name="Equity", index=False)
        funds.to_excel(writer, sheet_name="Mutual Funds", index=False)
    result = ZerodhaParser().parse("zerodha.xlsx", buffer.getvalue(), "both", "2026-12-15")
    assert len(result.stock_drafts) == 2
    assert len(result.mf_drafts) == 1
    assert result.stock_drafts[0]["symbol"] == "HDFCBANK"
    assert result.mf_drafts[0]["scheme_name"] == "HDFC FLEXI CAP FUND - DIRECT PLAN"
    assert result.mf_drafts[0]["category"] == "Flexi Cap"


ICICI_STOCK_SAMPLES = [
    PROJECT_ROOT / "ICICI Stock data.txt",
    PROJECT_ROOT / "ICICI Stock Details.xlsx",
]


@pytest.mark.skipif(not any(path.exists() for path in ICICI_STOCK_SAMPLES), reason="Attached ICICI stock sample is not present")
def test_attached_icici_stock_sample_parses():
    sample = next(path for path in ICICI_STOCK_SAMPLES if path.exists())
    parser = ICICIDirectParser()
    result = parser.parse(sample.name, sample.read_bytes(), "equity", "2026-12-15")
    assert result.errors == []
    assert len(result.stock_drafts) == 31
    assert all(draft["valid"] for draft in result.stock_drafts)
    assert any(draft["symbol"] == "HDFBAN" and draft["isin"] == "INE040A01034" for draft in result.stock_drafts)
    # Excel sheet names can contain client/account numbers; they must be masked in labels/sources.
    assert all(not re.search(r"\d{8,}", sheet) for sheet in result.sheets)
    assert all(not re.search(r"\d{8,}", str(draft.get("source") or "")) for draft in result.stock_drafts)


@pytest.mark.skipif(not (PROJECT_ROOT / "ICICI Mutual Fund statement.xlsx").exists(), reason="Attached ICICI sample is not present")
def test_attached_icici_mutual_fund_sample_parses():
    parser = ICICIDirectParser()
    content = (PROJECT_ROOT / "ICICI Mutual Fund statement.xlsx").read_bytes()
    result = parser.parse("ICICI Mutual Fund statement.xlsx", content, "mutual_funds", "2026-12-15")
    assert result.errors == []
    assert len(result.mf_drafts) == 9
    assert all(draft["valid"] for draft in result.mf_drafts)
    assert all(draft["reported_xirr"] is not None for draft in result.mf_drafts)


def test_icici_import_duplicate_prevention_and_broker_consolidation(client):
    headers, _ = register(client, f"br-{uuid.uuid4().hex[:8]}@example.com")
    content = _icici_stock(FIRST_STATEMENT_ROWS)
    preview = _preview(client, headers, content, "icici.txt", "icici", "equity", "ICICI Primary")
    assert preview.status_code == 200, preview.text
    pv = preview.json()
    assert pv["summary"]["stock_records"] == 3
    assert pv["summary"]["new_holdings"] == 3
    assert pv["summary"]["invalid_records"] == 0
    commit = _commit(client, headers, pv, account="ICICI Primary")
    assert commit.status_code == 200, commit.text
    assert commit.json()["summary"]["new_holdings"] == 3

    again = _preview(client, headers, content, "icici.txt", "icici", "equity", "ICICI Primary")
    assert again.status_code == 200
    assert again.json()["duplicate_statement"] is True
    blocked = _commit(client, headers, again.json(), account="ICICI Primary")
    assert blocked.status_code == 409

    # Same stocks through a second broker must remain separate broker rows.
    zerodha = _zerodha_csv([
        ["HDFCBANK", "INE040A01034", "Financial Services", 50, 1520, 1700, 9000, 11.84],
        ["INFY", "INE009A01021", "Information Technology", 25, 1420, 1600, 4500, 12.68],
    ])
    pv2 = _preview(client, headers, zerodha, "zerodha.csv", "zerodha", "equity", "Zerodha Primary").json()
    assert pv2["summary"]["new_holdings"] == 2
    assert _commit(client, headers, pv2, account="Zerodha Primary").status_code == 200

    portfolio = client.get("/api/broker-portfolio", headers=headers)
    assert portfolio.status_code == 200, portfolio.text
    body = portfolio.json()
    assert body["summary"]["stock_holding_rows"] == 5
    assert body["summary"]["consolidated_stock_count"] == 3
    assert {row["broker"] for row in body["brokerwise_stocks"]} == {"ICICI Direct", "Zerodha"}
    hdfc_rows = [row for row in body["brokerwise_stocks"] if row.get("isin") == "INE040A01034"]
    assert len(hdfc_rows) == 2
    assert {row["broker"] for row in hdfc_rows} == {"ICICI Direct", "Zerodha"}
    hdfc_group = next(group for group in body["consolidated_stocks"] if group["isin"] == "INE040A01034")
    assert hdfc_group["broker_count"] == 2
    assert hdfc_group["quantity"] == 70
    assert hdfc_group["symbol"] == "HDFCBANK"  # prefers the standard exchange symbol over ICICI's short code
    expected_avg = round((20 * 737.04 + 50 * 1520) / 70, 4)
    assert hdfc_group["weighted_avg_price"] == expected_avg
    assert body["summary"]["broker_count"] >= 2
    assert body["import_history"][0]["broker_code"] == "zerodha"


def test_reconciliation_missing_holdings_require_confirmation(client):
    headers, _ = register(client, f"recon-{uuid.uuid4().hex[:8]}@example.com")
    pv1 = _preview(client, headers, _icici_stock(FIRST_STATEMENT_ROWS), "s1.txt", "icici", "equity", "ICICI Primary").json()
    assert _commit(client, headers, pv1, account="ICICI Primary").status_code == 200

    # Second statement: HDFC quantity increased; INFY and MANDEV absent (not treated as sales).
    second_rows = [["HDFBAN", "HDFC BANK LIMITED", "INE040A01034", 30, 750, 900, 0, 22500, 27000, 0, 4500, 20.0]]
    pv2 = _preview(client, headers, _icici_stock(second_rows), "s2.txt", "icici", "equity", "ICICI Primary", "2026-12-20").json()
    assert pv2["summary"]["existing_holdings"] == 1
    assert pv2["summary"]["missing_from_statement"] == 2
    assert pv2["duplicate_statement"] is False
    assert any("missing" in str(item.get("status", "")) or item.get("symbol") == "INFY" for item in pv2["missing_from_statement"])
    result2 = _commit(client, headers, pv2, account="ICICI Primary", statement_date="2026-12-20", close_missing=False)
    assert result2.status_code == 200, result2.text
    summary2 = result2.json()["summary"]
    assert summary2["existing_holdings"] == 1
    assert summary2["increased"] == 1
    assert summary2["closed_positions"] == 0
    assert summary2["missing_from_statement"] == 2
    holdings = client.get("/api/portfolio", headers=headers).json()["items"]
    # ICICI HDFC updated to 30; INFY and MANDEV kept because closure was not confirmed.
    icici_rows = [row for row in holdings if row["broker"] == "ICICI Direct"]
    assert len(icici_rows) == 3
    assert next(row for row in icici_rows if row["symbol"] == "HDFBAN")["quantity"] == 30

    # Third statement with close_missing=True (user confirms a complete snapshot).
    third_rows = [["HDFBAN", "HDFC BANK LIMITED", "INE040A01034", 31, 750, 910, 0, 23250, 28210, 0, 4960, 20.13]]
    pv3 = _preview(client, headers, _icici_stock(third_rows), "s3.txt", "icici", "equity", "ICICI Primary", "2027-01-05").json()
    result3 = _commit(client, headers, pv3, account="ICICI Primary", statement_date="2027-01-05", close_missing=True)
    assert result3.status_code == 200, result3.text
    summary3 = result3.json()["summary"]
    assert summary3["closed_positions"] == 2
    assert summary3["missing_from_statement"] == 0
    holdings3 = client.get("/api/portfolio", headers=headers).json()["items"]
    assert [row["symbol"] for row in holdings3 if row["broker"] == "ICICI Direct"] == ["HDFBAN"]
    transactions = client.get("/api/broker-imports/transactions", headers=headers).json()
    assert transactions["count"] == 2
    assert all(tx["transaction_type"] == "closed_in_snapshot" for tx in transactions["transactions"])


def test_mutual_funds_from_two_platforms_are_separate_and_consolidated(client, monkeypatch):
    # Keep the test deterministic: MFAPI enrichment itself is covered by test_mf_upload.py.
    monkeypatch.setattr(
        broker_portfolio.mutual_funds, "enrich_drafts", lambda drafts: (drafts, [])
    )
    headers, _ = register(client, f"mfbr-{uuid.uuid4().hex[:8]}@example.com")
    icici = _preview(client, headers, _icici_mf_xlsx(), "icici_mf.xlsx", "icici", "mutual_funds", "ICICI MF")
    assert icici.status_code == 200, icici.text
    pv = icici.json()
    assert pv["summary"]["mf_records"] == 2
    assert pv["summary"]["new_holdings"] == 2
    assert _commit(client, headers, pv, account="ICICI MF").status_code == 200

    zerodha = _preview(
        client, headers,
        _zerodha_mf_csv([["HDFC FLEXI CAP FUND - DIRECT PLAN", "INF179K01UT0", "Equity - Flexi Cap", 100, 200, 240]]),
        "zerodha_mf.csv", "zerodha", "mutual_funds", "Zerodha MF",
    )
    assert zerodha.status_code == 200, zerodha.text
    pv2 = zerodha.json()
    assert pv2["summary"]["mf_records"] == 1
    assert _commit(client, headers, pv2, account="Zerodha MF").status_code == 200

    body = client.get("/api/broker-portfolio", headers=headers).json()
    mf = body["mutual_funds"]
    assert mf["count"] == 3
    assert {fund["broker"] for fund in mf["funds"]} == {"ICICI Direct", "Zerodha"}
    unique = mf["consolidated_funds"]
    assert len(unique) == 2
    hdfc_unique = next(item for item in unique if "hdfc" in item["scheme_name"].lower())
    assert hdfc_unique["broker_count"] == 2
    assert len(hdfc_unique["fund_ids"]) == 2
    assert hdfc_unique["units"] == 200
    assert hdfc_unique["invested_amount"] == 30000
    assert hdfc_unique["current_value"] == 35000
    rec_schemes = [rec["scheme_name"].lower() for rec in mf["recommendations"]]
    assert len(rec_schemes) == len(set(rec_schemes))
    groups = mf["consolidated_by_scheme"]
    hdfc = next(group for group in groups if "hdfc" in group["scheme_label"].lower())
    assert hdfc["broker_count"] == 2
    assert hdfc["holding_count"] == 2
    assert hdfc["units"] == 200
    assert hdfc["invested_amount"] == 30000
    assert hdfc["current_value"] == 35000
    assert {row["broker"] for row in hdfc["brokers"]} == {"ICICI Direct", "Zerodha"}
    assert mf["allocation"]["by_broker"]


def test_import_validation_errors_and_original_file_preserved(client):
    headers, _ = register(client, f"val-{uuid.uuid4().hex[:8]}@example.com")
    content = _icici_stock([
        ["GOOD", "GOOD COMPANY", "INE000000001", 10, 100, 120, 0, 1000, 1200, 0, 200, 20],
        ["BADQTY", "BAD QUANTITY CO", "INE000000002", 0, 100, 120, 0, 0, 0, 0, 0, 0],
    ])
    unsupported = client.post(
        "/api/broker-imports/preview", headers=headers,
        data={"broker": "icici", "investment_type": "equity"},
        files={"file": ("statement.exe", content, "application/octet-stream")},
    )
    assert unsupported.status_code == 400
    empty = _preview(client, headers, b"", "empty.txt", "icici", "equity", "ICICI Validation")
    assert empty.status_code == 400
    invalid_date = client.post(
        "/api/broker-imports/preview", headers=headers,
        data={"broker": "icici", "investment_type": "equity", "statement_date": "not-a-date"},
        files={"file": ("s.txt", content, "text/plain")},
    )
    assert invalid_date.status_code == 400

    preview = _preview(client, headers, content, "s.txt", "icici", "equity", "ICICI Validation")
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["summary"]["invalid_records"] == 1
    bad = next(draft for draft in body["stock_drafts"] if draft["symbol"] == "BADQTY")
    assert bad["valid"] is False
    assert any("Quantity" in error for error in bad["validation_errors"])
    commit = _commit(client, headers, body, account="ICICI Validation")
    assert commit.status_code == 200, commit.text
    result = commit.json()
    assert result["summary"]["new_holdings"] == 1
    assert result["summary"]["skipped_invalid"] == 1
    holdings = client.get("/api/portfolio", headers=headers).json()["items"]
    assert [row["symbol"] for row in holdings] == ["GOOD"]

    # The original uploaded statement is preserved privately; API responses expose only a flag, not a path.
    import_id = result["import_id"]
    history = client.get("/api/broker-imports/history", headers=headers).json()["imports"]
    record = next(item for item in history if item["id"] == import_id)
    assert record["has_original_file"] is True
    assert "stored_path" not in record
    detail = client.get(f"/api/broker-imports/{import_id}", headers=headers).json()
    assert detail["has_original_file"] is True
    assert "stored_path" not in detail
    original = client.get(f"/api/broker-imports/{import_id}/original", headers=headers)
    assert original.status_code == 200
    assert original.content == content

    other, _ = register(client, f"val2-{uuid.uuid4().hex[:8]}@example.com")
    assert client.get(f"/api/broker-imports/{import_id}/original", headers=other).status_code == 404
    assert client.get("/api/broker-imports/history", headers=other).json()["imports"] == []


def test_broker_portfolio_isolation(client):
    headers, _ = register(client, f"briso-{uuid.uuid4().hex[:8]}@example.com")
    pv = _preview(client, headers, _icici_stock(FIRST_STATEMENT_ROWS), "s.txt", "icici", "equity", "ICICI Primary").json()
    assert _commit(client, headers, pv, account="ICICI Primary").status_code == 200
    import_id = client.get("/api/broker-imports/history", headers=headers).json()["imports"][0]["id"]

    other, _ = register(client, f"briso2-{uuid.uuid4().hex[:8]}@example.com")
    other_portfolio = client.get("/api/broker-portfolio", headers=other).json()
    assert other_portfolio["summary"]["stock_holding_rows"] == 0
    assert other_portfolio["import_history"] == []
    assert client.get(f"/api/broker-imports/{import_id}", headers=other).status_code == 404


def test_statement_can_be_reimported_after_holdings_are_deleted(client):
    headers, _ = register(client, f"br-reimport-{uuid.uuid4().hex[:8]}@example.com")
    content = _icici_stock(FIRST_STATEMENT_ROWS)
    pv = _preview(client, headers, content, "icici.txt", "icici", "equity", "ICICI Primary").json()
    assert pv["duplicate_statement"] is False
    first = _commit(client, headers, pv, account="ICICI Primary")
    assert first.status_code == 200, first.text

    duplicate = _preview(client, headers, content, "icici.txt", "icici", "equity", "ICICI Primary").json()
    assert duplicate["duplicate_statement"] is True
    assert _commit(client, headers, duplicate, account="ICICI Primary").status_code == 409
    override = _commit(client, headers, duplicate, account="ICICI Primary", allow_duplicate=True)
    assert override.status_code == 200, override.text

    portfolio = client.get("/api/portfolio", headers=headers).json()
    ids = [item["id"] for item in portfolio["items"]]
    assert len(ids) == 3
    deleted = client.post("/api/portfolio/holdings/bulk-delete", headers=headers, json={"ids": ids})
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted"] == 3
    assert client.get("/api/portfolio", headers=headers).json()["items"] == []

    reimport = _preview(client, headers, content, "icici.txt", "icici", "equity", "ICICI Primary")
    assert reimport.status_code == 200, reimport.text
    body = reimport.json()
    assert body["duplicate_statement"] is False
    assert body["summary"]["new_holdings"] == 3
    committed = _commit(client, headers, body, account="ICICI Primary")
    assert committed.status_code == 200, committed.text
    assert len(client.get("/api/portfolio", headers=headers).json()["items"]) == 3


def test_mutual_fund_import_does_not_list_stock_holdings_as_missing(client, monkeypatch):
    monkeypatch.setattr(
        broker_portfolio.mutual_funds, "enrich_drafts", lambda drafts: (drafts, [])
    )
    headers, _ = register(client, f"mfmix-{uuid.uuid4().hex[:8]}@example.com")
    stock_preview = _preview(
        client, headers, _icici_stock(FIRST_STATEMENT_ROWS), "stocks.txt", "icici", "equity", "ICICI Primary"
    ).json()
    assert _commit(client, headers, stock_preview, account="ICICI Primary").status_code == 200
    assert len(client.get("/api/portfolio", headers=headers).json()["items"]) == 3

    mf_preview = _preview(
        client, headers, _icici_mf_xlsx(), "icici_mf.xlsx", "icici", "mutual_funds", "ICICI Primary"
    )
    assert mf_preview.status_code == 200, mf_preview.text
    mf_body = mf_preview.json()
    assert mf_body["summary"]["missing_from_statement"] == 0
    assert mf_body["missing_from_statement"] == []
    assert mf_body["summary"]["stock_records"] == 0
    assert mf_body["summary"]["mf_records"] == 2

    both_preview = _preview(
        client, headers, _icici_mf_xlsx(), "icici_mf.xlsx", "icici", "both", "ICICI Primary"
    )
    assert both_preview.status_code == 200, both_preview.text
    assert both_preview.json()["missing_from_statement"] == []

    committed = _commit(client, headers, mf_body, account="ICICI Primary", close_missing=True)
    assert committed.status_code == 200, committed.text
    assert committed.json()["summary"]["closed_positions"] == 0
    assert committed.json()["summary"]["missing_from_statement"] == 0
    holdings = client.get("/api/portfolio", headers=headers).json()["items"]
    assert len(holdings) == 3
    funds = client.get("/api/mutual-funds/holdings", headers=headers).json()["funds"]
    assert len(funds) == 2
