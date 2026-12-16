from __future__ import annotations

import logging
import sqlite3
import uuid
from datetime import datetime, timezone

from .config import settings
from .security import hash_password
from .services.market_data import get_sector
from .services.risk import QUESTIONNAIRE, assess

logger = logging.getLogger("investwise.seed")


DEMO_HOLDINGS = [
    ("RELIANCE", "NSE", 40, 1180.0, "2024-06-10"),
    ("TCS", "NSE", 12, 2950.0, "2024-08-22"),
    ("HDFCBANK", "NSE", 60, 815.0, "2025-01-15"),
    ("INFY", "NSE", 40, 1420.0, "2024-11-05"),
    ("ITC", "NSE", 150, 392.0, "2025-02-18"),
    ("TATAMOTORS", "NSE", 50, 635.0, "2025-03-12"),
    ("BHARTIARTL", "NSE", 30, 1480.0, "2024-09-30"),
]


def seed_demo(conn: sqlite3.Connection) -> None:
    if not settings.seed_demo:
        return
    existing = conn.execute("SELECT id FROM users WHERE email=?", (settings.demo_email,)).fetchone()
    if existing:
        return
    now = datetime.now(timezone.utc).isoformat()
    user_id = str(uuid.uuid4())
    try:
        conn.execute(
            "INSERT INTO users (id,email,name,password_hash,created_at) VALUES (?,?,?,?,?)",
            (user_id, settings.demo_email, "Demo Investor", hash_password(settings.demo_password), now),
        )
        answers = {q["id"]: 3 for q in QUESTIONNAIRE}
        profile = {
            "age": 32,
            "annual_income": 2_400_000,
            "investable_surplus": 800_000,
            "horizon_years": 8,
            "emergency_fund_months": 8,
            "obligations": "moderate",
            "experience": "intermediate",
            "liquidity_need": "medium",
            "liabilities": 500_000,
            "risk_answers": answers,
        }
        assessment = assess(profile)
        import json

        conn.execute(
            """INSERT INTO profiles
               (user_id,age,annual_income,investable_surplus,goals_json,horizon_years,
                emergency_fund_months,obligations,existing_investments,liabilities,experience,
                liquidity_need,risk_answers_json,tolerance_score,capacity_score,risk_category,
                risk_rationale_json,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                user_id, profile["age"], profile["annual_income"], profile["investable_surplus"],
                json.dumps(["Retirement", "Long-term wealth creation"]), profile["horizon_years"],
                profile["emergency_fund_months"], profile["obligations"], 0, profile["liabilities"],
                profile["experience"], profile["liquidity_need"], json.dumps(answers),
                assessment["tolerance_score"], assessment["capacity_score"],
                assessment["risk_category"], json.dumps(assessment), now,
            ),
        )
        for symbol, exchange, quantity, price, purchase_date in DEMO_HOLDINGS:
            conn.execute(
                """INSERT INTO holdings
                   (id,user_id,symbol,exchange,quantity,avg_price,purchase_date,sector,created_at,updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (
                    str(uuid.uuid4()), user_id, symbol, exchange, quantity, price, purchase_date,
                    get_sector(symbol), now, now,
                ),
            )
        conn.commit()
        logger.info("Seeded demo account %s", settings.demo_email)
    except sqlite3.IntegrityError:
        conn.rollback()
        logger.info("Demo seed skipped because data already exists")
