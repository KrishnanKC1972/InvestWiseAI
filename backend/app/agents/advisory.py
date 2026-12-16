from __future__ import annotations

import json
import logging
import re
import sqlite3
import time
from typing import Callable, TypedDict

try:
    from langgraph.graph import END, START, StateGraph
except ImportError:  # e.g. native deps blocked by an Application Control policy
    END = START = StateGraph = None

try:
    from langgraph.checkpoint.memory import MemorySaver
except Exception:  # pragma: no cover - optional
    MemorySaver = None

from ..config import DISCLAIMER, settings
from ..services.analysis import analyse_stock_risk, build_recommendation
from ..services.demo_data import COMPANY_NAMES
from ..services.fundamentals import get_fundamentals
from ..services.market_data import get_indices, get_quote, iso
from ..services.news import get_news, get_portfolio_news
from ..services.observability import trace_run
from ..services.portfolio import value_holdings
from ..services.reports import list_reports, search_reports
from ..services.risk import assess
from ..services.schemes import list_schemes
from .llm import DISCLAIMER as LLM_DISCLAIMER
from .llm import SYSTEM_PROMPT, generate
from .team import select_specialists, specialist_catalog
from .tool_runtime import ToolRuntime

logger = logging.getLogger("investwise.advisory")

TRADE_WORDS = {
    "execute trade", "place order", "buy for me", "sell for me", "guaranteed return",
    "guarantee me", "risk-free profit", "assure me",
}
STOPWORDS = {
    "what", "which", "should", "about", "there", "their", "would", "could", "please",
    "tell", "show", "give", "with", "from", "this", "that", "have", "does", "your",
    "portfolio", "stock", "stocks", "analysis", "recommend", "news", "report", "reports",
    "annual", "compare", "scheme", "schemes", "risk", "review", "hold", "sell", "buy",
    "current", "price", "financial", "fundamental", "india", "investment", "invest",
}

# User-scoped tools shared by the LangGraph advisory agent and the MCP endpoint.
# Each entry documents the deterministic service it wraps and its JSON schema.
TOOL_DEFINITIONS: dict[str, dict] = {
    "get_investor_profile": {
        "description": "Return the authenticated investor's profile and risk assessment.",
        "category": "profile",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    "get_portfolio_holdings": {
        "description": "Return the user's holdings, valuation, allocation and concentration.",
        "category": "portfolio",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    "get_current_stock_price": {
        "description": "Return a labelled quote (delayed/simulated/unavailable) for a symbol.",
        "category": "market",
        "input_schema": {
            "type": "object",
            "properties": {"symbol": {"type": "string", "minLength": 1}},
            "required": ["symbol"],
            "additionalProperties": False,
        },
    },
    "get_company_financial_metrics": {
        "description": "Return deterministic financial metrics with period and source.",
        "category": "fundamentals",
        "input_schema": {
            "type": "object",
            "properties": {"symbol": {"type": "string", "minLength": 1}},
            "required": ["symbol"],
            "additionalProperties": False,
        },
    },
    "retrieve_annual_report": {
        "description": "Search the user's cached annual reports for a cited passage.",
        "category": "documents",
        "input_schema": {
            "type": "object",
            "properties": {"symbol": {"type": "string", "minLength": 1}},
            "required": ["symbol"],
            "additionalProperties": False,
        },
    },
    "retrieve_company_news": {
        "description": "Return classified, deduplicated headlines for a symbol or portfolio.",
        "category": "news",
        "input_schema": {
            "type": "object",
            "properties": {"symbol": {"type": "string"}},
            "additionalProperties": False,
        },
    },
    "analyze_stock_risk": {
        "description": "Return the rule-based risk score and category-level risks.",
        "category": "risk",
        "input_schema": {
            "type": "object",
            "properties": {"symbol": {"type": "string", "minLength": 1}},
            "required": ["symbol"],
            "additionalProperties": False,
        },
    },
    "generate_stock_recommendation": {
        "description": "Return the research classification with evidence and suitability.",
        "category": "recommendation",
        "input_schema": {
            "type": "object",
            "properties": {"symbol": {"type": "string", "minLength": 1}},
            "required": ["symbol"],
            "additionalProperties": False,
        },
    },
    "compare_investment_schemes": {
        "description": "Return a suitability-aware scheme comparison for the investor.",
        "category": "schemes",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    "get_portfolio_performance": {
        "description": "Return portfolio return, benchmark context and data freshness.",
        "category": "portfolio",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    "market_indices": {
        "description": "Return current market index context with data labels.",
        "category": "market",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    "get_mutual_fund_summary": {
        "description": "Return authenticated user's mutual-fund holdings, analysis, allocation and actions.",
        "category": "mutual_funds",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    "get_financial_health_summary": {
        "description": "Return consolidated net worth, allocation analysis, ratios, recommendations and executive summary.",
        "category": "wealth",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    "get_retirement_projection": {
        "description": "Return retirement profile completeness, scenarios, spouse-income sensitivity and age guidance.",
        "category": "retirement",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    "get_insurance_coverage": {
        "description": "Return health/life insurance cover, premiums, policy types and investment-policy values.",
        "category": "insurance",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    "get_other_assets_summary": {
        "description": "Return other assets including deposits, provident funds, ULIPs, gold, unlisted and business investments.",
        "category": "assets",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    "get_property_summary": {
        "description": "Return real-estate properties, ownership-attributable values, loans and occupancy context.",
        "category": "properties",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    "get_loan_summary": {
        "description": "Return loan outstanding, EMI, interest, ratios and recommendations.",
        "category": "loans",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    "get_current_gold_rate": {
        "description": "Return current INR per gram gold rate for a requested carat purity.",
        "category": "gold",
        "input_schema": {
            "type": "object",
            "properties": {
                "carat": {"type": "integer", "minimum": 1, "maximum": 24, "default": 22}
            },
            "additionalProperties": False,
        },
    },
}

_CHECKPOINTER = MemorySaver() if MemorySaver is not None else None


class AdvisoryState(TypedDict, total=False):
    user_id: str
    question: str
    history: list[dict]
    conversation_id: str
    blocked: bool
    intents: list[str]
    symbols: list[str]
    selected_tools: list[dict]
    specialists: list[str]
    profile: dict | None
    assessment: dict | None
    context: dict
    citations: list[dict]
    tools_used: list[str]
    errors: list[str]
    response_checks: dict
    answer: str
    llm_provider: str
    llm_error: str | None


class _SequentialGraph:
    """Fallback runner used only when langgraph cannot be imported."""

    def __init__(self, guard, plan, run_tools, compose, route_after_plan):
        self._guard = guard
        self._plan = plan
        self._run_tools = run_tools
        self._compose = compose
        self._route_after_plan = route_after_plan

    def invoke(self, state: AdvisoryState, config: dict | None = None) -> AdvisoryState:
        state = self._guard(state)
        if state.get("blocked"):
            return state
        state = self._plan(state)
        if self._route_after_plan(state) == "tools":
            state = self._run_tools(state)
        return self._compose(state)


def _profile(conn: sqlite3.Connection, user_id: str) -> tuple[dict | None, dict | None]:
    row = conn.execute("SELECT * FROM profiles WHERE user_id=?", (user_id,)).fetchone()
    if not row:
        return None, None
    data = dict(row)
    data["goals"] = json.loads(data.pop("goals_json") or "[]")
    data["risk_answers"] = json.loads(data.pop("risk_answers_json") or "{}")
    data.pop("risk_rationale_json", None)
    return data, assess(data)


def _detect_symbols(question: str, known: list[str]) -> list[str]:
    upper = question.upper()
    found = []
    for symbol in known:
        if re.search(rf"\b{re.escape(symbol)}\b", upper):
            found.append(symbol)
    for symbol, name in COMPANY_NAMES.items():
        if name.upper().split(" LTD")[0] in upper and symbol not in found:
            found.append(symbol)
    return found[:4]


def _is_trade_request(question: str) -> bool:
    text = question.lower()
    return any(phrase in text for phrase in TRADE_WORDS)


def _citation(label: str, source: str, period: str | None, data_type: str | None = None, url: str | None = None) -> dict:
    return {
        "label": label,
        "source": source,
        "period": period,
        "data_type": data_type,
        "url": url,
    }


def _dedupe_citations(citations: list[dict]) -> list[dict]:
    deduped = []
    seen = set()
    for citation in citations:
        key = (citation.get("label"), citation.get("source"), citation.get("period"))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(citation)
    return deduped[:18]


def _run_with_retry(fn: Callable, retries: int = 1) -> object:
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            return fn()
        except Exception as exc:  # tool-level retry for transient provider errors
            last = exc
            if attempt < retries:
                time.sleep(0.05)
    raise last  # type: ignore[misc]


def build_graph(conn: sqlite3.Connection, user_id: str):
    runtime = ToolRuntime(conn, user_id)
    bundles = runtime.bundles
    portfolio_cache = runtime.portfolio_cache
    profile_cache = runtime.profile_cache
    current_question = runtime.current_question
    dispatch = runtime.dispatch

    # --- Graph nodes --------------------------------------------------------
    def guard(state: AdvisoryState) -> AdvisoryState:
        question = state["question"].strip()
        if _is_trade_request(question):
            return {
                **state,
                "blocked": True,
                "answer": (
                    "I cannot execute trades or guarantee returns. I can compare evidence, explain risks, "
                    "and prepare a research checklist for you to review. No order has been placed.\n\n"
                    + DISCLAIMER
                ),
                "citations": [],
                "tools_used": [],
                "selected_tools": [],
                "specialists": [],
                "errors": [],
            }
        return {**state, "blocked": False}

    def plan(state: AdvisoryState) -> AdvisoryState:
        question = state["question"]
        current_question["value"] = question
        lower = question.lower()
        holdings = [dict(r) for r in conn.execute(
            "SELECT DISTINCT symbol FROM holdings WHERE user_id=?", (user_id,)
        ).fetchall()]
        known = [r["symbol"] for r in holdings]
        symbols = _detect_symbols(question, known)
        context_text = question
        if len(question.strip()) < 25 and state.get("history"):
            previous = [m for m in state["history"] if m["role"] == "user"]
            if previous:
                context_text = previous[-1]["content"] + " " + question
        intents: list[str] = []

        if symbols:
            intents.append("stock")
        if any(word in lower for word in ["portfolio", "overall", "allocation", "diversif", "holding", "value", "return"]):
            intents.append("portfolio")
        if any(word in lower for word in ["risk", "exposure", "concentration", "volatil", "drawdown"]):
            intents.append("risk")
        if any(word in lower for word in ["news", "headline", "announcement", "update"]):
            intents.append("news")
        if any(word in lower for word in ["report", "annual", "filing", "auditor", "document"]):
            intents.append("reports")
        if any(word in lower for word in ["scheme", "fixed deposit", " fd ", "g-sec", "treasury", "recurring deposit", "compare"]):
            intents.append("schemes")
        if any(word in lower for word in ["mutual fund", "mutual funds", " nav", "nav ", "folio", "sip", " mf "]):
            intents.append("mutual_funds")
        if any(word in lower for word in ["net worth", "financial health", "allocation", "emergency fund", "liquidity", "ratio", "wealth", "asset mix"]):
            intents.append("wealth")
        if any(word in lower for word in ["retirement", "retire", "corpus", "pension", "nps", "annuity", "epf", "ppf", "vpf"]):
            intents.append("retirement")
        if any(word in lower for word in ["insurance", "health cover", "life cover", "policy", "premium", "sum insured", "ulip"]):
            intents.append("insurance")
        if any(word in lower for word in ["gold", "fixed deposit", " fd ", "unlisted", "hospital investment", "commercial investment", "other asset", "other assets"]):
            intents.append("assets")
        if any(word in lower for word in ["property", "properties", "real estate", "rent", "land", "apartment"]):
            intents.append("properties")
        if any(word in lower for word in ["loan", "loans", "emi", "mortgage", "liability", "liabilities"]):
            intents.append("loans")
        if "gold" in lower:
            intents.append("gold")
        if any(word in lower for word in ["buy", "sell", "recommend", "analyse", "analyze", "review", "hold", "valuation"]):
            if "stock" not in intents:
                intents.append("stock")
                if not symbols:
                    symbols = known[:3]
        if not intents:
            intents = ["portfolio"] if known else ["general"]
        if not symbols and "stock" in intents:
            symbols = known[:3]

        selected: list[dict] = [{"name": "get_investor_profile", "args": {}}]
        needs_portfolio = bool(known) and any(i in intents for i in ["portfolio", "risk", "stock", "news", "schemes"])
        if needs_portfolio:
            selected.append({"name": "get_portfolio_holdings", "args": {}})
            selected.append({"name": "get_portfolio_performance", "args": {}})
        if "stock" in intents:
            for symbol in symbols[:3]:
                selected.extend([
                    {"name": "get_current_stock_price", "args": {"symbol": symbol}},
                    {"name": "get_company_financial_metrics", "args": {"symbol": symbol}},
                    {"name": "analyze_stock_risk", "args": {"symbol": symbol}},
                    {"name": "generate_stock_recommendation", "args": {"symbol": symbol}},
                ])
        if "risk" in intents:
            for symbol in symbols[:4]:
                if not any(t["name"] == "analyze_stock_risk" and t["args"].get("symbol") == symbol for t in selected):
                    selected.append({"name": "analyze_stock_risk", "args": {"symbol": symbol}})
        if "news" in intents:
            if symbols:
                for symbol in symbols[:4]:
                    selected.append({"name": "retrieve_company_news", "args": {"symbol": symbol}})
            else:
                selected.append({"name": "retrieve_company_news", "args": {}})
        if "reports" in intents:
            for symbol in symbols[:2]:
                selected.append({"name": "retrieve_annual_report", "args": {"symbol": symbol}})
        if "schemes" in intents:
            selected.append({"name": "compare_investment_schemes", "args": {}})
        if "mutual_funds" in intents:
            selected.append({"name": "get_mutual_fund_summary", "args": {}})
        if "wealth" in intents:
            selected.append({"name": "get_financial_health_summary", "args": {}})
        if "retirement" in intents:
            selected.append({"name": "get_retirement_projection", "args": {}})
        if "insurance" in intents:
            selected.append({"name": "get_insurance_coverage", "args": {}})
        if "assets" in intents:
            selected.append({"name": "get_other_assets_summary", "args": {}})
        if "properties" in intents:
            selected.append({"name": "get_property_summary", "args": {}})
        if "loans" in intents:
            selected.append({"name": "get_loan_summary", "args": {}})
        if "gold" in intents:
            carat_match = re.search(r"\b(\d{1,2})\s*(?:k|karat|carat)\b", lower)
            carat = int(carat_match.group(1)) if carat_match else 22
            if not 1 <= carat <= 24:
                carat = 22
            selected.append({"name": "get_current_gold_rate", "args": {"carat": carat}})
        if "general" in intents and not known:
            selected.append({"name": "market_indices", "args": {}})

        unique_intents = list(dict.fromkeys(intents))
        return {
            **state,
            "intents": unique_intents,
            "symbols": symbols[:4],
            "selected_tools": selected,
            "specialists": select_specialists(unique_intents),
            "errors": [],
            "tools_used": [],
            "context": {},
            "citations": [],
            "question": question,
        }

    def route_after_plan(state: AdvisoryState) -> str:
        return "tools" if state.get("selected_tools") else "compose"

    def run_tools(state: AdvisoryState) -> AdvisoryState:
        context: dict = {}
        citations: list[dict] = []
        tools_used: list[str] = []
        errors: list[str] = []
        news_items: list[dict] = []
        stock_bundles: list[dict] = []
        extended_context_keys = {
            "get_mutual_fund_summary": "mutual_funds",
            "get_financial_health_summary": "financial_health",
            "get_retirement_projection": "retirement",
            "get_insurance_coverage": "insurance",
            "get_other_assets_summary": "other_assets",
            "get_property_summary": "properties",
            "get_loan_summary": "loans",
            "get_current_gold_rate": "gold_rate",
        }

        for spec in state.get("selected_tools", []):
            name = spec["name"]
            args = spec.get("args") or {}
            fn = dispatch.get(name)
            if fn is None:
                errors.append(f"unknown tool {name}")
                continue
            with trace_run(
                f"tool.{name}",
                run_type="tool",
                inputs=args,
                metadata={
                    "tool": name,
                    "category": TOOL_DEFINITIONS.get(name, {}).get("category"),
                    "user_id": user_id,
                    "conversation_id": state.get("conversation_id"),
                },
                tags=["tool", "user_scoped", "advisory"],
            ) as span:
                try:
                    result = _run_with_retry(lambda: fn(**args))
                    span.add_outputs({
                        "ok": True,
                        "result_keys": sorted(result.keys())[:40] if isinstance(result, dict) else None,
                        "result_type": type(result).__name__,
                    })
                except Exception as exc:
                    errors.append(f"{name} failed: {str(exc)[:140]}")
                    logger.warning("advisory_tool_failed tool=%s error=%s", name, str(exc)[:180])
                    span.end(error=f"{type(exc).__name__}: {exc}")
                    continue
            tools_used.append(name)

            if name == "get_investor_profile":
                assessment = result.get("assessment")
                profile = result.get("profile") or {}
                context["profile"] = {
                    "risk_category": result.get("risk_category"),
                    "tolerance_score": assessment["tolerance_score"] if assessment else None,
                    "capacity_score": assessment["capacity_score"] if assessment else None,
                    "horizon_years": profile.get("horizon_years"),
                    "liquidity_need": profile.get("liquidity_need"),
                    "goals": profile.get("goals"),
                    "has_profile": result.get("has_profile"),
                }
                if assessment:
                    citations.append(_citation(
                        "Investor risk assessment", assessment["methodology"], "current profile", "calculated"
                    ))
            elif name == "get_portfolio_holdings":
                context.setdefault("portfolio", {}).update({
                    "summary": result["summary"],
                    "allocation_by_sector": result["allocation"]["by_sector"][:6],
                    "top_holdings": result["allocation"]["by_stock"][:6],
                    "concentration": result["concentration"],
                    "data_status": result["data_status"],
                    "holdings": result["holdings"],
                })
                citations.append(_citation(
                    "Portfolio valuation", "Deterministic calculation over user holdings and labelled quotes",
                    "current", "calculated",
                ))
            elif name == "get_portfolio_performance":
                context.setdefault("portfolio", {}).update({
                    "benchmark": result["benchmark"],
                    "realized_pnl": result.get("realized_pnl"),
                })
            elif name == "get_current_stock_price":
                symbol = args["symbol"]
                bundle = bundles.get(symbol, {})
                quote = bundle.get("quote", {})
                citations.append(_citation(
                    f"{symbol} quote", quote.get("source"), quote.get("as_of"), quote.get("data_type")
                ))
            elif name == "get_company_financial_metrics":
                symbol = args["symbol"]
                fundamentals = bundles.get(symbol, {}).get("fundamentals", {})
                citations.append(_citation(
                    f"{symbol} fundamentals", fundamentals.get("source"),
                    fundamentals.get("period"), fundamentals.get("data_type"),
                ))
            elif name == "analyze_stock_risk":
                symbol = args["symbol"]
                stock_bundles.append(bundles.get(symbol, {}))
            elif name == "generate_stock_recommendation":
                pass  # assembled below from the bundle
            elif name == "retrieve_company_news":
                items = result.get("items", [])
                news_items.extend(items)
                for item in items[:3]:
                    citations.append(_citation(
                        f"News: {item.get('title', '')[:90]}",
                        item.get("source") or "news provider", item.get("published_at"),
                        item.get("data_type"), item.get("url"),
                    ))
            elif name == "retrieve_annual_report":
                symbol = args["symbol"]
                context.setdefault("reports", {})["search"] = result.get("search")
                context["reports"]["available"] = result.get("available")
                for found in (result.get("search") or {}).get("results", [])[:4]:
                    citations.append(_citation(
                        found["citation"], "User-supplied annual report", found["financial_year"],
                        "user_supplied_document", found.get("source_url"),
                    ))
            elif name == "compare_investment_schemes":
                context["schemes"] = {
                    "schemes": [
                        {
                            "name": s["name"], "return_range": s["return_range"],
                            "return_type": s["return_type"], "risk_level": s["risk_level"],
                            "liquidity": s["liquidity"], "lock_in": s["lock_in"],
                            "tax_treatment": s["tax_treatment"],
                            "suitability_score": s["suitability_score"],
                            "suitability_label": s["suitability_label"],
                            "reasons": s["suitability_reasons"],
                            "warnings": s["warnings"][:3],
                            "source": s["source"],
                        }
                        for s in result["schemes"][:6]
                    ],
                    "methodology": result["methodology"],
                    "as_of": result["as_of"],
                }
                citations.append(_citation(
                    "Investment scheme comparison",
                    "Issuer-verification required; illustrative reference data",
                    result["as_of"], "illustrative_reference",
                ))
            elif name == "market_indices":
                context["market_indices"] = result
            elif name in extended_context_keys:
                context[extended_context_keys[name]] = result
                citations.append(_citation(
                    name.replace("_", " "),
                    "Deterministic user-scoped capability",
                    "current",
                    "calculated",
                ))

        # Assemble per-stock evidence once, regardless of how many stock tools ran.
        if stock_bundles:
            deduped_bundles = []
            seen = set()
            for bundle in stock_bundles:
                if bundle and bundle.get("symbol") not in seen:
                    seen.add(bundle.get("symbol"))
                    deduped_bundles.append(bundle)
            stock_bundles = deduped_bundles
            context["stocks"] = [
                {
                    "symbol": b["symbol"],
                    "company_name": b["fundamentals"].get("company_name"),
                    "quote": {
                        "price": b["quote"].get("price"),
                        "change_pct": b["quote"].get("change_pct"),
                        "as_of": b["quote"].get("as_of"),
                        "source": b["quote"].get("source"),
                        "data_type": b["quote"].get("data_type"),
                        "is_stale": b["quote"].get("is_stale"),
                    },
                    "fundamentals": {
                        "period": b["fundamentals"].get("period"),
                        "source": b["fundamentals"].get("source"),
                        "data_type": b["fundamentals"].get("data_type"),
                        "values": b["fundamentals"].get("values"),
                    },
                    "risk": {
                        "score": b["risk"]["risk_score"],
                        "classification": b["risk"]["risk_classification"],
                        "top_risks": b["risk"]["risks"][:5],
                    },
                    "recommendation": {
                        "classification": b["recommendation"]["classification"],
                        "confidence": b["recommendation"]["confidence"],
                        "rationale": b["recommendation"]["rationale"],
                        "suitability": b["recommendation"]["investor_suitability"],
                        "monitoring": b["recommendation"]["monitoring_conditions"][:4],
                        "score": b["recommendation"]["score"],
                    },
                    "news": {},
                }
                for b in stock_bundles
            ]
            context["stock_risks"] = [
                {
                    "symbol": b["symbol"],
                    "score": b["risk"]["risk_score"],
                    "classification": b["risk"]["risk_classification"],
                    "categories": b["risk"]["risk_categories"],
                    "top_risks": b["risk"]["risks"][:3],
                }
                for b in stock_bundles
            ]

        if "news" in state.get("intents", []):
            if news_items:
                news_items.sort(key=lambda x: x.get("published_at", ""), reverse=True)
                context["news"] = {
                    "items": news_items[:10],
                    "note": "Headlines are classified, not verified facts.",
                }
            elif context.get("portfolio"):
                known_symbols = [h["symbol"] for h in (portfolio_cache.get("holdings") or [])]
                try:
                    portfolio_news = get_portfolio_news(known_symbols)
                    context["news"] = portfolio_news
                    for item in portfolio_news.get("items", [])[:6]:
                        citations.append(_citation(
                            f"News: {item.get('title', '')[:90]}",
                            item.get("source") or "news provider", item.get("published_at"),
                            item.get("data_type"), item.get("url"),
                        ))
                    tools_used.append("retrieve_company_news")
                except Exception as exc:
                    errors.append(f"news tool failed: {str(exc)[:140]}")

        context["data_policy"] = (
            "Delayed, simulated, illustrative and user-supplied data are labelled as such. "
            "Missing data is not estimated."
        )
        context["errors"] = errors
        return {
            **state,
            "profile": profile_cache.get("profile"),
            "assessment": profile_cache.get("assessment"),
            "context": context,
            "citations": _dedupe_citations(citations),
            "tools_used": list(dict.fromkeys(tools_used)),
            "errors": errors,
        }

    def compose(state: AdvisoryState) -> AdvisoryState:
        context = state.get("context", {})
        history = state.get("history", [])
        history_text = "\n".join(
            f"{m['role']}: {m['content'][:500]}" for m in history[-6:]
        )
        specialists = ", ".join(state.get("specialists") or []) or "(general advisory)"
        user_prompt = (
            f"QUESTION:\n{state['question']}\n\n"
            f"ACTIVE_SPECIALIST_ROLES:\n{specialists}\n\n"
            f"RECENT CONVERSATION:\n{history_text or '(none)'}\n\n"
            f"TOOL_CONTEXT (JSON):\n{json.dumps(context, default=str)[:14000]}\n\n"
            "Answer using only this context. Use the relevant specialist perspectives where supported "
            "by the tool context. Cite sources and periods. Do not add facts. If data is missing, ask "
            "for the missing input."
        )
        citations = state.get("citations", [])
        result = generate(SYSTEM_PROMPT, user_prompt)
        if result and result.text:
            answer, checks = _validate_and_finalise(result.text.strip(), state, citations)
            return {
                **state,
                "answer": answer,
                "response_checks": checks,
                "llm_provider": f"{result.provider}:{result.model}",
                "llm_error": None,
            }
        llm_error = result.error if result else None
        answer = deterministic_answer(state)
        answer, checks = _validate_and_finalise(answer, state, citations)
        if llm_error:
            answer += (
                f"\n\n> LLM provider unavailable ({llm_error}). The answer above was composed "
                "deterministically from the retrieved tool context."
            )
        return {
            **state,
            "answer": answer,
            "response_checks": checks,
            "llm_provider": "deterministic",
            "llm_error": llm_error,
        }

    def _trace_node(node_name: str, fn: Callable):
        def traced(state: AdvisoryState) -> AdvisoryState:
            with trace_run(
                f"advisory.node.{node_name}",
                run_type="chain",
                inputs={
                    "question": state.get("question"),
                    "conversation_id": state.get("conversation_id"),
                    "history_turns": len(state.get("history") or []),
                },
                metadata={
                    "node": node_name,
                    "user_id": user_id,
                    "specialists": state.get("specialists") or [],
                },
                tags=["agent", "langgraph", "node", node_name],
            ) as span:
                output = fn(state)
                tools = output.get("selected_tools") or []
                span.add_outputs({
                    "blocked": output.get("blocked"),
                    "intents": output.get("intents"),
                    "specialists": output.get("specialists"),
                    "selected_tools": [
                        tool.get("name") if isinstance(tool, dict) else tool for tool in tools
                    ],
                    "tools_used": output.get("tools_used"),
                    "citations_count": len(output.get("citations") or []),
                    "errors": output.get("errors"),
                    "llm_provider": output.get("llm_provider"),
                    "answer_preview": (output.get("answer") or "")[:1200],
                })
                return output
        return traced

    guard = _trace_node("guard", guard)
    plan = _trace_node("plan", plan)
    run_tools = _trace_node("tools", run_tools)
    compose = _trace_node("compose", compose)

    if StateGraph is None:
        return _SequentialGraph(guard, plan, run_tools, compose, route_after_plan)

    graph = StateGraph(AdvisoryState)
    graph.add_node("guard", guard)
    graph.add_node("plan", plan)
    graph.add_node("tools", run_tools)
    graph.add_node("compose", compose)
    graph.add_edge(START, "guard")
    graph.add_conditional_edges(
        "guard",
        lambda state: END if state.get("blocked") else "plan",
        {END: END, "plan": "plan"},
    )
    graph.add_conditional_edges(
        "plan",
        route_after_plan,
        {"tools": "tools", "compose": "compose"},
    )
    graph.add_edge("tools", "compose")
    graph.add_edge("compose", END)
    if _CHECKPOINTER is not None:
        return graph.compile(checkpointer=_CHECKPOINTER)
    return graph.compile()


def _validate_and_finalise(answer: str, state: AdvisoryState, citations: list[dict]) -> tuple[str, dict]:
    """Ensure citations and the risk disclaimer are present, and record checks."""
    text = (answer or "").rstrip()
    added_citations = False
    if citations and "Sources and periods" not in text:
        lines = ["\n**Sources and periods**"]
        for citation in citations[:12]:
            lines.append(
                f"- {citation.get('label')}: {citation.get('source')} "
                f"({citation.get('period') or 'period not stated'})."
            )
        text += "\n".join(lines)
        added_citations = True
    if DISCLAIMER not in text:
        text += f"\n\n_{DISCLAIMER}_"
    checks = {
        "has_citations": bool(citations) and ("Sources and periods" in text or added_citations),
        "citation_count": len(citations),
        "has_disclaimer": DISCLAIMER in text,
        "tools_used": state.get("tools_used", []),
        "data_freshness": _freshness_summary(state.get("context", {})),
    }
    return text, checks


def _freshness_summary(context: dict) -> dict:
    portfolio = context.get("portfolio") or {}
    data_status = portfolio.get("data_status") or {}
    stocks = context.get("stocks") or []
    return {
        "portfolio_quote_flags": data_status,
        "stock_data_types": {
            s.get("symbol"): (s.get("quote") or {}).get("data_type") for s in stocks
        },
        "fundamentals_periods": {
            s.get("symbol"): (s.get("fundamentals") or {}).get("period") for s in stocks
        },
    }


def deterministic_answer(state: AdvisoryState) -> str:
    context = state.get("context", {})
    intents = state.get("intents", [])
    profile = context.get("profile", {})
    lines: list[str] = []
    sources: list[str] = []

    if profile.get("risk_category"):
        lines.append(
            f"**Your risk classification:** {profile['risk_category']} "
            f"(tolerance {profile.get('tolerance_score')}/100, capacity {profile.get('capacity_score')}/100)."
        )
    else:
        lines.append(
            "**Your risk profile is incomplete.** Complete the questionnaire before acting on suitability statements."
        )

    portfolio = context.get("portfolio")
    if portfolio and any(i in intents for i in ["portfolio", "risk", "stock"]):
        summary = portfolio["summary"]
        lines.append("\n**Portfolio snapshot**")
        lines.append(
            f"- Invested: INR {summary.get('total_invested', 0):,.0f}; market value of priced holdings: "
            f"INR {summary.get('total_market_value', 0):,.0f}."
        )
        pnl_pct = summary.get("unrealized_pnl_pct")
        if pnl_pct is None:
            lines.append("- Unrealised return is unavailable because some prices are missing.")
        else:
            lines.append(
                f"- Unrealised P/L: INR {summary.get('unrealized_pnl', 0):,.0f} ({pnl_pct:+.2f}%). "
                f"Price coverage: {summary.get('coverage_pct', 0):.0f}%."
            )
        if summary.get("unavailable_count"):
            lines.append(
                f"- {summary['unavailable_count']} holding(s) have no validated price and are excluded from market value."
            )
        sectors = portfolio.get("allocation_by_sector", [])[:4]
        if sectors:
            lines.append(
                "- Sector mix: " + ", ".join(f"{s['sector']} {s['weight_pct']:.1f}%" for s in sectors)
                + "."
            )
        concentration = portfolio.get("concentration", {})
        warnings = concentration.get("warnings") or []
        lines.append(f"- Concentration level: {concentration.get('level')}; HHI {concentration.get('hhi')}.")
        if warnings:
            lines.append("- Concentration warnings: " + " ".join(warnings))
        benchmark = portfolio.get("benchmark") or {}
        if benchmark.get("available"):
            lines.append(
                f"- NIFTY 50 one-year return: {benchmark.get('benchmark_return_pct')}%. This is directional only; "
                "your portfolio return is since purchase, so periods do not match."
            )
        stale = portfolio.get("data_status", {}).get("stale_count", 0)
        simulated = portfolio.get("data_status", {}).get("simulated_count", 0)
        if stale or simulated:
            lines.append(f"- Data flags: {stale} stale quote(s), {simulated} simulated quote(s). Check the labels.")
        sources.append("Portfolio valuation: deterministic calculation over labelled quotes and your holdings (current).")

    stocks = context.get("stocks") or []
    if stocks:
        lines.append("\n**Stock evidence**")
        for stock in stocks:
            quote = stock.get("quote", {})
            recommendation = stock.get("recommendation", {})
            risk = stock.get("risk", {})
            price = quote.get("price")
            price_text = f"INR {price:,.2f}" if price is not None else "price unavailable"
            lines.append(
                f"- **{stock['symbol']}** — {price_text} ({quote.get('data_type') or 'unknown data'}). "
                f"Research label: **{recommendation.get('classification')}** "
                f"(confidence {recommendation.get('confidence')}). Risk: **{risk.get('classification')}** "
                f"({risk.get('score')}/100)."
            )
            why = recommendation.get("rationale") or []
            if why:
                lines.append("  - Evidence: " + " ".join(why[:3]))
            lines.append(f"  - Suitability: {recommendation.get('suitability')}")
            fundamentals = stock.get("fundamentals", {})
            lines.append(
                f"  - Fundamentals source: {fundamentals.get('source')} | period: {fundamentals.get('period')} | "
                f"type: {fundamentals.get('data_type')}."
            )
            if quote.get("is_stale"):
                lines.append("  - Warning: this quote is stale; do not treat it as current.")
            sources.append(
                f"{stock['symbol']} fundamentals: {fundamentals.get('source')} ({fundamentals.get('period')})."
            )
            sources.append(f"{stock['symbol']} quote: {quote.get('source')} at {quote.get('as_of')}.")

    if "risk" in intents and context.get("stock_risks"):
        lines.append("\n**Risk review priorities**")
        for item in context["stock_risks"]:
            lines.append(
                f"- {item['symbol']}: {item['classification']} ({item['score']}/100). "
                f"Categories: {', '.join(item.get('categories') or ['none triggered'])}."
            )
            for risk in item.get("top_risks", [])[:2]:
                lines.append(f"  - {risk['severity'].upper()}: {risk['description']} Evidence: {risk['evidence']}")
        sources.append("Stock risk: deterministic threshold analysis over labelled fundamentals, news and concentration.")

    news = context.get("news")
    if news:
        lines.append("\n**News requiring review**")
        items = news.get("items") or news.get("immediate_review") or []
        negative = [i for i in items if i.get("sentiment") == "negative"][:5]
        if negative:
            for item in negative:
                lines.append(
                    f"- [{item.get('severity', '').upper()}] {item['title']} — {item.get('source')} "
                    f"({item.get('published_at', '')[:10]}). This is a classified headline, not a verified fact."
                )
        else:
            lines.append("- No negative headline was returned by the provider for the selected stocks.")
        if not items:
            lines.append("- No recent articles were available; no news was invented.")
        sources.append("News: provider headlines, keyword-classified and deduplicated (verify the original source).")

    reports = context.get("reports")
    if reports:
        lines.append("\n**Annual report cache**")
        results = (reports.get("search") or {}).get("results", [])
        if results:
            for result in results[:4]:
                lines.append(
                    f"- {result['citation']}: “{result['text'][:220]}...” (local cache, user-supplied)."
                )
                if result.get("source_url"):
                    sources.append(f"Report source: {result['source_url']}.")
        available = reports.get("available") or []
        if available:
            lines.append(
                "- Cached reports: " + ", ".join(
                    f"{r['symbol']} {r['financial_year']} ({r.get('cache_status', 'ready')})" for r in available
                ) + "."
            )
        if not results:
            lines.append(
                "- No matching passage was found. Upload the authorized annual report PDF on the stock page; "
                "the system will hash, extract, cache and index it. No document was fabricated."
            )
        sources.append("Reports: user-supplied PDFs stored locally with SHA-256 integrity checks.")

    schemes = context.get("schemes")
    if schemes:
        lines.append("\n**Scheme comparison (suitability-aware)**")
        for scheme in schemes.get("schemes", [])[:4]:
            lines.append(
                f"- {scheme['name']}: {scheme['return_range']} | {scheme['return_type']} | "
                f"fit: {scheme['suitability_label']} ({scheme['suitability_score']}/100). "
                f"{' '.join(scheme.get('reasons') or [])}"
            )
            for warning in scheme.get("warnings", [])[:2]:
                lines.append(f"  - Caution: {warning}")
        lines.append(
            "- This is not a ranking by interest rate. Verify current rates, tax and lock-in with the issuer."
        )
        sources.append("Schemes: illustrative reference ranges; verify against the issuer's current terms.")

    indices = context.get("market_indices")
    if indices:
        lines.append("\n**Market context**")
        for index in indices:
            price = index.get("price")
            price_text = f"{price:,.2f}" if isinstance(price, (int, float)) else "unavailable"
            lines.append(f"- {index['name']}: {price_text} ({index.get('change_pct')}%) — {index.get('data_type')}.")

    financial_health = context.get("financial_health")
    if financial_health:
        net_worth = financial_health.get("net_worth") or {}
        lines.append("\n**Financial health snapshot**")
        lines.append(
            f"- Net worth: INR {net_worth.get('net_worth', 0):,.0f}; total assets: "
            f"INR {net_worth.get('total_assets', 0):,.0f}; liabilities: "
            f"INR {net_worth.get('total_liabilities', 0):,.0f}."
        )
        if financial_health.get("health_score") is not None:
            lines.append(
                f"- Health score: {financial_health.get('health_score')} "
                f"({financial_health.get('health_grade')})."
            )
        execution = financial_health.get("executive_summary") or {}
        if execution.get("allocation_opinion"):
            lines.append(f"- Allocation opinion: {execution.get('allocation_opinion')}")
        for rec in (financial_health.get("recommendations") or [])[:3]:
            lines.append(
                f"- Action: {rec.get('action')} — {rec.get('existing_investment')} "
                f"({rec.get('current_allocation')})."
            )
        sources.append("Financial health: deterministic aggregation of user records and labelled inputs (current).")

    mutual_funds = context.get("mutual_funds")
    if mutual_funds:
        summary = mutual_funds.get("summary") or {}
        lines.append("\n**Mutual fund snapshot**")
        lines.append(
            f"- Holdings: {mutual_funds.get('count', 0)}; invested: "
            f"INR {summary.get('total_invested', 0):,.0f}; current value: "
            f"INR {summary.get('current_value', 0):,.0f}; absolute return: "
            f"{summary.get('absolute_return_pct')}%."
        )
        for fund in (mutual_funds.get("funds") or [])[:4]:
            lines.append(
                f"- {fund.get('scheme_name')}: value INR {(fund.get('current_value') or 0):,.0f}, "
                f"action {fund.get('action')}."
            )
        sources.append("Mutual funds: user records + MFAPI/AMFI NAV history where scheme code exists.")

    retirement = context.get("retirement")
    if retirement:
        lines.append("\n**Retirement snapshot**")
        if retirement.get("profile_complete") and retirement.get("base_case"):
            base = retirement["base_case"]
            lines.append(
                f"- Moderate scenario: projected corpus INR {base.get('projected_corpus', 0):,.0f} vs "
                f"required INR {base.get('required_corpus', 0):,.0f}; gap "
                f"INR {base.get('corpus_gap', 0):,.0f}; depletion age "
                f"{base.get('corpus_depletion_age') or 'not depleted within horizon'}."
            )
            spouse = retirement.get("spouse_income")
            if spouse:
                lines.append(
                    f"- Spouse/partner income sensitivity: non-guaranteed assumption of "
                    f"INR {(spouse.get('monthly_income_at_retirement') or 0):,.0f} per month; "
                    f"without it required corpus is INR "
                    f"{(spouse.get('required_corpus_without_spouse_income') or 0):,.0f}."
                )
        else:
            lines.append("- Retirement profile is not complete; complete it to project corpus adequacy.")
        sources.append("Retirement projections: deterministic assumptions from the Retirement module.")

    insurance = context.get("insurance")
    if insurance:
        totals = insurance.get("totals") or {}
        lines.append("\n**Insurance coverage snapshot**")
        lines.append(
            f"- Policies: {insurance.get('count', 0)}; health cover INR "
            f"{(totals.get('total_health_sum_insured') or 0):,.0f}; life cover INR "
            f"{(totals.get('total_life_sum_insured') or 0):,.0f}; annual premium INR "
            f"{(totals.get('total_annual_premium') or 0):,.0f}; insurance investments INR "
            f"{(totals.get('total_current_value') or 0):,.0f}."
        )
        sources.append("Insurance: user-entered policy records; protection-only cover is excluded from net worth.")

    other_assets = context.get("other_assets")
    if other_assets:
        totals = other_assets.get("totals") or {}
        lines.append("\n**Other assets snapshot**")
        lines.append(
            f"- Records: {other_assets.get('count', 0)}; total current value INR "
            f"{(totals.get('total_current_value') or 0):,.0f}; by type: "
            + ", ".join(
                f"{item.get('label')} INR {(item.get('current_value') or 0):,.0f}"
                for item in (other_assets.get("by_type") or [])[:5]
            ) + "."
        )
        sources.append("Other assets: user-entered asset records.")

    properties = context.get("properties")
    if properties:
        totals = properties.get("totals") or {}
        lines.append("\n**Property snapshot**")
        lines.append(
            f"- Properties: {properties.get('count', 0)}; attributable value INR "
            f"{(totals.get('attributable_current_value') or 0):,.0f}; attributable net equity INR "
            f"{(totals.get('attributable_net_equity') or 0):,.0f}."
        )
        sources.append("Properties: user-entered properties and valuation history.")

    loans = context.get("loans")
    if loans:
        summary = loans.get("summary") or {}
        lines.append("\n**Loan snapshot**")
        lines.append(
            f"- Loans: {loans.get('count', 0)}; outstanding INR "
            f"{(summary.get('total_outstanding') or 0):,.0f}; monthly EMI INR "
            f"{(summary.get('total_monthly_emi') or 0):,.0f}."
        )
        sources.append("Loans: user-entered loan records and deterministic EMI analysis.")

    gold_rate = context.get("gold_rate")
    if gold_rate:
        lines.append("\n**Gold rate snapshot**")
        lines.append(
            f"- {gold_rate.get('carat')}K gold: INR {gold_rate.get('rate_per_gram', 0):,.2f} per gram "
            f"({gold_rate.get('rate_date')}); source: {gold_rate.get('source')}; "
            f"LLM used: {'yes' if gold_rate.get('used_llm') else 'no'}."
        )
        sources.append(f"Gold rate: {gold_rate.get('source')}.")

    if not state.get("tools_used"):
        lines.append(
            "\nI could not retrieve portfolio data yet. Add holdings and complete your risk profile, then ask again."
        )

    errors = state.get("errors") or context.get("errors") or []
    if errors:
        lines.append("\n**Partial retrieval failures**")
        for error in errors[:4]:
            lines.append(f"- {error}")

    if not sources and state.get("citations"):
        sources = [
            f"{c['label']}: {c['source']} ({c['period']})." for c in state["citations"][:5]
        ]

    lines.append("\n**Sources and periods**")
    for source in list(dict.fromkeys(sources))[:16]:
        lines.append(f"- {source}")
    lines.append(
        "\n**What I used:** " + ", ".join(state.get("tools_used", []))
        + ". The assistant cannot execute trades."
    )
    lines.append(f"\n_{DISCLAIMER}_")
    return "\n".join(lines)


def answer_question(
    conn: sqlite3.Connection,
    user_id: str,
    question: str,
    history: list[dict] | None = None,
    conversation_id: str = "",
) -> dict:
    with trace_run(
        "advisory.answer_question",
        run_type="chain",
        inputs={
            "question": question,
            "conversation_id": conversation_id,
            "history_turns": len(history or []),
        },
        metadata={
            "user_id": user_id,
            "conversation_id": conversation_id or "default",
            "agent": "langgraph_advisory",
            "tool_count": len(TOOL_DEFINITIONS),
        },
        tags=["agent", "langgraph", "investwise", "advisory"],
    ) as span:
        graph = build_graph(conn, user_id)
        initial: AdvisoryState = {
            "user_id": user_id,
            "question": question,
            "history": history or [],
            "conversation_id": conversation_id,
            "blocked": False,
        }
        config = {
            "configurable": {"thread_id": f"{user_id}:{conversation_id or 'default'}"},
            "recursion_limit": 12,
        }
        try:
            result = graph.invoke(initial, config)
        except TypeError:
            # Fallback runner without checkpointer/config support.
            result = graph.invoke(initial)
        response = {
            "answer": result.get("answer", ""),
            "citations": result.get("citations", []),
            "tools_used": result.get("tools_used", []),
            "intents": result.get("intents", []),
            "specialists": result.get("specialists", []),
            "errors": result.get("errors", []),
            "response_checks": result.get("response_checks", {}),
            "llm_provider": result.get("llm_provider", "deterministic"),
            "llm_error": result.get("llm_error"),
            "profile_category": (result.get("assessment") or {}).get("risk_category"),
            "disclaimer": DISCLAIMER,
        }
        span.add_outputs({
            "blocked": bool(result.get("blocked")),
            "intents": response["intents"],
            "specialists": response["specialists"],
            "tools_used": response["tools_used"],
            "citations_count": len(response["citations"]),
            "response_checks": response["response_checks"],
            "llm_provider": response["llm_provider"],
            "llm_error": response["llm_error"],
            "profile_category": response["profile_category"],
            "errors": response["errors"],
            "answer_preview": response["answer"][:2000],
        })
        return response


def tool_catalog() -> list[dict]:
    return [{"name": name, **meta} for name, meta in TOOL_DEFINITIONS.items()]
