from __future__ import annotations

import shutil
import sqlite3
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status

from ..config import settings
from ..db import db_dependency
from ..deps import audit, get_current_user
from ..schemas import AccountDeleteRequest, LoginRequest, RegisterRequest, TokenResponse, UserOut
from ..security import create_access_token, hash_password, verify_password
from ..services import vector_store

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@router.post("/register", response_model=TokenResponse, status_code=201)
def register(payload: RegisterRequest, request: Request, conn: sqlite3.Connection = Depends(db_dependency)):
    existing = conn.execute("SELECT id FROM users WHERE email=?", (payload.email,)).fetchone()
    if existing:
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    user_id = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO users (id,email,name,password_hash,created_at) VALUES (?,?,?,?,?)",
        (user_id, payload.email, payload.name.strip(), hash_password(payload.password), _now()),
    )
    conn.commit()
    audit(conn, user_id, "auth.register", payload.email, request)
    return TokenResponse(
        access_token=create_access_token(user_id, payload.email),
        user=UserOut(id=user_id, email=payload.email, name=payload.name.strip()),
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, conn: sqlite3.Connection = Depends(db_dependency)):
    email = payload.email.strip().lower()
    row = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if row is None or not verify_password(payload.password, row["password_hash"]):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    audit(conn, row["id"], "auth.login", email, request)
    return TokenResponse(
        access_token=create_access_token(row["id"], row["email"]),
        user=UserOut(id=row["id"], email=row["email"], name=row["name"]),
    )


@router.get("/me", response_model=UserOut)
def me(user: dict = Depends(get_current_user)):
    return UserOut(**user)


@router.post("/delete-account")
def delete_account(
    payload: AccountDeleteRequest,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    row = conn.execute("SELECT password_hash FROM users WHERE id=?", (user["id"],)).fetchone()
    if row is None or not verify_password(payload.password, row["password_hash"]):
        raise HTTPException(status_code=403, detail="Password confirmation failed")
    report_ids = [
        item["id"]
        for item in conn.execute("SELECT id FROM reports WHERE user_id=?", (user["id"],)).fetchall()
    ]
    for report_id in report_ids:
        vector_store.delete_chunks(report_id)
    conn.execute("DELETE FROM users WHERE id=?", (user["id"],))
    conn.execute("DELETE FROM audit_logs WHERE user_id=?", (user["id"],))
    conn.commit()
    user_dir = settings.reports_root / user["id"]
    if user_dir.exists():
        shutil.rmtree(user_dir, ignore_errors=True)
    statements_dir = settings.statements_root / user["id"]
    if statements_dir.exists():
        shutil.rmtree(statements_dir, ignore_errors=True)
    return {"message": "Account and locally stored reports and statements deleted."}
