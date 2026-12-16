from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..db import db_dependency
from ..deps import audit, get_current_user
from ..schemas import OtherAssetInput
from ..services import assets as asset_service
from ..services import gold_rate as gold_rate_service

router = APIRouter(prefix="/api/assets", tags=["other assets"])


@router.get("/gold-rate")
def gold_rate(
    carat: int = Query(22, ge=1, le=24),
    force: bool = Query(False),
    user: dict = Depends(get_current_user),
):
    try:
        return gold_rate_service.get_gold_rate(carat, force=force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("")
def assets_summary(
    asset_type: str | None = Query(None),
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    if asset_type:
        items = [asset_service.asset_analysis(item) for item in asset_service.list_assets(conn, user["id"], asset_type)]
        return {"assets": items, "count": len(items), "asset_type": asset_type}
    return asset_service.asset_summary(conn, user["id"])


@router.post("", status_code=201)
def create_asset(
    payload: OtherAssetInput,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    try:
        item, created = asset_service.save_asset(conn, user["id"], payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit(conn, user["id"], "asset.saved", f"{item['asset_type']} {item['name']}", request)
    return {"asset": item, "created": created, "summary": asset_service.asset_summary(conn, user["id"])}


@router.put("/{asset_id}")
def update_asset(
    asset_id: str,
    payload: OtherAssetInput,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    try:
        item, _ = asset_service.save_asset(conn, user["id"], payload.model_dump(), asset_id=asset_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit(conn, user["id"], "asset.updated", f"{item['asset_type']} {item['name']}", request)
    return {"asset": item, "summary": asset_service.asset_summary(conn, user["id"])}


@router.delete("/{asset_id}")
def delete_asset(
    asset_id: str,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    if not asset_service.delete_asset(conn, user["id"], asset_id):
        raise HTTPException(status_code=404, detail="Asset not found")
    audit(conn, user["id"], "asset.deleted", asset_id, request)
    return {"message": "Asset deleted", "summary": asset_service.asset_summary(conn, user["id"])}
