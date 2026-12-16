from __future__ import annotations

from app.services import long_term


def _fundamentals(symbol: str, market_cap_crore: float, **overrides) -> dict:
    values = {
        "revenue_growth": 18.0, "roe": 22.0, "roce": 24.0, "debt_to_equity": 0.3,
        "pe": 20.0, "pb": 3.0, "eps": 50.0, "cfo": 1200.0, "fcf": 1000.0,
        "operating_margin": 20.0, "net_margin": 14.0, "revenue_growth": 18.0,
    }
    values.update(overrides.pop("values", {}))
    data = {
        "symbol": symbol,
        "company_name": f"{symbol} Ltd",
        "exchange": "NSE",
        "sector": "Industrials",
        "industry": "Capital Goods",
        "period": "FY2025",
        "source": "Unit-test provider",
        "data_type": "provider_aggregated",
        "market_cap": market_cap_crore * 10_000_000,
        "market_cap_crore": market_cap_crore,
        "shares_outstanding": 10_000_000,
        "promoter_holding_pct": 55.0,
        "institutional_holding_pct": 25.0,
        "cagr": {
            "revenue_3y": 18.0, "revenue_5y": 15.0,
            "profit_3y": 20.0, "profit_5y": 18.0,
            "eps_3y": 19.0, "eps_5y": 17.0,
        },
        "margin_trend": {"direction": "improving", "delta_pct": 2.0},
        "values": values,
        "available": list(values.keys()),
        "missing": [],
        "trends": [],
        "notes": [],
    }
    data.update(overrides)
    return data


def _quote(price: float = 1000.0) -> dict:
    return {
        "symbol": "TEST", "exchange": "NSE", "price": price, "change_pct": 1.0,
        "as_of": "2026-01-01T00:00:00+00:00", "source": "Unit-test quote",
        "data_type": "delayed", "is_stale": False, "is_simulated": False,
        "status": "ok", "symbol_status": "ok",
    }


def test_market_cap_buckets():
    assert long_term.market_cap_bucket(100000) == "large"
    assert long_term.market_cap_bucket(40000) == "mid"
    assert long_term.market_cap_bucket(10000) == "small"
    assert long_term.market_cap_bucket(100) == "micro"
    assert long_term.market_cap_bucket(None) is None


def test_score_candidate_builds_long_term_view():
    entry = {"symbol": "TEST", "exchange": "NSE", "sector": "Industrials"}
    result = long_term.score_candidate(entry, _fundamentals("TEST", 100000), _quote(1000))
    assert result["eligible"] is True
    assert result["category"] == "large"
    assert result["score"] >= 70
    assert result["data_coverage_pct"] >= 80
    assert result["fair_value"] and result["entry_price"]
    assert result["investment_view"] in {"Strong Buy", "Buy", "Hold", "Avoid"}
    assert result["risk_level"] in {"Low", "Moderate", "High"}
    assert result["strategy"]["holding_period"] == "5-10 years"
    assert result["scenarios"]["base"]["value"] > 0
    assert result["rationale"]
    assert result["key_risks"]


def test_illustrative_data_is_not_eligible():
    fundamentals = _fundamentals("TEST", 100000)
    fundamentals["data_type"] = "illustrative_demo"
    result = long_term.score_candidate(
        {"symbol": "TEST", "exchange": "NSE"}, fundamentals, _quote()
    )
    assert result["eligible"] is False
    assert result["score"] is None
    assert any("illustrative" in issue.lower() for issue in result["issues"])


def test_build_screen_selects_top_ten_per_category(monkeypatch):
    def fake_fundamentals(symbol, exchange="NSE"):
        prefix = symbol[0]
        cap = {"L": 100000, "M": 40000, "S": 10000}[prefix]
        return _fundamentals(symbol, cap)

    monkeypatch.setattr(long_term, "get_fundamentals", fake_fundamentals)
    monkeypatch.setattr(long_term, "get_quote", lambda symbol, exchange="NSE": _quote())

    universe = (
        [{"symbol": f"L{i:02d}", "exchange": "NSE"} for i in range(12)]
        + [{"symbol": f"M{i:02d}", "exchange": "NSE"} for i in range(12)]
        + [{"symbol": f"S{i:02d}", "exchange": "NSE"} for i in range(12)]
    )
    result = long_term.build_screen(force=True, universe=universe)
    assert result["universe_size"] == 36
    assert result["counts"]["large"] == 10
    assert result["counts"]["mid"] == 10
    assert result["counts"]["small"] == 10
    for category in ("large", "mid", "small"):
        items = result["categories"][category]
        scores = [item["score"] for item in items]
        assert scores == sorted(scores, reverse=True)
        assert all(item["category"] == category for item in items)
