from __future__ import annotations

import hashlib
import os
import secrets
import shutil
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status

from ..config import settings
from ..db import db_dependency
from ..deps import audit, get_current_user
from ..schemas import (
    AccountDeleteRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserOut,
)
from ..security import create_access_token, hash_password, verify_password
from ..services import vector_store
from ..services.mailer import send_password_reset_email, smtp_configured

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


@router.post("/forgot-password")
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
):
    if settings.environment == "production" and not smtp_configured():
        raise HTTPException(
            status_code=503,
            detail="Password reset is not configured on this server yet. Please contact the administrator.",
        )
    generic_message = "If an account exists for that email, a password reset link has been sent."
    response: dict = {"message": generic_message}
    row = conn.execute(
        "SELECT id, email, name FROM users WHERE email=?", (payload.email,)
    ).fetchone()
    if row is None:
        return response
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=settings.password_reset_expire_minutes)
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    conn.execute("DELETE FROM password_reset_tokens WHERE user_id=?", (row["id"],))
    conn.execute(
        """INSERT INTO password_reset_tokens (user_id, token_hash, expires_at, created_at)
           VALUES (?,?,?,?)""",
        (row["id"], token_hash, expires_at.isoformat(), now.isoformat()),
    )
    conn.commit()
    base_url = settings.app_base_url
    if not os.getenv("APP_BASE_URL"):
        origin = request.headers.get("origin")
        if origin:
            base_url = origin.rstrip("/")
        elif request.url.hostname:
            base_url = f"{request.url.scheme}://{request.url.netloc}".rstrip("/")
    reset_url = f"{base_url}/reset-password?token={token}"
    mail_sent = send_password_reset_email(row["email"], row["name"], reset_url)
    audit(
        conn,
        row["id"],
        "auth.password_reset_request",
        "email" if mail_sent else "email_not_sent",
        request,
    )
    if settings.environment != "production":
        response["reset_url"] = reset_url
        response["reset_token"] = token
        if not mail_sent:
            response["message"] = (
                "Email delivery is not configured in this environment. "
                "Use the development reset link below."
            )
    return response


@router.post("/reset-password")
def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
):
    token_hash = hashlib.sha256(payload.token.encode()).hexdigest()
    row = conn.execute(
        """SELECT id, user_id, expires_at, used_at FROM password_reset_tokens
           WHERE token_hash=?""",
        (token_hash,),
    ).fetchone()
    now = datetime.now(timezone.utc)
    valid = False
    if row is not None and row["used_at"] is None:
        try:
            valid = datetime.fromisoformat(row["expires_at"]) > now
        except ValueError:
            valid = False
    if not valid:
        raise HTTPException(
            status_code=400,
            detail="This password reset link is invalid or has expired. Please request a new one.",
        )
    conn.execute(
        "UPDATE users SET password_hash=? WHERE id=?",
        (hash_password(payload.new_password), row["user_id"]),
    )
    conn.execute(
        "UPDATE password_reset_tokens SET used_at=? WHERE user_id=?",
        (now.isoformat(), row["user_id"]),
    )
    conn.commit()
    audit(conn, row["user_id"], "auth.password_reset", "completed", request)
    return {"message": "Password reset successfully. You can now sign in with your new password."}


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
