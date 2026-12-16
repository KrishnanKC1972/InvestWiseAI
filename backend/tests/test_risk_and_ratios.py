from __future__ import annotations

import json
from pathlib import Path

from app.services.analysis import analyse_stock_risk, build_recommendation
from app.services.fundamentals import compute_ratios
from app.services.market_data import get_quote
from app.services.news import classify_news
from app.services.risk import assess, compute_capacity, compute_tolerance
from app.services.symbols import resolve_symbol

GOLDEN = json.loads(
    (Path(__file__).parent.parent / "evaluation" / "golden_dataset.json").read_text(encoding="utf-8")
)


def test_risk_golden_cases():
    for case in GOLDEN["risk_cases"]:
        result = assess(case["profile"])
        assert result["risk_category"] == case["expected_category"], case["name"]


def test_tolerance_and_capacity_are_separate():
    profile = GOLDEN["risk_cases"][1]["profile"]
    tolerance, _ = compute_tolerance(profile["risk_answers"])
    capacity, _ = compute_capacity(profile)
    assert tolerance == 100.0
    assert capacity < 42
    assessment = assess(profile)
    assert assessment["risk_category"] == "Conservative"
    assert any("capped" in warning.lower() for warning in assessment["warnings"])


def test_questionnaire_requires_minimum_answers():
    tolerance, _ = compute_tolerance({"loss_reaction": 4, "experience": 3})
    assert tolerance is None
    result = assess(GOLDEN["risk_cases"][3]["profile"])
    assert result["risk_category"] == "Incomplete"


def test_ratio_golden_cases():
    for case in GOLDEN["ratio_cases"]:
        result = compute_ratios(case["raw"])
        for key, expected in case["expected"].items():
            if expected is None:
                assert result[key] is None, f"{case['name']}:{key}"
            else:
                assert result[key] == expected, f"{case['name']}:{key}={result[key]}"


def test_missing_values_do_not_get_calculated():
    result = compute_ratios({"revenue": 100})
    assert result["roe"] is None
    assert result["debt_to_equity"] is None
    assert result["fcf"] is None


def test_news_golden_cases():
    for case in GOLDEN["news_cases"]:
        result = classify_news(case["title"], case["summary"])
        assert result["sentiment"] == case["expected_sentiment"], case["title"]


def test_roi_is_defined_and_not_estimated():
    ratios = compute_ratios(
        {"net_income": 100_000_000, "equity": 500_000_000, "total_debt": 250_000_000}
    )
    assert ratios["roi"] == 13.33
    assert compute_ratios({"net_income": 10, "equity": 5})["roi"] is None


def _fundamentals(values: dict) -> dict:
    return {
        "symbol": "TEST",
        "company_name": "Test Ltd",
        "sector": "Industrials",
        "period": "FY2025",
        "source": "Unit-test provider",
        "data_type": "provider_aggregated",
        "values": values,
        "available": list(values.keys()),
        "missing": [],
    }


def test_risk_taxonomy_uses_low_medium_high_critical():
    quote = {"data_type": "delayed", "source": "Unit-test quote", "as_of": "2026-01-01", "is_stale": False}
    risky_values = {
        "debt_to_equity": 2.5, "interest_coverage": 1.5, "current_ratio": 1.0,
        "pe": 60, "pb": 15, "roe": 5, "roce": 5, "revenue_growth": -10,
        "fcf": -100, "beta": 1.8,
    }
    news = {
        "items": [
            {
                "sentiment": "negative", "severity": "high", "title": "SEBI opens investigation",
                "category": "regulatory", "source": "Unit-test wire", "published_at": "2026-01-01",
                "impact": "Regulatory action could affect approvals.",
            }
        ]
    }
    risk = analyse_stock_risk("TEST", "NSE", None, _fundamentals(risky_values), news, quote)
    assert risk["risk_classification"] in {"Low", "Medium", "High", "Critical"}
    assert risk["risk_classification"] == "Critical"
    assert "Regulatory" in risk["risk_categories"]
    for item in risk["risks"]:
        assert item["severity"] in {"low", "medium", "high", "monitor"}
        assert item["evidence"] and item["source"]

    healthy = analyse_stock_risk(
        "TEST", "NSE", None, _fundamentals({"roe": 24, "roce": 26, "debt_to_equity": 0.1, "pe": 20}),
        {"items": []}, quote,
    )
    assert healthy["risk_classification"] in {"Low", "Medium"}


def test_roe_uses_average_equity():
    ratios = compute_ratios(
        {"net_income": 100, "equity": 1000, "prev_equity": 500}
    )
    assert ratios["roe"] == 13.33
    # Without a prior-period value, period-end equity is used.
    assert compute_ratios({"net_income": 100, "equity": 1000})["roe"] == 10.0


def test_demerged_symbol_resolution():
    resolution = resolve_symbol("TATAMOTORS-T", "NSE")
    assert resolution["symbol"] == "TATAMOTORS"
    assert resolution["status"] == "demerged"
    assert set(resolution["successors"]) == {"TMPV", "TMCV"}
    assert resolution["is_resolved"] is False


def test_demerged_symbol_has_no_quote_or_seed_fundamentals():
    quote = get_quote("TATAMOTORS", "NSE", force=True)
    assert quote["data_type"] == "unavailable"
    assert quote["symbol_status"] == "demerged"
    assert set(quote["successors"]) == {"TMPV", "TMCV"}

    from app.services.fundamentals import get_fundamentals

    fundamentals = get_fundamentals("TATAMOTORS", "NSE", force=True)
    assert fundamentals["data_type"] == "unavailable"
    assert fundamentals["symbol_status"] == "demerged"


def _recommendation(fundamentals: dict, risk: dict, quote: dict, news: dict | None = None):
    return build_recommendation(
        fundamentals["symbol"], "NSE", "Moderate", None, fundamentals, risk, news or {"items": []}, quote
    )


def test_illustrative_data_does_not_get_a_research_label():
    fundamentals = {
        "symbol": "TATAMOTORS", "company_name": "Tata Motors", "sector": "Automobile",
        "period": "FY2025 illustrative snapshot", "source": "Demo",
        "data_type": "illustrative_demo",
        "values": {"pe": 10, "roe": 30, "roce": 22, "debt_to_equity": 0.7},
        "available": ["pe", "roe", "roce", "debt_to_equity"], "missing": [],
    }
    quote = {
        "price": None, "data_type": "unavailable", "source": "No price",
        "as_of": None, "is_stale": True, "status": "symbol_changed",
        "symbol_status": "demerged", "successors": ["TMPV", "TMCV"],
    }
    risk = {"risk_score": 33, "risk_classification": "Medium", "risk_categories": []}
    rec = _recommendation(fundamentals, risk, quote)
    assert rec["classification"] == "Review"
    assert rec["data_quality"]["status"] == "insufficient"
    assert rec["is_research_classification"] is False
    assert "No research classification is issued" in rec["rationale"][0]
    assert rec["summary"].startswith("Data is insufficient")


def test_provider_data_is_assessed_with_sector_caveats():
    fundamentals = {
        "symbol": "HDFCBANK", "company_name": "HDFC Bank", "sector": "Financial Services",
        "period": "FY ending 2026-03-31", "source": "Provider",
        "data_type": "provider_aggregated",
        "values": {
            "revenue_growth": 12.0, "roe": 11.0, "pe": 19.0, "pb": 2.2,
            "debt_to_equity": 0.8, "net_margin": 28.0,
        },
        "available": ["revenue_growth", "roe", "pe", "pb", "debt_to_equity", "net_margin", "eps", "cfo"],
        "missing": [],
    }
    quote = {"price": 950.0, "data_type": "delayed", "source": "Provider", "as_of": "2026-01-01", "is_stale": False}
    risk = {"risk_score": 45, "risk_classification": "Medium", "risk_categories": []}
    rec = _recommendation(fundamentals, risk, quote)
    assert rec["data_quality"]["status"] != "insufficient"
    assert rec["is_research_classification"] is True
    assert any("net interest margin" in caveat.lower() for caveat in rec["caveats"])
    # Leverage is not scored for a lender.
    assert not any(component["reason"].startswith("Leverage") for component in rec["score_components"])
