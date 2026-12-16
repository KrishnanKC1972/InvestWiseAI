from __future__ import annotations

from app.services import alphavantage


def test_parse_global_quote():
    data = {
        "Global Quote": {
            "01. symbol": "RELIANCE.BSE",
            "05. price": "1280.50",
            "08. previous close": "1260.00",
            "09. change": "20.50",
            "10. change percent": "1.63%",
            "06. volume": "123456",
            "07. latest trading day": "2026-12-11",
        }
    }
    quote = alphavantage.parse_global_quote(data, "reliance")
    assert quote is not None
    assert quote["symbol"] == "RELIANCE"
    assert quote["price"] == 1280.5
    assert quote["change_pct"] == 1.63
    assert quote["data_type"] == "delayed"
    assert quote["is_live"] is False
    assert quote["status"] == "ok"


def test_parse_global_quote_empty_returns_none():
    assert alphavantage.parse_global_quote({"Global Quote": {}}, "RELIANCE") is None


def test_parse_overview_computes_deterministic_values():
    data = {
        "Symbol": "RELIANCE.BSE",
        "Name": "Reliance Industries Ltd",
        "Sector": "Energy",
        "RevenueTTM": "1000000000000",
        "EBITDA": "160000000000",
        "ProfitMargin": "0.08",
        "OperatingMarginTTM": "0.12",
        "ReturnOnEquityTTM": "0.09",
        "EPS": "58",
        "TrailingPE": "21",
        "PriceToBookRatio": "2.2",
        "DividendYield": "0.004",
        "Beta": "1.05",
        "52WeekHigh": "1600",
        "52WeekLow": "1150",
    }
    fundamentals = alphavantage.parse_overview(data, "RELIANCE")
    assert fundamentals is not None
    values = fundamentals["values"]
    assert fundamentals["company_name"] == "Reliance Industries Ltd"
    assert values["revenue"] == 100000.0
    assert values["ebitda_margin"] == 16.0
    assert values["net_margin"] == 8.0
    assert values["roe"] == 9.0
    assert values["pe"] == 21.0
    assert values["pb"] == 2.2
    assert values["debt_to_equity"] is None
    assert values["cfo"] is None
    assert fundamentals["data_type"] == "provider_aggregated"


def test_parse_overview_missing_symbol_returns_none():
    assert alphavantage.parse_overview({"Information": "rate limited"}, "RELIANCE") is None


def test_parse_time_series_is_sorted():
    data = {
        "Time Series (Daily)": {
            "2026-12-11": {"4. close": "1280.5", "5. volume": "1000"},
            "2026-12-10": {"4. close": "1270", "5. volume": "900"},
        }
    }
    history = alphavantage.parse_time_series(data, "RELIANCE", "1y")
    assert [point["date"] for point in history["points"]] == ["2026-12-10", "2026-12-11"]
    assert history["data_type"] == "historical"
    assert history["is_simulated"] is False


def test_alphavantage_provider_integration(monkeypatch):
    from app.config import settings
    from app.services import fundamentals, market_data

    keys = ["market_provider", "fundamentals_provider", "alpha_vantage_api_key"]
    original = {key: getattr(settings, key) for key in keys}

    def fake_request(function, **params):
        if function == "GLOBAL_QUOTE":
            return {
                "Global Quote": {
                    "05. price": "1280.50", "08. previous close": "1260.00",
                    "09. change": "20.50", "10. change percent": "1.63%",
                    "06. volume": "123456", "07. latest trading day": "2026-12-11",
                }
            }
        if function == "OVERVIEW":
            return {
                "Symbol": "RELIANCE.BSE", "Name": "Reliance Industries Ltd", "Sector": "Energy",
                "RevenueTTM": "1000000000000", "EBITDA": "160000000000",
                "ProfitMargin": "0.08", "OperatingMarginTTM": "0.12",
                "ReturnOnEquityTTM": "0.09", "EPS": "58", "TrailingPE": "21",
                "PriceToBookRatio": "2.2", "DividendYield": "0.004", "Beta": "1.05",
                "52WeekHigh": "1600", "52WeekLow": "1150",
            }
        raise AssertionError(f"unexpected function {function}")

    try:
        object.__setattr__(settings, "market_provider", "alphavantage")
        object.__setattr__(settings, "fundamentals_provider", "alphavantage")
        object.__setattr__(settings, "alpha_vantage_api_key", "test-key")
        monkeypatch.setattr(alphavantage, "_request", fake_request)

        quote = market_data.get_quote("RELIANCE", "NSE", force=True)
        assert quote["source"].startswith("Alpha Vantage")
        assert quote["price"] == 1280.5
        assert quote["data_type"] == "delayed"

        data = fundamentals.get_fundamentals("RELIANCE", "NSE", force=True)
        assert data["data_type"] == "provider_aggregated"
        assert data["source"].startswith("Alpha Vantage")
        assert data["values"]["roe"] == 9.0
    finally:
        for key, value in original.items():
            object.__setattr__(settings, key, value)
