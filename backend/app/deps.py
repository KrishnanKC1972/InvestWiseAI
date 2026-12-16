from __future__ import annotations

import sqlite3

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .db import db_dependency
from .security import decode_access_token

bearer = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    conn: sqlite3.Connection = Depends(db_dependency),
) -> dict:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    try:
        payload = decode_access_token(credentials.credentials)
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    row = conn.execute("SELECT id, email, name FROM users WHERE id=?", (payload.get("sub"),)).fetchone()
    if row is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    return dict(row)


def audit(conn: sqlite3.Connection, user_id: str | None, action: str, detail: str = "", request: Request | None = None) -> None:
    from datetime import datetime, timezone

    ip = None
    if request is not None and request.client is not None:
        ip = request.client.host
    conn.execute(
        "INSERT INTO audit_logs (user_id, action, detail, ip, created_at) VALUES (?,?,?,?,?)",
        (user_id, action, detail[:500], ip, datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()
