from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse

from ..config import settings
from ..db import db_dependency
from ..deps import audit, get_current_user
from ..schemas import ReportFetchRequest, ReportSyncRequest
from ..services import agentic_rag
from ..services.reports import (
    delete_report,
    download_report,
    list_reports,
    load_manifest,
    manifest_status,
    reindex_symbol,
    save_report,
    search_reports,
    sync_symbol_reports,
)

router = APIRouter(prefix="/api/reports", tags=["reports"])
FY_PATTERN = re.compile(r"^FY\d{4}(-\d{2,4})?$")


@router.get("")
def all_reports(conn: sqlite3.Connection = Depends(db_dependency), user: dict = Depends(get_current_user)):
    reports = list_reports(conn, user["id"])
    return {"reports": reports, "count": len(reports), "cache_root": str(settings.reports_root / user["id"])}


@router.get("/search")
def search(
    q: str = Query(min_length=2, max_length=300),
    symbol: str | None = None,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    return search_reports(conn, user["id"], q, symbol)


@router.get("/ask")
def ask_reports(
    q: str = Query(min_length=2, max_length=500),
    symbol: str | None = None,
    limit: int = Query(6, ge=1, le=12),
    use_llm: bool = True,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    return agentic_rag.ask(conn, user["id"], q, symbol, limit, use_llm)


@router.get("/manifest")
def get_manifest(user: dict = Depends(get_current_user)):
    manifest = load_manifest()
    return {
        "version": manifest.get("version", 1),
        "symbols": manifest.get("symbols", {}),
        "count": len(manifest.get("symbols", {})),
        "manifest_path": str(settings.report_manifest_path),
    }


@router.get("/manifest/{symbol}")
def get_manifest_symbol(
    symbol: str,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    return manifest_status(conn, user["id"], symbol)


@router.get("/download/{report_id}")
def download(report_id: str, conn: sqlite3.Connection = Depends(db_dependency), user: dict = Depends(get_current_user)):
    row = conn.execute(
        "SELECT * FROM reports WHERE id=? AND user_id=?", (report_id, user["id"])
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Report not found")
    path = Path(row["file_path"])
    if not path.exists():
        raise HTTPException(status_code=410, detail="Cached report file is missing")
    return FileResponse(path, media_type="application/pdf", filename=row["filename"])


@router.get("/{symbol}")
def reports_for_symbol(
    symbol: str,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    items = list_reports(conn, user["id"], symbol.upper())
    return {"symbol": symbol.upper(), "reports": items, "count": len(items)}


@router.post("/{symbol}/upload", status_code=201)
async def upload_report(
    symbol: str,
    request: Request,
    file: UploadFile = File(...),
    financial_year: str = Form(...),
    exchange: str = Form("NSE"),
    source_url: str | None = Form(None),
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    if not FY_PATTERN.match(financial_year):
        raise HTTPException(status_code=400, detail="financial_year must look like FY2025")
    if exchange.upper() not in {"NSE", "BSE"}:
        raise HTTPException(status_code=400, detail="exchange must be NSE or BSE")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    if len(content) > settings.report_max_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File exceeds {settings.report_max_mb} MB")
    if not content.startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="Only PDF annual reports are accepted")
    try:
        report, cached = save_report(
            conn, user["id"], symbol.upper(), exchange.upper(), financial_year,
            file.filename or "annual_report.pdf", content, source_url,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not process PDF: {str(exc)[:200]}")
    if not cached:
        audit(conn, user["id"], "report.uploaded", f"{symbol} {financial_year}", request)
    return {
        "report": report,
        "cached": cached,
        "message": "A matching cached report was reused." if cached else "Report cached, extracted and indexed.",
    }


@router.post("/{symbol}/fetch")
def fetch_report(
    symbol: str,
    payload: ReportFetchRequest,
    request: Request,
    exchange: str = Query("NSE", pattern="^(NSE|BSE)$"),
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    try:
        report, cached = download_report(
            conn, user["id"], symbol.upper(), exchange, payload.financial_year, payload.source_url
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Download failed: {str(exc)[:200]}")
    if not cached:
        audit(conn, user["id"], "report.downloaded", payload.source_url, request)
    return {"report": report, "cached": cached}


@router.post("/{symbol}/sync")
def sync_reports(
    symbol: str,
    request: Request,
    payload: ReportSyncRequest | None = None,
    exchange: str = Query("NSE", pattern="^(NSE|BSE)$"),
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    entries = [entry.model_dump() for entry in payload.reports] if payload and payload.reports else None
    years = payload.years if payload else None
    try:
        summary = sync_symbol_reports(
            conn, user["id"], symbol.upper(), exchange, entries, years
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Report sync failed: {str(exc)[:200]}")
    audit(conn, user["id"], "report.synced", symbol.upper(), request)
    return summary


@router.post("/{symbol}/reindex")
def reindex_reports(
    symbol: str,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    try:
        summary = reindex_symbol(conn, user["id"], symbol.upper())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit(conn, user["id"], "report.reindexed", symbol.upper(), request)
    return summary


@router.delete("/{report_id}")
def remove_report(
    report_id: str,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    if not delete_report(conn, user["id"], report_id):
        raise HTTPException(status_code=404, detail="Report not found")
    audit(conn, user["id"], "report.deleted", report_id, request)
    return {"message": "Report deleted"}
