from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile

from ..db import db_dependency
from ..deps import audit, get_current_user
from ..schemas import BulkDeleteRequest, MutualFundCommitRequest, MutualFundInput
from ..services import mutual_funds as mf_service

router = APIRouter(prefix="/api/mutual-funds", tags=["mutual funds"])
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


def _risk_category(conn: sqlite3.Connection, user_id: str) -> str | None:
    row = conn.execute("SELECT risk_category FROM profiles WHERE user_id=?", (user_id,)).fetchone()
    return row["risk_category"] if row else None


@router.get("")
def mutual_fund_summary(
    conn: sqlite3.Connection = Depends(db_dependency), user: dict = Depends(get_current_user)
):
    return mf_service.portfolio_summary(conn, user["id"], _risk_category(conn, user["id"]))


@router.get("/holdings")
def mutual_fund_holdings(
    conn: sqlite3.Connection = Depends(db_dependency), user: dict = Depends(get_current_user)
):
    funds = mf_service.list_funds(conn, user["id"])
    return {"funds": funds, "count": len(funds)}


@router.get("/search")
def search_schemes(
    q: str = Query(min_length=2, max_length=120),
    user: dict = Depends(get_current_user),
):
    results = mf_service.search_schemes(q)
    return {"query": q, "results": results, "count": len(results)}


@router.post("/import/preview")
async def preview_import(
    file: UploadFile = File(...),
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    filename = file.filename or "upload.csv"
    suffix = Path(filename).suffix.lower()
    if suffix not in {".csv", ".xlsx", ".xls", ".pdf"}:
        raise HTTPException(status_code=400, detail="Upload a CSV, Excel or PDF statement")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds 10 MB")
    try:
        parsed = mf_service.parse_upload(filename, content)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not parse statement: {str(exc)[:200]}")
    enriched, enrich_warnings = mf_service.enrich_drafts(parsed.get("drafts", []))
    drafts = mf_service.annotate_drafts(conn, user["id"], enriched)
    return {
        "drafts": drafts,
        "warnings": parsed.get("warnings", []) + enrich_warnings,
        "format": parsed.get("format"),
        "count": len(drafts),
        "note": "Review and correct every extracted row before committing. Nothing has been saved yet.",
    }


@router.post("/import/commit")
def commit_import(
    payload: MutualFundCommitRequest,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    if not payload.funds:
        raise HTTPException(status_code=400, detail="No reviewed rows were supplied")
    result = mf_service.commit_import(conn, user["id"], payload.funds)
    audit(conn, user["id"], "mutual_funds.imported", str(result), request)
    return {
        **result,
        "summary": mf_service.portfolio_summary(conn, user["id"], _risk_category(conn, user["id"])),
    }


@router.post("/refresh-nav")
def refresh_nav(
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    result = mf_service.refresh_navs(conn, user["id"])
    audit(conn, user["id"], "mutual_funds.nav_refreshed", str(result), request)
    return {**result, "summary": mf_service.portfolio_summary(conn, user["id"], _risk_category(conn, user["id"]))}


@router.post("", status_code=201)
def create_fund(
    payload: MutualFundInput,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    try:
        item, created = mf_service.save_fund(conn, user["id"], payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit(conn, user["id"], "mutual_funds.created", item["scheme_name"], request)
    return {"fund": item, "created": created}


@router.put("/{fund_id}")
def update_fund(
    fund_id: str,
    payload: MutualFundInput,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    try:
        item, _ = mf_service.save_fund(conn, user["id"], payload.model_dump(), fund_id=fund_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit(conn, user["id"], "mutual_funds.updated", item["scheme_name"], request)
    return {"fund": item}


@router.post("/bulk-delete")
def bulk_delete_funds(
    payload: BulkDeleteRequest,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    deleted = mf_service.delete_funds(conn, user["id"], payload.ids)
    audit(conn, user["id"], "mutual_funds.bulk_deleted", f"deleted={deleted} requested={len(payload.ids)}", request)
    return {"deleted": deleted, "message": f"{deleted} mutual fund holding(s) deleted"}


@router.delete("/{fund_id}")
def delete_fund(
    fund_id: str,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    if not mf_service.delete_fund(conn, user["id"], fund_id):
        raise HTTPException(status_code=404, detail="Mutual fund holding not found")
    audit(conn, user["id"], "mutual_funds.deleted", fund_id, request)
    return {"message": "Mutual fund holding deleted"}
