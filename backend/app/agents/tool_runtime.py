from __future__ import annotations

import json
import re
import sqlite3
from typing import Callable

from ..config import settings
from ..services.analysis import analyse_stock_risk, build_recommendation
from ..services.assets import asset_summary
from ..services.gold_rate import get_gold_rate
from ..services.insurance import insurance_summary
from ..services.loans import loan_summary
from ..services.fundamentals import get_fundamentals
from ..services.market_data import get_indices, get_quote, iso
from ..services.mutual_funds import portfolio_summary as mutual_fund_portfolio_summary
from ..services.news import get_news, get_portfolio_news
from ..services.portfolio import value_holdings
from ..services.properties import property_summary
from ..services.reports import list_reports, search_reports
from ..services.retirement import build_retirement_plan
from ..services.risk import assess
from ..services.schemes import list_schemes
from ..services.wealth import build_financial_health


STOPWORDS = {
    "what", "which", "should", "about", "there", "their", "would", "could", "please",
    "tell", "show", "give", "with", "from", "this", "that", "have", "does", "your",
    "portfolio", "stock", "stocks", "analysis", "recommend", "news", "report", "reports",
    "annual", "compare", "scheme", "schemes", "risk", "review", "hold", "sell", "buy",
    "current", "price", "financial", "fundamental", "india", "investment", "invest",
}


def _load_profile(conn: sqlite3.Connection, user_id: str) -> tuple[dict | None, dict | None]:
    row = conn.execute("SELECT * FROM profiles WHERE user_id=?", (user_id,)).fetchone()
    if not row:
        return None, None
    data = dict(row)
    data["goals"] = json.loads(data.pop("goals_json") or "[]")
    data["risk_answers"] = json.loads(data.pop("risk_answers_json") or "{}")
    data.pop("risk_rationale_json", None)
    return data, assess(data)


class ToolRuntime:
    """Per-request, user-scoped tool registry shared by agents and MCP.

    Every closure binds the authenticated user_id and SQLite connection. It never
    accepts a user_id from tool arguments, so external protocols such as MCP cannot
    cross user boundaries.
    """

    def __init__(self, conn: sqlite3.Connection, user_id: str):
        self.conn = conn
        self.user_id = user_id
        self.bundles: dict[str, dict] = {}
        self.portfolio_cache: dict = {}
        self.profile_cache: dict = {
            "profile": None, "assessment": None, "category": None, "loaded": False,
        }
        self.current_question: dict = {"value": ""}
        self.dispatch: dict[str, Callable] = {
            "get_investor_profile": self.tool_get_investor_profile,
            "get_portfolio_holdings": self.tool_get_portfolio_holdings,
            "get_current_stock_price": self.tool_get_current_stock_price,
            "get_company_financial_metrics": self.tool_get_company_financial_metrics,
            "retrieve_annual_report": self.tool_retrieve_annual_report,
            "retrieve_company_news": self.tool_retrieve_company_news,
            "analyze_stock_risk": self.tool_analyze_stock_risk,
            "generate_stock_recommendation": self.tool_generate_stock_recommendation,
            "compare_investment_schemes": self.tool_compare_investment_schemes,
            "get_portfolio_performance": self.tool_get_portfolio_performance,
            "market_indices": self.tool_market_indices,
            "get_mutual_fund_summary": self.tool_get_mutual_fund_summary,
            "get_financial_health_summary": self.tool_get_financial_health_summary,
            "get_retirement_projection": self.tool_get_retirement_projection,
            "get_insurance_coverage": self.tool_get_insurance_coverage,
            "get_other_assets_summary": self.tool_get_other_assets_summary,
            "get_property_summary": self.tool_get_property_summary,
            "get_loan_summary": self.tool_get_loan_summary,
            "get_current_gold_rate": self.tool_get_current_gold_rate,
        }

    def _exchange_for(self, symbol: str) -> str:
        row = self.conn.execute(
            "SELECT exchange FROM holdings WHERE user_id=? AND symbol=?",
            (self.user_id, symbol),
        ).fetchone()
        return row["exchange"] if row else "NSE"

    def _weights(self) -> dict[str, float]:
        valued = self._portfolio_bundle()["valued"]
        return {item["symbol"]: item["weight_pct"] for item in valued["items"]}

    def _portfolio_bundle(self) -> dict:
        if "valued" not in self.portfolio_cache:
            holdings = [dict(r) for r in self.conn.execute(
                "SELECT * FROM holdings WHERE user_id=?", (self.user_id,)
            ).fetchall()]
            self.portfolio_cache["holdings"] = holdings
            self.portfolio_cache["valued"] = value_holdings(holdings)
        return self.portfolio_cache

    def _ensure_profile(self) -> None:
        if not self.profile_cache.get("loaded"):
            profile, assessment = _load_profile(self.conn, self.user_id)
            self.profile_cache["profile"] = profile
            self.profile_cache["assessment"] = assessment
            self.profile_cache["category"] = assessment["risk_category"] if assessment else None
            self.profile_cache["loaded"] = True

    def _stock_bundle(self, symbol: str) -> dict:
        symbol = str(symbol).upper()
        if symbol in self.bundles:
            return self.bundles[symbol]
        self._ensure_profile()
        exchange = self._exchange_for(symbol)
        weight = self._weights().get(symbol)
        quote = get_quote(symbol, exchange)
        fundamentals = get_fundamentals(symbol, exchange)
        news = get_news(symbol)
        risk = analyse_stock_risk(symbol, exchange, weight, fundamentals, news, quote)
        recommendation = build_recommendation(
            symbol, exchange, self.profile_cache.get("category"), weight,
            fundamentals, risk, news, quote,
        )
        self.bundles[symbol] = {
            "symbol": symbol,
            "exchange": exchange,
            "quote": quote,
            "fundamentals": fundamentals,
            "news": news,
            "risk": risk,
            "recommendation": recommendation,
        }
        return self.bundles[symbol]

    def tool_get_investor_profile(self) -> dict:
        self._ensure_profile()
        return {
            "profile": self.profile_cache["profile"],
            "assessment": self.profile_cache["assessment"],
            "risk_category": self.profile_cache["category"],
            "has_profile": bool(self.profile_cache["profile"]),
        }

    def tool_get_portfolio_holdings(self) -> dict:
        cache = self._portfolio_bundle()
        valued = cache["valued"]
        return {
            "summary": valued["summary"],
            "allocation": valued["allocation"],
            "concentration": valued["concentration"],
            "data_status": valued["data_status"],
            "holdings": [
                {
                    "symbol": i["symbol"], "exchange": i["exchange"], "sector": i["sector"],
                    "quantity": i["quantity"], "avg_price": i["avg_price"],
                    "price": i["price"], "market_value": i["market_value"],
                    "pnl_pct": i["unrealized_pnl_pct"], "weight_pct": i["weight_pct"],
                    "data_type": i["quote"]["data_type"], "is_stale": i["quote"]["is_stale"],
                    "source": i["quote"]["source"],
                }
                for i in valued["items"]
            ],
        }

    def tool_get_portfolio_performance(self) -> dict:
        valued = self._portfolio_bundle()["valued"]
        return {
            "summary": valued["summary"],
            "benchmark": valued["benchmark"],
            "realized_pnl": valued["summary"].get("realized_pnl"),
            "data_status": valued["data_status"],
            "checked_at": iso(),
        }

    def tool_get_current_stock_price(self, symbol: str) -> dict:
        quote = self._stock_bundle(symbol)["quote"]
        return {
            "price": quote.get("price"), "change_pct": quote.get("change_pct"),
            "as_of": quote.get("as_of"), "source": quote.get("source"),
            "data_type": quote.get("data_type"), "is_stale": quote.get("is_stale"),
            "is_simulated": quote.get("is_simulated"),
        }

    def tool_get_company_financial_metrics(self, symbol: str) -> dict:
        fundamentals = self._stock_bundle(symbol)["fundamentals"]
        return {
            "period": fundamentals.get("period"),
            "source": fundamentals.get("source"),
            "data_type": fundamentals.get("data_type"),
            "values": fundamentals.get("values"),
            "trends": fundamentals.get("trends"),
            "metric_details": fundamentals.get("metric_details"),
            "available": fundamentals.get("available"),
            "missing": fundamentals.get("missing"),
        }

    def tool_retrieve_annual_report(self, symbol: str) -> dict:
        query = " ".join(
            w for w in re.findall(r"[a-zA-Z]{3,}", self.current_question.get("value", ""))
            if w.lower() not in STOPWORDS
        ) or "risk auditor governance"
        found = search_reports(self.conn, self.user_id, query, symbol)
        report_list = list_reports(self.conn, self.user_id, symbol)
        return {
            "search": found,
            "available": [
                {
                    "symbol": r["symbol"], "financial_year": r["financial_year"],
                    "filename": r["filename"], "cache_status": r["cache_status"],
                    "source_url": r["source_url"], "uploaded_at": r["uploaded_at"],
                }
                for r in report_list[:5]
            ],
        }

    def tool_retrieve_company_news(self, symbol: str | None = None) -> dict:
        if symbol:
            return get_news(symbol)
        known_symbols = [h["symbol"] for h in self._portfolio_bundle()["holdings"]]
        return get_portfolio_news(known_symbols)

    def tool_analyze_stock_risk(self, symbol: str) -> dict:
        risk = self._stock_bundle(symbol)["risk"]
        return {
            "score": risk["risk_score"],
            "classification": risk["risk_classification"],
            "categories": risk["risk_categories"],
            "risks": risk["risks"],
            "data_freshness": risk["data_freshness"],
        }

    def tool_generate_stock_recommendation(self, symbol: str) -> dict:
        return self._stock_bundle(symbol)["recommendation"]

    def tool_compare_investment_schemes(self) -> dict:
        self._ensure_profile()
        profile = self.profile_cache.get("profile")
        return list_schemes(
            self.profile_cache.get("category"),
            profile.get("horizon_years") if profile else None,
            profile.get("liquidity_need") if profile else None,
            None,
        )

    def tool_market_indices(self) -> list[dict]:
        return get_indices()

    def tool_get_mutual_fund_summary(self) -> dict:
        self._ensure_profile()
        result = mutual_fund_portfolio_summary(
            self.conn, self.user_id, self.profile_cache.get("category")
        )
        funds = result.get("funds") or []
        return {
            "summary": result.get("summary"),
            "count": result.get("count", len(funds)),
            "allocation": result.get("allocation"),
            "funds": [
                {
                    key: fund.get(key)
                    for key in (
                        "scheme_name", "category", "plan_type", "option_type",
                        "units", "invested_amount", "current_value", "unrealized_pnl",
                        "absolute_return_pct", "xirr_pct", "expense_ratio", "action",
                        "suitability", "overlaps",
                    )
                }
                for fund in funds[:12]
            ],
            "notes": result.get("notes") or [],
        }

    def tool_get_financial_health_summary(self) -> dict:
        health = build_financial_health(self.conn, self.user_id)
        return {
            "net_worth": health.get("net_worth"),
            "asset_breakdown": health.get("asset_breakdown"),
            "allocation": health.get("allocation"),
            "ratios": health.get("ratios"),
            "health_score": health.get("health_score"),
            "health_grade": health.get("health_grade"),
            "recommendations": (health.get("recommendations") or [])[:8],
            "executive_summary": health.get("executive_summary"),
            "insurance": {
                "count": (health.get("insurance") or {}).get("count"),
                "totals": (health.get("insurance") or {}).get("totals"),
            },
            "notes": health.get("notes") or [],
        }

    def tool_get_retirement_projection(self) -> dict:
        result = build_retirement_plan(self.conn, self.user_id)
        plan = result.get("plan") or {}
        return {
            "profile_complete": bool(result.get("profile")),
            "inputs": plan.get("inputs"),
            "base_case": plan.get("base_case"),
            "scenarios": plan.get("scenarios"),
            "spouse_income": plan.get("spouse_income"),
            "age_guidance": plan.get("age_guidance"),
            "notes": plan.get("notes") or [],
            "message": result.get("message"),
        }

    def tool_get_insurance_coverage(self) -> dict:
        result = insurance_summary(self.conn, self.user_id)
        return {
            "count": result.get("count"),
            "totals": result.get("totals"),
            "by_type": result.get("by_type"),
            "policies": [
                {
                    key: policy.get(key)
                    for key in (
                        "policy_type", "policy_type_label", "name", "provider",
                        "insured_amount", "premium_amount", "premium_frequency",
                        "annual_premium", "invested_amount", "current_value",
                        "maturity_value", "maturity_date", "renewal_date",
                        "insured_members", "is_investment_policy", "policy_category",
                        "illustrative_maturity_value",
                    )
                }
                for policy in (result.get("policies") or [])
            ],
            "notes": result.get("notes") or [],
        }

    def tool_get_other_assets_summary(self) -> dict:
        result = asset_summary(self.conn, self.user_id)
        return {
            "count": result.get("count"),
            "totals": result.get("totals"),
            "by_type": result.get("by_type"),
            "assets": [
                {
                    key: item.get(key)
                    for key in (
                        "asset_type", "name", "institution", "invested_amount",
                        "current_value",
                    )
                }
                for item in (result.get("assets") or [])[:30]
            ],
            "notes": result.get("notes") or [],
        }

    def tool_get_property_summary(self) -> dict:
        result = property_summary(self.conn, self.user_id)
        return {
            "count": result.get("count"),
            "totals": result.get("totals"),
            "properties": [
                {
                    key: item.get(key)
                    for key in (
                        "name", "property_type", "property_type_label", "location",
                        "ownership_pct", "current_value", "attributable_value",
                        "attributable_net_equity", "occupancy", "monthly_rent",
                        "outstanding_loan", "valuation_date",
                    )
                }
                for item in (result.get("properties") or [])
            ],
            "notes": result.get("notes") or [],
        }

    def tool_get_loan_summary(self) -> dict:
        result = loan_summary(self.conn, self.user_id)
        return {
            "count": result.get("count"),
            "summary": result.get("summary"),
            "loans": [
                {
                    key: item.get(key)
                    for key in (
                        "loan_type", "loan_label", "lender", "outstanding_principal",
                        "interest_rate", "emi_used", "remaining_months",
                        "total_interest_payable", "loan_to_asset_pct",
                    )
                }
                for item in (result.get("loans") or [])
            ],
            "recommendations": (result.get("recommendations") or [])[:5],
        }

    def tool_get_current_gold_rate(self, carat: int = 22) -> dict:
        try:
            carat_value = max(1, min(24, int(carat)))
        except (TypeError, ValueError):
            carat_value = 22
        return get_gold_rate(carat_value)
