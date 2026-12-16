from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, Query

from ..agents.advisory import TOOL_DEFINITIONS, tool_catalog
from ..agents.llm import available_providers
from ..agents.team import specialist_catalog
from ..config import DISCLAIMER, settings
from ..db import db_dependency
from ..deps import get_current_user
from ..runtime import runtime_info
from ..services.market_data import iso, provider_status
from ..services.observability import langsmith_enabled

router = APIRouter(prefix="/api/system", tags=["system"])


@router.get("/status")
def status(user: dict = Depends(get_current_user)):
    llm = available_providers()
    return {
        "app": settings.app_name,
        "environment": settings.environment,
        "providers": provider_status(),
        "runtime": runtime_info(),
        "llm": llm,
        "advisory_tools": tool_catalog(),
        "agent_team": specialist_catalog(),
        "mcp": {
            "endpoint": "/api/mcp",
            "transport": "JSON-RPC 2.0 over HTTP",
            "tools_count": len(TOOL_DEFINITIONS),
            "authentication": "Bearer JWT",
        },
        "observability": {
            "provider": "LangSmith",
            "enabled": langsmith_enabled(),
            "project": settings.langsmith_project,
            "traces": [
                "advisory.answer_question",
                "advisory.node.guard",
                "advisory.node.plan",
                "advisory.node.tools",
                "advisory.node.compose",
                "tool.<name>",
                "llm.generate",
                "rag.retrieve",
                "rag.ask",
            ],
            "evaluation": {
                "framework": "LangSmith dataset + experiment runs with deterministic evaluators",
                "dataset": settings.langsmith_dataset_name,
                "experiment": settings.langsmith_eval_experiment,
                "golden_cases": 29,
                "golden_assertions": 62,
            },
        },
        "features": {
            "langgraph_advisory": True,
            "langgraph_checkpointer": "MemorySaver",
            "mcp_server": "HTTP JSON-RPC MCP bridge exposing user-scoped advisory tools",
            "agent_specialists": "Deterministic specialist routing (portfolio, risk, research, RAG, schemes, MF, health, retirement, insurance, assets) with shared LangGraph state",
            "rag_retrieval": "Hybrid vector + keyword fusion with lexical reranking and latest-FY priority",
            "llm_mode": (
                "multi-provider fallback (Gemini/Groq/OpenRouter/OpenAI) with deterministic grounded fallback"
                if llm["configured"]
                else "deterministic grounded composition (no LLM key configured)"
            ),
            "rag": (
                "AgenticRAG (multi-query plan, ChromaDB vector index, keyword fallback, "
                "latest-report prioritisation) over a local hash-verified PDF cache"
            ),
            "report_ingestion": "Manifest-driven annual/relevant report sync with latest-year prioritisation",
            "trade_execution": False,
            "exchanges": ["NSE", "BSE"],
        },
        "checked_at": iso(),
        "disclaimer": DISCLAIMER,
    }


@router.get("/audit")
def audit_log(
    limit: int = Query(50, ge=1, le=200),
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    rows = conn.execute(
        "SELECT action, detail, ip, created_at FROM audit_logs WHERE user_id=? ORDER BY id DESC LIMIT ?",
        (user["id"], limit),
    ).fetchall()
    return {"logs": [dict(row) for row in rows], "count": len(rows)}
