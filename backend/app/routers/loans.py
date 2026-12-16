from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request

from ..db import db_dependency
from ..deps import audit, get_current_user
from ..schemas import LoanInput
from ..services import loans as loan_service
from ..services.retirement import get_retirement_profile

router = APIRouter(prefix="/api/loans", tags=["loans"])


def _income_context(conn: sqlite3.Connection, user_id: str) -> tuple[float | None, float | None]:
    retirement = get_retirement_profile(conn, user_id)
    if retirement and retirement.get("monthly_income"):
        age = retirement.get("current_age")
        retirement_age = retirement.get("retirement_age")
        years = max(0.0, float(retirement_age - age)) if age and retirement_age else None
        return float(retirement["monthly_income"]), years
    row = conn.execute("SELECT age, annual_income FROM profiles WHERE user_id=?", (user_id,)).fetchone()
    if row and row["annual_income"]:
        return float(row["annual_income"]) / 12, None
    return None, None


def _summary(conn: sqlite3.Connection, user_id: str) -> dict:
    monthly_income, years = _income_context(conn, user_id)
    return loan_service.loan_summary(conn, user_id, monthly_income=monthly_income, years_to_retirement=years)


@router.get("")
def loans_summary(
    conn: sqlite3.Connection = Depends(db_dependency), user: dict = Depends(get_current_user)
):
    return _summary(conn, user["id"])


@router.post("", status_code=201)
def create_loan(
    payload: LoanInput,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    try:
        item, created = loan_service.save_loan(conn, user["id"], payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit(conn, user["id"], "loan.saved", f"{item['loan_type']} {item.get('lender') or ''}", request)
    return {"loan": item, "created": created, "summary": _summary(conn, user["id"])}


@router.put("/{loan_id}")
def update_loan(
    loan_id: str,
    payload: LoanInput,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    try:
        item, _ = loan_service.save_loan(conn, user["id"], payload.model_dump(), loan_id=loan_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit(conn, user["id"], "loan.updated", f"{item['loan_type']} {item.get('lender') or ''}", request)
    return {"loan": item, "summary": _summary(conn, user["id"])}


@router.delete("/{loan_id}")
def delete_loan(
    loan_id: str,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    if not loan_service.delete_loan(conn, user["id"], loan_id):
        raise HTTPException(status_code=404, detail="Loan not found")
    audit(conn, user["id"], "loan.deleted", loan_id, request)
    return {"message": "Loan deleted", "summary": _summary(conn, user["id"])}
