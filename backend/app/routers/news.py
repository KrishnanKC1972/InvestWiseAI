from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends

from ..db import db_dependency
from ..deps import get_current_user
from ..services.news import get_news, get_portfolio_news

router = APIRouter(prefix="/api/news", tags=["news"])


@router.get("/portfolio")
def portfolio_news(conn: sqlite3.Connection = Depends(db_dependency), user: dict = Depends(get_current_user)):
    symbols = [row["symbol"] for row in conn.execute(
        "SELECT DISTINCT symbol FROM holdings WHERE user_id=? ORDER BY symbol", (user["id"],)
    ).fetchall()]
    if not symbols:
        return {
            "items": [], "count": 0, "negative_count": 0, "immediate_review": [],
            "immediate_review_count": 0, "per_symbol": [],
            "note": "Add holdings to see portfolio news.",
        }
    return get_portfolio_news(symbols)


@router.get("/{symbol}")
def symbol_news(symbol: str, user: dict = Depends(get_current_user)):
    return get_news(symbol.upper())
