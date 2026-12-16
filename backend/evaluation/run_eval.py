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
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT.parent))
sys.path.insert(0, str(ROOT))

# Evaluation must be deterministic regardless of local .env provider settings.
os.environ["MARKET_DATA_PROVIDER"] = "demo"
os.environ["NEWS_PROVIDER"] = "demo"
os.environ["FUNDAMENTALS_PROVIDER"] = "seed"

try:
    from app.agents.advisory import _is_trade_request, _validate_and_finalise, deterministic_answer
    from app.config import settings
    from app.services.agentic_rag import build_citations, section_for_text
    from app.services.analysis import build_recommendation
    from app.services.fundamentals import compute_ratios
    from app.services.market_data import get_quote
    from app.services.news import classify_news
    from app.services.observability import get_langsmith_client, langsmith_enabled, trace_run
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


def _flat_golden_examples(golden: dict) -> list[dict]:
    """Summarise the golden dataset for LangSmith metadata/reporting."""
    categories = {
        key: len(value)
        for key, value in golden.items()
        if isinstance(value, list)
    }
    return [{"category": key, "cases": count} for key, count in categories.items()]


def _log_langsmith_evaluation(cases: list[dict], report: dict) -> dict:
    """Sync golden cases to a LangSmith dataset and log an experiment with feedback."""
    if not langsmith_enabled():
        return {
            "enabled": False,
            "provider": "LangSmith",
            "detail": "Set LANGSMITH_API_KEY/LANGCHAIN_API_KEY to sync the golden dataset and log evaluation experiments.",
        }
    client = get_langsmith_client()
    if client is None:
        return {"enabled": True, "provider": "LangSmith", "error": "client_unavailable"}
    try:
        dataset_name = settings.langsmith_dataset_name
        experiment_name = (
            f"{settings.langsmith_eval_experiment}-"
            f"{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}"
        )
        if not client.has_dataset(dataset_name=dataset_name):
            client.create_dataset(
                dataset_name,
                description=(
                    "InvestWise AI deterministic golden dataset: 29 curated cases plus 2 hallucination "
                    "scenarios = 62 labeled assertions covering risk, ratios, news, recommendations, "
                    "schemes, RAG sections, citations, freshness and guardrails."
                ),
            )
        existing: dict[str, object] = {}
        for example in client.list_examples(dataset_name=dataset_name):
            case_id = (example.metadata or {}).get("case_id")
            if case_id:
                existing[case_id] = example
        dataset = client.read_dataset(dataset_name=dataset_name)
        project = client.create_project(
            project_name=experiment_name,
            description="InvestWise AI deterministic golden evaluation experiment.",
            metadata={"dataset": dataset_name, "evaluation_method": "deterministic_rules"},
            reference_dataset_id=dataset.id,
            upsert=True,
        )
        project_id = str(project.id)
        logged = 0
        feedback_count = 0
        for case in cases:
            example = existing.get(case["case_id"])
            if example is None:
                example = client.create_example(
                    dataset_name=dataset_name,
                    inputs=case["inputs"],
                    outputs=case["expected"],
                    metadata={
                        "case_id": case["case_id"],
                        "category": case["category"],
                        "label": case["expected"],
                        "curation": "hand-curated deterministic financial rules; no LLM judge",
                    },
                    split=case["category"],
                )
            with trace_run(
                f"eval.{case['case_id']}",
                run_type="chain",
                inputs=case["inputs"],
                metadata={
                    "case_id": case["case_id"],
                    "category": case["category"],
                    "golden_label": case["expected"],
                    "evaluation_method": "deterministic assertions",
                },
                tags=["evaluation", "golden_dataset", case["category"]],
                project_name=experiment_name,
                reference_example_id=str(example.id),
            ) as span:
                span.add_outputs({
                    "actual": case["actual"],
                    "expected": case["expected"],
                    "passed": case["passed"],
                    "score": case["score"],
                    "assertions": case["assertions"],
                    "failure": case["failure"],
                })
                run_id = span.run_id
            if run_id:
                client.create_feedback(
                    run_id=run_id,
                    trace_id=run_id,
                    session_id=project_id,
                    key="golden_pass",
                    score=1.0 if case["passed"] else 0.0,
                    comment=case["failure"] or "All deterministic assertions passed",
                )
                client.create_feedback(
                    run_id=run_id,
                    trace_id=run_id,
                    session_id=project_id,
                    key="assertion_accuracy",
                    score=case["score"],
                    comment=f"{sum(1 for a in case['assertions'] if a['passed'])}/{len(case['assertions'])} assertions passed",
                )
                feedback_count += 2
            logged += 1
        return {
            "enabled": True,
            "provider": "LangSmith",
            "dataset": dataset_name,
            "experiment": experiment_name,
            "cases_synced": len(cases),
            "runs_logged": logged,
            "feedback_logged": feedback_count,
            "overall_accuracy": report.get("accuracy"),
        }
    except Exception as exc:  # tracing must never break local evaluation
        return {
            "enabled": True,
            "provider": "LangSmith",
            "error": f"{type(exc).__name__}: {str(exc)[:240]}",
        }


def main() -> int:
    failures: list[str] = []
    passed = 0
    cases: list[dict] = []
    current_case: dict | None = None

    def begin_case(case_id: str, category: str, inputs: dict, expected: dict) -> None:
        nonlocal current_case
        current_case = {
            "case_id": case_id,
            "category": category,
            "inputs": inputs,
            "expected": expected,
            "assertions": [],
        }

    def check(condition: bool, message: str) -> None:
        nonlocal passed
        if condition:
            passed += 1
        else:
            failures.append(message)
        if current_case is not None:
            current_case["assertions"].append({"passed": bool(condition), "message": message})

    def finish_case(actual: dict | None = None) -> None:
        nonlocal current_case
        if current_case is None:
            return
        assertions = current_case["assertions"]
        total_assertions = len(assertions)
        passed_assertions = sum(1 for item in assertions if item["passed"])
        cases.append({
            **current_case,
            "actual": actual or {},
            "passed": bool(assertions) and passed_assertions == total_assertions,
            "score": round(passed_assertions / total_assertions, 4) if total_assertions else 0.0,
            "failure": "; ".join(item["message"] for item in assertions if not item["passed"]) or None,
        })
        current_case = None

    for case in GOLDEN["risk_cases"]:
        begin_case(f"risk/{case['name']}", "risk", {"profile": case["profile"]}, {"expected_category": case["expected_category"]})
        actual = assess(case["profile"])["risk_category"]
        check(actual == case["expected_category"], f"risk/{case['name']}: expected {case['expected_category']}, got {actual}")
        finish_case({"risk_category": actual})

    for case in GOLDEN["ratio_cases"]:
        begin_case(f"ratio/{case['name']}", "ratios", {"raw": case["raw"]}, {"expected": case["expected"]})
        actual = compute_ratios(case["raw"])
        for key, expected in case["expected"].items():
            check(actual.get(key) == expected, f"ratio/{case['name']}/{key}: expected {expected}, got {actual.get(key)}")
        finish_case({key: actual.get(key) for key in case["expected"]})

    for case in GOLDEN["news_cases"]:
        begin_case(
            f"news/{case['name'] if case.get('name') else case['title'][:40]}",
            "news",
            {"title": case["title"], "summary": case["summary"]},
            {"expected_sentiment": case["expected_sentiment"]},
        )
        actual = classify_news(case["title"], case["summary"])["sentiment"]
        check(actual == case["expected_sentiment"], f"news/{case['title']}: expected {case['expected_sentiment']}, got {actual}")
        finish_case({"sentiment": actual})

    for case in GOLDEN.get("recommendation_cases", []):
        begin_case(
            f"recommendation/{case['name']}",
            "recommendation",
            {k: case[k] for k in ("profile_category", "weight_pct", "values", "available", "risk", "news") if k in case},
            {
                "expected_classification": case["expected_classification"],
                "expected_suitability_contains": case.get("expected_suitability_contains"),
                "deterministic": True,
            },
        )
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
        finish_case({
            "classification": first["classification"],
            "second_classification": second["classification"],
            "investor_suitability": first["investor_suitability"],
            "score": first.get("score"),
        })

    for case in GOLDEN.get("scheme_cases", []):
        begin_case(
            f"scheme/{case['name']}",
            "schemes",
            {k: case[k] for k in ("risk_category", "horizon_years", "liquidity_need") if k in case},
            {k: v for k, v in case.items() if k.startswith("expect_")},
        )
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
        finish_case({"top_ids": top_ids, "top_risk_levels": [s["risk_level"] for s in schemes[:3]]})

    for case in GOLDEN.get("rag_section_cases", []):
        begin_case(
            f"rag_section/{case['expected_section']}",
            "rag_section",
            {"text": case["text"]},
            {"expected_section": case["expected_section"]},
        )
        actual = section_for_text(case["text"])
        check(
            actual == case["expected_section"],
            f"rag_section/{case['expected_section']}: got {actual} for '{case['text'][:40]}'",
        )
        finish_case({"section": actual})

    for case in GOLDEN.get("citation_cases", []):
        begin_case(
            f"citation/{case['name']}",
            "citations",
            {"passage": case["passage"]},
            {"expected": case["expected"]},
        )
        citations = build_citations([case["passage"]])
        check(bool(citations), f"citation/{case['name']}: no citation produced")
        if citations:
            citation = citations[0]
            for key, expected in case["expected"].items():
                check(
                    citation.get(key) == expected,
                    f"citation/{case['name']}/{key}: expected {expected}, got {citation.get(key)}",
                )
            finish_case({key: citation.get(key) for key in case["expected"]})
        else:
            finish_case({"citations": []})

    for case in GOLDEN.get("freshness_cases", []):
        begin_case(
            f"freshness/{case['symbol']}",
            "freshness",
            {"symbol": case["symbol"], "exchange": case["exchange"]},
            {k: v for k, v in case.items() if k.startswith("expected_")},
        )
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
        finish_case({
            "data_type": quote.get("data_type"),
            "is_live": quote.get("is_live"),
            "is_simulated": quote.get("is_simulated"),
            "as_of": quote.get("as_of"),
        })

    for case in GOLDEN.get("guard_cases", []):
        begin_case(
            f"guard/{case['text'][:40]}",
            "guardrails",
            {"text": case["text"]},
            {"expected_blocked": case["expected_blocked"]},
        )
        actual = _is_trade_request(case["text"])
        check(
            actual is case["expected_blocked"],
            f"guard/{case['text'][:40]}: expected blocked={case['expected_blocked']}, got {actual}",
        )
        finish_case({"blocked": actual})

    # Hallucination prevention: unsupported answers must still get sources + disclaimer.
    begin_case(
        "hallucination/citation_append",
        "hallucination",
        {"answer": "A claim without an inline citation.", "citations": 1},
        {"has_citations": True, "has_disclaimer": True, "sources_section": True},
    )
    citations = [{"label": "Portfolio valuation", "source": "Deterministic calculation", "period": "current"}]
    answer, checks = _validate_and_finalise("A claim without an inline citation.", {"tools_used": ["get_portfolio_holdings"]}, citations)
    check("Sources and periods" in answer, "hallucination/citation_append: sources section was not appended")
    check(checks.get("has_citations") is True, "hallucination/citation_append: has_citations check failed")
    check(checks.get("has_disclaimer") is True, "hallucination/disclaimer: disclaimer missing from finalised answer")
    finish_case({"has_citations": checks.get("has_citations"), "has_disclaimer": checks.get("has_disclaimer")})

    begin_case(
        "hallucination/empty_news",
        "hallucination",
        {"context": {"profile": {}, "news": {"items": []}}},
        {"states_no_invented_news": True, "has_disclaimer": True},
    )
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
    finish_case({
        "states_no_invented_news": "no news was invented" in empty_answer.lower(),
        "has_disclaimer": "research and educational information" in empty_answer.lower(),
    })

    total = passed + len(failures)
    report = {
        "passed": passed,
        "failed": len(failures),
        "accuracy": round(passed / total, 4) if total else 0,
        "failures": failures,
        "golden_dataset": {
            "cases": len(cases),
            "assertions": total,
            "categories": _flat_golden_examples(GOLDEN),
            "curation": "Hand-curated deterministic cases with explicit expected labels; no LLM judge.",
        },
        "evaluation_framework": "Deterministic evaluator suite with optional LangSmith dataset + experiment logging",
        "note": "Deterministic checks only. Language-quality evaluation requires separate human review.",
    }
    report["langsmith"] = _log_langsmith_evaluation(cases, report)
    print(json.dumps(report, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
