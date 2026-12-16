from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request

from ..db import db_dependency
from ..deps import audit, get_current_user
from ..schemas import PensionSchemeInput, RetirementProfileInput
from ..services import retirement as retirement_service

router = APIRouter(prefix="/api/retirement", tags=["retirement"])


@router.get("")
def retirement_plan(
    conn: sqlite3.Connection = Depends(db_dependency), user: dict = Depends(get_current_user)
):
    return retirement_service.build_retirement_plan(conn, user["id"])


@router.put("/profile")
def save_profile(
    payload: RetirementProfileInput,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    try:
        retirement_service.save_retirement_profile(conn, user["id"], payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit(conn, user["id"], "retirement.profile_saved", f"retire at {payload.retirement_age}", request)
    return retirement_service.build_retirement_plan(conn, user["id"])


@router.post("/calculate")
def calculate(
    payload: RetirementProfileInput,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    module_inputs = retirement_service._module_retirement_inputs(conn, user["id"])
    plan = retirement_service.calculate_plan(payload.model_dump(), module_inputs)
    return {"profile": payload.model_dump(), "plan": plan, "module_inputs": module_inputs}


@router.post("/pensions", status_code=201)
def create_pension(
    payload: PensionSchemeInput,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    try:
        item, created = retirement_service.save_pension(conn, user["id"], payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit(conn, user["id"], "pension.saved", item["name"], request)
    return {"pension": item, "created": created, "plan": retirement_service.build_retirement_plan(conn, user["id"])}


@router.put("/pensions/{pension_id}")
def update_pension(
    pension_id: str,
    payload: PensionSchemeInput,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    try:
        item, _ = retirement_service.save_pension(conn, user["id"], payload.model_dump(), pension_id=pension_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit(conn, user["id"], "pension.updated", item["name"], request)
    return {"pension": item, "plan": retirement_service.build_retirement_plan(conn, user["id"])}


@router.delete("/pensions/{pension_id}")
def delete_pension(
    pension_id: str,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    if not retirement_service.delete_pension(conn, user["id"], pension_id):
        raise HTTPException(status_code=404, detail="Pension scheme not found")
    audit(conn, user["id"], "pension.deleted", pension_id, request)
    return {"message": "Pension scheme deleted", "plan": retirement_service.build_retirement_plan(conn, user["id"])}
