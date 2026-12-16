from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query

from ..agents.advisory import answer_question
from ..config import DISCLAIMER
from ..db import db_dependency
from ..deps import get_current_user
from ..schemas import ChatRequest

router = APIRouter(prefix="/api/chat", tags=["advisory chat"])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@router.get("/conversations")
def conversations(conn: sqlite3.Connection = Depends(db_dependency), user: dict = Depends(get_current_user)):
    rows = conn.execute(
        """SELECT conversation_id, MIN(created_at) AS started_at, MAX(created_at) AS last_at,
                  COUNT(*) AS messages
           FROM chat_messages WHERE user_id=? GROUP BY conversation_id
           ORDER BY last_at DESC LIMIT 20""",
        (user["id"],),
    ).fetchall()
    return {"conversations": [dict(row) for row in rows]}


@router.get("/history")
def history(
    conversation_id: str = Query(min_length=1),
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    rows = conn.execute(
        "SELECT role, content, citations_json, created_at FROM chat_messages "
        "WHERE user_id=? AND conversation_id=? ORDER BY id",
        (user["id"], conversation_id),
    ).fetchall()
    messages = []
    for row in rows:
        item = dict(row)
        item["citations"] = json.loads(item.pop("citations_json") or "[]")
        messages.append(item)
    return {"conversation_id": conversation_id, "messages": messages}


@router.post("")
def chat(
    payload: ChatRequest,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    conversation_id = payload.conversation_id or str(uuid.uuid4())
    existing = conn.execute(
        "SELECT id FROM chat_messages WHERE user_id=? AND conversation_id=? LIMIT 1",
        (user["id"], conversation_id),
    ).fetchone()
    if payload.conversation_id and not existing:
        raise HTTPException(status_code=404, detail="Conversation not found")

    rows = conn.execute(
        "SELECT role, content FROM chat_messages WHERE user_id=? AND conversation_id=? "
        "ORDER BY id DESC LIMIT 8",
        (user["id"], conversation_id),
    ).fetchall()
    history = [dict(row) for row in reversed(rows)]

    conn.execute(
        "INSERT INTO chat_messages (user_id,conversation_id,role,content,citations_json,created_at) "
        "VALUES (?,?,?,?,?,?)",
        (user["id"], conversation_id, "user", payload.message, "[]", _now()),
    )
    conn.commit()

    try:
        result = answer_question(conn, user["id"], payload.message, history, conversation_id)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Advisory workflow failed: {str(exc)[:240]}")

    conn.execute(
        "INSERT INTO chat_messages (user_id,conversation_id,role,content,citations_json,created_at) "
        "VALUES (?,?,?,?,?,?)",
        (
            user["id"], conversation_id, "assistant", result["answer"],
            json.dumps(result.get("citations", [])), _now(),
        ),
    )
    conn.commit()
    return {
        **result,
        "conversation_id": conversation_id,
        "disclaimer": DISCLAIMER,
    }
