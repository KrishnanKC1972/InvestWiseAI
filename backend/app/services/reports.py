from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
from pypdf import PdfReader

from ..config import settings
from . import agentic_rag, vector_store
from .demo_data import COMPANY_NAMES

CHUNK_SIZE = 1200
CHUNK_OVERLAP = 180
MAX_SEARCH_RESULTS = 6


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_symbol(symbol: str) -> str:
    symbol = re.sub(r"[^A-Z0-9&_-]", "", symbol.upper())
    if not symbol:
        raise ValueError("Invalid symbol")
    return symbol


def _report_dir(user_id: str, symbol: str, financial_year: str) -> Path:
    return (
        settings.reports_root / user_id / "portfolios" / "reports"
        / _safe_symbol(symbol) / financial_year
    )


def _hash_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _extract_pdf(content: bytes) -> tuple[list[str], dict]:
    import io

    reader = PdfReader(io.BytesIO(content))
    pages = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text() or "")
        except Exception:
            pages.append("")
    metadata = {}
    try:
        if reader.metadata:
            metadata = {str(k): str(v) for k, v in reader.metadata.items() if v is not None}
    except Exception:
        metadata = {}
    return pages, {"pages": len(reader.pages), "pdf_metadata": metadata}


def _chunks(pages: list[str]) -> list[dict]:
    output = []
    index = 0
    for page_number, text in enumerate(pages, start=1):
        clean = re.sub(r"[ \t]+", " ", text)
        clean = re.sub(r"\n{3,}", "\n\n", clean).strip()
        if not clean:
            continue
        start = 0
        while start < len(clean):
            end = min(len(clean), start + CHUNK_SIZE)
            segment = clean[start:end].strip()
            if segment:
                output.append(
                    {
                        "chunk_index": index,
                        "page": page_number,
                        "text": segment,
                        "section": agentic_rag.section_for_text(segment),
                    }
                )
                index += 1
            if end >= len(clean):
                break
            start = max(start + 1, end - CHUNK_OVERLAP)
    return output


def list_reports(conn: sqlite3.Connection, user_id: str, symbol: str | None = None) -> list[dict]:
    query = "SELECT * FROM reports WHERE user_id = ?"
    params: list = [user_id]
    if symbol:
        query += " AND symbol = ?"
        params.append(_safe_symbol(symbol))
    query += " ORDER BY uploaded_at DESC"
    rows = conn.execute(query, params).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        path = Path(item["file_path"])
        valid = path.exists() and _hash_bytes(path.read_bytes()) == item["sha256"] if path.exists() else False
        item["cache_valid"] = valid
        item["cache_status"] = "valid" if valid else "missing_or_corrupt"
        item["download_url"] = f"/api/reports/download/{item['id']}"
        try:
            item["metadata"] = json.loads(item.pop("metadata_json") or "{}")
        except json.JSONDecodeError:
            item["metadata"] = {}
            item.pop("metadata_json", None)
        items.append(item)
    return items


def save_report(
    conn: sqlite3.Connection,
    user_id: str,
    symbol: str,
    exchange: str,
    financial_year: str,
    filename: str,
    content: bytes,
    source_url: str | None = None,
) -> tuple[dict, bool]:
    symbol = _safe_symbol(symbol)
    primary_sha = _hash_bytes(content)
    existing = conn.execute(
        "SELECT * FROM reports WHERE user_id=? AND symbol=? AND exchange=? AND financial_year=? AND sha256=?",
        (user_id, symbol, exchange.upper(), financial_year, primary_sha),
    ).fetchone()
    if existing:
        items = [i for i in list_reports(conn, user_id, symbol) if i["id"] == existing["id"]]
        return (items[0] if items else dict(existing)), True

    folder = _report_dir(user_id, symbol, financial_year)
    folder.mkdir(parents=True, exist_ok=True)
    same_version = conn.execute(
        "SELECT COUNT(*) FROM reports WHERE user_id=? AND symbol=? AND financial_year=?",
        (user_id, symbol, financial_year),
    ).fetchone()[0]
    pdf_name = "annual_report.pdf" if same_version == 0 else f"annual_report_{primary_sha[:8]}.pdf"
    pdf_path = folder / pdf_name
    pdf_path.write_bytes(content)

    pages, extraction_meta = _extract_pdf(content)
    text = "\n\n".join(f"--- Page {i} ---\n{text}" for i, text in enumerate(pages, 1))
    text_path = folder / ("extracted_text.txt" if same_version == 0 else f"extracted_text_{primary_sha[:8]}.txt")
    text_path.write_text(text, encoding="utf-8")
    chunk_list = _chunks(pages)

    report_id = str(uuid.uuid4())
    version = same_version + 1
    extraction_status = "extracted" if text.strip() else "failed"
    metadata = {
        "symbol": symbol,
        "company_name": COMPANY_NAMES.get(symbol, symbol),
        "exchange": exchange.upper(),
        "financial_year": financial_year,
        "version": version,
        "document_hash": primary_sha,
        "sha256": primary_sha,
        "source_url": source_url,
        "download_date": _now(),
        "uploaded_at": _now(),
        "original_filename": filename,
        "file": pdf_name,
        "extracted_text": text_path.name,
        "extraction_status": extraction_status,
        "chunks": len(chunk_list),
        **extraction_meta,
        "data_type": "user_supplied_document",
        "note": "Report supplied by the user; extraction is mechanical and may miss complex tables.",
    }
    (folder / ("metadata.json" if same_version == 0 else f"metadata_{primary_sha[:8]}.json")).write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    with conn:
        conn.execute(
            """INSERT INTO reports
               (id,user_id,symbol,exchange,financial_year,filename,file_path,sha256,size_bytes,
                source_url,status,extracted_chars,uploaded_at,metadata_json)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                report_id, user_id, symbol, exchange.upper(), financial_year, filename,
                str(pdf_path), primary_sha, len(content), source_url, "ready",
                len(text), _now(), json.dumps(metadata),
            ),
        )
        conn.executemany(
            "INSERT INTO report_chunks (report_id, chunk_index, page, text) VALUES (?,?,?,?)",
            [(report_id, c["chunk_index"], c["page"], c["text"]) for c in chunk_list],
        )
        conn.execute(
            "INSERT INTO audit_logs (user_id, action, detail, created_at) VALUES (?,?,?,?)",
            (user_id, "report.saved", f"{symbol} {financial_year} {primary_sha[:12]}", _now()),
        )
    indexed = vector_store.index_chunks(
        user_id, report_id, symbol, financial_year, exchange.upper(), chunk_list, source_url
    )
    metadata["vector_index"] = "chromadb" if indexed else "keyword_fallback"
    (folder / ("metadata.json" if same_version == 0 else f"metadata_{primary_sha[:8]}.json")).write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    conn.execute(
        "UPDATE reports SET metadata_json=? WHERE id=?", (json.dumps(metadata), report_id)
    )
    conn.commit()
    row = conn.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
    item = dict(row)
    item["metadata"] = metadata
    item["cache_valid"] = True
    item["cache_status"] = "valid"
    item.pop("metadata_json", None)
    return item, False


def search_reports(
    conn: sqlite3.Connection, user_id: str, query: str, symbol: str | None = None, limit: int = MAX_SEARCH_RESULTS
) -> dict:
    terms = [t.lower() for t in re.findall(r"[a-zA-Z0-9]{3,}", query)]
    if not terms:
        return {"query": query, "results": [], "note": "Enter at least one search term of three or more characters."}
    context = agentic_rag.retrieve(conn, user_id, query, _safe_symbol(symbol) if symbol else None, limit)
    results = context["passages"]
    backend = context["backend"]
    note = (
        "AgenticRAG multi-query retrieval over user-supplied PDFs using a deterministic offline "
        "embedding. The latest financial year per symbol is prioritised; open the cited page to "
        "verify context."
        if backend == "chromadb"
        else (
            "Keyword retrieval over user-supplied PDFs (ChromaDB returned no passage above the "
            "similarity floor). The latest financial year per symbol is prioritised; open the cited "
            "page to verify context."
        )
    )
    return {
        "query": query,
        "results": results,
        "count": len(results),
        "backend": backend,
        "queries": context["queries"],
        "latest_by_symbol": context["latest_by_symbol"],
        "note": note,
    }


def download_report(
    conn: sqlite3.Connection,
    user_id: str,
    symbol: str,
    exchange: str,
    financial_year: str,
    source_url: str,
    extra_allowed_hosts: list[str] | None = None,
) -> tuple[dict, bool]:
    if not settings.allow_report_download:
        raise PermissionError(
            "Automatic report download is disabled. Upload the authorized PDF instead, or enable "
            "ALLOW_REPORT_DOWNLOAD after confirming source terms."
        )
    allowed_hosts = list(settings.allowed_report_hosts)
    for host in extra_allowed_hosts or []:
        cleaned = str(host).strip().lower()
        if cleaned and cleaned not in allowed_hosts:
            allowed_hosts.append(cleaned)

    def validate_url(url: str) -> None:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme not in {"https", "http"}:
            raise ValueError("Only http(s) URLs are allowed")
        if not any(
            host == allowed or host.endswith("." + allowed)
            for allowed in allowed_hosts
        ):
            raise ValueError(f"Host '{host}' is not on the authorized report-source allowlist")

    validate_url(source_url)
    max_bytes = settings.report_max_mb * 1024 * 1024

    def _fetch(client: httpx.Client) -> httpx.Response:
        current_url = source_url
        response: httpx.Response | None = None
        for _ in range(5):
            response = client.get(current_url)
            if 300 <= response.status_code < 400:
                location = response.headers.get("location")
                if not location:
                    raise ValueError("Report source returned a redirect without a location")
                current_url = urljoin(current_url, location)
                validate_url(current_url)
                continue
            break
        if response is None:
            raise ValueError("No response from the report source")
        response.raise_for_status()
        return response

    attempts = max(1, settings.report_download_retries + 1)
    content: bytes | None = None
    with httpx.Client(timeout=30, follow_redirects=False) as client:
        for attempt in range(attempts):
            try:
                response = _fetch(client)
                content = response.content
                break
            except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
                retryable = status is None or status == 429 or status >= 500
                if not retryable or attempt == attempts - 1:
                    raise
                time.sleep(min(0.5 * (2 ** attempt), 4.0))
    if content is None:
        raise ValueError("Report download failed after retries")
    if len(content) > max_bytes:
        raise ValueError("Report exceeds the configured size limit")
    if not content.startswith(b"%PDF"):
        raise ValueError("The source did not return a PDF document")
    return save_report(
        conn, user_id, symbol, exchange, financial_year, f"{symbol}_{financial_year}.pdf",
        content, source_url,
    )


def delete_report(conn: sqlite3.Connection, user_id: str, report_id: str) -> bool:
    row = conn.execute(
        "SELECT * FROM reports WHERE id=? AND user_id=?", (report_id, user_id)
    ).fetchone()
    if not row:
        return False
    path = Path(row["file_path"])
    try:
        if path.exists():
            path.unlink()
    except OSError:
        pass
    vector_store.delete_chunks(report_id)
    with conn:
        conn.execute("DELETE FROM report_chunks WHERE report_id=?", (report_id,))
        conn.execute("DELETE FROM reports WHERE id=? AND user_id=?", (report_id, user_id))
        conn.execute(
            "INSERT INTO audit_logs (user_id, action, detail, created_at) VALUES (?,?,?,?)",
            (user_id, "report.deleted", report_id, _now()),
        )
    return True


# --- Manifest-driven ingestion (last N years) ---------------------------------

FY_PATTERN = re.compile(r"^FY\d{4}(-\d{2,4})?$")


def _normalise_manifest_entry(item: dict) -> dict | None:
    financial_year = str(item.get("financial_year") or "").strip()
    source_url = str(item.get("source_url") or "").strip()
    if not FY_PATTERN.match(financial_year) or not source_url:
        return None
    parsed = urlparse(source_url)
    if parsed.scheme not in {"https", "http"} or not parsed.hostname:
        return None
    return {
        "financial_year": financial_year,
        "source_url": source_url,
        "title": item.get("title"),
        "report_type": item.get("report_type") or "annual_report",
    }


def load_manifest(path: Path | None = None) -> dict:
    """Load the admin-curated manifest of official report URLs per symbol."""
    path = path or settings.report_manifest_path
    if not path.exists():
        return {"version": 1, "symbols": {}}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read report manifest: {str(exc)[:200]}") from exc
    raw_symbols = raw.get("symbols") if isinstance(raw, dict) else None
    if raw_symbols is None and isinstance(raw, dict):
        raw_symbols = {k: v for k, v in raw.items() if not k.startswith("_")}
    symbols: dict[str, dict] = {}
    for key, entry in (raw_symbols or {}).items():
        if not isinstance(entry, dict):
            continue
        try:
            symbol = _safe_symbol(key)
        except ValueError:
            continue
        reports = [
            item for item in (
                _normalise_manifest_entry(raw_item)
                for raw_item in entry.get("reports", [])
                if isinstance(raw_item, dict)
            )
            if item
        ]
        reports.sort(key=lambda item: agentic_rag.fy_sort_key(item["financial_year"]), reverse=True)
        symbols[symbol] = {
            "company": entry.get("company") or symbol,
            "exchange": (entry.get("exchange") or "NSE").upper(),
            "reports": reports,
        }
    return {"version": raw.get("version", 1) if isinstance(raw, dict) else 1, "symbols": symbols}


def manifest_status(conn: sqlite3.Connection, user_id: str, symbol: str) -> dict:
    symbol = _safe_symbol(symbol)
    entry = load_manifest()["symbols"].get(symbol)
    if not entry:
        return {
            "symbol": symbol,
            "company": symbol,
            "exchange": "NSE",
            "latest_financial_year": None,
            "entries": [],
            "count": 0,
            "note": (
                "No manifest entry exists for this symbol. Add official annual-report URLs to "
                f"{settings.report_manifest_path} or supply them when calling /sync."
            ),
        }
    rows = conn.execute(
        "SELECT id, financial_year, file_path FROM reports WHERE user_id=? AND symbol=?",
        (user_id, symbol),
    ).fetchall()
    cached = {
        row["financial_year"]: row
        for row in rows
        if Path(row["file_path"]).exists()
    }
    latest = entry["reports"][0]["financial_year"] if entry["reports"] else None
    entries = []
    for item in entry["reports"]:
        row = cached.get(item["financial_year"])
        entries.append(
            {
                **item,
                "cached": bool(row),
                "report_id": row["id"] if row else None,
                "is_latest": item["financial_year"] == latest,
            }
        )
    return {
        "symbol": symbol,
        "company": entry["company"],
        "exchange": entry["exchange"],
        "latest_financial_year": latest,
        "entries": entries,
        "count": len(entries),
    }


def sync_symbol_reports(
    conn: sqlite3.Connection,
    user_id: str,
    symbol: str,
    exchange: str | None = None,
    entries: list[dict] | None = None,
    years: int | None = None,
) -> dict:
    """Download the last N years of reports for a symbol, cache them and index them.

    Older years are retained and indexed; the latest financial year is prioritised during
    retrieval. Existing valid downloads are reused via SHA-256 deduplication.
    """
    symbol = _safe_symbol(symbol)
    manifest_entry = load_manifest()["symbols"].get(symbol, {})
    raw_entries = entries if entries is not None else manifest_entry.get("reports", [])
    normalised = [
        item for item in (
            _normalise_manifest_entry(item) for item in raw_entries if isinstance(item, dict)
        )
        if item
    ]
    if not normalised:
        raise ValueError(
            f"No report URLs are configured for {symbol}. Add official annual-report links to "
            f"{settings.report_manifest_path} or pass them in the request body."
        )
    normalised.sort(key=lambda item: agentic_rag.fy_sort_key(item["financial_year"]), reverse=True)
    wanted = max(1, years or settings.report_history_years)
    normalised = normalised[:wanted]
    exchange = (exchange or manifest_entry.get("exchange") or "NSE").upper()
    latest_fy = normalised[0]["financial_year"]
    # Only hosts declared in the admin-curated manifest are trusted. Request-body
    # entries must stay within that set (or the configured allowlist), otherwise a
    # caller could point the downloader at arbitrary or internal hosts.
    extra_hosts = [
        host for host in (
            urlparse(item["source_url"]).hostname
            for item in manifest_entry.get("reports", [])
            if isinstance(item, dict) and item.get("source_url")
        )
        if host
    ]

    results = []
    downloaded = cached_count = failed = 0
    for item in normalised:
        financial_year = item["financial_year"]
        source_url = item["source_url"]
        existing = conn.execute(
            "SELECT id, file_path FROM reports WHERE user_id=? AND symbol=? AND financial_year=?",
            (user_id, symbol, financial_year),
        ).fetchone()
        if existing and Path(existing["file_path"]).exists():
            cached_count += 1
            results.append(
                {
                    "financial_year": financial_year,
                    "source_url": source_url,
                    "status": "cached",
                    "report_id": existing["id"],
                    "is_latest": financial_year == latest_fy,
                }
            )
            continue
        try:
            report, _ = download_report(
                conn, user_id, symbol, exchange, financial_year,
                f"{symbol}_{financial_year}.pdf", source_url,
                extra_allowed_hosts=extra_hosts,
            )
            downloaded += 1
            results.append(
                {
                    "financial_year": financial_year,
                    "source_url": source_url,
                    "status": "downloaded",
                    "report_id": report.get("id"),
                    "is_latest": financial_year == latest_fy,
                }
            )
        except Exception as exc:
            failed += 1
            results.append(
                {
                    "financial_year": financial_year,
                    "source_url": source_url,
                    "status": "failed",
                    "error": str(exc)[:240],
                    "is_latest": financial_year == latest_fy,
                }
            )

    with conn:
        conn.execute(
            "INSERT INTO audit_logs (user_id, action, detail, created_at) VALUES (?,?,?,?)",
            (user_id, "report.sync", f"{symbol} {downloaded} downloaded {cached_count} cached {failed} failed", _now()),
        )
    return {
        "symbol": symbol,
        "exchange": exchange,
        "latest_financial_year": latest_fy,
        "requested": len(normalised),
        "downloaded": downloaded,
        "cached": cached_count,
        "failed": failed,
        "results": results,
        "note": (
            "All requested years are retained and indexed; the latest financial year is prioritised "
            "during AgenticRAG retrieval. Older years remain available as historical context."
        ),
    }


def reindex_symbol(conn: sqlite3.Connection, user_id: str, symbol: str) -> dict:
    """Rebuild the vector index for every cached report of a symbol."""
    symbol = _safe_symbol(symbol)
    rows = conn.execute(
        "SELECT * FROM reports WHERE user_id=? AND symbol=?", (user_id, symbol)
    ).fetchall()
    latest = None
    indexed = 0
    for row in rows:
        if latest is None or agentic_rag.fy_sort_key(row["financial_year"]) > agentic_rag.fy_sort_key(latest):
            latest = row["financial_year"]
        chunk_rows = conn.execute(
            "SELECT chunk_index, page, text FROM report_chunks WHERE report_id=? ORDER BY chunk_index",
            (row["id"],),
        ).fetchall()
        chunks = [
            {
                "chunk_index": chunk["chunk_index"],
                "page": chunk["page"],
                "text": chunk["text"],
                "section": agentic_rag.section_for_text(chunk["text"]),
            }
            for chunk in chunk_rows
        ]
        vector_store.delete_chunks(row["id"])
        if vector_store.index_chunks(
            user_id, row["id"], row["symbol"], row["financial_year"], row["exchange"],
            chunks, row["source_url"],
        ):
            indexed += 1
    with conn:
        conn.execute(
            "INSERT INTO audit_logs (user_id, action, detail, created_at) VALUES (?,?,?,?)",
            (user_id, "report.reindexed", f"{symbol} {indexed}/{len(rows)}", _now()),
        )
    return {
        "symbol": symbol,
        "reports": len(rows),
        "indexed": indexed,
        "latest_financial_year": latest,
    }
