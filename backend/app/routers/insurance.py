from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..db import db_dependency
from ..deps import audit, get_current_user
from ..schemas import InsurancePolicyInput
from ..services import insurance as insurance_service

router = APIRouter(prefix="/api/insurance", tags=["insurance"])


@router.get("")
def insurance_summary(
    policy_type: str | None = Query(None),
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    if policy_type:
        items = insurance_service.list_policies(conn, user["id"], policy_type)
        return {"policies": items, "count": len(items), "policy_type": policy_type}
    return insurance_service.insurance_summary(conn, user["id"])


@router.post("", status_code=201)
def create_policy(
    payload: InsurancePolicyInput,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    try:
        item, created = insurance_service.save_policy(conn, user["id"], payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit(conn, user["id"], "insurance.saved", f"{item['policy_type']} {item['name']}", request)
    return {"policy": item, "created": created, "summary": insurance_service.insurance_summary(conn, user["id"])}


@router.put("/{policy_id}")
def update_policy(
    policy_id: str,
    payload: InsurancePolicyInput,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    try:
        item, _ = insurance_service.save_policy(conn, user["id"], payload.model_dump(), policy_id=policy_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit(conn, user["id"], "insurance.updated", f"{item['policy_type']} {item['name']}", request)
    return {"policy": item, "summary": insurance_service.insurance_summary(conn, user["id"])}


@router.delete("/{policy_id}")
def delete_policy(
    policy_id: str,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    if not insurance_service.delete_policy(conn, user["id"], policy_id):
        raise HTTPException(status_code=404, detail="Insurance policy not found")
    audit(conn, user["id"], "insurance.deleted", policy_id, request)
    return {"message": "Insurance policy deleted", "summary": insurance_service.insurance_summary(conn, user["id"])}
