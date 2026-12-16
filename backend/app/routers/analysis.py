from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, Depends, HTTPException, Query

from ..db import db_dependency
from ..deps import get_current_user
from ..services.analysis import build_recommendation, build_stock_analysis, metric_labels
from ..services.fundamentals import get_fundamentals
from ..services.market_data import get_quote
from ..services.portfolio import value_holdings

router = APIRouter(prefix="/api/analysis", tags=["analysis"])


def _profile_category(conn: sqlite3.Connection, user_id: str) -> str | None:
    row = conn.execute("SELECT risk_category FROM profiles WHERE user_id=?", (user_id,)).fetchone()
    return row["risk_category"] if row else None


@router.get("/metrics")
def metrics(user: dict = Depends(get_current_user)):
    return {"labels": metric_labels()}


@router.get("/portfolio")
def analyse_portfolio(
    conn: sqlite3.Connection = Depends(db_dependency), user: dict = Depends(get_current_user)
):
    holdings = [dict(row) for row in conn.execute(
        "SELECT * FROM holdings WHERE user_id=?", (user["id"],)
    ).fetchall()]
    if not holdings:
        return {"items": [], "risk_distribution": {}, "buy_candidates": [], "review_required": []}
    valued = value_holdings(holdings)
    category = _profile_category(conn, user["id"])
    weights = {item["symbol"]: item["weight_pct"] for item in valued["items"]}

    def analyse(holding: dict):
        return build_stock_analysis(
            holding["symbol"], holding["exchange"], category, weights.get(holding["symbol"])
        )

    with ThreadPoolExecutor(max_workers=min(4, len(holdings))) as pool:
        analyses = list(pool.map(analyse, holdings))

    items = []
    for holding, result in zip(holdings, analyses):
        items.append(
            {
                "symbol": holding["symbol"],
                "exchange": holding["exchange"],
                "weight_pct": weights.get(holding["symbol"]),
                "quote": {
                    "price": result["quote"].get("price"),
                    "change_pct": result["quote"].get("change_pct"),
                    "data_type": result["quote"].get("data_type"),
                    "is_stale": result["quote"].get("is_stale"),
                    "is_simulated": result["quote"].get("is_simulated"),
                    "source": result["quote"].get("source"),
                    "as_of": result["quote"].get("as_of"),
                },
                "fundamentals": {
                    "period": result["fundamentals"].get("period"),
                    "data_type": result["fundamentals"].get("data_type"),
                    "source": result["fundamentals"].get("source"),
                    "values": result["fundamentals"].get("values"),
                },
                "risk": result["risk"],
                "recommendation": result["recommendation"],
                "news_summary": {
                    "negative_count": result["news"].get("negative_count"),
                    "count": result["news"].get("count"),
                },
            }
        )
    distribution: dict[str, int] = {}
    for item in items:
        key = item["risk"]["risk_classification"]
        distribution[key] = distribution.get(key, 0) + 1
    return {
        "items": items,
        "risk_distribution": distribution,
        "buy_candidates": [i for i in items if i["recommendation"]["classification"] == "Buy candidate"],
        "review_required": [
            i for i in items
            if i["recommendation"]["classification"] in {"Review", "Avoid / watchlist"}
            or i["risk"]["risk_classification"] in {"High", "Critical", "Unknown"}
        ],
        "profile_category": category,
    }


@router.get("/{symbol}")
def stock_analysis(
    symbol: str,
    exchange: str = Query("NSE", pattern="^(NSE|BSE)$"),
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    category = _profile_category(conn, user["id"])
    holding = conn.execute(
        "SELECT * FROM holdings WHERE user_id=? AND symbol=? AND exchange=?",
        (user["id"], symbol.upper(), exchange),
    ).fetchone()
    weight = None
    if holding:
        valued = value_holdings([dict(holding)])
        weight = valued["items"][0]["weight_pct"] if valued["items"] else None
    return build_stock_analysis(symbol.upper(), exchange, category, weight)


@router.get("/{symbol}/fundamentals")
def fundamentals(
    symbol: str,
    exchange: str = Query("NSE", pattern="^(NSE|BSE)$"),
    user: dict = Depends(get_current_user),
):
    return get_fundamentals(symbol.upper(), exchange)


@router.get("/{symbol}/quote")
def quote(
    symbol: str,
    exchange: str = Query("NSE", pattern="^(NSE|BSE)$"),
    user: dict = Depends(get_current_user),
):
    return get_quote(symbol.upper(), exchange)


@router.get("/{symbol}/recommendation")
def recommendation(
    symbol: str,
    exchange: str = Query("NSE", pattern="^(NSE|BSE)$"),
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    category = _profile_category(conn, user["id"])
    holding = conn.execute(
        "SELECT * FROM holdings WHERE user_id=? AND symbol=? AND exchange=?",
        (user["id"], symbol.upper(), exchange),
    ).fetchone()
    weight = None
    if holding:
        valued = value_holdings([dict(holding)])
        weight = valued["items"][0]["weight_pct"] if valued["items"] else None
    return build_recommendation(symbol.upper(), exchange, category, weight)


@router.get("/{symbol}/risk")
def risk(
    symbol: str,
    exchange: str = Query("NSE", pattern="^(NSE|BSE)$"),
    user: dict = Depends(get_current_user),
):
    from ..services.analysis import analyse_stock_risk

    return analyse_stock_risk(symbol.upper(), exchange)
