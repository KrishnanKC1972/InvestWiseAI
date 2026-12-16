from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, Query

from ..db import db_dependency
from ..deps import get_current_user
from ..services.schemes import list_schemes

router = APIRouter(prefix="/api/schemes", tags=["schemes"])


@router.get("")
def schemes(
    amount: float | None = Query(None, gt=0),
    horizon_years: float | None = Query(None, gt=0),
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    row = conn.execute("SELECT * FROM profiles WHERE user_id=?", (user["id"],)).fetchone()
    category = row["risk_category"] if row else None
    horizon = horizon_years if horizon_years is not None else (row["horizon_years"] if row else None)
    liquidity = row["liquidity_need"] if row else None
    return list_schemes(category, horizon, liquidity, amount)


@router.get("/compare")
def compare(
    amount: float | None = Query(None, gt=0),
    horizon_years: float | None = Query(None, gt=0),
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    return schemes(amount=amount, horizon_years=horizon_years, conn=conn, user=user)
