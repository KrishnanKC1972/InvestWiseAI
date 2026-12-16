from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..db import db_dependency
from ..deps import audit, get_current_user
from ..schemas import PropertyInput
from ..services import properties as property_service

router = APIRouter(prefix="/api/properties", tags=["properties"])


@router.get("")
def properties_summary(
    property_type: str | None = Query(None),
    location: str | None = Query(None),
    ownership_type: str | None = Query(None),
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    return property_service.property_summary(
        conn, user["id"],
        property_type=property_type, location=location, ownership_type=ownership_type,
    )


@router.get("/{property_id}")
def property_detail(
    property_id: str,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    item = property_service.get_property(conn, user["id"], property_id)
    if not item:
        raise HTTPException(status_code=404, detail="Property not found")
    return {"property": item}


@router.post("", status_code=201)
def create_property(
    payload: PropertyInput,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    try:
        item, created = property_service.save_property(conn, user["id"], payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit(conn, user["id"], "property.created", item["name"], request)
    return {"property": item, "created": created, "summary": property_service.property_summary(conn, user["id"])}


@router.put("/{property_id}")
def update_property(
    property_id: str,
    payload: PropertyInput,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    try:
        item, _ = property_service.save_property(conn, user["id"], payload.model_dump(), property_id=property_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit(conn, user["id"], "property.updated", item["name"], request)
    return {"property": item, "summary": property_service.property_summary(conn, user["id"])}


@router.delete("/{property_id}")
def delete_property(
    property_id: str,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    if not property_service.delete_property(conn, user["id"], property_id):
        raise HTTPException(status_code=404, detail="Property not found")
    audit(conn, user["id"], "property.deleted", property_id, request)
    return {"message": "Property deleted", "summary": property_service.property_summary(conn, user["id"])}


@router.get("/{property_id}/valuations")
def property_valuations(
    property_id: str,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    if not property_service.get_property(conn, user["id"], property_id):
        raise HTTPException(status_code=404, detail="Property not found")
    return {"property_id": property_id, "valuations": property_service.list_valuations(conn, user["id"], property_id)}
