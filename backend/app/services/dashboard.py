from __future__ import annotations

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

from ..config import settings
from ..runtime import runtime_info
from .analysis import build_stock_analysis
from .market_data import get_indices, get_sector, iso
from .news import get_portfolio_news
from .portfolio import value_holdings
from .risk import assess
from .schemes import list_schemes
from .symbol_mapping import apply_equity_mappings_to_holdings, get_equity_mapping_dict


def _num(value) -> float:
    try:
        return float(value) if value not in (None, "") else 0.0
    except (TypeError, ValueError):
        return 0.0


def _group_equity_holdings(holdings: list[dict]) -> list[dict]:
    """Group broker rows by canonical symbol and exchange for the dashboard."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for holding in holdings:
        key = (str(holding.get("symbol") or "").upper(), str(holding.get("exchange") or "NSE").upper())
        groups.setdefault(key, []).append(holding)
    grouped: list[dict] = []
    for (symbol, exchange), rows in groups.items():
        first = dict(rows[0])
        quantity = sum(_num(row.get("quantity")) for row in rows)
        cost = sum(_num(row.get("quantity")) * _num(row.get("avg_price")) for row in rows)
        avg_price = round(cost / quantity, 4) if quantity else 0.0
        dates = [row.get("purchase_date") for row in rows if row.get("purchase_date")]
        source_symbols = sorted({str(row.get("source_symbol") or row.get("symbol") or "").upper() for row in rows if row.get("source_symbol") or row.get("symbol")})
        brokers = sorted({str(row.get("broker") or "Manual") for row in rows})
        all_statement = bool(rows) and all(
            row.get("use_statement_valuation") and row.get("statement_price") is not None for row in rows
        )
        statement_value = None
        statement_price = None
        statement_pnl = None
        statement_pnl_pct = None
        statement_date = None
        if all_statement and quantity:
            statement_value = round(
                sum(
                    _num(row.get("statement_value"))
                    if row.get("statement_value") is not None
                    else _num(row.get("quantity")) * _num(row.get("statement_price"))
                    for row in rows
                ),
                2,
            )
            statement_price = round(statement_value / quantity, 4)
            statement_pnl = round(
                sum(
                    _num(row.get("statement_pnl"))
                    if row.get("statement_pnl") is not None
                    else _num(row.get("quantity")) * (_num(row.get("statement_price")) - _num(row.get("avg_price")))
                    for row in rows
                ),
                2,
            )
            statement_pnl_pct = round(statement_pnl / cost * 100, 2) if cost else None
            dates_stmt = [row.get("statement_date") for row in rows if row.get("statement_date")]
            statement_date = max(dates_stmt) if dates_stmt else None
        item = {
            **first,
            "id": rows[0]["id"] if len(rows) == 1 else f"group:{symbol}:{exchange}",
            "symbol": symbol,
            "exchange": exchange,
            "quantity": round(quantity, 6),
            "avg_price": avg_price,
            "purchase_date": min(dates) if dates else first.get("purchase_date"),
            "sector": next(
                (str(row.get("sector")).strip() for row in rows if str(row.get("sector") or "").strip()),
                None,
            ) or get_sector(symbol),
            "company_name": next((row.get("company_name") for row in rows if row.get("company_name")), first.get("company_name")),
            "isin": next((row.get("isin") for row in rows if row.get("isin")), first.get("isin")),
            "broker": brokers[0] if len(brokers) == 1 else "Multiple brokers",
            "broker_account_label": first.get("broker_account_label") if len(rows) == 1 else None,
            "use_statement_valuation": 1 if all_statement else 0,
            "statement_price": statement_price,
            "statement_value": statement_value,
            "statement_pnl": statement_pnl,
            "statement_pnl_pct": statement_pnl_pct,
            "statement_date": statement_date,
            "source_symbols": source_symbols or [symbol],
            "brokers": brokers,
            "broker_count": len(brokers),
            "holding_ids": [row["id"] for row in rows],
            "broker_rows": [
                {
                    "id": row["id"],
                    "source_symbol": row.get("source_symbol") or row.get("symbol"),
                    "symbol": row.get("symbol"),
                    "broker": row.get("broker") or "Manual",
                    "broker_account_label": row.get("broker_account_label"),
                    "quantity": row.get("quantity"),
                    "avg_price": row.get("avg_price"),
                    "statement_date": row.get("statement_date"),
                }
                for row in rows
            ],
        }
        grouped.append(item)
    grouped.sort(key=lambda row: row["symbol"])
    return grouped


def _profile(conn: sqlite3.Connection, user_id: str) -> tuple[dict | None, dict | None]:
    row = conn.execute("SELECT * FROM profiles WHERE user_id=?", (user_id,)).fetchone()
    if not row:
        return None, None
    data = dict(row)
    data["goals"] = json.loads(data.pop("goals_json") or "[]")
    data["risk_answers"] = json.loads(data.pop("risk_answers_json") or "{}")
    data.pop("risk_rationale_json", None)
    return data, assess(data)


def build_dashboard(conn: sqlite3.Connection, user_id: str) -> dict:
    profile, assessment = _profile(conn, user_id)
    raw_holdings = [dict(r) for r in conn.execute(
        "SELECT * FROM holdings WHERE user_id=? ORDER BY symbol", (user_id,)
    ).fetchall()]
    mappings = get_equity_mapping_dict(conn, user_id)
    mapped_holdings = apply_equity_mappings_to_holdings(raw_holdings, mappings)
    holdings = _group_equity_holdings(mapped_holdings)
    valued = value_holdings(holdings)
    category = assessment["risk_category"] if assessment else None
    weights = {item["symbol"]: item["weight_pct"] for item in valued["items"]}

    def analyse(holding: dict):
        return build_stock_analysis(holding["symbol"], holding["exchange"], category, weights.get(holding["symbol"]))

    analyses = []
    if holdings:
        with ThreadPoolExecutor(max_workers=min(4, len(holdings))) as pool:
            analyses = list(pool.map(analyse, holdings))

    items = []
    for holding, analysis in zip(holdings, analyses):
        items.append({
            "symbol": holding["symbol"],
            "exchange": holding["exchange"],
            "source_symbols": holding.get("source_symbols") or [holding["symbol"]],
            "brokers": holding.get("brokers") or [holding.get("broker") or "Manual"],
            "broker_count": holding.get("broker_count", 1),
            "broker_rows": holding.get("broker_rows") or [],
            "holding_ids": holding.get("holding_ids") or [holding.get("id")],
            "sector": holding["sector"] or analysis["sector"],
            "weight_pct": weights.get(holding["symbol"]),
            "quantity": holding.get("quantity"),
            "avg_price": holding.get("avg_price"),
            "price": analysis["quote"].get("price"),
            "market_value": next(
                (i["market_value"] for i in valued["items"] if i["id"] == holding["id"]), None
            ),
            "unrealized_pnl_pct": next(
                (i["unrealized_pnl_pct"] for i in valued["items"] if i["id"] == holding["id"]), None
            ),
            "risk_score": analysis["risk"]["risk_score"],
            "risk_classification": analysis["risk"]["risk_classification"],
            "recommendation": analysis["recommendation"]["classification"],
            "confidence": analysis["recommendation"]["confidence"],
            "suitability": analysis["recommendation"]["investor_suitability"],
            "rationale": analysis["recommendation"]["rationale"],
            "summary": analysis["recommendation"].get("summary"),
            "quote_data_type": analysis["quote"].get("data_type"),
            "fundamentals_data_type": analysis["fundamentals"].get("data_type"),
            "fundamentals_source": analysis["fundamentals"].get("source"),
            "period": analysis["fundamentals"].get("period"),
            "symbol_status": analysis.get("symbol_status", "ok"),
            "successors": analysis.get("successors", []),
            "data_quality": analysis.get("data_quality"),
            "negative_news_count": analysis["news"].get("negative_count", 0),
        })

    risk_distribution: dict[str, int] = {}
    for item in items:
        key = item["risk_classification"]
        risk_distribution[key] = risk_distribution.get(key, 0) + 1

    review_required = []
    for item in items:
        reasons = []
        if item["recommendation"] in {"Review", "Avoid / watchlist"}:
            reasons.append(f"Research label: {item['recommendation']}")
        if item["risk_classification"] in {"High", "Critical"}:
            reasons.append(f"Risk classification: {item['risk_classification']}")
        if item["negative_news_count"] >= 2:
            reasons.append(f"{item['negative_news_count']} negative headlines")
        if item["weight_pct"] and item["weight_pct"] > 25:
            reasons.append(f"Concentration: {item['weight_pct']:.1f}% of portfolio")
        if (item.get("data_quality") or {}).get("status") == "insufficient":
            reasons.append("Insufficient verified data for a research label")
        if item.get("symbol_status") not in (None, "ok"):
            reasons.append(f"Symbol status: {item['symbol_status']}")
        if reasons:
            review_required.append({**item, "review_reasons": reasons})

    news = get_portfolio_news([h["symbol"] for h in holdings]) if holdings else {
        "items": [], "immediate_review": [], "immediate_review_count": 0,
        "negative_count": 0, "per_symbol": [],
    }

    scheme_comparison = list_schemes(
        category,
        profile.get("horizon_years") if profile else None,
        profile.get("liquidity_need") if profile else None,
        None,
    )

    financial_indicators = [
        {
            "symbol": item["symbol"],
            "sector": item["sector"],
            "period": item["period"],
            "data_type": item["fundamentals_data_type"],
            "source": item["fundamentals_source"],
            "values": {
                key: value
                for key, value in (next(
                    (a["fundamentals"]["values"] for a in analyses if a["symbol"] == item["symbol"]),
                    {},
                ) or {}).items()
                if key in {"revenue_growth", "roe", "roce", "roi", "pe", "pb", "ebitda_margin", "debt_to_equity", "dividend_yield"}
            },
        }
        for item in items
    ]

    flags = valued["data_status"]
    stale_count = flags.get("stale_count", 0)
    simulated_count = flags.get("simulated_count", 0)
    insufficient_count = sum(
        1 for i in items if (i.get("data_quality") or {}).get("status") == "insufficient"
    )
    partial_count = sum(
        1 for i in items if (i.get("data_quality") or {}).get("status") == "partial"
    )
    illustrative_count = sum(
        1 for i in items if i.get("fundamentals_data_type") == "illustrative_demo"
    )
    symbol_issue_count = sum(1 for i in items if i.get("symbol_status") not in (None, "ok"))
    runtime = runtime_info()
    coverage_warnings = []
    if runtime["missing_core"]:
        coverage_warnings.append(
            "The running backend is missing core packages ("
            + ", ".join(runtime["missing_core"])
            + f") in {runtime['executable']}. Start the backend with the project .venv "
            "(Python 3.14) using backend\\run_api.ps1; the legacy venv cannot fetch live data."
        )
    if insufficient_count:
        coverage_warnings.append(
            f"{insufficient_count} holding(s) have insufficient verified data; no research label is issued for them. "
            "Check network/provider access and keep FUNDAMENTALS_PROVIDER=auto (or alphavantage with a key)."
        )
    if illustrative_count:
        coverage_warnings.append(
            f"{illustrative_count} holding(s) use illustrative/demo fundamentals. Set FUNDAMENTALS_PROVIDER=auto "
            "and connect a live provider for meaningful research."
        )
    if symbol_issue_count:
        coverage_warnings.append(
            f"{symbol_issue_count} holding(s) have a changed/demerged symbol; update the holding to the successor symbols."
        )
    if simulated_count:
        coverage_warnings.append("Market quotes are simulated (demo mode); switch MARKET_DATA_PROVIDER to auto for live data.")
    source_status = [
        {
            "name": "Market quotes",
            "status": "degraded" if stale_count or flags.get("unavailable_count") else "ok",
            "detail": (
                f"{flags.get('priced_count', 0)} priced, {flags.get('unavailable_count', 0)} unavailable, "
                f"{stale_count} stale, {simulated_count} simulated. Quotes are never labelled live."
            ),
        },
        {
            "name": "Fundamentals",
            "status": "illustrative" if any(i["fundamentals_data_type"] == "illustrative_demo" for i in items) else "ok",
            "detail": "Sources and reporting periods are attached per holding.",
        },
        {
            "name": "News",
            "status": "ok",
            "detail": f"{news.get('count', 0)} deduplicated articles; keyword classification.",
        },
        {
            "name": "Annual reports",
            "status": "user-managed",
            "detail": "Only user-supplied, hash-verified PDFs are indexed locally.",
        },
    ]

    return {
        "as_of": iso(),
        "investor": {
            "name": None,
            "risk_category": category,
            "tolerance_score": assessment["tolerance_score"] if assessment else None,
            "capacity_score": assessment["capacity_score"] if assessment else None,
            "profile_complete": bool(profile and assessment and assessment["risk_category"] != "Incomplete"),
            "horizon_years": profile.get("horizon_years") if profile else None,
            "goals": profile.get("goals") if profile else [],
        },
        "kpis": {
            **valued["summary"],
            "holdings_count": len(holdings),
            "review_required_count": len(review_required),
            "buy_candidate_count": sum(1 for i in items if i["recommendation"] == "Buy candidate"),
            "hold_count": sum(1 for i in items if i["recommendation"] == "Hold"),
            "negative_news_count": news.get("negative_count", 0),
            "high_risk_count": sum(1 for i in items if i["risk_classification"] in {"High", "Critical"}),
            "insufficient_data_count": sum(
                1 for i in items if (i.get("data_quality") or {}).get("status") == "insufficient"
            ),
            "symbol_issue_count": sum(1 for i in items if i.get("symbol_status") not in (None, "ok")),
        },
        "allocation": valued["allocation"],
        "concentration": valued["concentration"],
        "benchmark": valued["benchmark"],
        "holdings": items,
        "risk_distribution": risk_distribution,
        "review_required": sorted(
            review_required,
            key=lambda x: (x["risk_score"] if x["risk_score"] is not None else 0, x["weight_pct"] or 0),
            reverse=True,
        ),
        "buy_candidates": [i for i in items if i["recommendation"] == "Buy candidate"],
        "hold_assessments": [i for i in items if i["recommendation"] == "Hold"],
        "news": {
            "items": news.get("items", [])[:12],
            "immediate_review": news.get("immediate_review", [])[:8],
            "immediate_review_count": news.get("immediate_review_count", 0),
            "negative_count": news.get("negative_count", 0),
            "per_symbol": news.get("per_symbol", []),
        },
        "financial_indicators": financial_indicators,
        "symbol_mappings": [
            {"source_symbol": source, "canonical_symbol": canonical}
            for source, canonical in sorted(mappings.items())
        ],
        "scheme_comparison": {
            "schemes": scheme_comparison["schemes"][:4],
            "methodology": scheme_comparison["methodology"],
            "as_of": scheme_comparison["as_of"],
        },
        "market_indices": get_indices(),
        "data_status": {
            **flags,
            "sources": source_status,
            "coverage": {
                "fundamentals_verified": sum(
                    1 for i in items if (i.get("data_quality") or {}).get("status") == "verified"
                ),
                "fundamentals_partial": partial_count,
                "fundamentals_insufficient": insufficient_count,
                "illustrative_fundamentals": illustrative_count,
                "quote_delayed": sum(1 for i in items if i.get("quote_data_type") == "delayed"),
                "quote_simulated": sum(1 for i in items if i.get("quote_data_type") == "simulated"),
                "symbol_issues": symbol_issue_count,
                "provider_modes": {
                    "market": settings.market_provider,
                    "fundamentals": settings.fundamentals_provider,
                    "news": settings.news_provider,
                },
                "runtime": runtime,
                "warnings": coverage_warnings,
            },
            "checked_at": iso(),
            "quote_policy": "Delayed or simulated data is labelled. Missing prices are shown as unavailable, not estimated.",
        },
        "disclaimer": (
            "Research and educational information only; not personalised investment advice and not a "
            "guarantee of returns. The application does not execute trades."
        ),
    }
