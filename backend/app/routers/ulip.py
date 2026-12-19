from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..db import db_dependency
from ..deps import audit, get_current_user
from ..schemas import UlipFundInput, UlipPolicyInput
from ..services import ulip as ulip_service

router = APIRouter(prefix="/api/ulip", tags=["ULIP"])


@router.get("")
def ulip_summary(
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    return ulip_service.ulip_summary(conn, user["id"])


@router.post("/policies", status_code=201)
def create_policy(
    payload: UlipPolicyInput,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    try:
        policy, created = ulip_service.save_policy(conn, user["id"], payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit(conn, user["id"], "ulip.policy_saved", f"{policy['provider']} {policy['policy_name']}", request)
    return {
        "policy": policy,
        "created": created,
        "summary": ulip_service.ulip_summary(conn, user["id"]),
    }


@router.put("/policies/{policy_id}")
def update_policy(
    policy_id: str,
    payload: UlipPolicyInput,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    try:
        policy, _ = ulip_service.save_policy(
            conn, user["id"], payload.model_dump(), policy_id=policy_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit(conn, user["id"], "ulip.policy_updated", f"{policy['provider']} {policy['policy_name']}", request)
    return {
        "policy": policy,
        "summary": ulip_service.ulip_summary(conn, user["id"]),
    }


@router.delete("/policies/{policy_id}")
def delete_policy(
    policy_id: str,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    if not ulip_service.delete_policy(conn, user["id"], policy_id):
        raise HTTPException(status_code=404, detail="ULIP policy not found")
    audit(conn, user["id"], "ulip.policy_deleted", policy_id, request)
    return {
        "message": "ULIP policy deleted",
        "summary": ulip_service.ulip_summary(conn, user["id"]),
    }


@router.post("/policies/{policy_id}/funds", status_code=201)
def create_fund(
    policy_id: str,
    payload: UlipFundInput,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    try:
        fund, policy, created = ulip_service.save_fund(
            conn, user["id"], policy_id, payload.model_dump()
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit(conn, user["id"], "ulip.fund_saved", fund["fund_name"], request)
    return {
        "fund": fund,
        "policy": policy,
        "created": created,
        "summary": ulip_service.ulip_summary(conn, user["id"]),
    }


@router.put("/policies/{policy_id}/funds/{fund_id}")
def update_fund(
    policy_id: str,
    fund_id: str,
    payload: UlipFundInput,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    try:
        fund, policy, _ = ulip_service.save_fund(
            conn, user["id"], policy_id, payload.model_dump(), fund_id=fund_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit(conn, user["id"], "ulip.fund_updated", fund["fund_name"], request)
    return {
        "fund": fund,
        "policy": policy,
        "summary": ulip_service.ulip_summary(conn, user["id"]),
    }


@router.delete("/policies/{policy_id}/funds/{fund_id}")
def delete_fund(
    policy_id: str,
    fund_id: str,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    policy = ulip_service.delete_fund(conn, user["id"], policy_id, fund_id)
    if policy is None:
        raise HTTPException(status_code=404, detail="ULIP fund not found")
    audit(conn, user["id"], "ulip.fund_deleted", fund_id, request)
    return {
        "message": "ULIP fund deleted",
        "policy": policy,
        "summary": ulip_service.ulip_summary(conn, user["id"]),
    }


def _refresh_response(conn, user_id: str, policy_id: str | None):
    try:
        return ulip_service.refresh_nav(conn, user_id, policy_id=policy_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/refresh-nav")
def refresh_all_nav(
    request: Request,
    policy_id: str | None = Query(None),
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    result = _refresh_response(conn, user["id"], policy_id)
    audit(
        conn, user["id"], "ulip.nav_refresh",
        f"verified {result['refreshed_count']}; unchanged {result['failed_count']}", request,
    )
    return result


@router.post("/policies/{policy_id}/refresh-nav")
def refresh_policy_nav(
    policy_id: str,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    result = _refresh_response(conn, user["id"], policy_id)
    audit(
        conn, user["id"], "ulip.nav_refresh",
        f"policy {policy_id}: verified {result['refreshed_count']}; unchanged {result['failed_count']}",
        request,
    )
    return result


@router.post("/sample-data", status_code=201)
def load_sample_data(
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    summary, created = ulip_service.create_sample_data(conn, user["id"])
    audit(
        conn, user["id"], "ulip.sample_data",
        "created" if created else "already present", request,
    )
    return {
        "created": created,
        "message": (
            "Sample ICICI Life LifeTime Pension Maxima policies loaded."
            if created else
            "Sample ULIP policies are already present; no duplicate policies were created."
        ),
        "summary": summary,
    }
