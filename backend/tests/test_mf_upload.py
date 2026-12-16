from __future__ import annotations

from pathlib import Path

import pytest

from app.services import mutual_funds

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MF_FILE = PROJECT_ROOT / "MFholdings-MFK166.xlsx"


@pytest.mark.skipif(not MF_FILE.exists(), reason="Zerodha MF export is not present in this checkout")
def test_zerodha_mutual_fund_export_is_parsed():
    parsed = mutual_funds.parse_upload(MF_FILE.name, MF_FILE.read_bytes())
    assert parsed["format"] == ".xlsx"
    drafts = parsed["drafts"]
    assert len(drafts) == 11
    by_name = {draft["scheme_name"].upper(): draft for draft in drafts}

    hdfc = by_name["HDFC FLEXI CAP FUND - DIRECT PLAN"]
    assert hdfc["plan_type"] == "Direct"
    assert hdfc["category"] == "Flexi Cap"
    assert hdfc["isin"] == "INF179K01UT0"
    assert hdfc["units"] == 44.762
    assert hdfc["avg_nav"] == 2233.9325
    assert hdfc["current_nav"] == 2472.978
    assert round(hdfc["invested_amount"], 2) == 99995.29
    assert round(hdfc["current_value"], 2) == 110695.44
    assert hdfc["scheme_code"] is None  # filled by MFAPI enrichment after preview

    assert by_name["NIPPON INDIA MULTI ASSET ALLOCATION FUND - DIRECT PLAN"]["category"] == "Hybrid"
    assert by_name["NIPPON INDIA MULTI CAP FUND - DIRECT PLAN"]["category"] == "Multi Cap"
    assert by_name["UTI NIFTY 50 INDEX FUND - DIRECT PLAN"]["category"] == "Index"
    assert any("purchase" in warning.lower() for warning in parsed["warnings"])
    assert any("folio" in warning.lower() for warning in parsed["warnings"])


def test_scheme_query_normalisation_and_ordering():
    assert (
        mutual_funds._clean_scheme_query("INVESCO INDIA MIDCAP FUND - DIRECT PLAN")
        == "INVESCO INDIA MID CAP FUND"
    )
    assert (
        mutual_funds._strip_plan("MOTILAL OSWAL MIDCAP FUND - DIRECT PLAN")
        == "MOTILAL OSWAL MIDCAP FUND"
    )
    results = [
        {"scheme_code": "147622", "scheme_name": "Motilal Oswal Nifty Midcap 150 Index Fund - Direct Plan - Growth"},
        {"scheme_code": "127039", "scheme_name": "Motilal Oswal Midcap Fund"},
        {"scheme_code": "127042", "scheme_name": "Motilal Oswal Midcap Fund"},
    ]
    ordered = mutual_funds._ordered_search_results(results, "Direct", "MOTILAL OSWAL MIDCAP FUND")
    assert [item["scheme_code"] for item in ordered[:2]] == ["127039", "127042"]


def test_enrichment_matches_by_isin_when_mfapi_name_omits_plan(monkeypatch):
    search_results = [
        {"scheme_code": "147622", "scheme_name": "Motilal Oswal Nifty Midcap 150 Index Fund - Direct Plan - Growth"},
        {"scheme_code": "127039", "scheme_name": "Motilal Oswal Midcap Fund"},
        {"scheme_code": "127040", "scheme_name": "Motilal Oswal Midcap Fund"},
        {"scheme_code": "127042", "scheme_name": "Motilal Oswal Midcap Fund"},
        {"scheme_code": "127044", "scheme_name": "Motilal Oswal Midcap Fund"},
    ]
    metas = {
        "147622": {"scheme_name": "Motilal Oswal Nifty Midcap 150 Index Fund - Direct Plan - Growth", "isin_growth": "OTHER1", "fund_house": "Motilal Oswal Mutual Fund", "scheme_category": "Equity Scheme - Index Funds"},
        "127039": {"scheme_name": "Motilal Oswal Midcap Fund", "isin_growth": "INF247L01411", "fund_house": "Motilal Oswal Mutual Fund", "scheme_category": "Equity Scheme - Mid Cap Fund"},
        "127040": {"scheme_name": "Motilal Oswal Midcap Fund", "isin_growth": "INF247L01437", "fund_house": "Motilal Oswal Mutual Fund", "scheme_category": "Equity Scheme - Mid Cap Fund"},
        "127042": {"scheme_name": "Motilal Oswal Midcap Fund", "isin_growth": "INF247L01445", "fund_house": "Motilal Oswal Mutual Fund", "scheme_category": "Equity Scheme - Mid Cap Fund"},
        "127044": {"scheme_name": "Motilal Oswal Midcap Fund", "isin_growth": "INF247L01460", "fund_house": "Motilal Oswal Mutual Fund", "scheme_category": "Equity Scheme - Mid Cap Fund"},
    }

    def fake_search(query):
        return search_results

    def fake_fetch(code, force=False):
        if code not in metas:
            return None
        return {
            "meta": metas[code],
            "data": [{"date": "11-12-2026", "nav": "123.5"}, {"date": "10-12-2026", "nav": "120.0"}],
        }

    monkeypatch.setattr(mutual_funds, "search_schemes", fake_search)
    monkeypatch.setattr(mutual_funds, "fetch_scheme", fake_fetch)
    draft = {
        "scheme_name": "MOTILAL OSWAL MIDCAP FUND - DIRECT PLAN",
        "isin": "INF247L01445",
        "plan_type": "Direct",
        "category": "Mid Cap",
        "units": 100,
        "avg_nav": 100,
        "current_nav": 110,
        "invested_amount": 10000,
        "current_value": 11000,
    }
    enriched, warnings = mutual_funds.enrich_drafts([draft])
    assert warnings == []
    item = enriched[0]
    assert item["scheme_code"] == "127042"
    assert item["plan_type"] == "Direct"
    assert item["option_type"] == "Growth"
    assert item["category"] == "Mid Cap"
    assert item["amc"] == "Motilal Oswal Mutual Fund"
    assert item["current_nav"] == 123.5
    assert item["current_value"] == 12350.0
    assert "Direct Plan" in item["scheme_name"]
    assert "Growth" in item["scheme_name"]


def test_enrichment_uses_normalised_name_and_statement_nav(monkeypatch):
    results = {
        "parag": [
            {"scheme_code": "122640", "scheme_name": "Parag Parikh Flexi Cap Fund - Regular Plan - Growth"},
            {"scheme_code": "122639", "scheme_name": "Parag Parikh Flexi Cap Fund - Direct Plan - Growth"},
        ],
        "nippon": [
            {"scheme_code": "106238", "scheme_name": "Nippon India Large Cap Fund-Institutional Plan Growth Plan Bonus Option"},
            {"scheme_code": "118632", "scheme_name": "Nippon India Large Cap Fund - Direct Plan - Growth Option"},
            {"scheme_code": "106240", "scheme_name": "Nippon India Large Cap Fund - Regular Plan - Bonus Option"},
            {"scheme_code": "106235", "scheme_name": "Nippon India Large Cap Fund - Regular Plan - Growth Option"},
        ],
        "motilal": [
            {"scheme_code": "147701", "scheme_name": "Motilal Oswal Large and Midcap Fund - Regular Plan - Growth"},
            {"scheme_code": "127042", "scheme_name": "Motilal Oswal Midcap Fund"},
            {"scheme_code": "127039", "scheme_name": "Motilal Oswal Midcap Fund"},
        ],
    }
    metas = {
        "122640": ("Parag Parikh Flexi Cap Fund - Regular Plan - Growth", "88.2419", "88.4767"),
        "122639": ("Parag Parikh Flexi Cap Fund - Direct Plan - Growth", "97.2656", "97.2656"),
        "106238": ("Nippon India Large Cap Fund-Institutional Plan Growth Plan Bonus Option", "10.0", "10.0"),
        "118632": ("Nippon India Large Cap Fund - Direct Plan - Growth Option", "108.4897", "108.4897"),
        "106240": ("Nippon India Large Cap Fund - Regular Plan - Bonus Option", "96.1771", "96.1771"),
        "106235": ("Nippon India Large Cap Fund - Regular Plan - Growth Option", "96.1771", "96.1771"),
        "147701": ("Motilal Oswal Large and Midcap Fund - Regular Plan - Growth", "37.44", "37.78"),
        "127042": ("Motilal Oswal Midcap Fund", "122.49", "123.01"),
        "127039": ("Motilal Oswal Midcap Fund", "105.77", "106.2306"),
    }
    dates = {"88.4767": "11-12-2026", "106.2306": "11-12-2026"}

    def fake_search(query):
        lower = query.lower()
        for key, value in results.items():
            if key in lower:
                return value
        return []

    def fake_fetch(code, force=False):
        if code not in metas:
            return None
        name, latest, previous = metas[code]
        return {
            "meta": {"scheme_name": name},
            "data": [
                {"date": "14-12-2026", "nav": latest},
                {"date": dates.get(previous, "11-12-2026"), "nav": previous},
            ],
        }

    monkeypatch.setattr(mutual_funds, "search_schemes", fake_search)
    monkeypatch.setattr(mutual_funds, "fetch_scheme", fake_fetch)
    drafts = [
        {
            "scheme_name": "Parag Parikh Flexi Cap Fund - Growth",
            "units": 100, "avg_nav": 80, "current_nav": 88.4767, "statement_date": "2026-12-11",
        },
        {
            "scheme_name": "Nippon India Large Cap Fund - Growth Plan - Growth",
            "units": 100, "avg_nav": 84, "current_nav": 96.1771, "statement_date": "2026-12-14",
        },
        {
            "scheme_name": "Motilal Oswal Midcap Fund - Regular Growth",
            "units": 100, "avg_nav": 100, "current_nav": 106.2306, "statement_date": "2026-12-11",
        },
    ]
    enriched, warnings = mutual_funds.enrich_drafts(drafts)
    assert warnings == []
    assert [item["scheme_code"] for item in enriched] == ["122640", "106235", "127039"]
    assert [item["plan_type"] for item in enriched] == ["Regular", "Regular", "Regular"]
    assert [item["option_type"] for item in enriched] == ["Growth", "Growth", "Growth"]
