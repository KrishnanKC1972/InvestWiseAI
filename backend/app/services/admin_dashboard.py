"""Admin dashboard data: observability, evaluation metrics and golden dataset."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from ..config import BACKEND_DIR, settings
from .observability import get_langsmith_client, langsmith_enabled

_LOCK = threading.Lock()
_EVAL_CACHE: dict = {"at": 0.0, "refresh": None, "data": None}
_LANGSMITH_CACHE: dict = {"at": 0.0, "data": None}
TRACE_SPANS = [
    "advisory.answer_question",
    "advisory.node.guard",
    "advisory.node.plan",
    "advisory.node.tools",
    "advisory.node.compose",
    "tool.<name>",
    "llm.generate",
    "rag.retrieve",
    "rag.ask",
]
TRACED_COMPONENTS = [
    "LangGraph advisory workflow (guard → plan → conditional tools → compose)",
    "All 19 user-scoped advisory tools",
    "LLM provider chain attempts/fallbacks (Gemini → Groq → OpenRouter → OpenAI-compatible)",
    "AgenticRAG retrieval/synthesis and page-level citations",
    "Evaluation experiments with per-case feedback",
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _golden_path() -> Path:
    return BACKEND_DIR / "evaluation" / "golden_dataset.json"


def load_golden_metadata() -> dict:
    try:
        raw = json.loads(_golden_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raw = {}
    categories = {
        key: len(value)
        for key, value in raw.items()
        if isinstance(value, list)
    }
    # The two hallucination/guardrail scenarios live in run_eval and are included here.
    categories["hallucination_cases"] = 2
    labeled_cases = sum(categories.values())
    return {
        "file": "backend/evaluation/golden_dataset.json",
        "version": raw.get("version", "1.0"),
        "description": raw.get("description", ""),
        "curation": raw.get("curation", "Hand-curated deterministic cases with explicit expected labels."),
        "labeling": raw.get("labeling", "Each case has explicit expected outputs; no generative model judge."),
        "total_cases": raw.get("total_cases", 29),
        "total_cases_with_hallucination_checks": raw.get(
            "total_cases_with_hallucination_checks", labeled_cases
        ),
        "total_assertions": raw.get("total_assertions", 62),
        "categories": categories,
        "labeled_examples": labeled_cases,
    }


def _run_local_evaluation(refresh: bool = False) -> dict:
    """Run the deterministic evaluator in a clean subprocess and cache its result."""
    with _LOCK:
        if (
            not refresh
            and _EVAL_CACHE["data"] is not None
            and time.time() - _EVAL_CACHE["at"] <= 120
        ):
            return _EVAL_CACHE["data"]
    env = os.environ.copy()
    env.update({
        "MARKET_DATA_PROVIDER": "demo",
        "NEWS_PROVIDER": "demo",
        "FUNDAMENTALS_PROVIDER": "seed",
        "LANGSMITH_API_KEY": "",
        "LANGCHAIN_API_KEY": "",
        "LANGSMITH_TRACING": "false",
        "LANGCHAIN_TRACING_V2": "false",
    })
    started = time.perf_counter()
    try:
        proc = subprocess.run(
            [sys.executable, str(BACKEND_DIR / "evaluation" / "run_eval.py")],
            cwd=str(BACKEND_DIR),
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        output = (proc.stdout or "").strip()
        start = output.find("{")
        report = json.loads(output[start:]) if start >= 0 else {}
        evaluation = report.get("golden_dataset") or {}
        passed = int(report.get("passed", 0))
        failed = int(report.get("failed", 0))
        total = passed + failed
        cases = int(evaluation.get("cases", 0))
        avg_latency = round(elapsed_ms / cases, 1) if cases else None
        result = {
            "status": "ok" if proc.returncode == 0 else "failed",
            "executed_at": _now(),
            "passed": passed,
            "failed": failed,
            "total_assertions": total,
            "accuracy": report.get("accuracy"),
            "success_rate_pct": round(passed / total * 100, 1) if total else None,
            "cases": cases,
            "assertions": total,
            "duration_ms": elapsed_ms,
            "avg_latency_ms": avg_latency,
            "latency_basis": "Average time per golden case in the deterministic evaluator run.",
            "failures": report.get("failures", []),
            "categories": evaluation.get("categories", []),
            "curation": evaluation.get("curation"),
            "evaluation_framework": report.get("evaluation_framework"),
            "note": report.get("note"),
        }
    except Exception as exc:  # noqa: BLE001
        result = {
            "status": "error",
            "executed_at": _now(),
            "error": f"{type(exc).__name__}: {str(exc)[:240]}",
            "passed": 0,
            "failed": 0,
            "total_assertions": 0,
            "success_rate_pct": None,
            "avg_latency_ms": None,
            "failures": [],
        }
    with _LOCK:
        _EVAL_CACHE.update({"at": time.time(), "data": result})
    return result


def _iso(value) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _langsmith_snapshot(refresh: bool = False) -> dict:
    if not langsmith_enabled():
        return {
            "enabled": False,
            "provider": "LangSmith",
            "project": settings.langsmith_project,
            "endpoint": settings.langsmith_endpoint,
            "dataset": settings.langsmith_dataset_name,
            "experiment_prefix": settings.langsmith_eval_experiment,
            "status": "not_configured",
            "detail": "Set LANGSMITH_API_KEY/LANGCHAIN_API_KEY to enable tracing and remote evaluation metadata.",
            "experiment": None,
            "experiments": [],
            "dataset_examples": None,
            "api_error": None,
        }
    with _LOCK:
        if (
            not refresh
            and _LANGSMITH_CACHE["data"] is not None
            and time.time() - _LANGSMITH_CACHE["at"] <= 120
        ):
            return _LANGSMITH_CACHE["data"]
    snapshot = {
        "enabled": True,
        "provider": "LangSmith",
        "project": settings.langsmith_project,
        "endpoint": settings.langsmith_endpoint,
        "dataset": settings.langsmith_dataset_name,
        "experiment_prefix": settings.langsmith_eval_experiment,
        "status": "configured",
        "detail": "LangSmith tracing is configured; remote read metadata is best-effort.",
        "experiment": None,
        "experiments": [],
        "dataset_examples": None,
        "dataset_description": None,
        "api_error": None,
    }
    client = get_langsmith_client()
    if client is None:
        snapshot["status"] = "client_unavailable"
        snapshot["api_error"] = "LangSmith client could not be initialised."
    else:
        try:
            dataset = client.read_dataset(dataset_name=settings.langsmith_dataset_name)
            snapshot["dataset_description"] = getattr(dataset, "description", None)
            try:
                examples = list(
                    client.list_examples(dataset_name=settings.langsmith_dataset_name, limit=500)
                )
                snapshot["dataset_examples"] = len(examples)
            except Exception:
                snapshot["dataset_examples"] = getattr(dataset, "example_count", None)
            try:
                projects = list(client.list_projects(limit=50))
                experiments = []
                for project in projects:
                    name = getattr(project, "name", "") or ""
                    if name.startswith(settings.langsmith_eval_experiment):
                        experiments.append({
                            "name": name,
                            "id": str(getattr(project, "id", "")),
                            "created_at": _iso(getattr(project, "start_time", None) or getattr(project, "created_at", None)),
                            "run_count": getattr(project, "run_count", None),
                            "feedback_stats": getattr(project, "feedback_stats", None),
                        })
                experiments.sort(key=lambda item: item.get("created_at") or "", reverse=True)
                snapshot["experiments"] = experiments[:10]
                snapshot["experiment"] = experiments[0] if experiments else None
            except Exception as exc:  # noqa: BLE001
                snapshot["api_error"] = f"{type(exc).__name__}: {str(exc)[:240]}"
            snapshot["status"] = "connected"
        except Exception as exc:  # noqa: BLE001
            # Some workspace keys allow trace ingestion but not read endpoints.
            snapshot["status"] = "read_unavailable"
            snapshot["api_error"] = f"{type(exc).__name__}: {str(exc)[:240]}"
    with _LOCK:
        _LANGSMITH_CACHE.update({"at": time.time(), "data": snapshot})
    return snapshot


def build_admin_dashboard(refresh: bool = False) -> dict:
    golden = load_golden_metadata()
    evaluation = _run_local_evaluation(refresh=refresh)
    langsmith = _langsmith_snapshot(refresh=refresh)
    metrics = {
        "accuracy_pct": round((evaluation.get("accuracy") or 0) * 100, 1) if evaluation.get("accuracy") is not None else None,
        "success_rate_pct": evaluation.get("success_rate_pct"),
        "avg_latency_ms": evaluation.get("avg_latency_ms"),
        "golden_cases": golden.get("total_cases_with_hallucination_checks", golden.get("labeled_examples", 31)),
        "golden_assertions": golden.get("total_assertions", 62),
        "passed_assertions": evaluation.get("passed", 0),
        "failed_assertions": evaluation.get("failed", 0),
    }
    observations = {
        "provider": "LangSmith",
        "enabled": langsmith.get("enabled"),
        "status": langsmith.get("status"),
        "project": langsmith.get("project"),
        "endpoint": langsmith.get("endpoint"),
        "dataset": langsmith.get("dataset"),
        "experiment_prefix": langsmith.get("experiment_prefix"),
        "tracing_active": bool(langsmith.get("enabled") and langsmith.get("status") == "connected"),
        "trace_spans": TRACE_SPANS,
        "traced_components": TRACED_COMPONENTS,
        "langsmith": langsmith,
        "local_logging": [
            "Structured request logs with request IDs and duration",
            "Audit trail (auth, profile, holdings, imports, reports, deletions)",
            "Provider freshness/data labels and response citation/freshness checks",
        ],
    }
    framework = {
        "framework": "Deterministic golden evaluator + LangSmith dataset/experiment logging",
        "method": (
            "Deterministic Python rules/assertions score every golden case; LangSmith stores the "
            "31-example dataset and logs experiment runs with golden_pass and assertion_accuracy "
            "feedback per case. No generative LLM judge is used for deterministic cases."
        ),
        "live_evaluation": evaluation,
        "langsmith": langsmith,
    }
    return {
        "generated_at": _now(),
        "observability": observations,
        "evaluation": framework,
        "golden_dataset": golden,
        "metrics": metrics,
        "disclaimer": (
            "Evaluation metrics are deterministic quality checks for this application's rules and "
            "grounded workflows; they are not a guarantee of investment performance or suitability."
        ),
    }
