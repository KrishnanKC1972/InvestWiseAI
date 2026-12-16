from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request

from ..db import db_dependency
from ..deps import audit, get_current_user
from ..schemas import ProfileInput
from ..services.risk import QUESTIONNAIRE, assess

router = APIRouter(prefix="/api/profile", tags=["profile"])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_profile(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["goals"] = json.loads(data.pop("goals_json") or "[]")
    data["risk_answers"] = json.loads(data.pop("risk_answers_json") or "{}")
    data.pop("risk_rationale_json", None)
    return data


def get_profile_row(conn: sqlite3.Connection, user_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM profiles WHERE user_id=?", (user_id,)).fetchone()
    return _row_to_profile(row) if row else None


@router.get("/questionnaire")
def questionnaire(user: dict = Depends(get_current_user)):
    return {
        "questions": QUESTIONNAIRE,
        "instructions": (
            "Answer all seven questions. These measure willingness to accept risk. Financial capacity "
            "is calculated separately from objective profile fields; conversational statements do not "
            "override the questionnaire."
        ),
        "scoring": "Each answer scores 0-4. At least four answers are required for a classification.",
    }


@router.get("")
def get_profile(conn: sqlite3.Connection = Depends(db_dependency), user: dict = Depends(get_current_user)):
    profile = get_profile_row(conn, user["id"])
    return {
        "profile": profile,
        "assessment": assess(profile) if profile else None,
        "questionnaire": QUESTIONNAIRE,
    }


@router.get("/assessments")
def assessment_history(
    conn: sqlite3.Connection = Depends(db_dependency), user: dict = Depends(get_current_user)
):
    rows = conn.execute(
        "SELECT version, tolerance_score, capacity_score, risk_category, overall_score, "
        "rationale_json, created_at FROM profile_assessments WHERE user_id=? ORDER BY version DESC",
        (user["id"],),
    ).fetchall()
    history = []
    for row in rows:
        item = dict(row)
        try:
            item["rationale"] = json.loads(item.pop("rationale_json") or "{}")
        except json.JSONDecodeError:
            item["rationale"] = {}
        history.append(item)
    return {"assessments": history, "count": len(history)}


@router.put("")
def save_profile(
    payload: ProfileInput,
    request: Request,
    conn: sqlite3.Connection = Depends(db_dependency),
    user: dict = Depends(get_current_user),
):
    data = payload.model_dump()
    assessment = assess(data)
    now = _now()
    conn.execute(
        """INSERT INTO profiles
           (user_id,age,annual_income,investable_surplus,goals_json,horizon_years,emergency_fund_months,
            obligations,existing_investments,liabilities,experience,liquidity_need,risk_answers_json,
            tolerance_score,capacity_score,risk_category,risk_rationale_json,updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(user_id) DO UPDATE SET
             age=excluded.age, annual_income=excluded.annual_income,
             investable_surplus=excluded.investable_surplus, goals_json=excluded.goals_json,
             horizon_years=excluded.horizon_years, emergency_fund_months=excluded.emergency_fund_months,
             obligations=excluded.obligations, existing_investments=excluded.existing_investments,
             liabilities=excluded.liabilities, experience=excluded.experience,
             liquidity_need=excluded.liquidity_need, risk_answers_json=excluded.risk_answers_json,
             tolerance_score=excluded.tolerance_score, capacity_score=excluded.capacity_score,
             risk_category=excluded.risk_category, risk_rationale_json=excluded.risk_rationale_json,
             updated_at=excluded.updated_at""",
        (
            user["id"], data["age"], data["annual_income"], data["investable_surplus"],
            json.dumps(data["goals"]), data["horizon_years"], data["emergency_fund_months"],
            data["obligations"], data["existing_investments"], data["liabilities"],
            data["experience"], data["liquidity_need"], json.dumps(data["risk_answers"]),
            assessment["tolerance_score"], assessment["capacity_score"],
            assessment["risk_category"], json.dumps(assessment), now,
        ),
    )
    version = conn.execute(
        "SELECT COALESCE(MAX(version), 0) + 1 FROM profile_assessments WHERE user_id=?",
        (user["id"],),
    ).fetchone()[0]
    conn.execute(
        """INSERT INTO profile_assessments
           (user_id, version, tolerance_score, capacity_score, risk_category, overall_score,
            rationale_json, created_at)
           VALUES (?,?,?,?,?,?,?,?)""",
        (
            user["id"], version, assessment["tolerance_score"], assessment["capacity_score"],
            assessment["risk_category"], assessment.get("overall_score"),
            json.dumps(assessment), now,
        ),
    )
    conn.commit()
    audit(conn, user["id"], "profile.saved", f"v{version} {assessment['risk_category']}", request)
    profile = get_profile_row(conn, user["id"])
    return {
        "profile": profile,
        "assessment": assessment,
        "assessment_version": version,
        "questionnaire": QUESTIONNAIRE,
    }
