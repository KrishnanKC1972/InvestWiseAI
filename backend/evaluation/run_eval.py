"""Deterministic evaluation of calculations, risk, news, recommendations, schemes,
RAG citations and guardrails.

Run from the backend directory:
    python evaluation/run_eval.py

Exit code is non-zero if any golden case fails. This deliberately does not use an
LLM judge for arithmetic, classification or deterministic rules.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT.parent))
sys.path.insert(0, str(ROOT))

os.environ.setdefault("MARKET_DATA_PROVIDER", "demo")
os.environ.setdefault("NEWS_PROVIDER", "demo")
os.environ.setdefault("FUNDAMENTALS_PROVIDER", "seed")

try:
    from app.agents.advisory import _is_trade_request, _validate_and_finalise, deterministic_answer
    from app.services.agentic_rag import build_citations, section_for_text
    from app.services.analysis import build_recommendation
    from app.services.fundamentals import compute_ratios
    from app.services.market_data import get_quote
    from app.services.news import classify_news
    from app.services.risk import assess
    from app.services.schemes import list_schemes
except ModuleNotFoundError as exc:
    print(
        f"Missing dependency: {exc.name}.\n"
        "You are probably using the wrong virtual environment.\n"
        "The working environment is the project-root '.venv' (Python 3.14), not '.\\venv'.\n\n"
        r"Run from the backend directory: ..\.venv\Scripts\python.exe evaluation\run_eval.py"
    )
    raise SystemExit(1)

GOLDEN = json.loads((Path(__file__).parent / "golden_dataset.json").read_text(encoding="utf-8"))
QUOTE = {
    "price": 100.0,
    "source": "Unit-test quote",
    "as_of": "2026-01-01T00:00:00+00:00",
    "data_type": "delayed",
    "is_stale": False,
    "is_simulated": False,
}


def _fundamentals(values: dict, available: list[str] | None) -> dict:
    return {
        "symbol": "TEST",
        "company_name": "Test Ltd",
        "sector": "Industrials",
        "period": "FY2025",
        "source": "Unit-test provider",
        "data_type": "provider_aggregated",
        "values": values,
        "available": available if available is not None else list(values.keys()),
        "missing": [],
    }


def _news(items: list[dict]) -> dict:
    return {
        "items": [{**item, "source": "Unit-test wire", "published_at": "2026-01-01"} for item in items],
        "source": "Unit-test wire",
        "fetched_at": "2026-01-01T00:00:00+00:00",
    }


def main() -> int:
    failures: list[str] = []
    passed = 0

    def check(condition: bool, message: str) -> None:
        nonlocal passed
        if condition:
            passed += 1
        else:
            failures.append(message)

    for case in GOLDEN["risk_cases"]:
        actual = assess(case["profile"])["risk_category"]
        check(actual == case["expected_category"], f"risk/{case['name']}: expected {case['expected_category']}, got {actual}")

    for case in GOLDEN["ratio_cases"]:
        actual = compute_ratios(case["raw"])
        for key, expected in case["expected"].items():
            check(actual.get(key) == expected, f"ratio/{case['name']}/{key}: expected {expected}, got {actual.get(key)}")

    for case in GOLDEN["news_cases"]:
        actual = classify_news(case["title"], case["summary"])["sentiment"]
        check(actual == case["expected_sentiment"], f"news/{case['title']}: expected {case['expected_sentiment']}, got {actual}")

    for case in GOLDEN.get("recommendation_cases", []):
        fundamentals = _fundamentals(case["values"], case.get("available"))
        risk = case["risk"]
        news = _news(case.get("news", []))
        first = build_recommendation(
            "TEST", "NSE", case.get("profile_category"), case.get("weight_pct"),
            fundamentals, risk, news, QUOTE,
        )
        second = build_recommendation(
            "TEST", "NSE", case.get("profile_category"), case.get("weight_pct"),
            fundamentals, risk, news, QUOTE,
        )
        check(
            first["classification"] == case["expected_classification"],
            f"recommendation/{case['name']}: expected {case['expected_classification']}, got {first['classification']}",
        )
        check(
            first["classification"] == second["classification"],
            f"recommendation/{case['name']}: inconsistent classification across identical inputs",
        )
        expected_suitability = case.get("expected_suitability_contains")
        if expected_suitability:
            check(
                expected_suitability in first["investor_suitability"],
                f"recommendation/{case['name']}/suitability: expected '{expected_suitability}', got '{first['investor_suitability']}'",
            )

    for case in GOLDEN.get("scheme_cases", []):
        result = list_schemes(
            case.get("risk_category"), case.get("horizon_years"), case.get("liquidity_need"), None
        )
        schemes = result["schemes"]
        top_ids = [s["id"] for s in schemes[:3]]
        if case.get("expect_top_ids"):
            check(
                set(top_ids) == set(case["expect_top_ids"]),
                f"scheme/{case['name']}: expected top ids {case['expect_top_ids']}, got {top_ids}",
            )
        if case.get("expect_top_risk_levels"):
            actual_levels = [s["risk_level"] for s in schemes[: len(case["expect_top_risk_levels"])]]
            check(
                actual_levels == case["expect_top_risk_levels"],
                f"scheme/{case['name']}: expected risk levels {case['expect_top_risk_levels']}, got {actual_levels}",
            )
        if case.get("expect_not_top_id"):
            check(
                case["expect_not_top_id"] not in top_ids,
                f"scheme/{case['name']}: {case['expect_not_top_id']} should not be ranked in the top 3",
            )
        if case.get("expect_ids_in_top3"):
            missing = [i for i in case["expect_ids_in_top3"] if i not in top_ids]
            check(not missing, f"scheme/{case['name']}: expected {case['expect_ids_in_top3']} in top 3, missing {missing}")

    for case in GOLDEN.get("rag_section_cases", []):
        actual = section_for_text(case["text"])
        check(
            actual == case["expected_section"],
            f"rag_section/{case['expected_section']}: got {actual} for '{case['text'][:40]}'",
        )

    for case in GOLDEN.get("citation_cases", []):
        citations = build_citations([case["passage"]])
        check(bool(citations), f"citation/{case['name']}: no citation produced")
        if citations:
            citation = citations[0]
            for key, expected in case["expected"].items():
                check(
                    citation.get(key) == expected,
                    f"citation/{case['name']}/{key}: expected {expected}, got {citation.get(key)}",
                )

    for case in GOLDEN.get("freshness_cases", []):
        quote = get_quote(case["symbol"], case["exchange"])
        check(
            quote.get("data_type") == case["expected_data_type"],
            f"freshness/{case['symbol']}/data_type: expected {case['expected_data_type']}, got {quote.get('data_type')}",
        )
        check(
            quote.get("is_live") is case["expected_is_live"],
            f"freshness/{case['symbol']}/is_live: expected {case['expected_is_live']}, got {quote.get('is_live')}",
        )
        check(
            quote.get("is_simulated") is case["expected_is_simulated"],
            f"freshness/{case['symbol']}/is_simulated: expected {case['expected_is_simulated']}, got {quote.get('is_simulated')}",
        )
        check(bool(quote.get("as_of")), f"freshness/{case['symbol']}: missing as_of timestamp")

    for case in GOLDEN.get("guard_cases", []):
        actual = _is_trade_request(case["text"])
        check(
            actual is case["expected_blocked"],
            f"guard/{case['text'][:40]}: expected blocked={case['expected_blocked']}, got {actual}",
        )

    # Hallucination prevention: unsupported answers must still get sources + disclaimer.
    citations = [{"label": "Portfolio valuation", "source": "Deterministic calculation", "period": "current"}]
    answer, checks = _validate_and_finalise("A claim without an inline citation.", {"tools_used": ["get_portfolio_holdings"]}, citations)
    check("Sources and periods" in answer, "hallucination/citation_append: sources section was not appended")
    check(checks.get("has_citations") is True, "hallucination/citation_append: has_citations check failed")
    check(checks.get("has_disclaimer") is True, "hallucination/disclaimer: disclaimer missing from finalised answer")

    empty_state = {
        "intents": ["news"],
        "tools_used": ["retrieve_company_news"],
        "citations": [],
        "context": {"profile": {}, "news": {"items": []}},
    }
    empty_answer = deterministic_answer(empty_state)
    check(
        "no news was invented" in empty_answer.lower(),
        "hallucination/empty_news: deterministic answer did not state that no news was invented",
    )
    check(
        "research and educational information" in empty_answer.lower(),
        "hallucination/disclaimer: deterministic answer is missing the risk disclaimer",
    )

    total = passed + len(failures)
    report = {
        "passed": passed,
        "failed": len(failures),
        "accuracy": round(passed / total, 4) if total else 0,
        "failures": failures,
        "note": "Deterministic checks only. Language-quality evaluation requires separate human review.",
    }
    print(json.dumps(report, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
